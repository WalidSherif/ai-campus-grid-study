"""Severe fault beside the converters: root cause, benchmark, mitigations and checks.

Run one stage at a time from the project root, or all of them in order:

    python -m gridstudy.stability.fault_study root | validate | cases | emt | select | checks | stress | sensitivity | report | all

The disturbance never changes between compared cases: three-phase fault of 0.0001 pu at bus 3088 from 1.000 to 1.083 s,
cleared by opening circuit L442. The archived ANDES results in results/rms_recovery and results/dynamics are read only.
"""
from __future__ import annotations
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"): os.environ.setdefault(_v, "2")
import json, sys, time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS
from . import rms_solver as rs, rms_recovery as rr
from .fault_emt import STEADY
from .stage_dynamics import events, prepare, split_project

OUT = RESULTS / "fault_study"
WAVES = OUT / "waves"
WORKERS = 5
START, CLEAR, END = 1.0, 1.083, 15.0
XF = 1e-4
NEAR = 315                                   # case index of bus 3092, the wind plant that shares the faulted bus
H, H_EVENT = 1 / 480, 1 / 2000
UNITS = {"re": "project plant", "315": "bus 3092 plant", "bess": "battery"}

# --- Acceptance criteria, fixed before any mitigation was compared -----------------------------------------------------
# PRC-029-2 Attachment 1, Table 1 (plants that include wind): voltage threshold in pu, minimum ride-through time in s.
# The times are cumulative over any 10 s. Above 1.20 pu the plant may trip. Voltage at the high side of the transformer.
RIDE_LOW = ((0.90, 3.0), (0.70, 2.5), (0.50, 1.2), (0.25, 0.16), (0.10, 0.16))
RIDE_HIGH = ((1.10, 1.0), (1.05, 1800.0))
CRITERIA = dict(
    residual_pu=1e-7,             # numerical: largest current-balance residual of any accepted step
    v_poi_max=1.20,               # PRC-029-2 R2.4 and Table 1: above this the plant is allowed to trip
    p_restore=0.95, p_time=1.0,   # PRC-029-2 R2.5: real power restored within 1.0 s of the voltage return. The 5 % tolerance is ASSUMED
    v_band=(0.90, 1.10),          # PRC-029-2 mandatory region boundary, used for the voltage recovery time
    v_time=1.0,                   # ASSUMED: POI voltage back in the band for good within 1.0 s of clearing
    i_gfl=1.30,                   # largest converter current, pu of its MVA: the study's own REECB1 Imax
    i_gfm=1.50,                   # lower end of the documented REGFM_A1 range (PNNL-35110 Table 1)
    v_term_max=1.40, v_term=1.20, v_term_s=0.015,   # converter terminal overvoltage. ASSUMED, see README
    angle_deg=180.0,              # study screen for loss of synchronism
    f_min=59.3,                   # ASSUMED: first under-frequency load shedding step in ERCOT
    v_final=(0.95, 1.05), p_final=0.01, f_final=0.02)
STEP = rr.STEP_LIMITS                                                                                # numerical repeatability
# Choice between cases that pass every criterion: the fewest changed settings, then the lowest POI peak.
# The averaged EMT circuit can only reject a case: its active power must settle there as well.
# K = 0 is a reference, not a candidate, because it withdraws the voltage-dependent current that ride-through asks for.
REFERENCE = ("original", "interface", "all_regc", "k0")


@lru_cache(1)
def system():
    f, cases = prepare()
    c, r = cases[rr.BLOCK, True]
    c2, mw, campus = split_project(c, r, f)
    ev, _ = events(rr.EVENT, c, r, f, True)
    if (ev[0][1]["xf"], ev[0][1]["tf"], ev[0][1]["tc"], ev[1][1]["dev"]) != (XF, START, CLEAR, "L442") or c.idx[3092] != NEAR or c.ext[f["re_poi"]] != 3088:
        raise ValueError("The benchmark disturbance is not the archived one")
    return f, c2, r, dict(re_bus=f["re_poi"], re_mw=mw, bess_rating=200.0, bess_mw_out=0.0), campus, ev


def raw_gains(sn, base=100.0):
    """The gains that ANDES really applies in this study, expressed on the converter's own base."""
    k, q = sn / base, rs.REGCA
    return dict(k=q["Kqv"] / k, iqmax=q["Iqh1"] / k, lvpl1=q["Lvpl1"] / k, ramp=q["Rrpwr"] / q["Tg"] / k)


