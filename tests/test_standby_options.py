"""Standby layouts: every outage category, negative controls, physical bounds and the saved results."""

import itertools
import json
import random
from dataclasses import replace
from math import comb

import numpy as np
import pandas as pd
import pytest

from gridstudy.campus_design import campus_revised as revised, standby, standby_options as so

SAVED = so.OUT
CHOSEN = so.OPTION["4x10"]


@pytest.fixture(scope="module")
def tables():
    return {key: so.screen(so.OPTION[key]) for key in ("3x11", "3x19", "4x10")}


def test_conservative_rule_repeats_the_baseline_screen(tables):
    for key, sets in (("3x11", 11), ("3x19", 19)):
        cases, extra = standby.screen(design=standby.Design(sets_per_train=sets))
        old = pd.concat([cases, extra], ignore_index=True)
        assert (tables[key].out.to_numpy() == old.out.to_numpy()).all()
        assert (tables[key].placements.to_numpy() == old.placements.to_numpy()).all()
        assert (tables[key].conservative_failed.to_numpy() == old.failed_placements.to_numpy()).all()
        assert np.allclose(tables[key].capacity_mw, old.capacity_mw)


def test_all_70_categories_and_every_placement(tables):
    for key, table in tables.items():
        units = sum(map(len, so.components(so.OPTION[key]).values()))
        assert len(table) == 70 and table.groupby("event").size().tolist() == [28, 28, 7, 7]
        assert table[table.event == so.EXTRA].placements.sum() == comb(units, 2)
        assert table.placements.sum() == 2 * units + 2 * comb(units, 2)
    assert tables["4x10"].placements.sum() == 9702


def test_present_failures_and_their_mechanisms(tables):
    failed = so.diagnose()
    assert len(failed) == 1323 and failed.out.nunique() == 6
    assert np.allclose(failed.conservative_mw, 11 * 2.7)
    real = failed[failed.kind == "physical shortage"]
    assert len(real) == 12 and not real.out.str.contains("LV").any()
    assert failed[failed.kind == "rule of the screen"].out.str.contains("LV").all()
    assert (tables["3x11"].detailed_failed > 0).sum() == 3  # the detailed rule does not clear the present layout


def test_chosen_layout_supplies_every_placement_under_both_rules(tables):
    table = tables["4x10"]
    assert table.conservative_failed.sum() == 0 and table.detailed_failed.sum() == 0
    assert table[table.event == so.EXTRA].capacity_mw.min() == pytest.approx(54.0)
    assert table.conservative_slowest_s.max() <= so.AGED * 300


def test_negative_controls_still_fail(tables):
    pairs = lambda opt, setting=so.BASE, rules=("conservative",): so.screen(opt, setting, rules, extra_only=True)
    fewer = pairs(replace(CHOSEN, sets=9), rules=("conservative", "detailed"))
    assert (fewer.conservative_failed > 0).sum() == 6 and (fewer.detailed_failed > 0).sum() == 3
    assert fewer.conservative_served_mw.min() == pytest.approx(48.6)
    assert (pairs(replace(so.PRESENT, sets=18)).conservative_failed > 0).sum() == 6
    assert pairs(so.OPTION["4x10-2"]).conservative_failed.sum() > 0  # two inputs cannot reach a live train
    assert pairs(CHOSEN, replace(so.BASE, demand=55.0)).conservative_failed.sum() > 0
    assert pairs(CHOSEN, replace(so.BASE, failed_starts=1)).conservative_failed.sum() > 0
    assert pairs(CHOSEN, replace(so.BASE, isolation_s=270.0)).conservative_failed.sum() > 0
    for key in ("3x11+R", "3x10+T", "4x7+T"):
        assert pairs(so.OPTION[key]).conservative_failed.sum() == 0
        assert pairs(so.OPTION[key], replace(so.BASE, shared_ok=False)).conservative_failed.sum() > 0


def test_detailed_rule_never_exceeds_the_physical_bound():
    pick = random.Random(7)
    for key in ("3x11", "4x10", "4x10-2", "4x7+T", "5x7"):
        opt = so.OPTION[key]
        units = [(k, i) for k, ids in so.components(opt).items() if k in so.KINDS[3:] for i in ids]
        for _ in range(40):
            out = tuple(pick.sample(units, pick.choice((1, 2, 3))))
            state = so.detailed(opt, out, True)
            assert state["served_mw"] <= so.physical_bound(opt, out) + 1e-3, (key, out)
            if not opt.tie:
                sets = np.array(so.condition(opt, out, True)["available"]) * opt.set_mw * 0.9
                excess = np.maximum(0, np.array(state["loads"]) - sets).sum()
                assert excess <= 50 - state["served_mw"] + 1e-3  # any load above the sets is counted as unserved


