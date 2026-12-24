"""Every improvement together: the saved results of the final configuration keep the limits, and the first cases stay as they were."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gridstudy.core.grid import RESULTS
from gridstudy.crosscheck import fault_plant
from gridstudy.planning.selection import chosen
from gridstudy.stability import fault_study, integrated_dynamics, integrated_fault, rms_solver
from gridstudy.steady_state import integrated


def csv(name):
    return pd.read_csv(RESULTS / name)


def js(name):
    return json.loads((RESULTS / name).read_text())


# ---- reserve: checked in the full dynamic model ------------------------------------------------------------------------
def test_every_large_trip_stays_above_the_frequency_limit():
    d = csv("reserve_check/trips.csv")
    assert set(d.block) == {f"block {k}" for k in range(24)} | {"system peak", "evening peak", "high renewables, low load", "lightest load"} or d.t.nunique() == 24
    assert d.finished.all() and (d.nadir_hz > 59.3).all() and d.above_limit.all()
    assert set(d.case) == {"no project", "Plan F"}
    # the planner's model may be too hopeful by less than the distance between its target and the limit
    assert (d.fast_nadir_hz - d.nadir_hz).max() < js("reserve/margin.json")["target_hz"] - 59.3


def test_first_dispatch_still_shows_the_original_failure():
    d = csv("dispatch_check/trips.csv")
    d = d[d.project].set_index("measure").f_nadir
    assert d["as planned"] == pytest.approx(58.11, abs=0.005) and d["reserve spread"] == pytest.approx(58.22, abs=0.005)
    a = csv("reserve/alternatives.csv").set_index("tag")
    assert a.loc["unsecured"].lowest_hz < 59.3


def test_reserve_after_a_single_unit_loss_fits_the_lines():
    a = csv("reserve/alternatives.csv")
    a = a[a.tag != "unsecured"]
    assert (a.unit_cases > 0).all() and a.unit_lines_over.sum() == 0 and a.unit_worst_pct.max() <= 100 + 1e-6
    assert a.delivery_worst_pct.min() > 100  # a whole plant is not secured on the lines; the report has to say so


def test_matlab_repeats_the_frequency_model():
    d = csv("reserve_check/matlab/comparison.csv")
    assert len(d) == 16 and d.max_difference_hz.max() < 1e-5


# ---- steady state ------------------------------------------------------------------------------------------------------
def test_final_grid_passes_every_outage_with_margin():
    d, first = csv("integrated/security.csv"), csv("integrated/security_before_margin.csv")
    assert len(d) == 8 and (d.outages == 3206).all() and (d.unsolved == 0).all()
    assert (d.n0 == 0).all() and (d.n1 == 0).all() and d.n1_loading_pct.max() <= integrated.MARGIN
    assert (d.n1_vmin >= 0.90).all() and (d.n1_vmax <= 1.10).all()
    assert first.groupby("case").n1.sum().to_dict() == {"reference": 16, "F": 26} and first.n1_loading_pct.max() > 110  # the case before the rating margin is kept


def test_the_other_blocks_pass_every_outage_with_the_equipment_of_the_design():
    d, near = csv("integrated/other_blocks.csv"), csv("integrated/other_blocks_near_limit.csv")
    assert len(d) == 40 and set(d.block) | {5, 6, 17, 20} == set(range(24)) and (d.outages == 3206).all()
    assert (d.n0 == 0).all() and (d.n1 == 0).all() and (d.unsolved == 0).all() and d.n1_loading_pct.max() <= integrated.MARGIN
    assert (d.vmin >= 0.95).all() and (d.vmax <= 1.05 + 1e-6).all() and (d.n1_vmin >= 0.90 - 1e-6).all() and (d.n1_vmax <= 1.10 + 1e-6).all()
    # the loading before the uprates of these blocks is kept, and it was above the target
    u = csv("integrated/margin_uprates.csv")
    assert set(u.found) == {integrated.DESIGN, "other blocks"} and not u.branch.duplicated().any()
    assert integrated.MARGIN < d.loading_before_added_uprates_pct.max() <= 100
    # the violations before an existing bank switches are kept, and each of them needed a bank
    first = near[near.violations_before_switching > 0]
    assert len(first) == d.outages_beyond_limits_before.sum() > 0 and first.banks_mvar.notna().all()


def test_commercial_programs_received_the_final_ratings():
    u = csv("integrated/margin_uprates.csv").set_index("branch").revised_mva
    for h in ("peak", "evening", "highre", "light"):
        rate = csv(f"pf/final/{h}_branch_python.csv").set_index("k").rate
        assert rate.loc[u.index].to_numpy() == pytest.approx(u.to_numpy(), rel=1e-4)


def test_powerfactory_and_psse_agree_on_the_final_configuration():
    a, b = csv("pf/final/comparison_loadflow_n1.csv"), csv("psse/final/comparison_grid.csv")
    assert (a.buses == 2000).all() and (a.outages_solved_pf == 80).all() and (a.outages_solved_python == 80).all()
    assert a.max_dv_pu.max() < 1e-4 and a.max_dflow_mva.max() < 0.1 and a.n1_max_dloading_pct.max() < 0.01
    assert b.max_dv_pu.max() < 1e-6 and b.max_dflow_mva.max() < 0.001 and b.n1_max_dv_pu.max() < 1e-4
    assert b.solved_psse.tolist() == [14, 13]  # one outage of the reduced equivalent has no solution in either program


# ---- dynamics ----------------------------------------------------------------------------------------------------------
def test_final_dynamics_are_damped_and_finish():
    d = csv("integrated/damping.csv")
    assert d[d.stabilizers != "none"].min_damping_pct.min() >= 5 and d[d.stabilizers == "none"].min_damping_pct.max() < 1
    e, r, s = csv("integrated/events.csv"), csv("integrated/ride_through.csv"), csv("integrated/swing_time.csv")
    assert len(e) == 12 and len(r) == 10 and len(s) == 2
    for t in (e, r, s):
        assert t.finished.all()
    assert e.f_nadir.min() > 59.3 and r.f_min.min() > 59.3 and e.v_swing_last_5s.max() < 0.005
    for r in e[e.event == "renewable plant trip"].itertuples():  # the run covers the lowest value: a minimum, or a level that has settled
        name = f"{r.block.replace(',', '').replace(' ', '_')}__project__final__renewable_plant_trip.npz"
        with np.load(RESULTS / "integrated" / "waves" / name) as w:
            t, f = w["t"], w["f"]
        assert t[-1] == pytest.approx(integrated_dynamics.KINDS["renewable plant trip"], abs=0.1) and f.min() == pytest.approx(r.f_nadir, abs=1e-4)
        assert r.t_nadir < r.t_end - 5 or np.ptp(f[t > t[-1] - 10]) < 1e-3


# ---- severe fault ------------------------------------------------------------------------------------------------------
def test_disturbance_and_limits_did_not_change():
    assert (fault_study.START, fault_study.CLEAR, fault_study.XF, integrated_fault.LINE) == (1.0, 1.083, 1e-4, 442)
    c = fault_study.CRITERIA
    assert (c["v_poi_max"], c["i_gfl"], c["i_gfm"], c["v_term_max"], c["p_time"], c["f_final"]) == (1.20, 1.30, 1.50, 1.40, 1.0, 0.02)
    ev = integrated_fault.disturbance("severe fault", dict(re_poi=0), None, None)
    assert ev[0][1] == dict(bus=0, tf=1.0, tc=1.083, xf=1e-4, rf=0.0) and ev[1][1] == dict(model="Line", dev="L442", t=1.083)


def test_chosen_control_passes_in_the_network_and_in_the_circuit():
    d, c, s = csv("integrated/fault_candidates.csv"), csv("integrated/fault_circuit.csv"), js("integrated/severe_fault.json")
    g, steady = d.groupby("name").accepted.all(), c[c.current_loop == "retuned"].groupby("name").circuit_ok.all()
    assert s["selected"] == "once_1ms" and s["on_original_schedule"] == "once"  # both are single withdrawals, with a filter of 1 and 2 ms
    assert all(g[k] and steady[k] for k in ("once_1ms", "once"))
    assert not g["improved"] and not g["quick"]  # overvoltage
    assert not c[c.current_loop == "original"].circuit_ok.any()  # no control passes with two plants and the first current loop
    assert set(d.fault) == {"original", "bolted", "160 ms"} and len(d) == 3 * len(integrated_fault.CANDIDATES)
    one = d[d.name == s["selected"]]
    assert one.v_poi_peak.max() < 1.20 and one.i_re_peak.max() <= 1.30 + 1e-9 and one.p_restore_s.max() < 1.0


def test_checks_of_the_chosen_control_and_every_known_failure():
    d = csv("integrated/severe_fault.csv").set_index("case")
    over = "poi_overvoltage, terminal_overvoltage"
    # The three rows leave out a part of the design or set the trigger below the rise that the plant's own current causes,
    # 0.14 pu. A new failure, or one that disappears, must be explained first. The fault at the campus missed the band of
    # 0.02 Hz on the schedule without the full fuel cost. The corrected schedule has other machines in service and ends inside it.
    assert d.failed.dropna().to_dict() == {"original converter model": over, "rise 0.1 pu": over, "selected control at the project only": over}
    assert 0.015 < d.loc["fault at the campus"].f_end - 60 <= fault_study.CRITERIA["f_final"]
    assert rms_solver.REGC["vrise"] > 1.3 * 0.10 * 880 / 800 > 0.1
    assert abs(d.loc["half the time step"].v_poi_peak - csv("integrated/fault_candidates.csv").query("name=='once_1ms' and fault=='original'").v_poi_peak.iloc[0]) < 1e-3


def test_pscad_and_matlab_repeat_the_severe_fault_plant():
    case, d = csv("emt/fault_plant/case.csv").set_index("parameter"), csv("emt/fault_plant/comparison.csv")
    for name, (setting, retuned, clear, _) in fault_plant.CASES.items():
        q = {**rms_solver.REGC, **(js("integrated/severe_fault.json")["settings"] if setting == "selected" else integrated_fault.CANDIDATES[setting][2])}
        loop = js("integrated/severe_fault.json")["current_loop"] if retuned else {"wc": 300.0, "ff": 400.0}
        assert all(case[name][k] / (2 * np.pi) == pytest.approx(v) or case[name][k] == pytest.approx(v) for k, v in loop.items())
        assert all(case[name][k] == pytest.approx(q[k]) for k in ("k", "quick", "thv", "vrise", "twin", "trv", "db", "vdip")) and case[name]["t_off"] - fault_plant.SHIFT == pytest.approx(clear)
    assert set(d.program) == {"python", "matlab", "pscad"} and len(d) == 16 and d.settled.all()
    ref = d[d.program == "python"].set_index("case")
    for r in d[d.program != "python"].itertuples():
        p = ref.loc[r.case.replace("_half_step", "")]
        assert abs(r.v_peak - p.v_peak) < 0.005 and abs(r.v_poi_peak - p.v_poi_peak) < 0.005 and abs(r.i_fault - p.i_fault) < 0.001 and abs(r.p_end - p.p_end) < 1e-3
    assert d.i_peak.max() < 1.40 and d.v_peak_instant.max() < 1.40


def test_fast_oscillation_is_gone_in_every_program():
    d = csv("emt/fault_plant/comparison.csv")
    left = d.assign(case=d.case.str.replace("_half_step", "")).groupby("case").ring_50ms_pu
    assert left.min()["selected_first_loop"] > 0.05  # the first current loop rings in all three programs on the weaker network
    assert left.max()[["selected", "selected_160", "selected_weaker"]].max() < 0.02


def test_damping_is_kept_far_from_the_design_point():
    a = csv("integrated/fault_strength.csv").pivot(index="network_impedance", columns=["name", "plants", "current_loop"], values="mode_damping_pct")
    new, first, alone, fast = a["once_1ms", 2, "retuned"], a["once_1ms", 2, "original"], a["once_1ms", 1, "original"], a["quick_1ms", 2, "retuned"]
    assert (new[new.index <= 2.0] >= 5).all() and new[2.5] < 5  # the limit of the design itself, reported
    assert first[1.0] < 5 and first[1.5] < 0 and alone[1.0] > 5 and alone[1.5] > 5  # one plant hides the problem of two
    assert fast[2.0] < new[2.0]


def test_every_setting_of_the_case_file_is_used_by_both_programs():
    here = Path(fault_plant.__file__).parent
    fortran, matlab = (here / "pscad" / "fault_plant" / "fault_ctrl.f").read_text(), (here / "matlab" / "run_fault_plant.m").read_text()
    n = len(fault_plant.ORDER)
    assert f"DO I = 1,{n}\n" in fortran and set(re.findall(r"\bP\((\d+)\)", fortran.split("SUBROUTINE PLANT_CTRL")[1].split("COMMON")[1])) == {str(k) for k in range(9, n + 1)} - {str(1 + fault_plant.ORDER.index(k)) for k in ("r_tr2", "x_tr2")}  # these two belong to the network
    assert all(re.search(rf"\bp\.{k}\b", matlab) for k in fault_plant.ORDER if k not in ("t_on", "t_off")) and "p.t_on" in matlab and "p.t_off" in matlab


def test_emtdc_page_source_matches_its_circuit_data():
    b = fault_plant.branches()
    main, _, m = fault_plant.data(3.5, 5e-6)
    page, _ = fault_plant.fortran()
    assert main.count("//") == len(b) + len(fault_plant.NODE) and f"BRANCHES   = {len(b):4d}" in m
    assert page.count("CALL E1PBRKR1_EXE") == page.count("CALL E1PBRKR1_CFG") == sum(x[3] == "RS" for x in b) == 6
    assert {i for x in b for i in x[1:3]} == set(range(len(fault_plant.NODE) + 1))


# ---- costs -------------------------------------------------------------------------------------------------------------
def test_costs_add_up_and_stay_on_their_level():
    c, s = csv("economics/costs.csv"), js("economics/summary.json")
    for level, v in s["levels"].items():
        g = c[c.level == level]
        assert g.revised_musd_yr.sum() == pytest.approx(v["revised_musd_yr"]) and g.original_musd_yr.sum() == pytest.approx(v["original_musd_yr"])
    a = csv("reserve/alternatives.csv")
    ref = a[a.tag == "reference"].iloc[0]
    best = chosen(a, "F")  # the site of the first design, kept because no other one is cheaper beyond doubt
    cost = [k for k in a if k.startswith("cost_") and k != "cost_capex_grid"]
    assert best.net_cost == pytest.approx((best[cost].sum() - ref[cost].sum()) / 1e6, abs=1e-6) == s["plan_f"]["net_musd_yr"]
    assert s["with_plants_and_om_musd_yr"] == pytest.approx(s["plan_f"]["net_musd_yr"] + s["plants"]["capital_musd_yr"] + s["plants"]["om_musd_yr"])
    assert s["frequency_security_musd_yr"] == pytest.approx(-a[a.tag == "unsecured"].net_cost.iloc[0])
    assert not np.isclose(s["plan_f"]["net_musd_yr"], s["plan_f"]["original_net_musd_yr"], atol=0.01)


def test_two_plants_are_tripped_in_every_block():
    """The frequency model is too low for Brownsville, so a single trip per block could miss the lowest frequency."""
    t = pd.read_csv(RESULTS / "reserve_check/trips.csv")
    assert t.groupby(["t", "case"]).lost.nunique().eq(2).all() and len(t) == 96
    assert t.above_limit.all() and t.finished.all()


def test_ground_fault_difference_has_a_known_cause():
    """The zero-sequence magnetizing branch that PowerFactory adds by default explains the difference."""
    t = pd.read_csv(RESULTS / "pf/final/ground_fault_cause.csv")
    without, with_branch = t[t.magnetizing_times_leakage == 0], t[t.magnetizing_times_leakage == 100]
    assert without.max_pct.max() > 4 and with_branch.max_pct.max() < 0.4
