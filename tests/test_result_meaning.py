"""Check the statements that keep surprising results from being misread."""

import re

import numpy as np
import pandas as pd
import pytest

from gridstudy.planning import weather
from gridstudy.planning.flow_audit import merit_cost
from gridstudy.core.grid import RESULTS


def test_existing_violations_come_from_few_elements():
    counted = pd.read_csv(RESULTS / "validate/existing.csv").set_index(["tag", "block"])
    summary = pd.read_csv(RESULTS / "validate/summary.csv").set_index(["tag", "block"])
    assert (counted.violations == summary.loc[counted.index].n1_preexisting).all()
    peak = counted.loc[("F", "system peak")]
    assert peak.violations > 6000 and peak.elements < 60
    assert peak.top1_outages + peak.top2_outages > 0.95 * peak.violations


def test_governors_balance_the_lost_plant_only_after_a_deep_fall():
    study = RESULTS / "dispatch_check"
    balance = pd.read_csv(study / "balance.csv").set_index(["project", "measure"])
    room = pd.read_csv(study / "reserve.csv").room_before_mw.iloc[0]
    planned, spread = balance.loc[(True, "as planned")], balance.loc[(True, "reserve spread")]
    assert 0.98 * room < planned.thermal_mw <= room and planned.hydro_mw > 500
    supply = balance.thermal_mw + balance.hydro_mw
    assert abs(supply[(True, "as planned")] / planned.lost_mw - 1) < 0.03
    assert supply[(True, "reserve spread")] < spread.lost_mw  # so the frequency still falls
    wave = np.load(study / "waves/system_peak__project__reserve_spread__largest_unit_trip.npz")
    late = wave["t"] > 50
    assert np.polyfit(wave["t"][late], wave["f"][late], 1)[0] < 0


def test_turbine_choice_changes_the_yield_and_not_the_ranking():
    speed = np.array([0.0, 2.9, 8.0, 10.0, 12.0, 24.0, 26.0])
    dark = np.zeros_like(speed)
    slow, fast = (weather.conversion(speed, dark, rated=r) for r in (12, 10))
    wind = lambda result: np.asarray(result[0] if isinstance(result, tuple) else result, dtype=float)
    assert np.all(wind(fast) >= wind(slow)) and np.any(wind(fast) > wind(slow))
    table = pd.read_csv(RESULTS / "weather/turbine.csv").pivot(index="rated_m_s", columns="site", values="wind_cf")
    assert table[311].is_monotonic_decreasing and table[111].is_monotonic_decreasing
    lead = table[311] - table[111]
    assert (lead > 0).all() and lead[10] > lead[12]


def test_limiter_priority_decides_recovery_at_the_site():
    dip = pd.read_csv(RESULTS / "emt/site_dip.csv")
    site = dip[dip.site]
    reactive = site[site.priority == "Q"]
    active = site[site.priority == "P"].set_index("xr")
    assert reactive.recovers.all() and (reactive.v_max_dip - reactive.v_min_dip).max() < 0.03
    assert not active.recovers[10.0]
    weakest = dip[(dip.scr == 3) & (dip.priority == "Q")]
    assert (weakest.v_max_dip - weakest.v_min_dip).max() > 0.5


def test_a_connected_bus_at_zero_voltage_is_a_false_solution():
    from gridstudy.stability.stage_dynamics import false_root

    t = np.linspace(0, 3, 301)
    healthy = np.where((t > 1) & (t <= 1.083), 0.0, 1.0)[:, None]  # zero during the fault only
    lost = np.where(t > 1, 0.0, 1.0)[:, None]
    assert not false_root(t, healthy, 1.083) and false_root(t, lost, 1.083)


def test_low_fuel_cost_is_explained_by_line_limits():
    """Plan F buys 279 GWh more than the plants make, yet its fuel cost barely rises."""
    table = pd.read_csv(RESULTS / "optimize/fuel_value.csv")
    plans = pd.read_csv(RESULTS / "optimize/alternatives.csv")
    best = plans[plans.tag == "F"].sort_values("net_cost").iloc[0]
    hours = table.weight
    assert hours.sum() == 8760
    assert table.plan_fuel_usd_h @ hours / 1e6 == pytest.approx(best.net_fuel, abs=1e-3)
    assert table.plant_mw @ hours / 1e3 == pytest.approx(best.re_gwh, abs=0.1)
    campus = table.campus_fuel_usd_h @ hours / (table.campus_mw @ hours)
    plant = (table.campus_fuel_usd_h - table.plan_fuel_usd_h) @ hours / (table.plant_mw @ hours)
    assert plant > campus
    assert table.plan_fuel_no_limits_usd_h @ hours > 4 * (table.plan_fuel_usd_h @ hours)


def test_merit_order_uses_the_cheapest_units_first():
    price, size = np.array([30.0, 10.0, 20.0]), np.array([100.0, 100.0, 100.0])
    assert merit_cost(price, size, 150.0) == pytest.approx(100 * 10 + 50 * 20)
    with pytest.raises(ValueError):
        merit_cost(price, size, 301.0)


def test_linear_swing_error_uses_the_simulation_as_its_base():
    numbers = (RESULTS.parent / "docs/report/latex/numbers.tex").read_text(encoding="utf-8")
    value = lambda name: float(re.search(rf"\\newcommand{{\\{name}}}{{([^}}]+)}}", numbers)[1])
    ratio = value("SwingSineLin") / value("SwingSine")
    assert value("SwingDiff") == pytest.approx(100 * (ratio - 1), abs=0.6)
