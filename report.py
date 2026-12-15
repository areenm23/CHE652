"""
Independent checking and reporting of a solved plan.

`evaluate()` recomputes the cost of a plan straight from the tables in data.py, with
its own code (it does not reuse the model's cost expressions). If the solver's objective
and this number disagree, the model has a bug. It also checks that the plan is physically
valid: every BOM line is bought once, from a country that sells it, by an allowed mode,
and the lead time is within the limit.
"""
from __future__ import annotations

import csv
import json
import os
from collections import defaultdict

import data as D

COST_KEYS = ("purchase", "freight", "packaging", "duty", "labour", "assembly_setup")


def _mult(s, sc):
    risk = sc.risk_uplift.get(s, D.RISK_UPLIFT[s])
    pct = D.INSURANCE_PCT[s] + D.SETUP_PCT[s] + D.INTERNAL_LOGISTICS_PCT[s]
    return 1 + pct / 100 + risk - 1


def _pkg(group, country):
    return min(D.PACKAGING_COST_PER_KG[country][t] for t in D.PACKAGING_BY_GROUP[group])


def _leg(o, d, mode, item, sc, problems, what):
    """(usd_per_kg, days) of a leg, recording a problem if the leg is not allowed."""
    if o == d:
        if mode != "local":
            problems.append(f"{what}: {o}->{d} should be local, got {mode}")
        return 0.0, 0.0
    if mode == "air":
        if item in D.SEA_ONLY:
            problems.append(f"{what}: {item} may not fly")
        km = D.AIR_KM[o][d]
        return sc.air_rate * km, sc.handling_days["air"] + km / D.AIR_SPEED / 24
    if mode == "sea":
        if item in D.AIR_ONLY:
            problems.append(f"{what}: {item} may not go by sea")
        km = D.SEA_KM[o][d]
        if km is None:
            problems.append(f"{what}: no sea route {o}->{d}")
            return 0.0, 0.0
        return sc.sea_rate * km, sc.handling_days["sea"] + km / D.SEA_SPEED / 24
    problems.append(f"{what}: bad mode {mode} for {o}->{d}")
    return 0.0, 0.0


def _wages(country, hours, sc):
    return sum(hrs * D.WAGE[country][skill] for skill, hrs in hours.items()) * sc.wage_scale


