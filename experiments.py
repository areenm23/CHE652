"""
All experiments used in the analysis. Every number is a real solve that passed the
independent check in report.py.

    python experiments.py            # all experiments (about 15-25 minutes)
    python experiments.py leadtime   # just one: sites | market | risk | disruption |
                                     #           leadtime | tornado | volume

Writes one CSV per experiment to results/experiments/ (results_2025/experiments/ with
CHE652_DATA=2025). Plot with plots.py.
"""
import csv
import os
import sys
import time
from dataclasses import replace

import data as D
from model import Scenario, solve, part_kg, machine_kg
from report import check, COST_KEYS

ROOT = "results" if D.DATA_VERSION == "workbook" else f"results_{D.DATA_VERSION}"
OUT = f"{ROOT}/experiments"
SWEEP = dict(mip_gap=1e-4, time_limit=180)   # 0.01% gap: well under a dollar-level difference

OTHER_RISK = sum(v for c, v in D.RISK_UPLIFT.items() if c != "India") / (len(D.COUNTRIES) - 1)


def describe(sc):
    """Solve and summarise one scenario as a flat dict (or record why it failed)."""
    row = {"scenario": sc.name}
    t0 = time.time()
    m = None
    for attempt in (1, 2):   # HiGHS presolve occasionally stalls; one retry fixes it
        try:
            m = solve(sc)
            break
        except RuntimeError as err:
            status = str(err).split("status ")[-1]
            if status == "Infeasible" or attempt == 2:
                row.update(status=status, seconds=round(time.time() - t0, 1))
                return row
    plan, ev = check(m)
    N = sc.n_machines
    value_by_country, total_value = {}, 0.0
    for (e, b), (s, _) in plan["sourcing"].items():
        v = D.BOM[b][e] * D.PRICE[s][e]
        value_by_country[s] = value_by_country.get(s, 0) + v
        total_value += v
    for e, (s, _) in plan["assembly_sourcing"].items():
        v = D.ASSEMBLY_BOM[e] * D.PRICE[s][e]
        value_by_country[s] = value_by_country.get(s, 0) + v
        total_value += v
    # kg moved internationally, and the part of it that flies
    intl = air = 0.0
    for (e, b), (s, mode) in plan["sourcing"].items():
        kg = D.BOM[b][e] * D.KG_PER_UNIT[e]
        if mode != "local":
            intl += kg
            air += kg if mode == "air" else 0
    for e, (s, mode) in plan["assembly_sourcing"].items():
        kg = D.ASSEMBLY_BOM[e] * D.KG_PER_UNIT[e]
        if mode != "local":
            intl += kg
            air += kg if mode == "air" else 0
    for b, mode in plan["part_mode"].items():
        if mode != "local":
            intl += part_kg(b)
            air += part_kg(b) if mode == "air" else 0
    if plan["delivery_mode"] != "local":
        intl += machine_kg()
        air += machine_kg() if plan["delivery_mode"] == "air" else 0
    top = sorted(value_by_country.items(), key=lambda kv: -kv[1])
    row.update(
        status=m.status, proven_optimal=m.proven_optimal, seconds=round(m.solve_seconds, 1),
        total_usd=round(ev["total"], 2), per_machine_usd=round(ev["total"] / N, 2),
        **{f"{k}_usd": round(ev[k], 2) for k in COST_KEYS},
        assembly=plan["assembly"],
        part_sites=" ".join(sorted(set(plan["part_site"].values()))),
        n_source_countries=len(value_by_country),
        top_sources="; ".join(f"{c} {v / total_value:.0%}" for c, v in top[:4]),
        india_value_share=round(value_by_country.get("India", 0) / total_value, 4),
        lines_bought_outside_india=sum(s != "India" for s, _ in plan["sourcing"].values())
        + sum(s != "India" for s, _ in plan["assembly_sourcing"].values()),
        n_lines=len(plan["sourcing"]) + len(plan["assembly_sourcing"]),
        magnet_from=plan["assembly_sourcing"]["Magnets"][0],
        intl_kg_per_machine=round(intl, 2),
        air_share_of_intl_kg=round(air / intl, 4) if intl else 0.0,
        lead_days=round(ev["lead_days"], 2),
        delivery_mode=plan["delivery_mode"],
    )
    return row