# name: (label, changed settings relative to the improved models with the original settings, converters, setpoints)
def plan():
    both = lambda **s: rs.improved("gfm", re=s, near=(NEAR,), near_set=s)
    bess = lambda **s: rs.improved("gfm", bess=s, near=(NEAR,))
    coord = {"RE": rr.VSET, str(NEAR): rr.VSET}
    fast, over, quick = dict(trv=0.01), dict(volim=1.10, khv=5.0), dict(quick=1.0)
    high_side = lambda s: rs.improved("gfm", re=dict(s, zt=complex(0.002, 0.10) * 1.1), near=(NEAR,), near_set=dict(s, zt=complex(0.00152, 0.0846) * 2.88))
    P = {
        "original": ("Original models and settings", 0, rs.original("gfm"), None),
        "original_bases": ("Original models, every gain on the machine base", 0, rs.original("gfm", "machine"), None),
        "original_project_105": ("Original models, project target 1.05", 1, rs.original("gfm"), {"RE": rr.VSET}),
        "original_coordinated": ("Original models, both targets 1.05", 1, rs.original("gfm"), coord),
        "interface": ("New grid-following interface only, gains as ANDES applied them", 0,
                      rs.improved("gfm", re=raw_gains(880.0), near=(NEAR,), near_set=raw_gains(288.0), bess=dict(kind="regf1")), None),
        "improved": ("Improved models, original settings", 0, both(), None),
        "p_priority": ("Active current priority", 1, both(prio="P"), None),
        "k0": ("No fault voltage support, K = 0", 1, both(k=0.0), None),
        "k1": ("K = 1", 1, both(k=1.0), None),
        "k3": ("K = 3", 1, both(k=3.0), None),
        "imax_11": ("Grid-following limit 1.1 pu", 1, both(imax=1.1), None),
        "imax_12": ("Grid-following limit 1.2 pu", 1, both(imax=1.2), None),
        "ramp_1": ("Active current recovery 1 pu/s", 1, both(ramp=1.0), None),
        "ramp_2": ("Active current recovery 2 pu/s", 1, both(ramp=2.0), None),
        "ramp_5": ("Active current recovery 5 pu/s", 1, both(ramp=5.0), None),
        "block": ("No current while the POI is below 0.10 pu", 1, high_side(dict(vblock=0.10)), None),
        "fast": ("10 ms voltage filter", 1, both(**fast), None),
        "over": ("Overvoltage response, gain 5 above 1.10 pu, 2 ms filter", 1, both(**over), None),
        "quick": ("Fast withdrawal of the voltage-dependent current, 2 ms", 1, both(**quick), None),
        "once": ("Single withdrawal when the voltage returns", 1, both(quick=2.0), None),
        "k1_fast": ("K = 1 and 10 ms filter", 2, both(k=1.0, **fast), None),
        "k1_over": ("K = 1 and overvoltage response", 2, both(k=1.0, **over), None),
        "fast_over": ("10 ms filter and overvoltage response", 2, both(**fast, **over), None),
        "k1_fast_over": ("K = 1, 10 ms filter and overvoltage response", 3, both(k=1.0, **fast, **over), None),
        "k1_fast_over_direct": ("The same, overvoltage response with a 0.5 ms filter", 3, both(k=1.0, **fast, **over, thv=0.0005), None),
        "quick_k1": ("Fast withdrawal and K = 1", 2, both(k=1.0, **quick), None),
        "quick_k3": ("Fast withdrawal and K = 3", 2, both(k=3.0, **quick), None),
        "quick_over": ("Fast withdrawal and overvoltage response", 2, both(**quick, **over), None),
        "quick_coordinated": ("Fast withdrawal and both targets 1.05", 2, both(**quick), coord),
        "gfm_12": ("Battery limit 1.2 pu", 1, bess(imax=1.2), None),
        "gfm_20": ("Battery limit 2.0 pu", 1, bess(imax=2.0), None),
        "gfm_windup": ("Battery voltage integrator not frozen", 1, bess(freeze=False), None),
        "coordinated": ("Both voltage targets 1.05", 1, both(), coord),
        "all_regc": ("Every grid-following plant in the grid on the new model", 0,
                     rs.improved("gfm", near=(NEAR,), existing=dict(rs.REGC)), None)}
    return P


def disturbance(ev, xf=None, clear=None):
    """The original events, or a more severe version for the stress runs only."""
    out = []
    for kind, d in ev:
        d = dict(d)
        if kind == "Fault": d["xf"] = xf or d["xf"]; d["tc"] = clear or d["tc"]
        elif clear: d["t"] = clear
        out.append((kind, d))
    return out


def job(a):
    name, conv, sp, o = a
    f, c, r, pr, campus, ev = system()
    slow = conv["bess"].get("kind") == "regf1"
    w = rs.simulate(c, r, pr, campus, disturbance(ev, o.get("xf"), o.get("clear")), tend=o.get("tend", END), h=o.get("h", H),
                    h_event=o.get("h_event", H_EVENT / 2 if slow else H_EVENT), converters=conv, setpoints=sp,
                    method=o.get("method", "rk4"), watch=tuple(o.get("watch", (NEAR,))), pss=o.get("pss", ()))
    row = dict(case=name, xf_pu=o.get("xf") or XF, clear_s=o.get("clear") or CLEAR, **metrics(w, conv, o.get("clear") or CLEAR))
    if o.get("save"): save(name, w)
    return row


