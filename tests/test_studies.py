"""Checks for siting, optimization, converter (EMT) and campus calculations."""
import numpy as np, pytest
import pandapower.networks as nw
from conftest import case_from_pp
from gridstudy.planning import siting, optimize
from gridstudy.converter import emt
from gridstudy.campus_design import campus
from gridstudy.core.acpf import admittance
from gridstudy.core.grid import GBUS, MBASE
import gridstudy.core.assumptions as A


# ---- siting ----

def nine_bus():
    _, c = case_from_pp(nw.case9)
    c.fuel = ["ng"] * len(c.gen)
    c.gen[:, MBASE] = 100.0        # the pandapower conversion leaves machine ratings blank
    return c


def test_hosting_bisection_finds_threshold():
    test = lambda mw: (mw <= 437, "ok" if mw <= 437 else f"overload at {mw}")
    mw, why = siting.hosting(test, hi=2000, step=10)
    assert 427 <= mw <= 437
    assert why.startswith("overload")


def test_hosting_reports_ceiling():
    mw, why = siting.hosting(lambda mw: (True, "secure"), hi=2000)
    assert mw == 2000 and "ceiling" in why


def test_fault_level_matches_dense_inverse():
    c = nine_bus()
    buses = [3, 5, 7]
    mva, _ = siting.fault_mva(c, buses)
    Y = admittance(c)[0].toarray()
    yg = np.bincount(c.gen[:, GBUS].astype(int), c.gen[:, MBASE] / c.baseMVA / A.XD2_SYNC, len(c.bus)) / 1j
    Z = np.linalg.inv(Y + np.diag(yg + 1e-7))
    np.testing.assert_allclose(mva, c.baseMVA / np.abs(np.diag(Z)[buses]), rtol=1e-9)


def test_fault_level_drops_with_outage():
    c = nine_bus()
    full, _ = siting.fault_mva(c, [4])
    weak, _ = siting.fault_mva(c, [4], off=[3])
    assert weak[0] < full[0]


# ---- optimization inputs ----

def test_capital_recovery_factor():
    assert optimize.crf(40, 0.08) == pytest.approx(0.083860, abs=1e-6)


def test_plant_cost_breakeven_by_hand():
    import pandas as pd
    from gridstudy.planning.stage_optimize import plant_cost
    t = pd.DataFrame(dict(tag=["A", "F", "F"], net_cost=[50.0, 10.0, 20.0], re_gwh=[np.nan, 2000.0, 1.0]))
    p = plant_cost(t)
    kw = 1e3 * (A.PROJECT["pv_mw"] + A.PROJECT["wind_mw"])
    assert p["saving_musd_yr"] == pytest.approx(40.0) and p["saving_usd_per_mwh"] == pytest.approx(20.0)
    # at the break-even price the yearly plant cost equals the saving
    assert p["breakeven_usd_per_kw"] * kw * optimize.crf(A.PLANT["life"], A.ECON["rate"]) / 1e6 == pytest.approx(40.0)
    assert p["net_with_plants_musd_yr"] == pytest.approx(10.0 + kw * A.PLANT["usd_per_kw"] / 1e6 * optimize.crf(A.PLANT["life"], A.ECON["rate"]))


def test_profiles_cover_a_year():
    p = optimize.profiles()
    assert len(p) == 24
    assert p.weight.sum() == pytest.approx(365 * 24)
    assert (p.pv >= 0).all() and (p.wind >= 0).all()


# ---- converter model ----

@pytest.fixture(scope="module")
def scr2():
    s = emt.Setup(mode=[0, 1], scr=2.0, xr=10.0)
    x, ok = emt.steady(s)
    return s, x, ok


def test_steady_state_solves(scr2):
    assert scr2[2].all()


def test_gfl_unstable_gfm_stable_at_scr2(scr2):
    s, x, _ = scr2
    gfl, gfm = emt.eigen(s, x)
    assert gfl["max_real"] > 0
    assert gfm["max_real"] < 0


