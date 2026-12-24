"""Coverage, reproduction and negative controls for the two peak corrections."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.steady_state import peak_support as peak, voltage_support as light
from gridstudy.core.grid import BKV, GBUS, GSTAT, PG, PMAX, QMAX, QMIN, RATEA


@pytest.fixture(scope="module")
def planner():
    return light.Planner(light.apply(light.load_case()))


def test_original_idle_off_crossings_reproduce(planner):
    saved = pd.read_csv(peak.OUT / "oilton_before.csv")
    pd.testing.assert_frame_equal(peak.original_oilton(planner), saved)
    bad = saved[saved.origin.isin(["new", "worsened"])]
    assert bad.groupby("outage").size().to_dict() == {814: 8, 815: 4}
    assert bad.type.eq("low V").all()


def test_peak_screen_counts_all_outages_without_masking_islands():
    summary = pd.read_csv(peak.OUT / "corrected.csv")
    data = pd.read_csv(peak.OUT / "outages.csv")
    assert len(data) == 12824
    assert len(summary) == 4
    assert set(zip(summary.block, summary.case)) == {
        (s, t) for s in peak.PEAKS for t in ("F", "reference")
    }
    assert summary.status.eq("pass").all()
    assert summary[["n0", "n1", "unsolved", "slack_limit_cases"]].eq(0).all().all()
    assert summary.pmin_shortfall_mw.le(1e-5).all()
    for row in summary.itertuples():
        subset = data[(data.case == row.case) & (data.block == row.block)]
        assert len(subset) == row.outages == 3206
        assert sorted(subset.outage) == list(range(3206))
        assert subset.status.isin(["ok", "islanded"]).all()
        assert subset.status.eq("islanded").sum() == row.islanded == 450
        assert subset.isolated_load_mw.gt(1e-6).sum() == row.isolated_load_cases > 0
        assert subset.isolated_load_mw.max() == row.max_isolated_load_mw
        assert subset.loc[subset.outage == 2448, "isolated_load_mw"].item() == 0
        assert subset.violations.eq("[]").all()
        assert subset[["excess_mw", "excess_mvar"]].le(1e-3).all().all()
        assert subset.min_voltage.min() == row.min_n1_pu >= 0.90 - 1e-6
        assert subset.max_voltage.max() == row.max_n1_pu <= 1.10 + 1e-6
        assert subset.max_loading_pct.max() == row.max_n1_loading_pct <= 100


def test_intact_dispatch_and_critical_outages(planner):
    saved = pd.read_csv(peak.OUT / "corrected.csv").set_index(["block", "case"])
    detail = pd.read_csv(peak.OUT / "outages.csv").set_index(["block", "case", "outage"])
    devices = {**light.DEVICES, **peak.EXTRA}
    assert 232 in peak.EXTRA and planner.c.ext[232] == 3009
    assert not set(devices).intersection(planner.c.gen[:, GBUS])
    for block in peak.PEAKS:
        reference = None
        for plan in (peak.REFERENCE, light.design()):
            c, f, starts = peak.build(planner, block, plan, reference)
            if reference is None:
                reference = c
            row = saved.loc[block, plan["tag"]]
            assert row.starts == len(starts)
            assert light.room(c) == pytest.approx(row.reserve_mw)
            assert row.reserve_mw >= light.RESERVE_MW
            assert light.thermal_shortfall(c, planner) <= 1e-5
            assert (c.gen[c.gen[:, GSTAT] <= 0, PG] == 0).all()
            assert f.vm[c.bus[:, BKV] > 60].min() == pytest.approx(row.vmin)
            assert row.vmin >= 0.95 - 1e-6 and row.vmax <= 1.05 + 1e-6
            for bus, capacity in devices.items():
                gen = c.gen[c.gen[:, GBUS] == bus]
                assert len(gen) == 1
                assert gen[0, QMAX] == -gen[0, QMIN] == capacity
                assert gen[0, PMAX] == 0 and abs(f.Qg[bus]) <= capacity + 1e-3
            for k in (*light.REINFORCE, *peak.WIRES):
                assert c.branch[k, RATEA] == pytest.approx(1.5 * planner.c.branch[k, RATEA])
            for outage in (353, 814, 815):
                result = light.evaluate(c, f, outage)
                exported = detail.loc[block, plan["tag"], outage]
                assert result[1] == exported.status and result[-1] == []
                assert result[7] == pytest.approx(exported.min_voltage)
                assert result[9] == pytest.approx(exported.max_loading_pct)
            before_bus, before_gen = c.bus.copy(), c.gen.copy()
            for outage in (296, 891):
                result = peak.evaluate(c, f, outage)
                exported = detail.loc[block, plan["tag"], outage]
                assert result[1] == exported.status and result[-1] == []
                assert result[4] == exported.shunt_removed_mvar
                assert result[8] == pytest.approx(exported.max_voltage)
                assert result[9] == pytest.approx(exported.max_loading_pct)
            np.testing.assert_array_equal(c.bus, before_bus)
            np.testing.assert_array_equal(c.gen, before_gen)


def test_peak_responses_use_the_same_control_on_both_grids():
    data = pd.read_csv(peak.OUT / "responses.csv")
    assert len(data) == 8 and not data.duplicated(["block", "case", "outage"]).any()
    same = data[data.outage == 296]
    assert len(same) == 4 and same.statcom_target_pu.eq(0.98).all()
    limiting = same[(same.block == "system peak") & (same.case == "reference")].iloc[0]
    assert limiting.loading_before_pct > 100 > limiting.loading_after_pct
    switched = data[data.outage == 891]
    assert len(switched) == 4 and switched.removed_mvar.eq(62.5).all()
    assert (switched.max_after_pu < switched.max_before_pu).all()
    assert data.n1_after.eq(0).all()


def test_peak_ledger_avoids_duplicate_costs_and_devices(planner, monkeypatch):
    cost = json.loads((peak.OUT / "capital.json").read_text())
    assert peak.price(planner.c) == cost
    base = light.price(planner.c)
    assert cost["combined_capital_usd"] == pytest.approx(base["capital_usd"] + cost["capital_usd"])
    assert cost["combined_annual_usd"] == pytest.approx(base["annual_usd"] + cost["annual_usd"])
    assert cost["statcom_usd"] == sum(peak.EXTRA.values()) * 90000
    monkeypatch.setitem(peak.EXTRA, next(iter(light.DEVICES)), 50)
    with pytest.raises(ValueError, match="duplicate"):
        peak.build(planner, peak.PEAKS[0], peak.REFERENCE)
