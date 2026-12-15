"""Sanity tests.   python -m pytest -q test_model.py   (or: python test_model.py)"""
import pulp

import data as D
from model import Scenario, MRIModel, solve
from report import check, evaluate


def test_data_consistent():
    for b in D.PARTS:
        assert D.BOM[b], b
        for e in D.BOM[b]:
            assert any(D.PRICE[s][e] is not None for s in D.COUNTRIES), e
    assert set(D.KG_PER_UNIT) == set(D.COMPONENTS) == set(D.COMPONENT_GROUP) == set(D.UNIT)
    for a in D.COUNTRIES:
        for c in D.COUNTRIES:
            assert D.AIR_KM[a][c] == D.AIR_KM[c][a]


def test_baseline_checks_out():
    m = solve(Scenario())
    plan, ev = check(m)          # raises if invalid or if costs disagree
    assert m.proven_optimal
    assert set(plan["part_site"]) == set(D.PARTS)


def test_pruning_is_exact():
    """Same optimum with and without dropping dominated options, on a case with trade
    and a binding lead-time limit."""
    sc = Scenario(blocked_sourcing=("India",), max_lead_days=10, time_limit=600)
    a = solve(sc)
    b = solve(Scenario(**{**vars(sc), "prune": False}))
    assert a.proven_optimal and b.proven_optimal
    assert abs(pulp.value(a.objective) - pulp.value(b.objective)) < 1e-3
    assert b.n_vars() > a.n_vars()


def test_impossible_lead_time_is_infeasible():
    # Indian suppliers gone, so something must cross a border, and nothing arrives in < 1 day
    m = MRIModel(Scenario(blocked_sourcing=("India",), max_lead_days=0.5))
    assert m.solve() == "Infeasible"


def test_checker_catches_bad_plan():
    m = solve(Scenario())
    plan = m.plan()
    e, b = next(iter(plan["sourcing"]))
    plan["sourcing"][(e, b)] = ("Saudi Arabia", "sea") if e == "Nb" else ("Kazakhstan", "sea")
    ev = evaluate(plan, m.sc)
    assert ev["problems"], "checker should flag a wrong mode / unavailable seller"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
