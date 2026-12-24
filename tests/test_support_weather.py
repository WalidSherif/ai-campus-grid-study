"""Reconcile the corrective AC screen, source weather and the two-site annual objectives."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.steady_state import voltage_support as vs
from gridstudy.planning import weather
from gridstudy.core.grid import BTYPE, GSTAT, MBASE, PG, PMAX, QMAX, QMIN, RESULTS
from gridstudy.core.security import incremental


def test_bounded_screen_has_every_outage_once():
    summary = pd.read_csv(vs.OUT / "corrected.csv")
    detail = pd.read_csv(vs.OUT / "outages.csv")
    assert set(summary.block) == set(vs.STRESS)
    assert set(summary.case) == {"F", "reference"}
    assert len(summary) == 4 and not summary.duplicated(["block", "case"]).any()
    assert summary.status.eq("pass").all()
    assert (summary.reserve_mw >= vs.RESERVE_MW).all()
    assert (summary[["n0", "n1", "slack_limit_cases", "unsolved"]] == 0).all().all()
    for r in summary.itertuples():
        one = detail[(detail.block == r.block) & (detail.case == r.case)]
        assert sorted(one.outage) == list(range(3206))
        assert one.status.isin(["ok", "islanded"]).all()
        assert one.status.eq("islanded").sum() == r.islanded == 450
        assert one.isolated_load_mw.max() > 0
        # Loss of the original reference transformer must not shed the entire grid.
        assert one.set_index("outage").at[2448, "isolated_load_mw"] == 0
        assert one.min_voltage.ge(0.90 - 1e-6).all()
        assert one.max_voltage.le(1.10 + 1e-6).all()
        assert one.max_loading_pct.le(100.0).all()
        assert one.excess_mw.le(0.001).all() and one.excess_mvar.le(0.001).all()
        assert one.violations.eq("[]").all()
        assert set(one.loc[one.shunt_removed_mvar > 0, "outage"]) <= set(vs.SWITCH)


def test_cost_and_actions_reconcile():
    d = pd.read_csv(vs.OUT / "actions.csv")
    cost = json.loads((vs.OUT / "capital.json").read_text())
    assert cost["statcom_mvar"] == sum(vs.DEVICES.values())
    assert cost["capital_usd"] == pytest.approx(
        cost["statcom_usd"] + sum(x["capex_usd"] for x in cost["uprates"])
    )
    assert [x["branch"] for x in cost["uprates"]] == vs.REINFORCE
    for _, group in d.groupby(["case", "block"]):
        q = group[group.device == "STATCOM"]
        assert q.bus.nunique() == len(vs.DEVICES)
        assert q.rating.sum() == cost["statcom_mvar"]
        assert (q.mvar.abs() <= q.rating + 1e-3).all()
        assert group.loc[group.device != "STATCOM", "mw"].gt(0).all()
    replay = pd.read_csv(vs.OUT / "idle_off.csv")
    assert replay.status.eq("FAIL").all() and len(replay) == 2
    assert replay.set_index("block").n1_unresolved_project.to_dict() == {
        "high renewables, low load": 2, "lightest load": 0,  # one more since a flow whose limits do not settle counts as unsolved
    }
    bad = pd.read_csv(vs.OUT / "idle_off_violations.csv")
    assert len(bad) == (replay.n0_new + replay.n1_project).sum()


def test_switched_banks_and_live_reference():
    p = vs.Planner(vs.apply(vs.load_case()))
    t = vs.blocks()[vs.STRESS[0]]
    ref, _, _ = vs.build(p, t, {"tag": "reference", "l": None, "r": None})
    c, r, starts = vs.build(p, t, vs.design(), ref)
    assert len(starts) == 9 and c.gen[starts, PG].min() > 0
    assert (c.gen[starts, GSTAT] == 1).all()
    off = c.gen[:, GSTAT] == 0
    assert off.any() and (c.gen[off, PG] == 0).all()
    assert np.allclose(
        c.gen[-len(vs.DEVICES) :, QMAX], -c.gen[-len(vs.DEVICES) :, QMIN]
    )
    devices = c.gen[-len(vs.DEVICES) :]
    assert (devices[:, PMAX] == 0).all()
    np.testing.assert_allclose(devices[:, MBASE], devices[:, QMAX])
    archived = pd.read_csv(vs.OUT / "corrected.csv")
    row = archived[(archived.block == vs.STRESS[0]) & (archived.case == "F")].iloc[0]
    assert vs.room(c) == pytest.approx(row.reserve_mw)
    assert r.vm[c.bus[:, vs.BKV] > 60].min() == pytest.approx(row.vmin)
    g, f, _ = vs.outage_flow(c, r.V, 2448, r.limits, main_island=True)
    assert f.converged and f.lost_load == 0
    assert (g.bus[:, BTYPE] == 3).sum() == 1
    assert np.argmax(c.bus[:, BTYPE] == 3) != np.argmax(g.bus[:, BTYPE] == 3)
    detail = pd.read_csv(vs.OUT / "outages.csv")
    switched = detail[(detail.block == vs.STRESS[0]) & detail.case.eq("F")].set_index("outage")
    for k in vs.SWITCH:
        row = vs.evaluate(c, r, k)
        assert row[4] == pytest.approx(switched.at[k, "shunt_removed_mvar"])
        assert row[-1] == []
    assert set(detail.loc[detail.shunt_removed_mvar.gt(0), "outage"]) == set(vs.SWITCH)


def test_parallel_attribution_preserves_duplicate_indices(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from gridstudy.core import security

    c = SimpleNamespace(branch=np.ones((81, 13)))
    f = SimpleNamespace(V=None, limits=None)

    def mock(c, v, k, limits):
        return (
            c,
            SimpleNamespace(
                converged=True,
                loading=lambda c: np.zeros(81),
                vm=np.array([0.90 + k / 1e4]),
            ),
            0,
        )

    monkeypatch.setattr(security, "outage_flow", mock)
    data = pd.DataFrame(
        {"outage": list(range(81)) * 2, "type": "low V", "element": 0, "value": 0.89},
        index=[2, 1] * 81,
    )
    with ThreadPoolExecutor(2) as ex:
        monkeypatch.setattr(security, "_pool", lambda: ex)
        pd.testing.assert_frame_equal(
            incremental(data, c, f, 1000), incremental(data, c, f, 1000, parallel=True)
        )


def test_weather_energy_and_solver_bounds():
    raw = dict(weather.read_weather())
    assert set(raw) == {311, 111}
    solves = pd.read_csv(RESULTS / "weather/comparison.csv").set_index(["year", "site"])
    assert len(solves) == 10 and solves.index.is_unique
    for site, sample in raw.items():
        assert len(sample) == 43848
        for year in weather.YEARS:
            frame = sample[sample.index.year == year]
            b = weather.weather_blocks(frame)
            assert len(b) == 24 and b.weight.sum() == 8760
            result = solves.loc[(year, site)]
            assert result.relative_gap <= 5e-6 + 1e-10
            assert result.cost_usd - result.lower_bound_usd == pytest.approx(
                result.gap_usd
            )
            assert result.re_gwh == pytest.approx(
                b.weight @ b.available_mw / 1000, abs=1e-4
            )
    for year, g in solves.groupby(level=0):
        assert g.loc[(year, 311)].cost_usd < g.loc[(year, 111)].lower_bound_usd


@pytest.mark.parametrize("value", [-1, 801, float("nan")])
def test_invalid_weather_profiles_rejected_before_optimization(value):
    p = vs.Planner(vs.apply(vs.load_case()))
    with pytest.raises(ValueError, match="in-range MW profile"):
        p.solve([1502], [311], plant_profiles={311: np.full(len(p.prof), value)})


def test_coverage_and_costs_in_portfolio():
    from gridstudy.reporting import portfolio

    values = portfolio.corrective_numbers()
    assert values["MabankFix"] == "0.960467"
    assert values["SonoraFix"] == "0.958074"
    assert values["GridFixed"] == "44.14"
    assert values["PlanFixed"] == "1.44"
    assert values["PlanAllFixed"] == "79.60"
    assert values["SupportCapital"] == "310.07"
    assert values["SupportOutages"] == "12,824"
    assert values["ResultsLightPlan"] == "2,577 & 0.9239--1.0963 & 96.06"
    comparison = pd.read_csv(RESULTS / "weather/comparison.csv")
    costs = comparison.pivot(index="year", columns="site", values="cost_usd")
    savings = (costs[111] - costs[311]) / 1e6
    assert values["WeatherLow"] == f"{savings.min():.2f}"
    assert values["WeatherHigh"] == f"{savings.max():.2f}"
    # The brief and the main report must state the same cost with weather data.
    report = (RESULTS.parent / "docs/report/latex/numbers.tex").read_text(encoding="utf-8")
    assert f"\\WeatherPlanLo}}{{{values['WeatherPlanLow']}}}" in report
    assert f"\\WeatherPlanHi}}{{{values['WeatherPlanHigh']}}}" in report


def test_wind_cut_out_and_solar_clipping():
    wind, solar = weather.conversion(
        np.array([1.0, 3.0, 12.0, 24.0, 25.0]),
        np.array([0.0, 500.0, 1000.0, 1100.0, 100.0]),
    )
    np.testing.assert_allclose(wind, [0, 0, 300, 300, 0])
    np.testing.assert_allclose(solar, [0, 250, 500, 500, 50])