def pool(jobs):
    rows = []
    with ProcessPoolExecutor(min(WORKERS, len(jobs))) as ex:
        for row in ex.map(job, jobs):
            rows.append(row)
            print(row["case"], "|", row["status"], "|", {k: round(row[k], 4) for k in ("v_poi_fault", "v_poi_peak", "p_restore_s", "i_re_peak", "i_bess_peak", "f_nadir") if k in row and row[k] is not None}, "PASS" if row["accepted"] else "fails: " + row["failed"], flush=True)
    return rows


def save(name, w):
    WAVES.mkdir(parents=True, exist_ok=True)
    keep = {k: (v if k == "t" else v.astype(bool) if v.dtype == bool else v.astype(np.float32)) for k, v in w.items() if k != "meta"}
    np.savez_compressed(WAVES / f"{name}.npz", **keep)


# --- Measures ----------------------------------------------------------------------------------------------------------
def held(t, bad):
    """Time in seconds spent where `bad` is true. Each sample holds until the next one."""
    return float((np.diff(t) * bad[:-1]).sum())


def ride_through(t, v):
    """Compare a POI voltage trace with PRC-029-2 Table 1. True trip decisions need the equipment's own curves."""
    out = {}
    for lim, tmin in RIDE_LOW: out[f"below_{lim:.2f}"] = (held(t, v < lim), tmin)
    for lim, tmin in RIDE_HIGH: out[f"above_{lim:.2f}"] = (held(t, v > lim if lim < 1.1 else v >= lim), tmin)
    out["above_1.20"] = (held(t, v > 1.20), 0.0)
    may = [k for k, (d, tmin) in out.items() if d > tmin]
    return out, may


def metrics(w, conv, clear=CLEAR):
    """Every quantity asked for in the fault study, and the acceptance result."""
    m, t, C = w["meta"], w["t"], CRITERIA
    row = dict(status=m["status"], message=m["message"], t_end=m["t_end"], wall_s=m["wall_s"], method=m["method"], h_s=m["h"], h_event_s=m["h_event"],
               max_residual=m["max_residual"], initial_rate=m["initial_rate"], accepted=False, failed="no solution")
    if m["status"] != "completed": return row
    post, dur = t > clear, (t > START) & (t <= clear)
    v = w["v_poi"]
    row.update(v_poi_fault=float(v[dur].min()), v_poi_peak=float(v[post].max()), t_v_poi_peak=float(t[post][v[post].argmax()] - clear),
               v_poi_end=float(v[-1]), v_ehv_min_fault=float(w["v_ehv_min"][dur].min()), v_ehv_min_post=float(w["v_ehv_min"][post].min()),
               v_ehv_max_post=float(w["v_ehv_max"][post].max()), v_any_min=float(w["v_min"].min()), v_any_max=float(w["v_max"].max()),
               v_campus_min=float(w["v_campus"][t > START].min()), f_nadir=float(w["f"].min()), f_peak=float(w["f"].max()), f_end=float(w["f"][-1]),
               angle_max=float(w["angle"].max()), angle_start=float(w["angle"][0]))
    inside = (v >= C["v_band"][0]) & (v <= C["v_band"][1])
    late = np.flatnonzero(post & ~inside)
    back = float(t[min(late[-1] + 1, len(t) - 1)] - clear) if len(late) else 0.0
    row["v_recovery_s"] = back
    first = np.flatnonzero(post & (v >= 0.90))
    t_back = t[first[0]] if len(first) else np.nan
    for u in UNITS:
        if f"p_{u}" not in w: continue
        i, vt, p, q = w[f"i_{u}"], w[f"v_{u}"], w[f"p_{u}"], w[f"q_{u}"]
        row.update({f"i_{u}_peak": float(i.max()), f"i_{u}_fault": float(np.interp(clear - 1e-6, t, i)), f"v_{u}_min": float(vt.min()), f"v_{u}_peak": float(vt.max()),
                    f"v_{u}_above_1p2_s": held(t, vt > C["v_term"]), f"saturated_{u}_s": held(t, w[f"lim_{u}"] | w.get(f"blocked_{u}", np.zeros(len(t), bool))),
                    f"p_{u}_0": float(p[0]), f"p_{u}_min": float(p.min()), f"p_{u}_max": float(p.max()), f"p_{u}_end": float(p[-1]),
                    f"q_{u}_0": float(q[0]), f"q_{u}_min": float(q.min()), f"q_{u}_max": float(q.max()), f"q_{u}_end": float(q[-1])})
        # a current at the cap set by the command, without the algebraic limiter, is saturation as well
        cap = {"re": conv["re"], "315": conv["override"].get(NEAR, conv["existing"]), "bess": conv["bess"]}[u].get("imax", 1.3 if u != "bess" else np.inf)
        row[f"at_cap_{u}_s"] = held(t, i >= 0.999 * cap)
        if f"demand_{u}" in w: row[f"demand_{u}_peak"] = float(w[f"demand_{u}"].max()); row[f"emf_{u}_peak"] = float(w[f"emf_{u}"].max())
    for u in ("re", "bess"):
        if f"igsu_{u}" not in w: continue
        row[f"i_gsu_{u}_peak"] = float(w[f"igsu_{u}"].max())
        row[f"i_gsu_{u}_bound"] = float((np.abs(w[f"v_{u}"] - v) / np.hypot(0.002, 0.10)).max())
    p, p0 = w["p_re"], w["p_re"][0]
    low = np.flatnonzero(post & (p < C["p_restore"] * p0))
    row["p_restore_s"] = float(max(0.0, t[min(low[-1] + 1, len(t) - 1)] - t_back)) if len(low) else 0.0
    row["p_dip_mwh"] = float((np.diff(t) * np.maximum(p0 - p, 0)[:-1]).sum() / 3600)
    a, b = (t > 5) & (t <= 10), t > 10
    row["v_swing_5_10"], row["v_swing_10_15"] = (float(np.ptp(v[k])) if k.sum() > 1 else np.nan for k in (a, b))
    s = (t > clear + 0.5) & (t <= clear + 3)
    row["p_re_swing_mw"] = float(np.ptp(p[s])) if s.sum() > 1 else np.nan            # 0.5 to 3 s after clearing
    zone, may = ride_through(t, v)
    row["poi_zone"] = "may trip: " + ", ".join(may) if may else "must ride through"
    row.update({f"poi_{k}_s": d for k, (d, _) in zone.items()})
    lim = C
    ok = dict(solved=m["t_end"] >= END - 1e-6 and m["max_residual"] < lim["residual_pu"],
              poi_overvoltage=row["v_poi_peak"] <= lim["v_poi_max"] and row["poi_above_1.10_s"] <= RIDE_HIGH[0][1],
              voltage_recovery=back <= lim["v_time"], power_recovery=row["p_restore_s"] <= lim["p_time"],
              follower_current=max(row["i_re_peak"], row["i_315_peak"]) <= lim["i_gfl"] * (1 + 1e-6), battery_current=row.get("i_bess_peak", 0.0) <= lim["i_gfm"] * (1 + 1e-6),
              terminal_overvoltage=all(row[f"v_{u}_peak"] <= lim["v_term_max"] and row[f"v_{u}_above_1p2_s"] <= lim["v_term_s"] for u in UNITS if f"v_{u}_peak" in row),
              synchronism=row["angle_max"] < lim["angle_deg"], frequency=row["f_nadir"] >= lim["f_min"],
              damped=row["v_swing_10_15"] < 0.02 or row["v_swing_10_15"] < 0.9 * row["v_swing_5_10"],
              final_state=lim["v_final"][0] <= row["v_poi_end"] <= lim["v_final"][1] and abs(p[-1] / p0 - 1) <= lim["p_final"] and abs(row["f_end"] - 60) <= lim["f_final"])
    row.update({f"ok_{k}": bool(x) for k, x in ok.items()})
    row["failed"] = ", ".join(k for k, x in ok.items() if not x); row["accepted"] = not row["failed"]
    return row


