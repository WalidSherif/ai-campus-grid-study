"""Nine-bus replay tests using archived vendor data and a short local ANDES run."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.stability import fault_benchmark as bench
from gridstudy.crosscheck import rms_crosscheck as rms
from gridstudy.core.grid import RESULTS


def test_default_model_and_short_replay_are_isolated(monkeypatch):
    # Run through both events. Custom GENROU equations must stay local to the replay.
    monkeypatch.setattr(bench, "END", 0.06)
    replay = bench.simulate("winding", 0, 0.05)
    assert replay.t.iloc[0] == pytest.approx(-0.001)
    assert replay["G2 field voltage"].iloc[0] == pytest.approx(1.913719, abs=1e-6)
    assert replay["Bus 7 u"].iloc[-1] > 0.85
    assert replay.loc[replay.t.between(0.001, 0.049), "Bus 7 u"].max() < 0.15
    stock = rms.build_system()
    assert stock.GENROU.tm.e_str == "tm0 - tm"
    assert stock.GENROU.xq1.v[0] == pytest.approx(0.999 * stock.GENROU.xq.v[0])
    np.testing.assert_allclose(stock.GENROU.S10.v, 0)
    np.testing.assert_allclose(stock.GENROU.S12.v, 0)
    np.testing.assert_allclose(stock.Fault.tf.v, [0.0167])
    np.testing.assert_allclose(stock.Fault.tc.v, [0.1])
    np.testing.assert_allclose(stock.Fault.xf.v, [1e-5])
    np.testing.assert_allclose(stock.Toggle.t.v, [0.1, 0.1001])
    assert stock.PQ.config.p2z == stock.PQ.config.q2z == 1
    # The archived trace has the original one-millisecond delay at fault inception.
    baseline, _ = rms.andes_case(0, 0.05, tf=0.06)
    archive = pd.read_csv(RESULTS / "pf/ninebus_rms_andes_3cycle.csv")
    keep = baseline.t < 0.059
    np.testing.assert_allclose(baseline[keep], archive.iloc[:keep.sum()], atol=1e-7)


def test_machine_inputs_explain_independent_prefault_observations():
    machines = pd.read_csv(bench.OUT / "machine_inputs.csv").set_index("generator")
    assert set(machines.index) == set(rms.GENS)
    for g, data in rms.GENS.items():
        np.testing.assert_allclose(machines.loc[g, ["sg10", "sg12"]].astype(float),
                                   bench.PF_SATURATION)
        assert machines.loc[g, "xl"] == data[10]
        assert machines.loc[g, "tag"] == data[3]
    vendor = bench.powerfactory_trace(RESULTS / "pf/ninebus_rms_powerfactory_3cycle.csv")
    replay = pd.read_csv(bench.OUT / "andes_winding_3cycle.csv")
    for name in ["G2 angle", "G3 angle"]:
        assert replay[name].iloc[0] == pytest.approx(vendor[name].iloc[0], abs=2e-5)


def test_clearance_brackets_and_half_step_stability():
    summary = json.loads((bench.OUT / "summary.json").read_text())
    trials = pd.read_csv(bench.OUT / "trials.csv")
    assert len(trials) == len(bench.TRIALS)
    assert trials.t_end_s.ge(3).all()
    assert trials.in_step.eq(trials.peak_deg < rms.SWING_LIMIT_DEG).all()
    assert summary["cct_timestamp_ms"]["andes_original"] == [70, 80]
    assert summary["swing_at_100ms_deg"]["andes_leakage_flux"] < 180
    assert summary["swing_at_100ms_deg"]["andes_winding"] < 180
    assert summary["swing_at_100ms_deg"]["andes_fixed_power"] > 180
    for model, vendor, expected in [
        ("fixed_power", "psse", [80, 90]),
        ("leakage_flux", "powerfactory", [100, 120]),
        ("winding", "powerfactory", [100, 120]),
    ]:
        subset = trials[trials.model == model]
        for step in (0.001, 0.0005):
            case = subset[(subset.t_fault_s == bench.ONSET) & (subset.step_s == step)]
            measured = bench.bracket_ms(case.set_index("t_clear_s").peak_deg)
            assert measured == summary["cct_timestamp_ms"][vendor] == expected
            assert measured == summary["cct_timestamp_ms"][f"andes_{model}"]
        assert subset[subset.t_fault_s == 0].peak_deg.std() < 0.001
        np.testing.assert_allclose(summary["cct_duration_ms"][vendor],
                                   np.array(expected) - 16.7)


@pytest.mark.parametrize("model,vendor,cycles,passed", [
    ("fixed_power", "psse", 3, 7),
    ("fixed_power", "powerfactory", 3, 0),
    ("leakage_flux", "powerfactory", 3, 7),
    ("leakage_flux", "powerfactory", 5, 0),
    ("winding", "powerfactory", 3, 7),
    ("winding", "powerfactory", 5, 7),
])
def test_each_replay_against_saved_vendor_trace(model, vendor, cycles, passed):
    if vendor == "psse":
        ref = pd.read_csv(RESULTS / "psse/ninebus_rms_psse.csv")
    else:
        suffix = "_3cycle" if cycles == 3 else ""
        ref = bench.powerfactory_trace(RESULTS / f"pf/ninebus_rms_powerfactory{suffix}.csv")
    replay = pd.read_csv(bench.OUT / f"andes_{model}_{cycles}cycle.csv")
    measured = pd.DataFrame(bench.waveform_errors(ref, replay))
    saved = pd.read_csv(bench.OUT / "waveforms.csv")
    clear = 0.05 if cycles == 3 else 0.1
    saved = saved[(saved.model == model) & (saved.reference == vendor)
                  & (saved.step_s == bench.STEP) & (saved.t_clear_s == clear)]
    pd.testing.assert_frame_equal(measured, saved[measured.columns].reset_index(drop=True))
    assert len(measured) == 7 and measured.passed.sum() == passed
    summary = json.loads((bench.OUT / "summary.json").read_text())
    key = {"leakage_flux": "powerfactory_leakage_flux", "winding": "powerfactory_matched"}.get(model, vendor)
    reported = summary["three_cycle" if cycles == 3 else "five_cycle"][key]
    assert reported == pytest.approx(bench.metrics(saved, model, vendor, clear))
    with pytest.raises(ValueError, match="Missing the end"):
        bench.waveform_errors(ref, replay[replay.t < 1])


def test_unwrapped_angles_and_torque_balance_from_original_records():
    sweep = bench.powerfactory_sweep()
    pd.testing.assert_frame_equal(sweep, pd.read_csv(bench.OUT / "powerfactory_sweep.csv"))
    lost = sweep[sweep.t_clear_s == 0.12].iloc[0]
    assert lost.wrapped_peak_deg < 240 and lost.peak_deg > 12000
    assert not lost.in_step
    balance = bench.powerfactory_balance()
    pd.testing.assert_frame_equal(balance, pd.read_csv(bench.OUT / "powerfactory_balance.csv"))
    assert (balance.speed_flux_rmse_pu < balance.fixed_power_rmse_pu).all()
    assert (balance.speed_flux_rmse_pu < balance.fixed_torque_rmse_pu).all()


def test_winding_conversion_and_half_step_waveforms():
    converted = bench.winding_parameters()
    pd.testing.assert_frame_equal(converted, pd.read_csv(bench.OUT / "winding_parameters.csv"))
    assert converted.loc[0, "Tq20"] == pytest.approx(0.12)
    source = pd.read_csv(bench.OUT / "machine_inputs.csv").set_index("generator")
    for row in converted.itertuples():
        g = source.loc[row.generator]
        # Reconstruct the product of the short-circuit time constants.
        assert row.Td10 * row.Td20 * g.xdss / g.xd == pytest.approx(g.tds * g.tdss)
        if g.iturbo:
            assert row.Tq10 * row.Tq20 * g.xqss / g.xq == pytest.approx(g.tqs * g.tqss)
    waves = pd.read_csv(bench.OUT / "waveforms.csv")
    selected = waves[(waves.model == "winding") & (waves.reference == "powerfactory")]
    assert len(selected) == 28 and selected.passed.all()
    trials = pd.read_csv(bench.OUT / "trials.csv")
    stable = trials[(trials.model == "winding") & trials.in_step]
    assert stable.t_clear_s.value_counts().to_dict() == {0.05: 2, 0.10: 2}
    for _, group in stable.groupby("t_clear_s"):
        assert np.ptp(group.peak_deg.to_numpy()) < 0.002


def test_load_law_against_withheld_generator_power():
    check = bench.load_response()
    pd.testing.assert_frame_equal(check, pd.read_csv(bench.OUT / "load_response.csv"))
    assert check.samples.groupby(check.t_clear_s).first().to_dict() == {0.05: 328, 0.1: 322}
    assert check.loc[check.load_law == "impedance", "g1_max_error_mw"].max() < 0.0024
    assert check.loc[check.load_law != "impedance", "g1_max_error_mw"].min() > 11