def run(name, scenarios):
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for sc in scenarios:
        r = describe(sc)
        rows.append(r)
        print(f"  [{name}] {sc.name:<40} {r.get('status', '?'):<10} "
              f"{r.get('per_machine_usd', float('nan')):>12,.2f}  {r.get('assembly', '')} "
              f"{r.get('seconds')}s", flush=True)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(os.path.join(OUT, f"{name}.csv"), "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=keys)
        wr.writeheader()
        wr.writerows(rows)
    return rows


# ---------------------------------------------------------------------------
EXPERIMENTS = {}


def experiment(f):
    EXPERIMENTS[f.__name__] = f
    return f


@experiment
def sites():
    """Cost if final assembly were forced into each country (everything else re-optimised)."""
    return run("sites", [Scenario(name=f"assemble in {h}", fix_assembly=h, **SWEEP) for h in D.COUNTRIES])


@experiment
def market():
    """Deliver the machines to a different market."""
    return run("market", [Scenario(name=f"market {mk}", market=mk, **SWEEP)
                          for mk in ["India", "USA", "Germany", "China", "Japan", "Brazil"]])


@experiment
def risk():
    """Workbook: India is the only country with risk factor 0; give it a risk premium.
    2025 data: risk premium = k% per OECD risk category; vary k."""
    if D.DATA_VERSION == "2025":
        import data_2025
        return run("risk", [Scenario(name=f"risk pct per category {k}",
                                     risk_uplift={c: 1 + k * cat / 100
                                                  for c, cat in data_2025.OECD_RISK_CATEGORY.items()},
                                     **SWEEP)
                            for k in (0, 2, 3, 5, 8, 10)])
    vals = [1.0, 1.05, 1.10, 1.15, round(OTHER_RISK, 4), 1.25, 1.30, 1.35]
    return run("risk", [Scenario(name=f"India risk uplift {u}", risk_uplift={"India": u}, **SWEEP)
                        for u in vals])


@experiment
def disruption():
    """Supplier / site outages."""
    return run("disruption", [
        Scenario(name="none", **SWEEP),
        Scenario(name="no Indian suppliers", blocked_sourcing=("India",), **SWEEP),
        Scenario(name="no Indian factories or assembly", blocked_sites=("India",), **SWEEP),
        Scenario(name="India fully unavailable (still the market)", blocked_sites=("India",),
                 blocked_sourcing=("India",), **SWEEP),
        Scenario(name="no Chinese suppliers", blocked_sourcing=("China",), **SWEEP),
        Scenario(name="no Indian or Chinese suppliers", blocked_sourcing=("India", "China"), **SWEEP),
    ])


@experiment
def leadtime():
    """Cost vs delivery-time limit when India cannot supply components, so goods must move.
    Two freight assumptions: the workbook's air rate, and a market-like air rate."""
    limits = [None, 30, 25, 20, 16, 14, 12, 10, 8, 6, 5, 4]
    out = []
    if D.DATA_VERSION == "2025":   # the base case already imports, so study it directly
        rates, blocked = [(D.AIR_RATE, "updated air rate"), (0.0035, "workbook air rate")], ()
    else:
        rates, blocked = [(D.AIR_RATE, "workbook air rate"), (0.0005, "market-like air rate")], ("India",)
    for air_rate, tag in rates:
        out += [Scenario(name=f"{tag} | limit {lim}", blocked_sourcing=blocked,
                         max_lead_days=lim, air_rate=air_rate, **SWEEP) for lim in limits]
    return run("leadtime", out)


@experiment
def tornado():
    """One parameter at a time, -20% and +20%, on the base case and on the
    'no Indian suppliers' case (where trade actually happens)."""
    params = {"price_scale": 1.0, "wage_scale": 1.0, "duty_scale": 1.0, "setup_scale": 1.0,
              "air_rate": D.AIR_RATE, "sea_rate": D.SEA_RATE}
    out = []
    for case, base in [("base", Scenario(**SWEEP)),
                       ("no Indian suppliers", Scenario(blocked_sourcing=("India",), **SWEEP))]:
        out.append(replace(base, name=f"{case} | reference"))
        for p, v in params.items():
            for f in (0.8, 1.2):
                out.append(replace(base, name=f"{case} | {p} x{f}", **{p: v * f}))
    return run("tornado", out)


@experiment
def volume():
    """Machines built with the same network: the assembly setup cost is shared."""
    return run("volume", [Scenario(name=f"{n} machines", n_machines=n, **SWEEP) for n in (1, 5, 20, 100)])


if __name__ == "__main__":
    chosen = sys.argv[1:] or list(EXPERIMENTS)
    for name in chosen:
        print(f"\n=== {name}: {EXPERIMENTS[name].__doc__.strip().splitlines()[0]}", flush=True)
        EXPERIMENTS[name]()
