"""The reserve rule of the planner and the frequency model behind it."""

import numpy as np
import pytest

from gridstudy.core.grid import GBUS, PG, PMAX, PMIN, from_arrays
from gridstudy.planning import optimize, reserve, stage_reserve
from gridstudy.stability import frequency as fq


@pytest.fixture
def grid():
    """A cheap plant without a governor, two responsive plants and a load, on a strong triangle."""
    bus = [[1, 3, 0, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95], [2, 1, 400, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95], [3, 2, 0, 0, 0, 0, 1, 1, 0, 230, 1, 1.05, 0.95]]
    gen = [[1, 300, 0, 500, -500, 1, 600, 1, 500, 0], [2, 50, 0, 500, -500, 1, 1000, 1, 400, 100], [3, 50, 0, 500, -500, 1, 1000, 1, 400, 100]]
    line = [[i, j, 0, 0.01, 0, 5000, 0, 0, 0, 0, 1] for i, j in [(1, 2), (2, 3), (3, 1)]]
    return from_arrays("reserve", 100, bus, gen, line, np.array([[2, 0, 0, 3, 0, 10, 0], [2, 0, 0, 3, 0, 20, 300], [2, 0, 0, 3, 0, 21, 300]]), ["ng"] * 3)


def rule(p, gov=(1, 2), **kw):
    return reserve.rule(p, gov=set(gov), **kw)


def test_droop_not_headroom_sets_the_credit(grid):
    p = optimize.Planner(grid)
    rv = rule(p)
    # 0.7 Hz on a 5 % droop moves a governor by 23.3 % of its rating, although each unit has 300 MW above its minimum.
    assert reserve.droop_share("ng") == pytest.approx(0.7 / 60 / 0.05)
    assert rv.cap == pytest.approx([233.333, 233.333], abs=1e-2)
    assert reserve.droop_share("nuclear") == 0
    # The plant without a governor is not a reserve unit, however much capacity it has free.
    assert set(p.gb[rv.units]) == {1, 2}


def test_schedule_covers_the_loss_of_every_plant_without_its_own_reserve(grid):
    p = optimize.Planner(grid)
    free, rv = p.solve(), rule(p, margin=1.5)
    s = p.solve(reserve=rv)
    u, r, out = s.reserve["commit"], s.reserve["unit_mw"], s.dispatch
    assert free.dispatch[0] == pytest.approx(-p.fixed.sum(0), abs=1e-6)  # the cheap plant alone, with no reserve at all
    full = grid.gen[p.disp[rv.units], PMAX][:, None]
    assert (out[rv.units] + r <= full * u + 1e-6).all()  # no megawatt is sold twice
    assert (r <= rv.cap[:, None] * u + 1e-6).all() and (out[rv.units] >= rv.pmin[:, None] * u - 1e-6).all()
    for lost in range(3):
        own = r[rv.units == lost].sum(0)
        assert (r.sum(0) - own >= 1.5 * out[lost] - 1e-6).all()
    assert s.cost["fuel"] + s.cost["no_load"] > free.cost["fuel"]
    check = reserve.held(p, rv, out, u)
    assert check["largest_loss_mw"] == pytest.approx(out.max(0))


def test_no_rule_and_an_empty_rule_give_the_original_dispatch(grid):
    p = optimize.Planner(grid)
    rv = rule(p)
    rv.floor[:], rv.fixed[:], rv.plants, rv.no_load, rv.full_load, rv.pmin = 0, 0, (), np.zeros(2), np.zeros(3), np.zeros(2)
    a, b = p.solve(), p.solve(reserve=rv)
    assert a.reserve is None and b.dispatch == pytest.approx(a.dispatch, abs=1e-6)
    assert b.cost["fuel"] == pytest.approx(a.cost["fuel"])


def test_a_running_unit_pays_its_whole_no_load_fuel(grid):
    """The published cost is c0 + c1 P + c2 P^2. The energy price c1 + c2 Pmax holds no part of c0, so none may be credited."""
    grid.gencost[0, 6] = 1200  # the plant without a governor has no commitment and pays its average cost at full output
    p = optimize.Planner(grid)
    rv = rule(p, margin=1.5)
    s = p.solve(reserve=rv)
    u, out, hours = s.reserve["commit"], s.dispatch, p.prof.weight.to_numpy()
    by_hand = 300 * u.sum(0) @ hours + 1200 / 500 * out[0] @ hours
    assert s.cost["no_load"] == pytest.approx(by_hand)
    assert s.cost["fuel"] == pytest.approx(np.array([10, 20, 21]) @ out @ hours)
    assert s.log[-1]["objective"] == pytest.approx(s.cost["fuel"] + s.cost["no_load"])  # the solver minimizes the same cost


