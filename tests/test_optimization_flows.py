"""Pricing and convergence checks for the DC expansion model."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.planning import optimize, stage_baseline_plan, stage_optimize
from gridstudy.core.grid import from_arrays


def test_screening_matches_exhaustive_signed_outages_and_intact():
    rng = np.random.default_rng(123)
    f = rng.normal(size=(288, 5))
    d = rng.normal(size=(len(f), len(f))) / 8
    d[:, 9] = 0  # islanding outage
    np.fill_diagonal(d, -1)
    limits = rng.uniform(0.1, 4.0, len(f))
    paid = rng.uniform(0.0, 0.6, f.shape)
    expected = {}
    for t, base in enumerate(f.T):
        post = base[:, None] + d * base
        np.fill_diagonal(post, 0)
        post = np.column_stack((post, base))
        for line, row in enumerate(post):
            k = np.abs(row).argmax()
            if abs(row[k]) > limits[line] + paid[line, t] + optimize.FLOW_TOL_MW:
                expected[line, -1 if k == len(f) else k, t] = row[k]
    actual = {
        (l, k, t): flow for l, k, t, flow in optimize.worst_flows(f, d, limits, paid)
    }
    assert actual == pytest.approx(expected)


def test_small_generator_shift_is_priced_and_frozen_line_cannot_be_rebought():
    # A controlled 1000 MW injection with a 0.00009 PTDF contributes 0.09 MW.
    # Dropping this coefficient can hide the whole overload in every block.
    case = from_arrays(
        "small coefficient",
        100,
        [[1, 3, 0, 0, 0, 0, 1], [2, 1, 1000, 0, 0, 0, 1]],
        [[2, 1000, 0, 0, 0, 1, 100, 1, 1500, 0]],
        [[1, 2, 0, 0.1, 0, 100, 0, 0, 0, 0, 1]],
        np.array([[2, 0, 0, 3, 0, 1, 0]]),
        ["ng"],
    )
    p = optimize.Planner(case, derate=1.0, frozen={0})
    p.fixed[:] = 0
    p.fixed[0] = -1000
    p.L.flows = lambda _: np.full((1, len(p.prof)), 99.96)
    p.L.ptdf_bus = lambda _: np.array([[9e-5]])
    solution = p.solve()
    assert solution.dispatch is not None and not solution.upgrades
    assert solution.overload_mwh == pytest.approx(0.05 * 8760)
    assert solution.cost["overload"] == pytest.approx(0.05 * 8760 * 2000)
    assert solution.log[-1]["new_cuts"] == 0
    with pytest.raises(ValueError, match="second uprate"):
        p.solve(force_up=[0])


def test_archived_costs_match_dispatch_uprates_and_solver_bounds():
    out = stage_optimize.OUT
    frozen = set(stage_baseline_plan.frozen_branches())
    for name in ("alternatives", "sensitivity"):
        table = pd.read_csv(out / f"{name}.csv")
        assert table.mip_gap.between(0, stage_optimize.PLAN_GAP + 1e-10).all()
        assert (table.gap_usd >= 0).all()
        assert np.allclose(
            table.cost_overload, table.overload_mwh * optimize.OVERLOAD_PRICE
        )
        for row in table.itertuples():
            upgrades = {int(k): v[0] for k, v in json.loads(row.upgrades).items()}
            assert not frozen.intersection(upgrades)
            assert sum(upgrades.values()) == pytest.approx(row.cost_capex_grid)
            if name == "alternatives":
                load = None if pd.isna(row.load_poi) else int(row.load_poi)
                re = None if pd.isna(row.re_poi) else int(row.re_poi)
                with np.load(out / f"plan_{row.tag}_{load}_{re}.npz") as archive:
                    assert archive["upgrades"].tolist() == sorted(upgrades)


def test_independent_flow_audit_covers_all_schedules():
    out = stage_optimize.OUT
    audit = pd.read_csv(out / "flow_audit.csv")
    plan = pd.read_csv(out / "alternatives.csv")
    keys = ["tag", "load_poi", "re_poi"]
    assert len(audit) == len(plan) == 31
    pd.testing.assert_frame_equal(audit[keys], plan[keys])
    assert audit.max_imbalance_mw.max() <= 1e-5
    for key in ("cost_overload", "cost_fuel", "cost_grid"):
        np.testing.assert_allclose(audit[key], plan[key], rtol=0, atol=1)
    np.testing.assert_allclose(
        audit.overload_mwh, plan.overload_mwh, rtol=0, atol=0.0005
    )


def test_equal_resource_check_reproduces_nominal_sites_and_compares_solver_bounds():
    out = stage_optimize.OUT
    sites = pd.read_csv(out / "site_equal_resource.csv")
    alt = pd.read_csv(out / "alternatives.csv")
    assert len(sites) == 4 and sites[sites.equal_resource].re_gwh.std() < 1e-5
    charges = [
        "cost_" + k for k in ("grid", "bess", "fuel", "wear", "curtail", "overload")
    ]
    for row in sites[~sites.equal_resource].itertuples():
        same = alt[
            (alt.tag == "B")
            & (alt.load_poi == row.load_poi)
            & (alt.re_poi == row.re_poi)
        ]
        assert len(same) == 1
        assert same[charges].sum(axis=1).iloc[0] == pytest.approx(
            row.cost_musd * 1e6, abs=1
        )
    for _, pair in sites.groupby("equal_resource"):
        assert np.array_equal(
            pair.separated, pair.lower_bound_musd > pair.cost_musd.min() + 1e-8
        )
