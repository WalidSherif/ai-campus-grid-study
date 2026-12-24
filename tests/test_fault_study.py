"""Properties behind the severe-fault study. Long runs are read from results/fault_study; short ones are repeated here."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from gridstudy.core.grid import RESULTS
from gridstudy.stability import fault_emt as fe, fault_study as fs, rms_solver as rs

OUT = RESULTS / "fault_study"


def device(**sets):
    """One improved grid-following plant that delivers 0.6 pu and absorbs 0.1 pu at 1.03 pu voltage."""
    q = {("_gain" if n == "k" else n): v for n, v in {**rs.REGC, **sets}.items() if n != "kind"}
    d = rs.Regc([dict(bus=0, tag="RE", sn=100.0, v=1.03, s0=0.6 - 0.1j)], np.array([1.03 + 0j]), 100.0, "machine", [q])
    return d, d.x0.copy()


@pytest.fixture(scope="module")
def original():
    f, c, r, pr, campus, ev = fs.system()
    return rs.simulate(c, r, pr, campus, ev, tend=1.05, h=1 / 480, h_event=1 / 2000, converters=rs.original("gfm"), watch=(fs.NEAR,))


@pytest.fixture(scope="module")
def improved():
    f, c, r, pr, campus, ev = fs.system()
    return rs.simulate(c, r, pr, campus, ev, tend=1.10, h=1 / 480, h_event=1 / 2000, converters=rs.improved("gfm", near=(fs.NEAR,)), watch=(fs.NEAR,))


def wave(name):
    with np.load(fs.WAVES / f"{name}.npz") as z:
        return {k: z[k] for k in z.files}


def test_benchmark_is_the_archived_disturbance():
    f, *_, ev = fs.system()                                            # raises if the bus, reactance, times or circuit differ
    old = pd.read_csv(RESULTS / "rms_recovery/original_initialization.csv").iloc[-1]
    assert old.xf_pu == ev[0][1]["xf"] == 1e-4
    assert old.v_re_terminal < 0                                       # the archived finding that this study explains


def test_original_model_has_no_solution_at_the_fault(original):
    m = original["meta"]
    assert m["status"] == "no solution" and m["fail_t"] == pytest.approx(1.0)
    assert m["fail_residual"] > 1e-3                                   # far above the 1e-10 tolerance
    assert m["initial_rate"] < 1e-9 and m["max_residual"] < 1e-9       # it starts at rest and solves up to the fault


def test_proof_bound_and_negative_root():
    p = json.loads((OUT / "root_cause.json").read_text())["proof"]
    assert p["poi_voltage_upper_bound"] < p["poi_voltage_needed"]
    assert p["roots_found"] == 0
    a = p["andes_frozen"]                                              # the ANDES root is the negative branch of the closed form
    assert a["v_re_terminal"] < 0 and a["max_g"] < 1e-10
    assert a["v_re_terminal"] == pytest.approx(a["predicted_v_re"], abs=1e-6)


def test_existence_boundary_follows_the_closed_form():
    d = pd.read_csv(OUT / "existence_boundary.csv")
    d = d[(d.iq_pu < 0) & (d.xf_min_formula > 5e-5)]
    assert len(d) > 8
    assert np.allclose(d.xf_min_solver, d.xf_min_formula, rtol=0.05)
    assert (d.exists_at_fault == (d.xf_min_solver <= 1e-4)).all()


def test_angle_locked_current_has_no_nonnegative_voltage_below_the_boundary():
    r, x, q = 0.00025, 0.0125, 0.78
    for e in (0.2, 0.012, 1.0001 * math.hypot(r, x) * q):
        v = -x * q + math.sqrt(e * e - (r * q) ** 2)
        assert v >= -1e-9 and abs((v + (x - 1j * r) * q)) == pytest.approx(e)
    e = 0.9 * math.hypot(r, x) * q
    assert min(abs(v + (x - 1j * r) * q) for v in np.linspace(0, 2, 20001)) > e


@pytest.mark.parametrize("mag", [0.0, 1e-6, 0.01, 0.3, 1.0, 1.3])
def test_capped_source_solves_at_any_grid_voltage(mag):
    d, x = device(); z = 0.02 + 0.28j
    for a in np.linspace(-np.pi, np.pi, 13):
        e = mag * np.exp(1j * a); emf, zc = complex(d.emf(x)[0]), complex(d.z[0])
        i = (emf - e) / (zc + z)
        if abs(i) > 1.3:
            i = (emf - e) / (fe.brentq(lambda s: abs((emf - e) / (s * zc + z)) - 1.3, 1, 1e9) * zc + z)
        v = np.array([e + z * i])
        assert abs(d.current(x, v)[0] - i) < 1e-7
        assert abs(i) <= 1.3 + 1e-9


@pytest.mark.parametrize("prio", ["P", "Q"])
def test_command_stays_inside_the_circle_with_the_right_priority(prio):
    d, x = device(prio=prio)
    x[6], x[4] = 1.2, 0.3                                              # large active reference during a deep dip
    ip, iq = (float(a[0]) for a in d.command(x))
    assert math.hypot(ip, iq) <= 1.3 + 1e-9
    assert (iq == pytest.approx(1.05 + x[5, 0])) if prio == "Q" else (ip == pytest.approx(1.2))


def test_overvoltage_response_and_blocking():
    d, x = device(volim=1.10, khv=5.0)
    base = d.command(x)[1][0]; x[7] = 1.2                              # voltage behind the short overvoltage filter
    assert d.command(x)[1][0] == pytest.approx(base - 0.5)
    support = {}
    for quick in (0.0, 1.0):                                           # the voltage is back, the slow filter still reads 0.1 pu
        d, x = device(quick=quick); x[4], x[7] = 0.1, 1.03; support[quick] = d.command(x)[1][0] - x[5, 0]
    assert support[0.0] == pytest.approx(1.05) and support[1.0] == 0
    d, x = device(vblock=0.10)
    d.clip(x, np.array([0.05 + 0j])); assert abs(d.current(x, np.array([0.05 + 0j]))[0]) == 0
    d.clip(x, np.array([0.5 + 0j])); assert abs(d.current(x, np.array([0.5 + 0j]))[0]) > 0


def test_single_withdrawal_acts_once_per_dip():
    d, x = device(quick=2.0); d.dt = 0.001
    v = lambda slow, fast: (x.__setitem__(4, slow), x.__setitem__(7, fast), d.clip(x, np.array([1.0 + 0j])), float(x[4][0]))[-1]
    assert v(1.03, 1.03) == 1.03 and d.left[0] == 0                    # nothing happens at normal voltage
    assert v(0.5, 0.05) == 0.5 and v(0.1, 0.20) == 0.1                 # in the dip, and after a small rise
    assert v(0.1, 0.30) == 0.1 and d.left[0] == 0                      # 0.25 pu above the lowest value: below the setting of 0.30 pu
    assert v(0.1, 0.40) == pytest.approx(1.03) and d.left[0] == pytest.approx(0.010)     # 0.35 pu above it: withdrawn
    assert v(0.4, 0.60) == 0.4 and d.left[0] == pytest.approx(0.009)   # not a second time in the same dip
    assert v(0.8, 1.00) == 0.8                                         # and not when the voltage passes the end of the dip
    assert v(0.3, 0.30) == 0.3 and v(0.3, 0.90) == pytest.approx(1.03) # a new dip is a new event
    d, x = device(quick=0.0); d.dt = 0.001
    assert v(0.1, 0.05) == 0.1 and v(0.1, 1.0) == 0.1 and d.left[0] == 0


def test_two_plants_need_the_retuned_current_loop():
    d = pd.read_csv(OUT / "emt_check.csv").set_index("case")
    assert d.mode_damping_pct["once"] == pytest.approx(d.mode_damping_pct["improved"]) and d.mode_damping_pct["once"] > 5 and d.mode_damping_weaker_pct["once"] > 5
    assert d.circuit_ok["once"] and d.mode_damping_pct["quick"] < d.mode_damping_pct["once"]
    first = d.loc["once, original current loop"]
    assert not first.circuit_ok and first.mode_damping_pct < 5 and first.mode_damping_weaker_pct < 0
    assert fs.chosen() == "once"


def test_improved_model_solves_the_original_fault_within_its_limits(improved):
    w = improved; m = w["meta"]
    assert m["status"] == "completed" and m["max_residual"] < 1e-9
    assert w["i_re"].max() <= 1.3 * (1 + 1e-6) and w["i_315"].max() <= 1.3 * (1 + 1e-6) and w["i_bess"].max() <= 1.5 * (1 + 1e-6)
    assert 0 < w["v_poi"].min() < 0.01                                 # the fault is as severe as the original
    assert w["lim_bess"].any()
    s = wave("improved"); k = w["t"] < 1.0999                          # the stored run is the same one
    assert np.interp(1.05, s["t"], s["v_re"]) == pytest.approx(np.interp(1.05, w["t"], w["v_re"]), abs=2e-3)
    assert np.isfinite(w["v_poi"][k]).all()


def test_stored_cases_respect_caps_and_reproduce_their_table():
    d = pd.read_csv(OUT / "mitigations.csv").set_index("case"); P = fs.plan()
    assert set(d.index) == set(P)
    for n in d.index[d.status == "completed"]:
        w = wave(n)
        assert w["v_min"].min() >= 0
        assert w["v_poi"][w["t"] > fs.CLEAR].max() == pytest.approx(d.v_poi_peak[n], abs=1e-5)
        if P[n][2]["re"]["kind"] == "regc": assert w["i_re"].max() <= P[n][2]["re"]["imax"] * (1 + 1e-5)
        if P[n][2]["bess"]["kind"] == "regfm": assert w["i_bess"].max() <= P[n][2]["bess"]["imax"] * (1 + 1e-5)
    assert d.status["original"] == "no solution" and not d.accepted["original"]


def test_acceptance_follows_the_written_criteria():
    d = pd.read_csv(OUT / "mitigations.csv"); s = json.loads((OUT / "selection.json").read_text()); C = fs.CRITERIA
    assert s["criteria"] == json.loads(json.dumps(C))
    done = d[d.status == "completed"]; ok = done[[k for k in d if k.startswith("ok_")]].astype(bool).all(axis=1)
    assert (ok == done.accepted.astype(bool)).all()
    a = done[done.accepted.astype(bool)]
    assert (a.v_poi_peak <= C["v_poi_max"]).all() and (a.i_re_peak <= C["i_gfl"] * 1.000001).all() and (a.i_bess_peak <= C["i_gfm"] * 1.000001).all() and (a.p_restore_s <= C["p_time"]).all()
    if s["selected"]: assert s["selected"] in set(a.case) and s["selected"] not in fs.REFERENCE


def test_ride_through_clock():
    t = np.arange(0, 5, 0.001)
    v = np.where((t > 1) & (t <= 1.10), 0.05, 1.0)
    assert fs.ride_through(t, v)[1] == []
    assert "below_0.25" in fs.ride_through(t, np.where((t > 1) & (t <= 1.30), 0.05, 1.0))[1]
    assert "above_1.20" in fs.ride_through(t, np.where((t > 1) & (t <= 1.01), 1.25, 1.0))[1]


def test_solver_agrees_with_andes_where_both_solve():
    d = pd.read_csv(OUT / "solver_validation.csv")
    assert len(d) == 5 and (d.status == "completed").all()
    assert d.hz_largest_error.max() < 0.001 and d.v_poi_largest_error.max() < 0.005 and d.angle_largest_error.max() < 0.2


def test_step_and_method_checks():
    d = pd.read_csv(OUT / "step_check.csv")
    assert set(d.check) == {"halved steps", "trapezoidal rule"} and (d.status == "completed").all()
    assert d.within_limits.all() and d.same_decision.all()


def test_emt_and_phasor_solutions_agree_during_and_after_the_fault():
    d = pd.read_csv(OUT / "emt_check.csv").set_index("case")
    n = fs.chosen(); r = d.loc[n]
    assert r.emt_settled
    assert abs(r.i_fault_rms - r.i_fault_emt) < 0.05 and abs(r.v_end_rms - r.v_end_emt) < 0.005
    # the retuned loop has a slower feed-forward filter: the first loop passes the limit by 1 %, the retuned one by 13 % for about a millisecond
    first = d.loc[f"{n}, original current loop"]
    assert first.emt_peak_current_pu < 1.05 * first.cap_pu and first.cap_pu < r.emt_peak_current_pu < 1.13 * r.cap_pu and r.emt_time_above_cap_ms < 2


def test_condition_numbers_repeat_and_are_close_to_the_exact_value():
    """The estimate started from random vectors without a seed, and a repeat run gave values up to 36 % apart."""
    import scipy.sparse as sp
    rng = np.random.default_rng(3)
    for part in (0, 1j):
        A = sp.csc_matrix(sp.random(120, 120, 0.05, random_state=3) + part * sp.random(120, 120, 0.05, random_state=4) + sp.diags(rng.uniform(0.5, 2, 120)))
        got = fs.condition(A)
        np.random.random(5)
        assert fs.condition(A) == got
        exact = np.linalg.cond(A.toarray(), 1)
        assert 0.5 * exact <= got <= exact * (1 + 1e-9)


def test_saved_conditioning_summary_belongs_to_the_saved_table():
    k = pd.read_csv(OUT / "conditioning.csv")
    saved = json.loads((OUT / "root_cause.json").read_text(encoding="utf-8"))["conditioning"]
    assert saved["scaled_before"] == pytest.approx(k.cond_andes_gy_scaled[0]) and saved["scaled_at_original_fault"] == pytest.approx(k.cond_andes_gy_scaled.iloc[-1])
    assert saved["scaled_at_original_fault"] < 1.1 * saved["scaled_before"]  # the network at the fault is not harder to solve than before it