def test_current_limit_priority():
    i = np.array([1.0 + 1.0j])
    q = emt._sat(i, 1.2, prio_q=True)
    d = emt._sat(i, 1.2, prio_q=False)
    assert abs(q[0]) == pytest.approx(1.2) and q[0].imag == pytest.approx(1.0)
    assert abs(d[0]) == pytest.approx(1.2) and d[0].real == pytest.approx(1.0)


# ---- campus ----

def test_relay_curve_shape():
    t = campus.relay_time([0.5, 2, 5, 20], pickup=1.0, td=0.5)
    assert np.isinf(t[0])
    assert np.all(np.diff(t[1:]) < 0)


def test_arc_flash_scope_and_time_scaling():
    assert "not assessed" in campus.arc_flash(30, 34.5, 0.1, 152, 910, 0.973)["status"]
    a = campus.arc_flash(30, 13.8, 0.1, 152, 910, 0.973)["e_cal"]
    b = campus.arc_flash(30, 13.8, 0.2, 152, 910, 0.973)["e_cal"]
    assert b == pytest.approx(2 * a)


def test_redundancy_worst_cases():
    r = campus.redundancy().set_index(["topology", "event", "out"]).sort_index().it_supplied
    assert not r["4-to-make-3", "single failure", "13.8 kV bus"]
    assert r["2N", "single failure"].all()
    assert not r["2N", "single failure during utility loss", "generator switchgear section"]


# ---- voltage stability ----

def test_pv_nose_is_last_solvable_load():
    from gridstudy.stability.stage_stability import nose
    from gridstudy.core.acpf import solve
    from gridstudy.core.security import redispatch
    from gridstudy.core.grid import PD, QD
    c = nine_bus()
    c.fuel = ["ng"] * len(c.gen)
    r = solve(c)
    bus = 4
    m, pts, why = nose(c, r, bus, step=100.0, cap=3000.0)
    assert why == "power flow limit" and m > 0
    v = [p[1] for p in pts]
    assert v[0] > v[-1]                                  # voltage falls along the upper branch
    tanphi = np.tan(np.arccos(A.PROJECT["load_pf"]))
    def at(x):
        cc = c.copy(); cc.bus[bus, PD] += x; cc.bus[bus, QD] += x * tanphi
        redispatch(cc, x * 1.03); return solve(cc, r.V).converged
    assert at(m) and not at(m + 25)


def test_light_load_capacitor_switching_restores_convergence():
    from gridstudy.steady_state.validate import vset_fix
    from gridstudy.core.acpf import solve
    from gridstudy.core.grid import BS, PD, QD, QMIN
    c = nine_bus()
    c.bus[:, [PD, QD]] *= 0.3
    c.bus[[4, 6, 8], BS] = 200.0                        # capacitors left in at light load
    c.gen[:, QMIN] = -50.0                              # units cannot absorb the surplus
    assert not solve(c).converged                       # the situation the fix is for
    r, n = vset_fix(c)
    assert r.converged and n > 0
    assert np.nanmax(r.vm) < 1.05 + 1e-6


# ---- grid measures and AI load ----

def test_site_leaves_on_the_third_dip_only():
    from gridstudy.stability.ai_load import Site, DIPS
    t = np.arange(0, 25, 1 / 120)
    v = np.where(np.any([(t >= 1 + a) & (t < 1 + a + d) for a, d in DIPS], axis=0), 0.3, 1.0)
    v[(t > 1.06) & (t < 1.08)] = 0.88                       # flicker right after the first dip is not a new dip
    s = Site("counts dips"); p = np.array([s.step(a, b) for a, b in zip(t, v)])
    assert len(s.count) == 3 and s.away and p[-1] == 0
    assert p[(t > 5) & (t < 16)].min() == 1.0               # back at full load between the second and third dip
    q = Site("returns"); assert [q.step(a, b) for a, b in zip(t, v)][-1] == 1.0 and not q.away


