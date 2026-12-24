"""Regression checks for plan ranking, solver termination and AC attribution."""

import numpy as np
import pandas as pd
import pytest

from gridstudy.planning import optimize, stage_optimize
from gridstudy.steady_state import validate
from gridstudy.core.acpf import solve
from gridstudy.core.grid import RATEA, from_arrays


@pytest.fixture
def triangle():
    """A dispatchable unit and two candidate renewable sites on a small mesh."""
    bus = [
        [1, 3, 0, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95],
        [2, 1, 60, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95],
        [3, 1, 0, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95],
    ]
    gen = [[1, 60, 0, 500, -500, 1, 100, 1, 500, 0]]
    lines = [
        [i, j, 0, 0.01, 0, 1000, 0, 0, 0, 0, 1] for i, j in [(1, 2), (2, 3), (3, 1)]
    ]
    return from_arrays(
        "triangle", 100, bus, gen, lines, np.array([[2, 0, 0, 3, 0, 1, 0]]), ["ng"]
    )


@pytest.mark.parametrize("rating,expected_cuts", [(1000, False), (10, True)])
def test_round_limit_cannot_publish_a_relaxation_or_unpriced_cuts(
    triangle, rating, expected_cuts
):
    triangle.branch[:, RATEA] = rating
    plan = optimize.Planner(triangle).solve(max_rounds=1)
    assert bool(plan.log[-1]["new_cuts"]) == expected_cuts
    assert "round limit" in plan.status
    assert plan.dispatch is None and not plan.cost


def test_time_limited_incumbent_cannot_be_ranked_as_optimal(monkeypatch, triangle):
    run = optimize.milp

    def timeout(*args, **kwargs):
        result = run(*args, **kwargs)
        assert result.x is not None
        result.success, result.message = False, "time limit"
        return result

    monkeypatch.setattr(optimize, "milp", timeout)
    monkeypatch.setattr(stage_optimize, "planner", lambda: optimize.Planner(triangle))
    with pytest.raises(RuntimeError, match="time limit"):
        stage_optimize.job({"tag": "F", "load": 1, "re": 2})


def test_joint_site_choice_matches_enumeration_including_curtailment(triangle):
    planner = optimize.Planner(triangle)
    planner.res[1], planner.res[2] = 1.1, 0.4
    # Both sites spill power. The lower-resource site saves more on curtailment
    # than it costs in extra fuel, despite dispatching fewer renewable MWh.
    joint = planner.solve(re_pois=[1, 2])
    separate = [planner.solve(re_pois=[i]) for i in (1, 2)]
    assert all(plan.status.startswith("optimal") for plan in [joint, *separate])
    assert separate[0].cost["fuel"] < separate[1].cost["fuel"]
    assert sum(separate[0].cost.values()) > sum(separate[1].cost.values())
    assert joint.re_poi == 2
    assert joint.cost == pytest.approx(separate[1].cost)


def test_incomplete_plan_cannot_win_with_zero_cost():
    t = pd.DataFrame({"tag": ["reference", "F"], "cost_grid": [1, np.nan]})
    for key in ("bess", "fuel", "wear", "curtail", "overload"):
        t[f"cost_{key}"] = 0
    with pytest.raises(ValueError, match="Incomplete costs for F"):
        stage_optimize.total(t)


def test_intact_violation_does_not_count_again_as_an_outage(monkeypatch, triangle):
    before, after = solve(triangle), solve(triangle)
    after.V[1] = 0.94997
    monkeypatch.setattr(
        validate, "solved_pair", lambda *args, **kwargs: (triangle, before, 0, triangle, after, 0)
    )
    row, bad, *_ = validate.check(None, "evening peak", 0, {"tag": "A"})
    assert row["status"] == "FAIL" and row["n0_new"] == 1
    assert row["n1_violations"] == row["n1_project"] == 0
    assert bad.origin.tolist() == ["new N-0"]
    assert bad.value_before.iloc[0] == pytest.approx(before.vm[1])


def test_marginal_evidence_tracks_chosen_iteration_and_current_run(
    monkeypatch, tmp_path, triangle
):
    pd.DataFrame(
        {
            "tag": ["A", "C", "F"],
            "load_poi": 1,
            "re_poi": 2,
            "bess_mw": 0,
            "net_cost": 1,
            "upgrades": "{}",
        }
    ).to_csv(tmp_path / "alternatives.csv", index=False)
    monkeypatch.setattr(validate, "OPT", tmp_path)
    monkeypatch.setattr(validate, "OUT", tmp_path)
    monkeypatch.setattr(validate, "load_case", lambda: triangle)
    monkeypatch.setattr(validate, "apply", lambda c: c)
    monkeypatch.setattr(validate, "blocks", lambda: {"peak": 0})

    emit_marginal = True

    def check(pl, name, t, plan, *, marginal, diagnostics):
        fixed = bool(plan["statcom"])
        if emit_marginal:
            marginal.append(
                pd.DataFrame(
                    [{"tag": plan["tag"], "block": name, "outage": 1 if fixed else 0}]
                )
            )
        bad = (
            None
            if fixed
            else pd.DataFrame([{"type": "low V", "element": 1, "value": 0.94}])
        )
        return (
            {"status": "pass" if fixed else "FAIL", "n0_new": int(not fixed)},
            bad,
            None,
            None,
        )

    monkeypatch.setattr(validate, "check", check)
    validate.main()
    detail = pd.read_csv(tmp_path / "marginal.csv")
    assert detail.tag.tolist() == ["F", "C", "A"]
    assert detail.outage.tolist() == [1, 1, 1]
    emit_marginal = False
    validate.main()
    assert pd.read_csv(tmp_path / "marginal.csv").empty