# --- Stage 1: root cause -----------------------------------------------------------------------------------------------
def frozen(conv, sp=None):
    f, c, r, pr, campus, _ = system()
    g = rs.Grid(c, r, pr, campus, conv, (), None, sp); y = g.pack0(); xm, _, *xs = g.split(y)
    return f, g, xm, xs


def solve_frozen(g, xm, xs, bus, xf):
    """Network solution at the instant of the fault, with every state at its pre-fault value."""
    g.fault = {bus: complex(0, xf)}; g.rebuild(); g.Vc = g.V0[g.cb].copy()
    _, _, Im, Ic = g.network(xm, xs, START)
    return g.full(Im, Ic)


def boundary():
    """Smallest fault reactance that leaves a solution, against the reactive power the plant absorbs before the fault."""
    f = system()[0]; poi = f["re_poi"]; rows = []
    for v in np.round(np.arange(1.015, 1.0651, 0.005), 4):
        for who, sp in (("project plant", {"RE": v, str(NEAR): 1.06}), ("bus 3092 plant", {"RE": 1.06, str(NEAR): v})):
            _, g, xm, xs = frozen(rs.original("gfm"), sp)
            q = {t: xs[0][0, k] for k, t in enumerate(g.groups[0].tag)}[("RE" if who == "project plant" else str(NEAR))]
            z = abs(complex(0.002, 0.10) / 8) if who == "project plant" else abs(complex(0.00152, 0.0846))
            lo, hi = 1e-6, 2e-2
            def exists(x):
                try: solve_frozen(g, xm, xs, poi, x); return True
                except rs.NoSolution: return False
            if exists(lo): x = 0.0
            else:
                while hi / lo > 1.01:
                    mid = np.sqrt(lo * hi)
                    lo, hi = (lo, mid) if exists(mid) else (mid, hi)
                x = hi
            # closed form: |V_POI| = |Z| |Iq|, with the POI behind the fault-free network equivalent
            g.fault = {}; g.rebuild(); e = np.zeros(len(g.case.bus), complex); e[poi] = 1; zth = g.lu.solve(e)[poi]
            need = z * -q if q < 0 else (0.00025 if who == "project plant" else 0.00152) * q; v0 = abs(g.V0[poi])
            rows.append(dict(plant=who, target_pu=v, iq_pu=q, q_mvar=q * v * 100, z_pu=z, v_poi_needed=need, xf_min_solver=x, xf_min_formula=need * abs(zth) / (v0 - need), exists_at_fault=x <= XF))
    pd.DataFrame(rows).to_csv(OUT / "existence_boundary.csv", index=False)
    return rows


