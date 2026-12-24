"""Numerical claims that must stay consistent between the report and the evidence."""

import json
import re
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from gridstudy.crosscheck import pf_plan
from gridstudy.reporting import portfolio
from gridstudy.converter import stage_emt
from gridstudy.steady_state import validate
from gridstudy.core.grid import GSTAT, RESULTS, ROOT, load_case
from gridstudy.planning.stage_baseline_plan import apply

LATEX = ROOT / "docs/report/latex"


def number(key):
    text = (LATEX / "numbers.tex").read_text(encoding="utf-8")
    return float(re.search(rf"\\newcommand{{\\{key}}}{{([^}}]+)}}", text)[1])


def test_endpoint_and_minimum_are_distinct_observations():
    raw = (
        pd.read_csv(RESULTS / "dispatch_check/trips.csv")
        .query("project")
        .set_index("measure")
    )
    brief = portfolio.dispatch_numbers()
    for label, minimum, end, b_min, b_end in (
        ("as planned", "NewNadir", "NewEnd", "ReplayPlan", "ReplayEnd"),
        (
            "reserve spread",
            "NewSpread",
            "NewSpreadEnd",
            "ReplaySpread",
            "ReplaySpreadEnd",
        ),
    ):
        row = raw.loc[label]
        assert row.t_nadir < row.t_end == pytest.approx(60)
        assert number(minimum) == float(brief[b_min]) == round(row.f_nadir, 2)
        assert number(end) == float(brief[b_end]) == round(row.f_end, 2)
        assert number(minimum) < number(end)
    trace = pd.read_csv(ROOT / "docs/report/traceability.csv").set_index("case_id")
    assert "58.22 Hz" in trace.loc["TRIP-NEW", "result"]
    assert "58.23 Hz" in trace.loc["TRIP-NEW", "result"]


def test_renewable_trip_compares_the_same_15_seconds():
    runs = pd.read_csv(RESULTS / "dynamics/events.csv")
    peak = runs[(runs.event == "renewable plant trip") & (runs.block == "system peak")]
    assert peak.t_end.eq(15).all()
    modes = ["no battery", "GFL battery", "GFM battery"]
    expected = [f"{v:.2f}" for v in peak.set_index("mode").loc[modes].f_nadir]
    table = (LATEX / "tables/events.tex").read_text(encoding="utf-8").splitlines()
    row = next(line for line in table if line.startswith("Project solar and wind lost"))
    assert " & ".join(expected) in row


def test_dip_uses_the_impedance_and_fault_level_from_one_outage():
    bus, outage, fault, xr = stage_emt.site_equivalent()
    saved = pd.read_csv(RESULTS / "emt/site_matched.csv")
    assert saved.bus.eq(bus).all() and saved.outage.eq(outage).all()
    np.testing.assert_allclose(saved.scr * saved.base_mw, fault)
    np.testing.assert_allclose(saved.xr, xr)
    assert len(saved) == 8
    assert number("SiteXR") == round(xr, 2)
    assert number("SitePlantSCR") == round(fault / 800, 2)
    assert number("SiteSCR") == round(fault / 1000, 2)
    for (mw, priority), group in saved.groupby(["base_mw", "priority"]):
        assert sorted(group.step_us) == [25, 50]
        assert group.recovers.eq(mw == 800 or priority == "Q").all()
        assert np.ptp(group.v_min_dip.to_numpy()) < 0.001
    assert portfolio.matched_site_numbers()["MatchedOutage"] == str(outage)


def test_fault_share_keeps_the_campus_and_shunt_settings_fixed():
    plan = json.loads((RESULTS / "validate/plan_F.json").read_text())
    p = SimpleNamespace(c=apply(load_case()), prof=validate.profiles())
    config = {"tag": "F", "l": plan["load_poi"], "r": plan["re_poi"]}
    base, _, _, project, _, _ = validate.solved_pair(
        p, validate.blocks()["system peak"], config
    )
    flags = project.gen[:, GSTAT].copy()
    cases = pf_plan.converter_cases(base, project)
    assert [include for _, _, include in cases] == [False, True, True]
    for _, case, _ in cases:
        np.testing.assert_array_equal(case.bus, project.bus)
        np.testing.assert_array_equal(case.branch, project.branch)
    existing = cases[1][1]
    np.testing.assert_array_equal(
        existing.gen[: len(base.gen)], project.gen[: len(base.gen)]
    )
    assert np.all(existing.gen[len(base.gen) :, GSTAT] == 0)
    np.testing.assert_array_equal(project.gen[:, GSTAT], flags)
    assert flags[-1] > 0


def test_support_table_does_not_truncate_peak_loading():
    peak = pd.read_csv(RESULTS / "peak_support/outages.csv").max_loading_pct.max()
    assert number("SupMaxLoad") == round(peak, 3)
    table = (LATEX / "tables/support.tex").read_text(encoding="utf-8")
    assert f"{peak:.3f}" in table
    reference = (
        pd.read_csv(RESULTS / "validate/existing.csv")
        .query("tag == 'F'")
        .set_index("block")
    )
    for macro, block in (("ExLow", "system peak"), ("ExLowEvening", "evening peak")):
        assert number(macro) == round(reference.loc[block, "lowest_reference"], 3)
