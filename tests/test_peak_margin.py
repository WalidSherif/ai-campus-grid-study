"""Check the optional peak rating package and independent light-load overlap."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.steady_state import peak_margin as margin, peak_support as peak, thermal_margin
from gridstudy.steady_state import voltage_support as light
from gridstudy.core.assumptions import ECON
from gridstudy.core.grid import RATEA


def test_secondary_hot_lines_are_included():
    # The maximum alone would miss branch 1.
    loads = np.array([[99.9, 99.1, 99.0], [98.0, 97.0, 98.9]])
    assert margin.candidates(loads) == [0, 1]


def test_margin_selection_bounds_and_price():
    summary = json.loads((peak.OUT / "rating_sensitivity.json").read_text())
    details = pd.read_csv(peak.OUT / "rating_sensitivity.csv")
    source = pd.read_csv(peak.OUT / "outages.csv")
    selected = source[source.max_loading_pct > margin.SCREEN]
    keys = ["block", "case", "outage"]
    expected = selected.set_index(keys, verify_integrity=True).max_loading_pct.sort_index()
    actual = details.set_index(keys, verify_integrity=True).before_pct.sort_index()
    pd.testing.assert_series_equal(expected, actual, check_names=False)
    assert summary["events"] == len(source) == 12824
    assert summary["rechecked"] == len(details)
    assert summary["cases_over_trigger"] == int(expected.gt(margin.TRIGGER).sum())
    assert details.after_pct.le(details.before_pct).all()
    assert summary["revised_upper_bound_pct"] == pytest.approx(max(margin.SCREEN, details.after_pct.max()))
    assert summary["revised_upper_bound_pct"] <= margin.TRIGGER
    lines = [u["branch"] for u in summary["upgrades"]]
    assert len(lines) == len(set(lines)) > 0
    assert not set(lines).intersection([*peak.WIRES, *light.REINFORCE, *light.frozen_branches()])
    c = light.apply(light.load_case())
    total = sum(light.uprate_capex(c, k) for k in lines)
    combined = sum(light.uprate_capex(c, k) for k in set(lines) | {thermal_margin.LINE})
    assert summary["capital_usd"] == pytest.approx(total)
    assert summary["combined_margin_capital_usd"] == pytest.approx(combined)
    assert summary["combined_margin_annual_usd"] == pytest.approx(combined * light.crf(ECON["life_grid"]))


def test_evening_limit_after_rating_adjustments():
    summary = json.loads((peak.OUT / "rating_sensitivity.json").read_text())
    revised = pd.read_csv(peak.OUT / "rating_sensitivity.csv")
    limiting = revised.loc[revised.before_pct.idxmax()]
    assert limiting.block == "evening peak" and limiting.case == "reference"
    p = light.Planner(light.apply(light.load_case()))
    c, f, _ = peak.build(p, limiting.block, peak.REFERENCE)
    for line in summary["upgrades"]:
        c.branch[line["branch"], RATEA] = line["revised_mva"]
    event = peak.evaluate(c, f, int(limiting.outage))
    assert event[1] in ("ok", "islanded") and not event[-1]
    assert event[9] == pytest.approx(limiting.after_pct)
