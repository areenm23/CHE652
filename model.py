"""
MRI supply-chain network design as a mixed-integer LINEAR program (PuLP + HiGHS).

Decisions
  z[b,a]          part b is manufactured in country a                         (binary)
  w[h]            final assembly happens in country h                         (binary)
  f[e,b,s,a,m]    component e for part b is bought in country s and moved to
                  part factory a by mode m (air / sea / local)                 (binary)
  g[b,a,h,m]      part b is moved from its factory a to assembly h by mode m  (binary)
  fa[e,s,h,m]     assembly item e (magnet, helium) bought in s, moved to h    (binary)
  k[h,m]          finished machines moved from h to the market by mode m      (binary)

Because a shipping arc is chosen as a whole (who, from where, to where, how), the cost of
each arc is a known number: purchase + freight + packaging + import duty are all
"cost of arc x binary". Nothing is multiplied by anything else, so the model is linear
and no NonConvex setting is needed (the old code needed it only because of y * y_BINARY).

The one place a product appears is import duty on parts and on the finished machine:
duty = rate of the importing country x customs value, and both the country and the value
depend on decisions. It is linearised exactly with one big-M constraint per country
(see `_add_duty`), using a tight M equal to the largest possible customs value.

Lead time (optional): for every part, slowest inbound component leg + part leg +
delivery leg <= max_lead_days, and likewise for the magnet/helium legs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time

import pulp

import data as D

MODES_INTL = ("air", "sea")


# ---------------------------------------------------------------------------
# Scenario = everything you might want to change between runs
# ---------------------------------------------------------------------------
@dataclass
class Scenario:
    name: str = "baseline"
    n_machines: int = 1                 # machines built with this network
    market: str = D.DEFAULT_MARKET      # where the machines are delivered
    max_lead_days: float | None = None  # None = no lead-time limit
    # multipliers for sensitivity analysis
    price_scale: float = 1.0
    wage_scale: float = 1.0
    duty_scale: float = 1.0
    air_rate: float = D.AIR_RATE
    sea_rate: float = D.SEA_RATE
    setup_scale: float = 1.0
    handling_days: dict = field(default_factory=lambda: dict(D.HANDLING_DAYS))
    # disruptions / policy
    blocked: tuple = ()                 # countries that cannot sell, make or assemble anything
    blocked_sourcing: tuple = ()        # countries that cannot SELL components (can still make/assemble)
    blocked_sites: tuple = ()           # countries that cannot make parts or assemble (can still sell)
    risk_uplift: dict = field(default_factory=dict)   # override data.RISK_UPLIFT for some countries
    # fixing decisions (used for baselines)
    fix_assembly: str | None = None
    fix_part_site: str | None = None    # every part made in this country
    fix_sourcing: dict | None = None    # {(component, part or None): country}
    prune: bool = True                  # drop dominated buying options (exact, see _buy_options)
    # solver
    time_limit: float = 300
    mip_gap: float = 1e-6


# ---------------------------------------------------------------------------
# Pre-computed arc data (shared with the independent checker in report.py only
# through the raw tables in data.py)
# ---------------------------------------------------------------------------
def landed_multiplier(s: str, sc: "Scenario") -> float:
    """Purchase price multiplier in country s: insurance + supplier set-up + internal
    logistics (all % of value) + risk premium (uplift - 1). Additive, as in the old code,
    which also used insurance, set-up and risk; internal logistics is new."""
    return (1 + (D.INSURANCE_PCT[s] + D.SETUP_PCT[s] + D.INTERNAL_LOGISTICS_PCT[s]) / 100
            + (sc.risk_uplift.get(s, D.RISK_UPLIFT[s]) - 1))


def packaging_rate(group: str, country: str) -> tuple[float, str]:
    """Cheapest suitable packaging (USD/kg, type) for a group of goods dispatched from country."""
    options = [(D.PACKAGING_COST_PER_KG[country][t], t) for t in D.PACKAGING_BY_GROUP[group]]
    return min(options)


def legs(origin: str, dest: str, item: str | None, sc: Scenario):
    """All allowed ways of moving `item` (None = a part or a finished machine) from origin
    to dest: list of (mode, km, usd_per_kg, days)."""
    if origin == dest:
        return [("local", 0.0, 0.0, 0.0)]
    out = []
    if item not in D.SEA_ONLY:
        km = D.AIR_KM[origin][dest]
        out.append(("air", km, sc.air_rate * km, sc.handling_days["air"] + km / D.AIR_SPEED / 24))
    if item not in D.AIR_ONLY and D.SEA_KM[origin][dest] is not None:
        km = D.SEA_KM[origin][dest]
        out.append(("sea", km, sc.sea_rate * km, sc.handling_days["sea"] + km / D.SEA_SPEED / 24))
    return out


def part_kg(b: str) -> float:
    return sum(q * D.KG_PER_UNIT[e] for e, q in D.BOM[b].items())


def machine_kg() -> float:
    return (sum(part_kg(b) for b in D.PARTS)
            + sum(q * D.KG_PER_UNIT[e] for e, q in D.ASSEMBLY_BOM.items()))


def part_labour_cost(b: str, a: str, sc: Scenario) -> float:
    return sum(h * D.WAGE[a][d] for d, h in D.PART_LABOUR_HOURS[b].items()) * sc.wage_scale


def assembly_labour_cost(h: str, sc: Scenario) -> float:
    return sum(hrs * D.WAGE[h][d] for d, hrs in D.ASSEMBLY_LABOUR_HOURS.items()) * sc.wage_scale


def sellers(e: str, sc: Scenario):
    return [s for s in D.COUNTRIES if D.PRICE[s][e] is not None
            and s not in sc.blocked and s not in sc.blocked_sourcing]


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
class MRIModel:
    def __init__(self, sc: Scenario):
        self.sc = sc
        self.prob = pulp.LpProblem("mri_supply_chain", pulp.LpMinimize)
        self.sites = [c for c in D.COUNTRIES if c not in sc.blocked and c not in sc.blocked_sites]
        self.cost_terms: dict[str, list] = {k: [] for k in
            ("purchase", "freight", "packaging", "duty", "labour", "assembly_setup")}
        self._n = 0
        self.n_pruned = 0
        self._build()

    # -- helpers -------------------------------------------------------------
    def _bin(self, prefix):
        self._n += 1
        return pulp.LpVariable(f"{prefix}_{self._n}", cat="Binary")

    def _cont(self, prefix, lb=0):
        self._n += 1
        return pulp.LpVariable(f"{prefix}_{self._n}", lowBound=lb)

    def _add_cost(self, kind, coef, var):
        if coef:
            self.cost_terms[kind].append(coef * var)

    def _arc_costs(self, qty_units, item_kg_per_unit, group, origin, dest, usd_per_kg,
                   unit_price=None):
        """Cost of one arc, by kind, plus the customs (list-price) value it carries."""
        sc, N = self.sc, self.sc.n_machines
        kg = N * qty_units * item_kg_per_unit
        c = {"freight": kg * usd_per_kg, "packaging": kg * packaging_rate(group, origin)[0]}
        value = 0.0
        if unit_price is not None:
            value = N * qty_units * unit_price * sc.price_scale
            c["purchase"] = value * landed_multiplier(origin, sc)
            if origin != dest:
                c["duty"] = value * D.IMPORT_DUTY_PCT[dest] / 100 * sc.duty_scale
        return c, value

    def _buy_options(self, e, q, srcs, dest):
        """All (seller, mode) ways of getting q units of e to `dest`, minus the dominated ones.
        Option X is dropped if some option Y costs no more, arrives no later and carries no
        more customs value (so Y also pays no more duty further down the chain). Replacing X
        by Y in any solution keeps it feasible and never raises its cost, so dropping X
        cannot change the optimum; it only makes the model smaller."""
        opts = []
        for s in srcs:
            for m, km, usd_kg, days in legs(s, dest, e, self.sc):
                c, value = self._arc_costs(q, D.KG_PER_UNIT[e], D.COMPONENT_GROUP[e],
                                           s, dest, usd_kg, unit_price=D.PRICE[s][e])
                t = days if self.sc.max_lead_days is not None else 0.0
                opts.append((sum(c.values()), t, value, s, m, c, days))
        if not self.sc.prune:
            return [(s, m, c, days, value) for _, _, value, s, m, c, days in opts]
        keep = []
        for i, x in enumerate(opts):
            dominated = any(
                y[0] <= x[0] + 1e-9 and y[1] <= x[1] + 1e-9 and y[2] <= x[2] + 1e-9
                and (y[:3] != x[:3] or j < i)
                for j, y in enumerate(opts) if j != i)
            if not dominated:
                keep.append(x)
        self.n_pruned += len(opts) - len(keep)
        return [(s, m, c, days, value) for _, _, value, s, m, c, days in keep]

    def _use(self, var, costs):
        for kind, coef in costs.items():
            self._add_cost(kind, coef, var)

    # -- build ---------------------------------------------------------------
    def _build(self):
        sc, P, N = self.sc, self.prob, self.sc.n_machines
        sites = self.sites

        # site choices
        self.z = {(b, a): self._bin("z") for b in D.PARTS for a in sites}
        self.w = {h: self._bin("w") for h in sites}
        for b in D.PARTS:
            P += pulp.lpSum(self.z[b, a] for a in sites) == 1, f"one_site_{D.PARTS.index(b)}"
        P += pulp.lpSum(self.w.values()) == 1, "one_assembly_site"
        if sc.fix_assembly:
            P += self.w[sc.fix_assembly] == 1
        if sc.fix_part_site:
            for b in D.PARTS:
                P += self.z[b, sc.fix_part_site] == 1

        # labour for parts, assembly labour + fixed setup
        for b in D.PARTS:
            for a in sites:
                self._add_cost("labour", N * part_labour_cost(b, a, sc), self.z[b, a])
        for h in sites:
            self._add_cost("labour", N * assembly_labour_cost(h, sc), self.w[h])
            self._add_cost("assembly_setup", D.ASSEMBLY_SETUP_COST[h] * sc.setup_scale, self.w[h])

        # component arcs: (e, b) bought in s, sent to the factory a of part b
        self.f = {}
        self.part_value = {b: [] for b in D.PARTS}   # customs value terms of each part
        self.t_in = {b: self._cont("tin") for b in D.PARTS}
        for b in D.PARTS:
            for e, q in D.BOM[b].items():
                srcs = sellers(e, sc)
                fixed = (sc.fix_sourcing or {}).get((e, b))
                if fixed:
                    srcs = [fixed]
                by_dest = {a: [] for a in sites}
                time_terms = []
                for a in sites:
                    for s, m, costs, days, value in self._buy_options(e, q, srcs, a):
                        v = self._bin("f")
                        self.f[e, b, s, a, m] = v
                        by_dest[a].append(v)
                        self._use(v, costs)
                        self.part_value[b].append(value * v)
                        time_terms.append(days * v)
                for a in sites:   # component goes exactly to where the part is made
                    P += pulp.lpSum(by_dest[a]) == self.z[b, a]
                if sc.max_lead_days is not None:
                    P += self.t_in[b] >= pulp.lpSum(time_terms)
            for a in sites:
                self.part_value[b].append(N * part_labour_cost(b, a, sc) * self.z[b, a])

        # part arcs: factory a -> assembly h
        self.g = {}
        self.t_out = {}
        for b in D.PARTS:
            time_terms = []
            into = {h: [] for h in sites}
            for a in sites:
                out_of_a = []
                for h in sites:
                    for m, km, usd_kg, days in legs(a, h, None, sc):
                        v = self._bin("g")
                        self.g[b, a, h, m] = v
                        out_of_a.append(v)
                        into[h].append(v)
                        self._use(v, self._arc_costs(1, part_kg(b), "part", a, h, usd_kg)[0])
                        time_terms.append(days * v)
                P += pulp.lpSum(out_of_a) == self.z[b, a]
            for h in sites:
                P += pulp.lpSum(into[h]) == self.w[h]
            self.t_out[b] = pulp.lpSum(time_terms)

        # magnet + helium for final assembly
        self.fa = {}
        self.asm_value = []
        self.t_asm = self._cont("tasm")
        for e, q in D.ASSEMBLY_BOM.items():
            srcs = sellers(e, sc)
            fixed = (sc.fix_sourcing or {}).get((e, None))
            if fixed:
                srcs = [fixed]
            into = {h: [] for h in sites}
            time_terms = []
            for h in sites:
                for s, m, costs, days, value in self._buy_options(e, q, srcs, h):
                    v = self._bin("fa")
                    self.fa[e, s, h, m] = v
                    into[h].append(v)
                    self._use(v, costs)
                    self.asm_value.append(value * v)
                    time_terms.append(days * v)
            for h in sites:
                P += pulp.lpSum(into[h]) == self.w[h]
            if sc.max_lead_days is not None:
                P += self.t_asm >= pulp.lpSum(time_terms)
        for h in sites:
            self.asm_value.append(N * assembly_labour_cost(h, sc) * self.w[h])

        # delivery of finished machines to the market
        self.k = {}
        time_terms = []
        for h in sites:
            arcs = []
            for m, km, usd_kg, days in legs(h, sc.market, None, sc):
                v = self._bin("k")
                self.k[h, m] = v
                arcs.append(v)
                self._use(v, self._arc_costs(1, machine_kg(), "part", h, sc.market, usd_kg)[0])
                time_terms.append(days * v)
            P += pulp.lpSum(arcs) == self.w[h]
        self.t_del = pulp.lpSum(time_terms)

        # import duty on parts entering the assembly country and on machines entering the market
        self._add_duty()

        # lead time
        if sc.max_lead_days is not None:
            for b in D.PARTS:
                P += self.t_in[b] + self.t_out[b] + self.t_del <= sc.max_lead_days
            P += self.t_asm + self.t_del <= sc.max_lead_days

        self.objective = pulp.lpSum(t for terms in self.cost_terms.values() for t in terms)
        P += self.objective

    def _add_duty(self):
        """duty_b >= rate[h] * value_b - M_b * (1 - w[h] + z[b,h])   for every h.
        If assembly is in h and the part is made elsewhere the bound is exactly
        rate[h] * value_b; in every other case the right-hand side is <= 0. Minimisation
        pushes duty_b down onto the active bound, so duty_b equals the true duty."""
        sc, P, N = self.sc, self.prob, self.sc.n_machines
        max_rate = max(max(D.IMPORT_DUTY_PCT.values()), max(D.MACHINE_DUTY_PCT.values())) / 100 * sc.duty_scale
        assert max_rate <= 1, "big-M argument needs duty rate <= 100%"
        self.part_duty = {}
        machine_value_terms = []
        for b in D.PARTS:
            value = pulp.lpSum(self.part_value[b])
            machine_value_terms.append(value)
            m_b = N * (sum(q * max(p for s in D.COUNTRIES if (p := D.PRICE[s][e]) is not None)
                           for e, q in D.BOM[b].items()) * sc.price_scale
                       + max(part_labour_cost(b, a, sc) for a in self.sites))
            d_b = self._cont("dutyp")
            self.part_duty[b] = d_b
            for h in self.sites:
                rate = D.IMPORT_DUTY_PCT[h] / 100 * sc.duty_scale
                P += d_b >= rate * value - m_b * (1 - self.w[h] + self.z[b, h])
            self.cost_terms["duty"].append(d_b)
        # finished machine into the market (no duty if assembled in the market country)
        machine_value_terms.append(pulp.lpSum(self.asm_value))
        m_val = N * (sum(q * max(p for s in D.COUNTRIES if (p := D.PRICE[s][e]) is not None)
                         for b in D.PARTS for e, q in D.BOM[b].items())
                     + sum(q * max(p for s in D.COUNTRIES if (p := D.PRICE[s][e]) is not None)
                           for e, q in D.ASSEMBLY_BOM.items())) * sc.price_scale \
            + N * (sum(max(part_labour_cost(b, a, sc) for a in self.sites) for b in D.PARTS)
                   + max(assembly_labour_cost(h, sc) for h in self.sites))
        self.machine_duty = self._cont("dutym")
        rate = D.MACHINE_DUTY_PCT[sc.market] / 100 * sc.duty_scale
        local = self.w[sc.market] if sc.market in self.w else 0   # assembled in the market itself
        P += self.machine_duty >= rate * pulp.lpSum(machine_value_terms) - m_val * local
        self.cost_terms["duty"].append(self.machine_duty)

    # -- solve ---------------------------------------------------------------
    def solve(self, msg=False):
        solver = pulp.HiGHS(msg=msg, timeLimit=self.sc.time_limit, gapRel=self.sc.mip_gap)
        t0 = time.time()
        self.prob.solve(solver)
        self.solve_seconds = time.time() - t0
        self.status = pulp.LpStatus[self.prob.status]
        # PuLP reports a run that hit the time limit as "Optimal"; the solution status tells
        # them apart (1 = proven optimal, 2 = feasible only).
        self.proven_optimal = self.prob.sol_status == pulp.LpSolutionOptimal
        if self.status == "Optimal" and not self.proven_optimal:
            self.status = "Feasible (time limit, not proven optimal)"
        return self.status

    def n_vars(self):
        return len(self.prob.variables())

    # -- read the plan back --------------------------------------------------
    def plan(self) -> dict:
        on = lambda v: v.value() is not None and v.value() > 0.5
        p = {
            "assembly": next(h for h, v in self.w.items() if on(v)),
            "part_site": {b: a for (b, a), v in self.z.items() if on(v)},
            "sourcing": {(e, b): (s, m) for (e, b, s, a, m), v in self.f.items() if on(v)},
            "part_mode": {b: m for (b, a, h, m), v in self.g.items() if on(v)},
            "assembly_sourcing": {e: (s, m) for (e, s, h, m), v in self.fa.items() if on(v)},
            "delivery_mode": next(m for (h, m), v in self.k.items() if on(v)),
        }
        return p

    def breakdown(self) -> dict:
        return {k: sum(t.value() for t in terms) if terms else 0.0
                for k, terms in self.cost_terms.items()}


def solve(sc: Scenario, msg=False):
    m = MRIModel(sc)
    status = m.solve(msg=msg)
    if not (status == "Optimal" or status.startswith("Feasible")):
        raise RuntimeError(f"{sc.name}: solver status {status}")
    return m
