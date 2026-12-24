"""Evidence and failure-mode tests for the full-grid GFM fault recheck."""
import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.stability import rms_recovery as rms


def _trace():
    t = np.unique(np.r_[np.arange(0, 15.01, 0.01), 1.083])
    ones = np.ones_like(t)
    dip = np.where((t > 1) & (t <= 1.083), 0.2, 1.0)
    wave = dict(t=t, f=60*ones, vl=ones, vr=dip, v_re_terminal=dip,
                v_bess_terminal=dip, angle=45*ones, v_ehv_min=dip,
                v_min=dip.copy(), v_max=ones)
    run = dict(initialized=True, solver_ok=True, fault_applied=True,
               fault_cleared=True, circuit_open=True, fault_start=1, fault_clear=1.083)
    return wave, run


def test_metrics_distinguish_fault_from_post_clearance():
    wave, run = _trace()
    result = rms.metrics(wave, run)
    assert result["finished"] and result["stable"]
    assert result["v_re_fault_min"] == 0.2
    assert result["v_re_min"] == 1
    wave["angle"][120] = 181
    result = rms.metrics(wave, run)
    assert result["finished"] and not result["stable"]


@pytest.mark.parametrize("error", ["voltage", "zero", "nan", "end", "trip", "solver"])
def test_solver_success_alone_cannot_pass(error):
    wave, run = _trace()
    if error == "trip":
        run["circuit_open"] = False
    elif error == "solver":
        run["solver_ok"] = False
    elif error == "end":
        wave = {k: v[:-1] for k, v in wave.items()}
    else:
        wave["v_min"][102] = {"voltage": -0.003, "zero": 1e-12, "nan": np.nan}[error]
    row = rms.metrics(wave, run)
    assert not row["finished"] and not row["stable"]
    assert "f_nadir" not in row


def test_step_check_rejects_changed_physics_or_missing_refinement():
    wave, params = _trace()
    coarse = dict(params, **rms.metrics(wave, params), block=rms.BLOCK, mode=rms.MODE,
                  event=rms.EVENT, poi=1, circuit="L1", xf_pu=0.005, setpoint=1.03,
                  existing_setpoint=1.04,
                  re_mw=541, method="trapezoid", tol=1e-5, run="retry",
                  step_limit_s=1/120, event_step_limit_s=0.0005, rotation_step_limit_s=0.0005)
    fine = dict(coarse, run="retry_fine", step_limit_s=1/240,
                event_step_limit_s=0.00025, rotation_step_limit_s=0.00025)
    assert rms.compare(coarse, fine)["status"] == "pass"
    for change in (dict(xf_pu=0.0001), dict(setpoint=1.05), dict(step_limit_s=1/120)):
        with pytest.raises(ValueError):
            rms.compare(coarse, {**fine, **change})
    for change in (dict(finished=False), dict(stable=False), dict(f_nadir=59.99)):
        assert rms.compare(coarse, {**fine, **change})["status"] == "inconclusive"


def test_saved_recovery_evidence_replays_metrics():
    runs = pd.read_csv(rms.OUT / "events.csv").set_index("run")
    summary = json.loads((rms.OUT / "summary.json").read_text())
    pairs = ("retry", "setpoint", "setpoint_refined", "coordinated")
    expected = {"original"} | {n + suf for n in pairs for suf in ("", "_fine")}
    assert set(runs.index) == expected
    assert set(runs.poi) == {3088} and set(runs.circuit) == {"L442"}
    assert set(runs.fault_start) == {1} and set(runs.fault_clear) == {1.083}
    for run, row in runs.iterrows():
        curve = pd.read_csv(rms.OUT / f"{run}_initialization.csv")
        assert len(curve) == 40 and curve.max_g.max() < 1e-9
        assert np.isfinite(curve.to_numpy()).all()
        assert curve.xf_pu.iloc[-1] == row.xf_pu
        assert (curve.v_existing_terminal.iloc[-1] < 0) == run.startswith("setpoint")
        with np.load(rms.OUT / f"{run}.npz") as wave:
            recomputed = rms.metrics(wave, row)
            assert row.finished == recomputed["finished"]
            assert row.stable == recomputed["stable"]
            assert row.samples == len(wave["t"])
            assert wave["v_re_terminal"][0] == pytest.approx(row.setpoint, abs=1e-9)
            if row.finished:
                assert np.isclose(wave["t"], row.fault_start).any()
                assert np.isclose(wave["t"], row.fault_clear).any()
                during = (wave["t"] >= 1) & (wave["t"] <= 1.233)
                assert np.diff(wave["t"][during]).max() <= row.event_step_limit_s + 1e-12
                if run.startswith("coordinated"):
                    assert wave["v_existing_terminal"].min() > 1e-6
                    rotation = (wave["t"] >= 1.0125) & (wave["t"] <= 1.020)
                    assert np.diff(wave["t"][rotation]).max() <= row.rotation_step_limit_s + 1e-12
                i_bound = np.abs(wave["v_bess_terminal"] - wave["vr"]) / np.hypot(0.002, 0.10)
                assert row.bess_current_lower_bound_pu == pytest.approx(i_bound.max(), abs=1e-10)
                for key in rms.STEP_LIMITS:
                    assert row[key] == pytest.approx(recomputed[key], abs=1e-10)
    original = summary["original"]
    assert original["status"] == "inconclusive"
    assert original["v_poi"] < original["poi_lower_bound_pu"]
    assert original["v_re_terminal"] < 0 and original["max_g"] < 1e-9
    assert not runs.at["original", "admissible"]
    assert not runs.at["original", "finished"]
    for name in pairs:
        pair = [json.loads((rms.OUT / f"{name}{suffix}.json").read_text())
                for suffix in ("", "_fine")]
        assert summary[name] == rms.compare(*pair)
        assert summary[name]["step_check"] == (name in ("retry", "coordinated"))
    assert runs.at["retry", "xf_pu"] == 0.005
    assert runs.at["retry", "setpoint"] == runs.at["original", "setpoint"]
    assert runs.at["setpoint", "xf_pu"] == runs.at["original", "xf_pu"] == 1e-4
    assert runs.at["setpoint", "setpoint"] == runs.at["coordinated", "setpoint"] == 1.05
    assert runs.at["setpoint", "existing_setpoint"] == runs.at["original", "existing_setpoint"]
    assert runs.at["coordinated", "existing_setpoint"] == 1.05


def test_initial_reactive_dispatch_against_plan():
    initial = pd.read_csv(rms.OUT / "prefault.csv")
    assert set(initial["case"]) == {"original", "setpoint", "coordinated"}
    generation = initial[initial.generator != "GBESS"]
    assert (generation.q_mvar >= generation.plan_min_mvar).all()
    assert (generation.q_mvar <= generation.plan_max_mvar).all()
    battery = initial[initial.generator == "GBESS"]
    assert (battery.p_mw == 0).all() and battery.target_pu.nunique() == 1
    assert (battery.q_mvar.abs() < 220).all()
    assert initial.groupby("generator").p_mw.nunique().max() == 1