def proof():
    """No root with nonnegative magnitudes: a bound on the POI voltage that holds for any converter angle, and a multi-start search."""
    f, g, xm, xs = frozen(rs.original("gfm")); poi = f["re_poi"]
    g.fault = {poi: 1j * XF}; g.rebuild()
    e = np.zeros(len(g.case.bus), complex); e[poi] = 1
    z = g.lu.solve(e, "T")                                                 # transfer impedances from every bus to the POI
    source = abs(z[g.m.bus] @ g.m.norton(xm))
    n = 0.0
    for q, x in zip(g.groups, xs):                                         # largest current each converter could give, any angle
        size = np.abs(q.inject(x, g.V0[q.bus])) if isinstance(q, rs.Regf1) else np.hypot(x[1], np.abs(x[0]) + 0.7 * 0.3)
        n += float((np.abs(z[q.bus]) * size).sum())
    k = g.groups[0].tag.index("RE"); iq = xs[0][0, k]
    need = abs(complex(0.002, 0.10) / 8) * -iq
    rng, best, found = np.random.default_rng(1), np.inf, 0
    for _ in range(60):
        g.Vc = g.V0[g.cb] * rng.uniform(0, 1.2, len(g.cb)) * np.exp(1j * rng.uniform(-np.pi, np.pi, len(g.cb)))
        try: g.network(xm, xs, START); found += 1
        except rs.NoSolution as err: best = min(best, err.residual)
    init = pd.read_csv(RESULTS / "rms_recovery/original_initialization.csv").iloc[-1]
    x = 0.10 / 8; rr_ = 0.002 / 8
    return dict(poi_voltage_upper_bound=source + n, poi_voltage_from_machines=source, poi_voltage_needed=need, iq_re_pu=float(iq), starts=60, roots_found=found, smallest_residual=best,
                andes_frozen=dict(v_poi=init.v_poi, v_re_terminal=init.v_re_terminal, max_g=init.max_g, predicted_v_re=float(x * iq + np.sqrt(init.v_poi ** 2 - (rr_ * iq) ** 2))))


def condition(A, seed=1):
    """Estimated condition number in the 1-norm. The norm of the inverse is estimated from random start vectors, so the seed is fixed."""
    from scipy.sparse.linalg import LinearOperator, onenormest, splu
    lu, kept = splu(A.tocsc()), np.random.get_state()
    np.random.seed(seed)
    try: inverse = onenormest(LinearOperator(A.shape, matvec=lu.solve, rmatvec=lambda b: lu.solve(b, "H"), dtype=A.dtype), t=8)
    finally: np.random.set_state(kept)
    return float(abs(A).sum(axis=0).max() * inverse)


def condition_summary(rows):
    k = pd.DataFrame(rows); zero = k.v_re_terminal.abs().idxmin()
    return dict(before_fault=k.cond_andes_gy[0], at_original_fault=k.cond_andes_gy.iloc[-1], worst=k.cond_andes_gy.max(), worst_at_xf=k.xf_pu[k.cond_andes_gy.idxmax()], v_re_there=k.v_re_terminal[k.cond_andes_gy.idxmax()],
                scaled_before=k.cond_andes_gy_scaled[0], scaled_first_fault=k.cond_andes_gy_scaled[1], scaled_at_original_fault=k.cond_andes_gy_scaled.iloc[-1], scaled_worst=k.cond_andes_gy_scaled.max(), newton_iterations_max=int(k.newton.max()), residual_max=k.residual.max(),
                xf_nearest_zero_terminal_voltage=k.xf_pu[zero], current_balance_before=k.cond_current_balance[0], current_balance_at_fault=k.cond_current_balance.iloc[-1])


