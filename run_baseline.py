"""
Solve the base case and compare it with a simple rule-of-thumb plan.

    python run_baseline.py

Writes results/baseline/ and results/rule_of_thumb/ (sourcing.csv, parts.csv,
summary.json, flows_sankey.html) and prints a short comparison. With CHE652_DATA=2025
the updated inputs of data_2025.py are used and the output goes to results_2025/.
"""
import data as D
from model import Scenario, solve
from report import write_run, COST_KEYS


def cheapest_list_price_plan():
    """What a buyer might do without a model: buy every component where its list price is
    lowest, make and assemble everything in the market country."""
    fix = {}
    for b in D.PARTS:
        for e in D.BOM[b]:
            fix[(e, b)] = min((p, s) for s in D.COUNTRIES if (p := D.PRICE[s][e]) is not None)[1]
    for e in D.ASSEMBLY_BOM:
        fix[(e, None)] = min((p, s) for s in D.COUNTRIES if (p := D.PRICE[s][e]) is not None)[1]
    return Scenario(name="rule_of_thumb", fix_sourcing=fix,
                    fix_part_site=D.DEFAULT_MARKET, fix_assembly=D.DEFAULT_MARKET)


def show(label, ev, summary):
    print(f"\n{label}: USD {ev['total']:,.2f} per machine  ({summary['status']}, "
          f"{summary['n_variables']} variables, {summary['solve_seconds']} s)")
    for k in COST_KEYS:
        print(f"   {k:<15} {ev[k]:>12,.2f}  ({ev[k] / ev['total']:6.1%})")
    print(f"   assembly in {summary['assembly_site']}, parts made in {summary['part_sites']}, "
          f"components from {summary['countries_used_for_sourcing']}, lead time {summary['lead_time_days']} d")


if __name__ == "__main__":
    out = "results" if D.DATA_VERSION == "workbook" else f"results_{D.DATA_VERSION}"
    print(f"data version: {D.DATA_VERSION}")
    best = solve(Scenario(name="baseline"))
    _, ev_best, s_best = write_run(best, f"{out}/baseline", "optimal plan")
    show("OPTIMAL", ev_best, s_best)

    rot = solve(cheapest_list_price_plan())
    _, ev_rot, s_rot = write_run(rot, f"{out}/rule_of_thumb", "rule of thumb: cheapest list price")
    show("RULE OF THUMB (cheapest list price, build in India)", ev_rot, s_rot)

    saving = ev_rot["total"] - ev_best["total"]
    print(f"\nOptimisation saves USD {saving:,.2f} per machine ({saving / ev_rot['total']:.1%}) "
          f"against the rule of thumb.")
