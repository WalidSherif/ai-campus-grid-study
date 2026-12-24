"""Check that a separated angle reference cannot hide the energized grid."""

import numpy as np
import pandas as pd
import pytest

from gridstudy.core.grid import (
    BSTAT, BTYPE, GBUS, GSTAT, PG, QMAX, QMIN, RESULTS, from_arrays, load_case,
)
from gridstudy.core.security import balanced, n1, outage_flow, slack_excess


def test_wadsworth_generator_isolation_preserves_the_loaded_grid():
    c = load_case()
    base = balanced(c)
    old = c.idx[7098]
    assert c.bus[old, BTYPE] == 3
    tripped = (c.gen[:, GBUS] == old) & (c.gen[:, GSTAT] > 0)
    g, f, lost = outage_flow(c, base.V, 2448, base.limits)
    assert f.converged and f.status == "islanded"
    assert np.flatnonzero(~np.isfinite(f.V)).tolist() == [old]
    assert f.lost_load == 0
    assert lost == pytest.approx(c.gen[tripped, PG].sum())
    assert lost == pytest.approx(1236.1)
    assert (g.gen[tripped, GSTAT] == 0).all()
    assert (g.bus[:, BTYPE] == 3).sum() == 1 and g.bus[old, BTYPE] != 3
    assert max(slack_excess(g, f)) <= 1e-3
    # Neither the detached generator nor the replacement may leak into later runs.
    assert c.bus[old, BTYPE] == 3 and c.branch[2448, BSTAT] == 1
    assert (c.gen[tripped, GSTAT] == 1).all()

    _, status = n1(c, base, outages=[2448, 970], workers=1)
    saved = pd.read_csv(RESULTS / "base/n1_status.csv").set_index("outage")
    pd.testing.assert_frame_equal(
        status.set_index("outage"), saved.loc[[2448, 970]], check_dtype=False
    )
    assert saved.at[970, "lost_load_mw"] == pytest.approx(43.74)
    assert (saved.lost_load_mw > 0).sum() == 5


def test_replacement_cannot_exceed_its_reactive_capability():
    c = load_case()
    base = balanced(c)
    first, flow, _ = outage_flow(c, base.V, 2448, base.limits)
    bus = int(np.flatnonzero(first.bus[:, BTYPE] == 3)[0])
    assert abs(flow.Qg[bus]) > 1
    # The highest-reserve unit can no longer provide the required Mvar.
    unit = c.gen[:, GBUS] == bus
    c.gen[unit, QMAX] = c.gen[unit, QMIN] = 0
    other, f, _ = outage_flow(c, base.V, 2448, base.limits)
    assert f.converged and f.lost_load == 0
    assert other.bus[bus, BTYPE] == 2 and abs(f.Qg[bus]) < 1e-3
    assert max(slack_excess(other, f)) <= 1e-3


def test_saved_plans_cover_main_grid_after_every_transformer_trip():
    summary = pd.read_csv(RESULTS / "validate/summary.csv")
    records = pd.read_csv(RESULTS / "validate/outages.csv")
    keys = ["tag", "block", "iteration"]
    selected = records.merge(summary.loc[summary.chosen, keys], on=keys, validate="m:1")
    assert not selected.duplicated(keys + ["outage"]).any()
    assert len(selected) == 3 * 4 * 3206
    tripped = selected.loc[selected.outage == 2448]
    assert len(tripped) == 3 * 4
    assert tripped.status.eq("islanded").all()
    assert tripped.lost_load_mw.eq(0).all()
    assert tripped.lost_gen_mw.gt(1200).all()
    # The two peak states contain low voltages on the retained grid.
    peaks = tripped.block.isin(["system peak", "evening peak"])
    assert tripped.loc[peaks, "n_viol"].gt(0).all()


def test_serving_a_larger_radial_load_requires_a_live_generator():
    # The isolated demand exceeds the retained demand. No machine can feed it.
    c = from_arrays(
        "radial", 100,
        [[1, 3, 10, 0, 0, 0, 1, 1, 0, 230], [2, 1, 90, 0, 0, 0, 1, 1, 0, 230]],
        [[1, 100, 0, 100, -100, 1, 150, 1, 150, 0]],
        [[1, 2, 0, 0.01, 0, 150, 0, 0, 0, 0, 1]],
    )
    base = balanced(c)
    g, f, lost = outage_flow(c, base.V, 0, base.limits)
    assert f.converged and f.status == "islanded"
    assert f.lost_load == 90 and lost == 0
    assert f.Pg_slack == pytest.approx(10)
    assert g.bus[0, BTYPE] == 3 and np.isnan(f.V[1])