def conditioning():
    """Condition of the ANDES power-balance Jacobian and of the current-balance matrix as the fault reactance falls."""
    import scipy.sparse as sp
    from kvxopt import klu, matrix
    f, cases = prepare(); c, r = cases[rr.BLOCK, True]
    ss = rr._model(f, c, r, XF, None, False)[0]
    ss.PFlow.run(); ss.TDS.config.no_tqdm = 1; ss.TDS.init()
    cond = condition
    buses = list(ss.Bus.idx.v); at = ss.Bus.v.a[[buses.index(b) for b in (f["re_poi"], 90000, NEAR)]]
    dae, rows = ss.dae, []
    x = dae.x.copy(); b0 = ss.Fault.bf.v.copy(); ss.Fault.uf.v[:] = 1
    _, g, xm, xs = frozen(rs.original("gfm"))
    grid_x = np.r_[1e9, np.geomspace(0.05, 1e-3, 10), np.geomspace(8e-4, 1e-4, 19)]
    for xf in grid_x:
        ss.Fault.bf.v[:] = -1 / xf
        for it in range(25):
            ss.TDS.fg_update(ss.exist.pflow_tds); ss.j_update(ss.exist.pflow_tds)
            res = np.max(np.abs(dae.g))
            if res < 1e-11: break
            s = matrix(dae.g); klu.linsolve(dae.gy, s); dae.y[:] -= np.ravel(s); dae.x[:] = x; ss.vars_to_models()
        G = dae.gy; I, J, V = (np.ravel(np.array(a)) for a in (G.I, G.J, G.V))
        gy = sp.csc_matrix((V, (I.astype(int), J.astype(int))), G.size)
        g.fault = {f["re_poi"]: 1j * xf}; g.rebuild()
        vp, vr, ve = dae.y[at]
        d = sp.diags(1 / abs(gy).max(axis=1).toarray().ravel()); eqd = d @ gy; eqd = (eqd @ sp.diags(1 / np.maximum(abs(eqd).max(axis=0).toarray().ravel(), 1e-300))).tocsc()
        rows.append(dict(xf_pu=xf, newton=it, residual=res, v_poi=vp, v_re_terminal=vr, v_3092_terminal=ve, cond_andes_gy=cond(gy), cond_andes_gy_scaled=cond(eqd), cond_current_balance=cond(g.Y)))
    ss.Fault.bf.v[:] = b0
    pd.DataFrame(rows).to_csv(OUT / "conditioning.csv", index=False)
    return rows


def first_step(a):
    """First fault-on sample of ANDES for one step size and Newton tolerance."""
    h, tol = a
    f, cases = prepare(); c, r = cases[rr.BLOCK, True]
    ss = rr._model(f, c, r, XF, None, False)[0]
    cfg = ss.TDS.config; cfg.method, cfg.tol, cfg.max_iter, cfg.chatter_iter = "trapezoid", tol, 35, 36
    buses = list(ss.Bus.idx.v); vi = ss.Bus.v.a[[buses.index(b) for b in (f["re_poi"], 90000, 90001, NEAR)]]
    done = []
    def hook(t, s):
        cfg.tstep = h if t >= START - 1e-9 else 1 / 120
        if t > START and not done: rr._continuation(s, vi); done.append(1)
    ok = rs.dy.run(ss, START + 3 * h, h=1 / 120, hook=hook)
    ts = ss.dae.ts; k = np.flatnonzero(ts.t > START)[:1]
    return dict(step_s=h, newton_tol=tol, solver_ok=bool(ok), t=float(ts.t[k[0]]) if len(k) else np.nan, v_poi=float(ts.y[k[0], vi[0]]) if len(k) else np.nan,
                v_re_terminal=float(ts.y[k[0], vi[1]]) if len(k) else np.nan)


def bases():
    """Which converter settings ANDES puts on the system base, and which it leaves as typed."""
    f, cases = prepare(); c, r = cases[rr.BLOCK, True]
    ss = rr._model(f, c, r, XF, None, False)[0]
    k, rows = {}, []
    for model, dev, names in (("REECB1", "ERE", ("Imax", "QMax", "PMAX", "dPmax", "Kqv", "Iqh1")), ("REGCA1", "RRE", ("Iolim", "Rrpwr", "Lvpl1", "Khv")),
                              ("REGF1", "GFM", ("Pmax", "Qmax", "xf", "wdrp", "Qdrp", "KPv", "KIv", "KPi", "KIi"))):
        m = getattr(ss, model); i = list(m.idx.v).index(dev)
        for n in names:
            p = getattr(m, n); typed, used = float(p.vin[i]), float(p.v[i])
            rows.append(dict(model=model, unit=dev, parameter=n, typed=typed, used_on_100_mva=used, converted=not np.isclose(typed, used),
                             effective_on_machine_base=used if n in ("wdrp",) else used / {"ERE": 8.8, "RRE": 8.8, "GFM": 2.2}[dev] if n not in ("xf", "Qdrp", "KPi", "KIi") else used * 2.2))
    pd.DataFrame(rows).to_csv(OUT / "base_audit.csv", index=False)
    return rows


