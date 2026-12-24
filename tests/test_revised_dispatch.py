"""Check the revised dispatch against the AC model and independent controls replay."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from gridstudy.core import assumptions as A
from gridstudy.reporting import portfolio
from gridstudy.core import security
from gridstudy.steady_state import validate
from gridstudy.steady_state import voltage_support as vs
from gridstudy.core.grid import BTYPE, GSTAT, PG, PMIN, RATEA, RESULTS, load_case
from gridstudy.planning.stage_baseline_plan import apply, frozen_branches


def test_case_cannot_drop_an_economic_reinforcement():
    schedule = {"upgrades": np.array([1963])}
    assert validate.costed_uprates(schedule, None) == [1963]
    assert validate.costed_uprates(schedule, [1963, 1963, 10]) == [10, 1963]
    with pytest.raises(ValueError, match="Missing costed"):
        validate.costed_uprates(schedule, [])
    with pytest.raises(ValueError, match="lacks costed"):
        validate.costed_uprates({}, None)


def test_all_selected_ac_snapshots_have_their_costed_ratings():
    alternatives = pd.read_csv(validate.OPT / "alternatives.csv")
    orig = load_case()
    p = SimpleNamespace(c=apply(orig.copy()), prof=validate.profiles())
    common = set(frozen_branches())
    assert not common.intersection(vs.REINFORCE)
    for tag in ("reference", "A", "C", "F"):
        row = alternatives[alternatives.tag == tag].sort_values("net_cost").iloc[0]
        chosen = set(map(int, json.loads(row.upgrades)))
        assert not common.intersection(chosen)
        args = {"tag": tag, "l": None, "r": None}
        if tag != "reference":
            result = json.loads((validate.OUT / f"plan_{tag}.json").read_text())
            assert set(result["optimizer_uprates"]) == chosen
            assert result["load_poi"] == row.load_poi
            assert result["re_poi"] == (None if pd.isna(row.re_poi) else row.re_poi)
            assert result["bess_mw"] == pytest.approx(row.bess_mw)
            args.update(
                l=result["load_poi"], r=result["re_poi"], bess=result["bess_mw"]
            )
        expected = orig.branch[:, RATEA].copy()
        expected[list(common | chosen)] *= 1 + A.ECON["uprate"]
        for t in validate.blocks().values():
            c = validate.plan_case(p, **args, t=t)
            np.testing.assert_allclose(c.branch[:, RATEA], expected)
            if tag == "reference":
                assert c.branch[1963, RATEA] == pytest.approx(223.5)


def test_every_selected_outage_has_a_record_and_counts_reconcile():
    summary = pd.read_csv(validate.OUT / "summary.csv").query("chosen")
    detail = pd.read_csv(validate.OUT / "outages.csv")
    keys = ["tag", "block", "iteration"]
    assert not detail.duplicated(keys + ["outage"]).any()
    for row in summary.itertuples():
        d = detail[
            (detail.tag == row.tag)
            & (detail.block == row.block)
            & (detail.iteration == row.iteration)
        ]
        assert sorted(d.outage) == list(range(3206))
        assert d.n_viol.sum() == row.n1_violations
        assert d.status.eq("diverged").sum() == row.n1_unresolved
        assert d.also_diverged_in_reference.sum() == row.n1_unresolved_preexisting
        assert d.status.eq("islanded").sum() == row.n1_islanding
        off = d.set_index("outage").loc[2448]
        assert off.status == "islanded" and off.lost_load_mw == 0
        assert off.lost_gen_mw > 0


@pytest.mark.parametrize("name,expected", [("system peak", 2), ("evening peak", 1)])
def test_reference_transformer_loss_keeps_main_grid_low_voltages(name, expected):
    p = SimpleNamespace(c=apply(load_case()), prof=validate.profiles())
    plan = vs.design()
    c0, r0, _, c, r, _ = validate.solved_pair(p, validate.blocks()[name], plan)
    network, flow, lost = security.outage_flow(c, r.V, 2448, r.limits)
    assert flow.converged and np.isfinite(flow.vm).sum() == 1999
    assert lost > 0 and flow.lost_load == 0
    assert (network.bus[:, BTYPE] == 3).sum() == 1
    assert max(security.slack_excess(network, flow)) <= 1e-3
    issues, _ = security.n1(c, r, outages=[2448])
    assert len(issues) == expected and issues.type.eq("low V").all()
    attribution = security.incremental(issues, c0, r0, 1000)
    assert attribution.origin.eq("pre-existing").all()


def test_both_grids_respect_thermal_minimums_in_the_corrective_study():
    p = vs.Planner(vs.apply(load_case()))
    for name in vs.STRESS:
        ref = None
        for plan in [{"tag": "reference", "l": None, "r": None}, vs.design()]:
            c, f, starts = vs.build(p, validate.blocks()[name], plan, ref)
            if ref is None:
                ref = c
            ids = p.disp[c.gen[p.disp, GSTAT] > 0]
            assert (c.gen[ids, PG] >= p.c.gen[ids, PMIN] - 1e-6).all()
            assert (c.gen[starts, PG] >= 0.25 * c.gen[starts, vs.PMAX] - 1e-6).all()
            assert f.converged and not security.violations(c, f, A.VNORM)


def test_replay_uses_new_operating_point_and_matching_windows():
    from gridstudy.stability import dispatch_check

    measures = portfolio.dispatch_numbers()
    study = RESULTS / "dispatch_check"
    assert dispatch_check.selected() == json.loads((study / "input.json").read_text())
    current = pd.read_csv(study / "swing_time.csv")
    assert len(current) == 2 and current.t_end.eq(40).all()
    assert current.hz.eq(float(measures["ReplayHz"])).all()
    before, after = portfolio.matched_swings("dispatch_check")
    assert 0 < after < before
    fixed_before, fixed_after = portfolio.matched_swings()
    assert not np.isclose(before, fixed_before)
    assert not np.isclose(after, fixed_after)
    assert float(measures["ReplayDamping"]) < 5 < float(measures["ReplayControl"])
    assert float(measures["ReplayPlan"]) < float(measures["ReplaySpread"]) < 59.3
    assert float(measures["ReplayRaised"]) > 59.3
    assert float(measures["ReplayFull"]) >= round(before)
    assert float(measures["ReplayFullFix"]) >= round(after)


def test_matched_full_and_sparse_mode_results_at_both_operating_points():
    """An independent AC solve per project would use different capacitor settings."""
    full = pd.read_csv(RESULTS / "stability/eigenvalues.csv")
    replay = pd.read_csv(RESULTS / "dispatch_check/damping.csv")
    base = full[full["mode"] == "no battery"].set_index("block")
    linear = replay[replay.stabilizers == "none"].set_index("block")
    assert (
        set(base.index)
        == set(linear.index)
        == {"system peak", "high renewables, low load"}
    )
    np.testing.assert_allclose(
        base.min_damping_pct, linear.loc[base.index].min_damping_pct, atol=1e-5, rtol=0
    )
    for block in base.index:
        mode = json.loads(base.loc[block, "least_damped"])[0]
        assert mode[0] == pytest.approx(linear.loc[block, "at_hz"], abs=5e-4)


def test_peak_reserve_trajectories_and_cost():
    study = RESULTS / "dispatch_check"
    raised = pd.read_csv(study / "raised.csv").iloc[0]
    trial = pd.read_csv(study / "trip_raised.csv").iloc[0]
    assert trial.finished and trial.t_end == pytest.approx(60.0)
    assert raised.room_after_mw > raised.room_before_mw
    assert raised.extra_fuel_usd_per_h > 0 and raised.overloads_after == 0
    for r in [trial, *pd.read_csv(study / "trips.csv").itertuples()]:
        key = "project" if r.project else "grid"
        label = r.measure.replace(" ", "_")
        with np.load(
            study / "waves" / f"system_peak__{key}__{label}__largest_unit_trip.npz"
        ) as w:
            assert w["t"][-1] > 59.96 and np.diff(w["t"]).min() > 0
            assert np.min(w["f"]) == pytest.approx(r.f_nadir, abs=0.001)


def test_ac_packages_combine_once_and_track_disconnected_demand():
    data = portfolio.corrective_numbers()
    assert data["CombinedOutages"] == "25,648"
    assert data["CombinedIsolated"] == "40" and data["CombinedLost"] == "43.3"
    assert data["CombinedCapital"] == "546.86" and data["CombinedAnnual"] == "47.02"
    assert data["CombinedOption"] == "90.21" and data["CombinedTotal"] == "637.07"
    assert float(data["CombinedLimit"]) < 99 < float(data["PeakLargest"]) < 100


def test_rating_sensitivity_covers_every_high_loading():
    from gridstudy.steady_state import thermal_margin as margin

    raw = pd.read_csv(vs.OUT / "outages.csv")
    data = json.loads((vs.OUT / "rating_sensitivity.json").read_text())
    keys = ["case", "block", "outage"]
    replay = pd.read_csv(vs.OUT / "rating_sensitivity.csv").set_index(keys).sort_index()
    selected = raw[raw.max_loading_pct > margin.SCREEN].set_index(keys).sort_index()
    assert len(replay) == data["rechecked"] == len(selected)
    assert replay.index.equals(selected.index)
    np.testing.assert_allclose(replay.before_pct, selected.max_loading_pct)
    assert (replay.after_pct <= replay.before_pct + 1e-7).all()
    assert data["revised_upper_bound_pct"] == pytest.approx(replay.after_pct.max())
    assert (
        margin.SCREEN < data["revised_upper_bound_pct"] < data["initial_peak_pct"] < 100
    )
    assert data["capital_usd"] == pytest.approx(
        vs.uprate_capex(load_case(), margin.LINE)
    )