@pytest.fixture(scope="module")
def one_machine():
    """One generator with exciter and stabilizer on a line to a strong grid, small enough for a full eigenvalue solution."""
    import andes, logging
    from gridstudy.stability import dynamics as dy
    from gridstudy.core import smallsignal as sm
    logging.getLogger("andes").setLevel(logging.ERROR)
    def make(pss):
        ss = andes.System(default_config=True, no_output=True); ss.add("Area", dict(idx=1, name="1"))
        for i in (1, 2): ss.add("Bus", dict(idx=i, name=f"B{i}", Vn=230.0, v0=1.0, a0=0.0, area=1))
        ss.add("Line", dict(idx="L", bus1=1, bus2=2, r=0.0, x=0.4, b=0.0, Sn=100, Vn1=230.0, Vn2=230.0, tap=1.0, phi=0.0, trans=0))
        ss.add("PV", dict(idx="G1", bus=1, p0=0.8, q0=0.0, v0=1.02, Sn=100, Vn=230.0)); ss.add("Slack", dict(idx="G2", bus=2, p0=0.0, q0=0.0, v0=1.0, a0=0.0, Sn=1e5, Vn=230.0))
        ss.add("GENROU", dict(idx="M1", bus=1, gen="G1", Sn=100, Vn=230.0, fn=60, M=9.0, **dy.GENROU)); ss.add("GENCLS", dict(idx="M2", bus=2, gen="G2", Sn=1e5, Vn=230.0, fn=60, M=100.0, D=0.0, xd1=0.2, ra=0.0))
        ss.add("SEXS", dict(idx="X1", syn="M1", TATB=0.1, TB=10.0, K=100.0, TE=0.05, EMIN=-4.0, EMAX=8.0))
        if pss: ss.add("IEEEST", dict(idx="P1", avr="X1", **dy.PSS))
        ss.setup(); return sm.init(ss)
    return make


def test_sparse_modes_match_full_eigenvalues(one_machine):
    from gridstudy.core import smallsignal as sm
    ss = one_machine(False); lam, _ = sm.modes(*sm.linear(ss), k=4)
    ss.EIG.config.plot = 0; ss.EIG.run(); full = np.asarray(ss.EIG.mu).ravel()
    swing = full[(full.imag > 5) & (full.imag < 10)][0]
    assert np.abs(lam - swing).min() < 1e-4


def test_stabilizer_raises_damping(one_machine):
    from gridstudy.core import smallsignal as sm
    z = []
    for p in (False, True):
        lam, _ = sm.modes(*sm.linear(one_machine(p)), k=6); hz, d = sm.damping(lam); z.append(d[(hz > 0.8) & (hz < 1.6)].min())
    assert z[1] > z[0] + 5


def test_response_peaks_at_the_swing_mode(one_machine):
    from gridstudy.core import smallsignal as sm
    ss = one_machine(False); J, E = sm.linear(ss); lam, _ = sm.modes(J, E, k=4); hz, d = sm.damping(lam); f0 = hz[(hz > 0.8) & (hz < 1.6)][0]
    b = np.zeros(J.shape[0]); b[ss.dae.n + ss.Bus.a.a[0]] = 1.0; f = np.linspace(0.5, 2.0, 301)
    w = np.abs(sm.response(J, E, b, f)[:, ss.GENROU.omega.a[0]])
    assert f[w.argmax()] == pytest.approx(f0, abs=0.02)


def test_spreading_reserve_keeps_the_balance():
    from gridstudy.stability import stabilize as st
    from gridstudy.core.grid import PG, PMAX, GSTAT
    _, base = st.prepare(); c, r = base[(st.PEAK, True)]
    n, q, d = st.spread_reserve(c, r, raised=False); on = c.gen[:, GSTAT] > 0
    ref = int(np.flatnonzero(c.bus[:, 1] == 3)[0]); keep = on & (c.gen[:, GBUS] != ref)
    more = (n.gen[keep, PG] - c.gen[keep, PG]).sum() + q.Pg_slack - r.Pg_slack
    assert more == pytest.approx(q.losses - r.losses, abs=1.0)                 # generation changes only by the change in losses
    water = on & (np.array(c.fuel) == "hydro")
    assert np.allclose(n.gen[water, PG], c.gen[water, PG])                     # no extra water is used
    assert (n.gen[on, PG] <= n.gen[on, PMAX] + 1e-6).all()
    assert d["room_after_mw"] == pytest.approx(d["room_before_mw"], rel=0.03)