def regf1_modes():
    """Small-signal modes of the REGF1 battery against the frozen network, before and during the fault."""
    f, g, xm, xs = frozen(rs.original("gfm"), {"RE": rr.VSET, str(NEAR): rr.VSET}); out = {}
    q = next(i for i, k in enumerate(g.groups) if isinstance(k, rs.Regf1)); d, x0 = g.groups[q], xs[q]; j = g.gs[q]
    for label, fault in (("before the fault", {}), ("during the fault", {f["re_poi"]: 1j * XF})):
        g.fault = fault; g.rebuild(); g.Vc = g.V0[g.cb].copy(); _, V, _, _ = g.network(xm, xs, START)
        z, v0 = g.Zcc[j, j], V[j]; i0 = d.inject(x0, V[j:j + 1])
        def F(x): x = x.reshape(d.N, 1); return d.deriv(x, v0 + z * (d.inject(x, None) - i0)).ravel()
        J = np.array([(F(x0.ravel() + 1e-6 * e) - F(x0.ravel() - 1e-6 * e)) / 2e-6 for e in np.eye(d.N)]).T
        ev = np.linalg.eigvals(J); ev = ev[np.argsort(-ev.real)]
        out[label] = dict(terminal_pu=float(abs(v0)), worst_real=float(ev.real.max()), modes=[dict(real=float(e.real), hz=float(abs(e.imag) / 2 / np.pi), damping=float(-e.real / abs(e)) if abs(e) > 1e-6 else 1.0) for e in ev if e.imag >= 0])
    return out


def root():
    """Separate the four possible causes. Writes root_cause.json and the tables behind it."""
    OUT.mkdir(parents=True, exist_ok=True); P = plan()
    steps = [(1e-4, 1e-5), (1e-5, 1e-5), (1e-6, 1e-5), (1e-4, 1e-8)]
    with ProcessPoolExecutor(WORKERS) as ex:
        first = [ex.submit(first_step, a) for a in steps]
        rest = {k: ex.submit(globals()[k]) for k in ("boundary",)}
        early = [ex.submit(job, (n, P[n][2], P[n][3], dict(tend=1.2))) for n in ("original", "original_bases", "original_project_105", "original_coordinated")]
        steps = [a.result() for a in first]; pd.DataFrame(steps).to_csv(OUT / "andes_first_step.csv", index=False)
        early = [{k: r[k] for k in ("case", "status", "message", "t_end")} for r in (a.result() for a in early)]
        edge = rest["boundary"].result()
        a, b, d, e = (ex.submit(globals()[k]) for k in ("proof", "conditioning", "bases", "regf1_modes"))
        res = dict(proof=a.result(), regf1_modes=e.result(), early_solver=early, andes_first_step=steps)
        cond, table = b.result(), d.result()
    f, g, _, _ = frozen(rs.original("gfm"))
    r = system()[2]
    res["initial"] = dict(poi_planned_pu=float(r.vm[f["re_poi"]]), poi_in_model_pu=float(abs(g.V0[f["re_poi"]])), q_planned_mvar=float(r.Qg[f["re_poi"]]),
                          q_in_model_mvar=float(g.groups[0].q0[g.groups[0].tag.index("RE")] * 100), rate_at_rest=float(np.abs(g.deriv(g.pack0(), 0.0)).max()))
    at = [q for q in edge if q["exists_at_fault"]]
    res["boundary"] = {w: dict(least_target_that_solves=min(q["target_pu"] for q in at if q["plant"] == w), largest_absorption_that_solves_mvar=float(min(q["q_mvar"] for q in at if q["plant"] == w))) for w in ("project plant", "bus 3092 plant")}
    res["conditioning"] = condition_summary(cond)
    res["not_converted"] = [q["parameter"] for q in table if not q["converted"] and q["model"] != "REGF1"]
    (OUT / "root_cause.json").write_text(json.dumps(res, indent=2) + "\n"); print(json.dumps(res, indent=1))


# --- Stage 2: solver validation ----------------------------------------------------------------------------------------
def validate_one(a):
    name, block, mode, kind, xf, sp, archive, tend = a
    f, cases = prepare(); c, r = cases[block, mode != "grid alone"]
    camp = pr = None; c2 = c
    if mode != "grid alone":
        c2, mw, camp = split_project(c, r, f); pr = dict(re_bus=f["re_poi"], re_mw=mw)
        if mode == "GFM battery": pr.update(bess_rating=200.0, bess_mw_out=0.0)
    ev, _ = events(kind, c, r, f, mode != "grid alone")
    if xf: ev = disturbance(ev, xf)
    w = rs.simulate(c2, r, pr, camp, ev, tend=tend, h=1 / 240 if tend > 20 else 1 / 480, h_event=1 / 480 if tend > 20 else 1 / 4000,
                    converters=rs.original("gfm" if mode == "GFM battery" else "none"), setpoints=sp, watch=(f["load_poi"], f["re_poi"]))
    z = np.load(RESULTS / archive); t = z["t"]; row = dict(case=name, block=block, project=mode, event=kind, archive=archive, status=w["meta"]["status"], wall_s=w["meta"]["wall_s"])
    pairs = [("f", "f", "hz"), ("vl", f"v_{f['load_poi']}", "v_campus"), ("vr", f"v_{f['re_poi']}", "v_poi"), ("v_re_terminal", "v_re", "v_re"), ("v_bess_terminal", "v_bess", "v_bess"), ("angle", "angle", "angle")]
    for q, m, n in pairs:
        if q not in z.files or m not in w: continue
        # exclude 20 ms around each switching, where the two programs store different sides of the jump
        k = np.abs(np.interp(t, w["t"], w[m]) - z[q]); far = (np.abs(t - START) > 0.02) & (np.abs(t - CLEAR) > 0.02) if "fault" in kind else np.abs(t - START) > 0.02
        row.update({f"{n}_min_andes": float(z[q].min()), f"{n}_min": float(w[m].min()), f"{n}_max_andes": float(z[q].max()), f"{n}_max": float(w[m].max()), f"{n}_largest_error": float(k[far].max())})
    if "igsu_bess" in w: row["battery_transformer_current_pu"] = float(w["igsu_bess"].max()); row["battery_current_pu"] = float(w["i_bess"].max())
    return row