def evaluate(plan, sc):
    N, problems = sc.n_machines, []
    cost = defaultdict(float)
    h, mkt = plan["assembly"], sc.market
    no_site = set(sc.blocked) | set(sc.blocked_sites)
    for where in [h, *plan["part_site"].values()]:
        if where in no_site:
            problems.append(f"{where} is blocked as a manufacturing/assembly site")
    part_value = defaultdict(float)
    slowest_in = defaultdict(float)

    # components -> part factories
    for b in D.PARTS:
        a = plan["part_site"][b]
        part_value[b] += N * _wages(a, D.PART_LABOUR_HOURS[b], sc)
        cost["labour"] += N * _wages(a, D.PART_LABOUR_HOURS[b], sc)
        for e, q in D.BOM[b].items():
            if (e, b) not in plan["sourcing"]:
                problems.append(f"{e} for {b} is never bought")
                continue
            s, mode = plan["sourcing"][(e, b)]
            if D.PRICE[s][e] is None:
                problems.append(f"{e} bought in {s}, which does not sell it")
                continue
            if s in sc.blocked or s in sc.blocked_sourcing:
                problems.append(f"{e} bought in blocked country {s}")
            value = N * q * D.PRICE[s][e] * sc.price_scale
            kg = N * q * D.KG_PER_UNIT[e]
            usd_kg, days = _leg(s, a, mode, e, sc, problems, f"{e}->{b}")
            cost["purchase"] += value * _mult(s, sc)
            cost["freight"] += kg * usd_kg
            cost["packaging"] += kg * _pkg(D.COMPONENT_GROUP[e], s)
            if s != a:
                cost["duty"] += value * D.IMPORT_DUTY_PCT[a] / 100 * sc.duty_scale
            part_value[b] += value
            slowest_in[b] = max(slowest_in[b], days)
    extra = set(plan["sourcing"]) - {(e, b) for b in D.PARTS for e in D.BOM[b]}
    if extra:
        problems.append(f"bought things no part needs: {sorted(extra)}")

    # parts -> assembly
    part_days = {}
    for b in D.PARTS:
        a = plan["part_site"][b]
        kg = N * sum(q * D.KG_PER_UNIT[e] for e, q in D.BOM[b].items())
        usd_kg, part_days[b] = _leg(a, h, plan["part_mode"][b], None, sc, problems, f"part {b}")
        cost["freight"] += kg * usd_kg
        cost["packaging"] += kg * _pkg("part", a)
        if a != h:
            cost["duty"] += part_value[b] * D.IMPORT_DUTY_PCT[h] / 100 * sc.duty_scale

    # magnet + helium -> assembly, assembly labour and setup
    asm_days, asm_value = 0.0, N * _wages(h, D.ASSEMBLY_LABOUR_HOURS, sc)
    cost["labour"] += asm_value
    cost["assembly_setup"] += D.ASSEMBLY_SETUP_COST[h] * sc.setup_scale
    for e, q in D.ASSEMBLY_BOM.items():
        s, mode = plan["assembly_sourcing"][e]
        if D.PRICE[s][e] is None:
            problems.append(f"{e} bought in {s}, which does not sell it")
            continue
        value = N * q * D.PRICE[s][e] * sc.price_scale
        kg = N * q * D.KG_PER_UNIT[e]
        usd_kg, days = _leg(s, h, mode, e, sc, problems, f"{e}->assembly")
        cost["purchase"] += value * _mult(s, sc)
        cost["freight"] += kg * usd_kg
        cost["packaging"] += kg * _pkg(D.COMPONENT_GROUP[e], s)
        if s != h:
            cost["duty"] += value * D.IMPORT_DUTY_PCT[h] / 100 * sc.duty_scale
        asm_value += value
        asm_days = max(asm_days, days)

    # finished machines -> market
    m_kg = N * (sum(q * D.KG_PER_UNIT[e] for b in D.PARTS for e, q in D.BOM[b].items())
                + sum(q * D.KG_PER_UNIT[e] for e, q in D.ASSEMBLY_BOM.items()))
    usd_kg, del_days = _leg(h, mkt, plan["delivery_mode"], None, sc, problems, "delivery")
    cost["freight"] += m_kg * usd_kg
    cost["packaging"] += m_kg * _pkg("part", h)
    if h != mkt:
        cost["duty"] += (sum(part_value.values()) + asm_value) * D.MACHINE_DUTY_PCT[mkt] / 100 * sc.duty_scale

    lead = max([slowest_in[b] + part_days[b] for b in D.PARTS] + [asm_days]) + del_days
    if sc.max_lead_days is not None and lead > sc.max_lead_days + 1e-6:
        problems.append(f"lead time {lead:.2f} d > limit {sc.max_lead_days}")
    out = {k: cost[k] for k in COST_KEYS}
    out["total"] = sum(out.values())
    out["lead_days"] = lead
    out["problems"] = problems
    return out


def check(model, tol=1e-6):
    """Raise if the plan is invalid or its recomputed cost differs from the solver's."""
    plan = model.plan()
    ev = evaluate(plan, model.sc)
    if ev["problems"]:
        raise AssertionError("invalid plan:\n  " + "\n  ".join(ev["problems"]))
    solver_total = sum(model.breakdown().values())
    if abs(ev["total"] - solver_total) > tol * max(1.0, abs(ev["total"])):
        raise AssertionError(f"cost mismatch: solver {solver_total:.4f} vs recomputed {ev['total']:.4f}")
    return plan, ev


