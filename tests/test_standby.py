"""Regression and negative controls for the independent three-train screen."""

import json
from math import comb

import pandas as pd
import pytest

from gridstudy.campus_design import campus, standby


@pytest.fixture(scope="module")
def study():
    return standby.screen()


def test_case_coverage_and_baseline(study):
    cases, extra = study
    baseline = pd.read_csv(campus.OUT / "redundancy.csv")
    oracle = baseline.loc[baseline.topology == "2N", ["event", "out", "it_supplied"]]
    pd.testing.assert_frame_equal(
        cases[["event", "out", "baseline_supplied"]],
        oracle.rename(columns={"it_supplied": "baseline_supplied"}).reset_index(
            drop=True
        ),
    )
    assert [
        (g.shape[0], (~g.baseline_supplied).sum())
        for _, g in cases.groupby("event", sort=False)
    ] == [(7, 0), (7, 1), (28, 3)]
    n = 2 + 4 + 3 * (1 + 1 + 19 + 11 + 1)
    assert cases.placements.sum() == 2 * n + comb(n, 2)
    assert cases.supplied.all() and cases.failed_placements.sum() == 0
    assert len(extra) == 28 and extra.placements.sum() == comb(n, 2)


def test_only_surviving_paths_and_sets_can_supply_load(study):
    cases, extra = study
    loss = cases[cases.event == standby.LOSS].set_index("out")
    section = loss.loc[standby.SECTION]
    assert section.routes == "BC" and section.firm_sets == section.connected_sets == 22
    assert section.standby_mw == pytest.approx(22 * 2.7)
    assert section.transfer_s == 50 and section.step_mw == pytest.approx(14.85)
    assert loss.loc[standby.BUS].standby_mw == section.standby_mw
    assert (
        loss.loc[standby.PATH].connected_sets == 33
    )  # local generators bypass the utility feeder
    assert loss.loc[standby.SET].connected_sets == 32
    assert (
        loss.loc[standby.SET].firm_sets == 30
    )  # weakest of three isolated islands has ten sets

    pairs = cases[cases.event == standby.PAIR].set_index("out")
    for row in pairs[~pairs.baseline_supplied].itertuples():
        assert row.routes == "C" and row.source == "utility"
        assert row.capacity_mw == pytest.approx(19 * 3 * 0.8 * 0.95 * 0.96 * 1.25)
    assert pairs.loc["main transformer + main transformer"].source == "generators"
    # Two trains lost with the grid already down are outside the original event list.
    failed = extra[~extra.supplied]
    assert len(failed) == 6 and failed.source.eq("none").all()
    assert failed.capacity_mw.round(2).eq(29.7).all()
    bus_lv = failed[failed.out == "13.8 kV bus + LV critical transformer"].iloc[0]
    assert (
        bus_lv.failed_placements == 3 * 2 * 19
    )  # coincident loss on one train is survivable


@pytest.mark.parametrize(
    "design",
    [
        standby.Design(sets_per_train=9),
        standby.Design(isolation_s=261),
    ],
)
def test_insufficient_generation_or_late_transfer_is_a_failure(design):
    d = campus.D
    state = standby.evaluate(
        [(standby.SECTION, "A1")], True, d, design, standby.capacities(d, design)
    )
    assert not state["supplied"]
    assert state["capacity_mw"] < 50 or state["transfer_s"] > 300


def test_one_undersized_ups_bank_cannot_supply_whole_block():
    design = standby.Design(ups_per_lv=1)
    d = campus.D
    state = standby.evaluate(
        [(standby.BUS, "A1"), (standby.BUS, "B1")],
        False,
        d,
        design,
        standby.capacities(d, design),
    )
    assert not state["supplied"] and state["utility_mw"] < 50


def test_capacity_bound_leaves_only_one_full_block_of_standby():
    bound, cases = standby.capacity_bound(campus.D, standby.Design())
    assert bound["sets_per_train"] == 19 and bound["sets_per_block"] == 57
    assert bound["events"] == 42 and bound["extra_blackout_pairs"] == 28
    assert bound["placements"] == 8514 and bound["extra_blackout_placements"] == 8256
    assert cases.supplied.all() and cases.failed_placements.sum() == 0
    assert bound["min_extra_blackout_mw"] == 51.3 and bound["margin_mw"] == 1.3
    assert bound["max_transfer_s"] == 50 and bound["ups_margin_s"] == 250

    # Dropping one set per train must fail the same two lost bus case.
    d = campus.D
    smaller = standby.Design(sets_per_train=18)
    state = standby.evaluate(
        [(standby.BUS, "A1"), (standby.BUS, "B1")],
        True,
        d,
        smaller,
        standby.capacities(d, smaller),
    )
    assert not state["supplied"]
    assert state["standby_mw"] == pytest.approx(bound["one_fewer_set_mw"]) == 48.6


def test_saved_results_reproduce(tmp_path, monkeypatch):
    saved = standby.OUT
    monkeypatch.setattr(standby, "OUT", tmp_path)
    standby.main()
    for name in (
        "summary.json",
        "comparison.csv",
        "blackout_pairs.csv",
        "pickup.csv",
        "capacity_bound.csv",
    ):
        assert (tmp_path / name).read_text() == (saved / name).read_text()
    summary = json.loads((tmp_path / "summary.json").read_text())
    pickup = pd.read_csv(tmp_path / "pickup.csv")
    assert summary["baseline_half_section_approximation_mw"] == 28.35
    assert summary["baseline_smaller_section_whole_sets_mw"] == 27
    assert summary["min_blackout_mw"] == 59.4
    assert summary["extra_blackout_pair_failures"] == 6
    assert summary["capacity_bound"]["extra_blackout_pair_failures"] == 0
    assert pickup.out.eq(standby.SECTION).all()
    assert pickup.step_mw.sum() == pytest.approx(50)
    assert pickup.t_s.tolist() == [20, 30, 40, 50]
    assert pickup.ups_margin_s.iloc[-1] == summary["ups_margin_s"] == 250
