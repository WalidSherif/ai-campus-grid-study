"""Check section connectivity, power accounting and the capacity of the revised campus."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.campus_design import campus, campus_routes as routes, standby
from gridstudy.crosscheck import etap_model, etap_raw


@pytest.fixture(scope="module")
def study():
    s = json.loads((campus.OUT / "summary.json").read_text())
    return campus.D, campus.impedances(s["sk_min"], s["xr"])


def test_energy_budget_and_motor_base():
    d = campus.D
    _, block = campus.sizing(d)
    assert block["it"] == 40
    assert block["ups_in"] - block["it"] == pytest.approx(5 / 3)
    assert block["aux"] == pytest.approx(1 / 3)
    assert block["ups_in"] + block["aux"] + d["motor_mw"] == pytest.approx(50)
    assert d["motor_eff"] * d["motor_mw"] == pytest.approx(7.6)
    with pytest.raises(ValueError, match="Block MW"):
        campus.sizing(dict(d, motor_mw=8.5))
    # Varying shaft efficiency cannot increase the electrical motor base.
    base = campus.faults(20000, 9500, 18)
    alt = campus.faults(20000, 9500, 18, dict(d, motor_eff=0.90))
    pd.testing.assert_frame_equal(base, alt)
    z = campus.impedances(20000, 18)
    upstream = sum(z[k] for k in ("source", "main", "feeder", "mid"))
    admittance = 1 / upstream + (8 / 0.88) / (100 * 0.167j)
    actual = base[(base.case == "maximum") & (base.kv == 13.8)].ik3_ka.item()
    assert actual == pytest.approx(110 * abs(admittance) / (np.sqrt(3) * 13.8))


def test_legacy_block_sheet_balances_both_real_and_reactive_power():
    tags, rows = etap_model.sheets()["Lumped Load"]
    s = []
    for row in rows:
        kv_a = row[tags.index("MVA")]  # ETAP field holds kVA
        pf = row[tags.index("PF")] / 100
        s.append(kv_a * (pf + 1j * np.sqrt(1 - pf**2)) / 1000)
    assert s[2].real == pytest.approx(8)
    assert sum(s[1:]).real == pytest.approx(50)
    assert abs(sum(s[1:])) == pytest.approx(50 / 0.95)
    assert sum(s).real == pytest.approx(100)


@pytest.mark.parametrize("prefix", ["main", "mid", "lv"])
def test_transformer_nameplate_and_xr_both_preserved(study, prefix):
    d, z = study
    assert abs(z[prefix]) == pytest.approx(d[prefix + "_z"] * 100 / d[prefix + "_mva"])
    assert z[prefix].imag / z[prefix].real == pytest.approx(d[prefix + "_xr"])


def test_each_single_main_loss_requires_a_healthy_block_transfer(study):
    d, z = study
    scenarios, transfers, volts = routes.check_routes(d, z)
    assert len(scenarios) == 15 and len(transfers) == 90
    assert scenarios.loc[scenarios.main_out == "none", "status"].eq("pass").all()
    failures = scenarios[scenarios.main_out != "none"]
    for layout, peak_mw, ok in (("paired", 150, False), ("cross-fed, local transfer only", 125, False),
                                ("cross-fed, coordinated", 100, True)):
        subset = failures[failures.layout == layout]
        assert set(subset.main_out) == set(routes.SECTIONS)
        assert subset.status.eq("pass").eq(ok).all()
        for row in subset.itertuples():
            allocation = transfers[(transfers.layout == layout) & (transfers.main_out == row.main_out)]
            assert len(allocation) == 6 and (allocation.A_MW + allocation.B_MW).eq(50).all()
            assert allocation.extra_transfer.sum() == int(ok)
            for s in routes.SECTIONS:
                load = allocation.loc[allocation.path_A == s, "A_MW"].sum()
                load += allocation.loc[allocation.path_B == s, "B_MW"].sum()
                assert load == getattr(row, s + "_mw")
                if s == row.main_out:
                    assert load == 0 and getattr(row, s + "_mva") == 0
                elif ok:
                    assert load == 100
            assert row.demand_pct == pytest.approx(100 * peak_mw / 0.95 / 120)
            assert row.main_pct > row.demand_pct
            if ok:
                assert 94 < row.main_pct < 95
                assert row.poi_mw > 300 and row.mid_pct < 100 and row.feeder_pct < 100
    assert volts.status.eq("pass").all()


def test_all_twelve_path_transfers_and_tap_limit(study):
    d, z = study
    cases, transfers, _ = routes.check_routes(d, z, path_events=True)
    assert len(cases) == 12 and cases.status.eq("pass").all()
    assert set(cases.path_out) == {f"BLK{n}{s}" for n in range(1, 7) for s in "AB"}
    for row in transfers.itertuples():
        if row.path_out == f"BLK{row.block}A":
            assert (row.A_MW, row.B_MW) == (0, 50)
        elif row.path_out == f"BLK{row.block}B":
            assert (row.A_MW, row.B_MW) == (50, 0)
        else:
            assert (row.A_MW, row.B_MW) == (25, 25)
    limited = routes.check_routes(dict(d, main_tap_range=0.05), z)[0]
    assert limited.loc[limited.main_out != "none", "status"].eq("FAIL").all()


def test_nominal_raw_and_revised_routes_match(tmp_path, monkeypatch):
    target = tmp_path / "crossfed.raw"
    published = etap_raw.OUT
    monkeypatch.setattr(etap_raw, "OUT", target)
    etap_raw.main()
    assert published.read_text() == target.read_text()
    s, num, bus, load, lines, transformers = etap_raw.network()
    feeds = {b: a for a, b, *_ in lines}
    assert len(bus) == 31 and len(transformers) == 17
    assert sum(p for _, p, _ in load) == pytest.approx(300)
    for i, pair in enumerate(routes.CROSSFED, 1):
        assert tuple(feeds[f"BLK{i}{side}-35"] for side in "AB") == tuple(f"MV35-{s}" for s in pair)
    assert feeds["BLK5B-35"] == "MV35-B2" and feeds["BLK6B-35"] == "MV35-B1"


def test_standby_routes_account_for_missing_main_and_a_local_path():
    assert all(len(set(feed)) == 3 for feed in standby.FEEDS)
    assert all(tuple(f[:2]) == ab for f, ab in zip(standby.FEEDS, routes.CROSSFED, strict=True))
    d, design = campus.D, standby.Design()
    limits = standby.capacities(d, design)
    state = standby.evaluate([(standby.MAIN, "M1"), (standby.PATH, "A1")], False, d, design, limits)
    assert state["routes"] == "B" and state["limiting_grid_block"] == "2"
    assert state["utility_mw"] == pytest.approx(limits["block_mw_per_train"])
    # Block 1 train C is fed from A2. Losing that main and both other trains
    # leaves no usable utility path even though the other three mains are up.
    capacity, block, connected = standby.utility_limit(114, 51.984, ("C",), frozenset({"A2"}))
    assert capacity == 0 and block == 1 and not connected


def test_campus_tables_reproduce_in_a_clean_directory(tmp_path, monkeypatch):
    saved = campus.OUT
    s = json.loads((saved / "summary.json").read_text())
    monkeypatch.setattr(campus, "OUT", tmp_path)
    campus.main(s["sk_max"], s["sk_min"], s["xr"], s["poi_kv"])
    expected = {"transformer_outages.csv", "transfers.csv", "path_outages.csv", "sizing.csv",
                "faults.csv", "redundancy.csv", "arc_flash.csv", "coordination.csv", "harmonics.csv",
                "loadflow.csv", "scan.csv", "generator_steps.csv"}
    assert {f.name for f in tmp_path.glob("*.csv")} == expected
    for table in expected:
        pd.testing.assert_frame_equal(pd.read_csv(tmp_path / table), pd.read_csv(saved / table))
