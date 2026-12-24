"""The revised campus in PowerFactory against the radial solution of the same exported file."""
import json

import pandas as pd
import pytest

from gridstudy.campus_design import campus_revised as cr
from gridstudy.crosscheck import campus_check as cc


def test_radial_solution_repeats_the_archived_intact_state():
    load = {(b, t): cr.EVEN for b in range(6) for t in cr.TRAINS}
    volts, flow, total = cc.solve(load)
    saved = pd.read_csv(cc.OUT / "bus_python.csv").set_index("name").vm
    assert len(volts) == len(saved) == 55
    assert max(abs(volts[n] - saved[n]) for n in saved.index) < 1e-9
    # expected_reduced keeps the path losses of a section at 1.02 pu, while the section settles at 1.0205 pu here.
    # That approximation is worth 0.015 Mvar. PowerFactory, which has no such step, is the strict reference.
    want = cr.expected_reduced()
    assert total.real == pytest.approx(want["p"], abs=0.002)
    assert total.imag == pytest.approx(want["q"], abs=0.02)
    pf = pd.read_csv(cc.OUT / "states_pf.csv").iloc[0]
    assert total.real == pytest.approx(pf.poi_mw, abs=1e-3) and total.imag == pytest.approx(pf.poi_mvar, abs=1e-3)


def test_powerfactory_covers_every_exported_state():
    p, q = pd.read_csv(cc.OUT / "states_python.csv"), pd.read_csv(cc.OUT / "states_pf.csv")
    assert list(p.state) == list(q.state) and (q.converged == 1).all()
    lost = pd.read_csv(cc.OUT / "loads.csv").groupby("state").mw.sum()
    assert (lost > 199.9).all() and (lost < 300.1).all()


def test_powerfactory_summary_follows_from_the_archived_tables():
    s = json.loads((cc.OUT / "summary.json").read_text())
    t = pd.read_csv(cc.OUT / "states_python.csv").merge(pd.read_csv(cc.OUT / "states_pf.csv"), on="state", suffixes=("_python", "_pf"))
    assert s["max_main_loading_difference_pp"] == pytest.approx((t.main_pct_pf - t.main_pct_python).abs().max())
    assert s["max_main_loading_difference_pp"] < 1e-3 and s["max_bus_voltage_difference_pu"] < 1e-4
    assert s["highest_main_loading_pct"] < 100
    f = pd.read_csv(cc.OUT / "comparison_faults.csv")
    assert len(f) == 9 and f.difference_pct.abs().max() < 5