# ---------------------------------------------------------------------------
# Writing results
# ---------------------------------------------------------------------------
def write_run(model, outdir, title=None):
    os.makedirs(outdir, exist_ok=True)
    plan, ev = check(model)
    sc, N = model.sc, model.sc.n_machines
    h = plan["assembly"]

    with open(os.path.join(outdir, "sourcing.csv"), "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["part", "component", "qty_per_machine", "unit", "bought_in", "made_in", "mode",
                     "unit_price_usd", "kg_per_machine"])
        for b in D.PARTS:
            for e, q in D.BOM[b].items():
                s, m = plan["sourcing"][(e, b)]
                wr.writerow([b, e, q, D.UNIT[e], s, plan["part_site"][b], m, D.PRICE[s][e],
                             round(q * D.KG_PER_UNIT[e], 4)])
        for e, q in D.ASSEMBLY_BOM.items():
            s, m = plan["assembly_sourcing"][e]
            wr.writerow(["(final assembly)", e, q, D.UNIT[e], s, h, m, D.PRICE[s][e],
                         round(q * D.KG_PER_UNIT[e], 4)])

    with open(os.path.join(outdir, "parts.csv"), "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["part", "made_in", "shipped_to_assembly_by"])
        for b in D.PARTS:
            wr.writerow([b, plan["part_site"][b], plan["part_mode"][b]])

    summary = {
        "scenario": {k: v for k, v in vars(sc).items() if k not in ("fix_sourcing",)},
        "status": model.status,
        "proven_optimal": model.proven_optimal,
        "solve_seconds": round(model.solve_seconds, 2),
        "n_variables": model.n_vars(),
        "assembly_site": h,
        "market": sc.market,
        "delivery_mode": plan["delivery_mode"],
        "cost_total_usd": round(ev["total"], 2),
        "cost_per_machine_usd": round(ev["total"] / N, 2),
        "cost_breakdown_usd": {k: round(ev[k], 2) for k in COST_KEYS},
        "lead_time_days": round(ev["lead_days"], 2),
        "countries_used_for_sourcing": sorted({s for s, _ in plan["sourcing"].values()}
                                              | {s for s, _ in plan["assembly_sourcing"].values()}),
        "part_sites": sorted(set(plan["part_site"].values())),
    }
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, default=str)

    sankey(plan, sc, os.path.join(outdir, "flows_sankey.html"), title or sc.name)
    return plan, ev, summary


def sankey(plan, sc, path, title):
    """Money flow: where components are bought -> where parts are made -> assembly -> market.
    Link width = purchase value (USD, list price) that travels along that route."""
    import plotly.graph_objects as go

    flows = defaultdict(float)
    h, N = plan["assembly"], sc.n_machines
    for b in D.PARTS:
        a = plan["part_site"][b]
        for e, q in D.BOM[b].items():
            s, _ = plan["sourcing"][(e, b)]
            v = N * q * D.PRICE[s][e] * sc.price_scale
            flows[(f"Bought in {s}", f"Parts made in {a}")] += v
            flows[(f"Parts made in {a}", f"Assembled in {h}")] += v
    for e, q in D.ASSEMBLY_BOM.items():
        s, _ = plan["assembly_sourcing"][e]
        v = N * q * D.PRICE[s][e] * sc.price_scale
        flows[(f"Bought in {s}", f"Assembled in {h}")] += v
    total = sum(v for (src, dst), v in flows.items() if dst.startswith("Assembled"))
    flows[(f"Assembled in {h}", f"Delivered to {sc.market}")] = total

    nodes = sorted({n for pair in flows for n in pair},
                   key=lambda n: (["Bought", "Parts", "Assembled", "Delivered"].index(n.split()[0]), n))
    idx = {n: i for i, n in enumerate(nodes)}
    fig = go.Figure(go.Sankey(
        node=dict(label=nodes, pad=18, thickness=16),
        link=dict(source=[idx[s] for s, _ in flows], target=[idx[t] for _, t in flows],
                  value=[round(v, 2) for v in flows.values()]),
    ))
    fig.update_layout(title_text=f"Component value flow (USD at list price) - {title}", font_size=12)
    fig.write_html(path, include_plotlyjs="cdn")