def validate():
    OUT.mkdir(parents=True, exist_ok=True)
    pair = {"RE": rr.VSET, str(NEAR): rr.VSET}
    J = [("unit trip, 60 s", "system peak", "no battery", "largest unit trip", None, None, "dynamics/waves/system_peak__no_battery__largest_unit_trip__60s.npz", 60.0),
         ("campus fault, peak", "system peak", "grid alone", "fault at campus POI", None, None, "dynamics/waves/system_peak__grid_alone__fault_at_campus_POI.npz", 15.0),
         ("campus fault, low load", rr.BLOCK, "no battery", "fault at campus POI", None, None, "dynamics/waves/high_renewables_low_load__no_battery__fault_at_campus_POI.npz", 15.0),
         ("impedance retry", rr.BLOCK, "GFM battery", rr.EVENT, rr.RETRY_X, None, "rms_recovery/retry_fine.npz", 15.0),
         ("coordinated targets", rr.BLOCK, "GFM battery", rr.EVENT, None, pair, "rms_recovery/coordinated_fine.npz", 15.0)]
    with ProcessPoolExecutor(WORKERS) as ex: d = pd.DataFrame(ex.map(validate_one, J))
    d.to_csv(OUT / "solver_validation.csv", index=False); print(d.T.to_string())


# --- Stage 3: mitigations under the identical original disturbance -----------------------------------------------------
def candidates(rows):
    return [r for r in rows if r["accepted"] and not r["case"].startswith(REFERENCE)]


def select():
    """Apply the selection rule to the stored cases and the EMT check."""
    rows = pd.read_csv(OUT / "mitigations.csv").to_dict("records"); e = pd.read_csv(OUT / "emt_check.csv").set_index("case")
    ok = [r for r in candidates(rows) if e.circuit_ok[r["case"]]]
    best = min(ok, key=lambda r: (r["changes"], r["v_poi_peak"]))["case"] if ok else None
    loop = pd.read_csv(OUT / "current_loop.csv").query("selected").iloc[0]
    (OUT / "selection.json").write_text(json.dumps(dict(selected=best, current_loop=dict(wc=float(loop.current_loop_hz), ff=float(loop.feed_forward_hz)), label=plan()[best][0] if best else None, criteria=CRITERIA, ride_through_low=RIDE_LOW, ride_through_high=RIDE_HIGH,
                                                        rule="passes every criterion, stays damped in the EMT circuit of both plants with the retuned current loop, then fewest changed settings, then lowest POI peak", reference_only={"k0": "withdraws voltage-dependent current"},
                                                        accepted=[r["case"] for r in rows if r["accepted"]], rejected_by_emt=[r["case"] for r in candidates(rows) if not e.circuit_ok[r["case"]]], circuit_criteria=STEADY,
                                                        failed={r["case"]: r["failed"] for r in rows if not r["accepted"]}), indent=2) + "\n")
    print("selected:", best)


def cases():
    OUT.mkdir(parents=True, exist_ok=True); P = plan()
    rows = pool([(n, p[2], p[3], dict(save=True, **(dict(h=1 / 1200) if p[2]["re"].get("thv", 1) < 0.001 else {}))) for n, p in P.items()])
    for r in rows: r["label"], r["changes"] = P[r["case"]][:2]
    d = pd.DataFrame(rows); d.insert(1, "label", d.pop("label")); d.insert(2, "changes", d.pop("changes"))
    d.to_csv(OUT / "mitigations.csv", index=False)


def chosen():
    return json.loads((OUT / "selection.json").read_text())["selected"] or "improved"


if __name__ == "__main__":
    todo = sys.argv[1:] or ["all"]
    from . import fault_checks
    for s in ("root", "validate", "cases", "emt", "select", "checks", "stress", "sensitivity", "report") if todo == ["all"] else todo:
        t0 = time.time(); print("==", s, flush=True); (globals().get(s) or getattr(fault_checks, s))(); print(f"== {s} took {time.time() - t0:.0f} s", flush=True)