def test_reserve_that_cannot_be_met_is_reported_as_infeasible(grid):
    p = optimize.Planner(grid)
    rv = rule(p)
    rv.cap[:] = 1.0
    s = p.solve(reserve=rv)
    assert "infeasible" in s.status and s.dispatch is None


def test_battery_reserve_needs_free_power_droop_and_stored_energy(grid):
    p = optimize.Planner(grid)
    rv = rule(p, margin=1.0)
    rv.cap[:] = 120.0  # too little alone, so that the battery has to help
    s = p.solve(re_pois=[2], bess="fixed", reserve=rv)
    b, x = s.reserve["bess_mw"], s.plant
    assert b.max() > 1
    assert (b <= 200 * rv.bess_share + 1e-6).all() and rv.bess_share == pytest.approx(0.7 / 60 / 0.02)
    assert (b + x.discharge - x.charge <= 200 + 1e-6).all()
    assert (b * rv.bess_hours / 0.92 <= x.soc + 1e-6).all()


def test_lines_can_carry_the_replacement_power_after_the_loss_of_any_unit(grid):
    """Bus 3 answers a loss at bus 1, but its line to the load is too weak for the free schedule."""
    grid.branch[1, 5:8], grid.gen[1:, PMIN] = 137, 10
    p = optimize.Planner(grid)
    def worst(delivery):
        rv = rule(p, margin=1.0)
        s, bound = stage_reserve.solve(p, None, None, "none", rv, delivery)
        rows = [r for t in range(len(p.prof)) for r in stage_reserve.deliver(p, s, rv, t, size="unit")]
        assert len(rows) >= len(p.prof) and s.log[-1]["objective"] >= bound - 1e-3
        return max(r["worst_pct"] for r in rows), len(rv.after_loss), s
    free, none, a = worst(None)
    held, limits, b = worst("unit")
    assert none == 0 and free > 101
    assert limits > 0 and held <= 100.01
    assert sum(b.cost.values()) >= sum(a.cost.values()) - 1e-3          # a further limit can only cost more


def test_a_repeated_solve_from_earlier_cuts_gives_the_same_plan(grid):
    grid.branch[1, 5:8] = 120
    p = optimize.Planner(grid)
    a = p.solve(reserve=rule(p))
    b = p.solve(reserve=rule(p), warm=a.cuts)
    assert b.log[-1]["objective"] == pytest.approx(a.log[-1]["objective"], rel=1e-4)


def fleet(sn, p, pmax, gov, fuel="ng"):
    n = len(sn)
    return fq.Fleet(np.arange(n), np.array([fuel] * n), *(np.array(v, float) for v in (p, pmax, sn)), np.array(gov))


def test_frequency_model_matches_the_closed_form_limits():
    f = fleet([1000, 1000, 500], [500, 500, 100], [1000, 1000, 500], [True, True, False])
    t, hz, thermal, hydro, bess = fq.trip(f, 100, lost_bus=2, tend=120)
    # Start: -loss / (M S). End: every governor moves by loss / sum(S / R).
    assert (hz[5] - hz[0]) / t[5] == pytest.approx(-60 * 100 / (9 * 2000), rel=0.01)
    assert hz[-1] == pytest.approx(60 * (1 - 100 * 0.05 / 2000), abs=1e-4)
    assert thermal[-1] == pytest.approx(100, abs=0.1) and hydro[-1] == bess[-1] == 0


def test_free_capacity_without_a_governor_or_beyond_the_limit_does_not_hold_the_frequency():
    held = fq.nadir(fleet([1000, 1000, 500], [500, 500, 100], [1000, 1000, 500], [True, True, False]), 100, 2)[0]
    none = fq.nadir(fleet([1000, 1000, 500], [500, 500, 100], [1000, 1000, 500], [False, True, False]), 100, 2)[0]
    full = fq.nadir(fleet([1000, 1000, 500], [980, 980, 100], [1000, 1000, 500], [True, True, False]), 100, 2, tend=30)[0]
    assert held > none > 59 and full < 58


def test_battery_response_follows_its_droop_and_rating():
    f = fleet([1000, 1000, 500], [500, 500, 100], [1000, 1000, 500], [True, True, False])
    base, helped = fq.nadir(f, 200, 2), fq.nadir(f, 200, 2, bess=dict(mw=100, droop=0.02))
    assert helped[0] > base[0]
    full = fq.trip(f, 200, 2, bess=dict(mw=100, droop=0.02, p0=100.0))
    assert np.abs(full[4]).max() < 1e-9  # already at its rating, so nothing is left to add