def test_rack_wiring_survives_any_two_lost_trains():
    limit = so.limits(CHOSEN)["board_mw"]
    for pair in itertools.combinations(range(4), 2):
        live = tuple(t not in pair for t in range(4))
        ways, served = so.cell(CHOSEN, live)
        assert served == 1 and max(ways[0]) <= limit
        assert sum(ways[0]) == pytest.approx(so.limits(CHOSEN)["critical"] / CHOSEN.boards)
        assert so.cell(so.OPTION["4x10-2"], live)[1] < 1


def test_saved_comparison_and_choice_reproduce(tables):
    saved = pd.read_csv(SAVED / "comparison.csv").set_index("option")
    assert list(saved.index) == [o.key for o in so.OPTIONS]
    for key, table in tables.items():
        assert saved.loc[key, "conservative_categories"] == (table.conservative_failed == 0).sum()
        assert saved.loc[key, "placements"] == table.placements.sum()
        _, capital, _, annual = so.cost(so.OPTION[key])
        assert saved.loc[key, "capital_middle_musd"] == pytest.approx(capital["middle"] / 1e6, rel=1e-5)
        assert saved.loc[key, "annual_high_musd"] == pytest.approx(annual["high"] / 1e6, rel=1e-5)
    gates = pd.read_csv(SAVED / "criteria.csv")
    assert set(gates.criterion) == set(so.CRITERIA)
    fit = gates.groupby("option").passed.all()
    summary = json.loads((SAVED / "summary.json").read_text())
    for case in ("low", "middle", "high"):
        best = saved.loc[fit[fit].index, f"annual_{case}_musd"].idxmin()
        assert summary["choice_by_cost_case"][case] == best == CHOSEN.key
    # Cheaper layouts exist and must be reported with the criterion that excludes them.
    cheaper = {c["option"]: c["fails"] for c in summary["cheaper_but_excluded"]}
    assert set(cheaper) == set(saved.index[saved.annual_middle_musd < saved.loc[CHOSEN.key, "annual_middle_musd"]])
    assert all(cheaper.values())


def test_triple_outages_are_counted_and_not_all_covered():
    saved = pd.read_csv(SAVED / "triple_outages.csv").query("option == '4x10'")
    assert saved.placements.sum() == comb(98, 3)
    assert 0 < saved.detailed_failed.sum() < saved.conservative_failed.sum()
    out = ((so.BUS, "A1"), (so.BUS, "B1"), (so.BUS, "C1"))
    for rule in (so.conservative, so.detailed):
        assert rule(CHOSEN, out, True)["served_mw"] == pytest.approx(27.0)


def test_revised_routes_and_outage_loadings():
    assert all(sorted(f) == sorted(revised.SECTIONS) for f in revised.FEEDS)
    saved = pd.read_csv(SAVED / "revised_outages.csv")
    assert len(saved) == 1 + 28 + comb(28, 2) and saved.status.eq("pass").all()
    for mains, trains in (((), ()), (("A1",), ()), (("A1",), ((0, 2),)), ((), ((3, 0), (3, 1))), (("A1", "B2"), ())):
        state, loads = revised.outage_state(mains, trains)
        name = " + ".join([*mains, *(f"BLK{b + 1}-T{t + 1}" for b, t in trains)]) or "none"
        row = saved[saved.out.fillna("none") == name].iloc[0]
        assert row.main_pct == pytest.approx(state["main_pct"], abs=0.01) and row.poi_mw == pytest.approx(state["poi_mw"], abs=0.01)
        assert sum(p for _, p in loads) == pytest.approx(300 - 50 * state["blocks_on_generators"])
        assert not any(s in mains and p > 1e-9 for s, p in loads)


def test_electrical_results_and_independent_checks():
    flow = pd.read_csv(SAVED / "check_load_flow.csv")
    assert (flow[flow.tool == "pandapower"].difference_pct.abs() < 1e-3).all() and (flow.difference_pct.abs() < 0.2).all()
    fault = pd.read_csv(SAVED / "check_faults.csv")
    assert (abs(fault.pandapower_ka / fault.python_ka - 1) < 0.06).all()
    now = revised.fault_table()
    assert now.status.eq("pass").all()
    assert np.allclose(now.ik3_ka, pd.read_csv(SAVED / "revised_faults.csv").ik3_ka, rtol=1e-4)
    intake, _ = revised.intake()
    assert np.allclose(intake.p_mw, pd.read_csv(SAVED / "revised_intake.csv").p_mw, rtol=1e-5)
    before = intake[intake.layout == "before"].iloc[0]
    assert before.p_mw == pytest.approx(301.418066, abs=1e-4)  # the saved baseline of results/campus


def test_raw_file_holds_the_whole_campus():
    text = (SAVED / "campus_revised_v30.raw").read_text().splitlines()
    buses = text[3 : next(i for i, line in enumerate(text) if "END OF BUS DATA" in line)]
    first = next(i for i, line in enumerate(text) if "BEGIN LOAD DATA" in line) + 1
    loads = text[first : next(i for i, line in enumerate(text) if "END OF LOAD DATA" in line)]
    assert len(buses) == 55
    assert sum(float(line.split(",")[5]) for line in loads) == pytest.approx(300.0, abs=1e-3)
