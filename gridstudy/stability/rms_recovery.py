"""Full-grid, high-renewables GFM fault recheck. Preserve all Stage 6 outputs.

Run with python -m gridstudy.stability.rms_recovery. This uses the same case builder,
machine models, dispatch, and switching times as stage_dynamics.one(). The
stage's 0.005 pu retry is kept distinct from the intended 0.0001 pu fault.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import dynamics as dy
from ..core.grid import BKV, GBUS, PMAX, QMAX, QMIN, RESULTS
from .stage_dynamics import events, prepare, split_project

OUT = RESULTS / "rms_recovery"
BLOCK = "high renewables, low load"
MODE = "GFM battery"
EVENT = "fault at renewable POI"
END = 15.0
RETRY_X = 0.005
TOL = 1e-5
VSET = 1.05


def _continuation(ss, addresses):
    """Follow the prefault branch at fixed time and frozen differential states.

    Newton solves only g(x0,y)=0. The intermediate shunt values are initial
    guesses, never accepted TDS samples. Restore the actual shunt, x and f
    before the first integration step, including on an unsuccessful solve.
    """
    from kvxopt import klu, matrix

    dae = ss.dae
    x, f = dae.x.copy(), dae.f.copy()
    b = ss.Fault.bf.v.copy()
    rows = []
    try:
        for magnitude in np.geomspace(20.0, -b[0], 40):
            ss.Fault.bf.v[:] = -magnitude
            for _ in range(15):
                ss.TDS.fg_update(ss.exist.pflow_tds)
                residual = np.max(np.abs(dae.g))
                if residual < 1e-9:
                    break
                ss.j_update(ss.exist.pflow_tds)
                step = matrix(dae.g)
                klu.linsolve(dae.gy, step)
                dae.y[:] -= np.ravel(step)
                dae.x[:] = x
                ss.vars_to_models()
            else:
                raise RuntimeError(f"Fault initialization failed at |B|={magnitude}")
            vp, vr, vb, ve = dae.y[addresses]
            rows.append(dict(xf_pu=1/magnitude, v_poi=vp, v_re_terminal=vr,
                             v_bess_terminal=vb, v_existing_terminal=ve, max_g=residual))
    finally:
        ss.Fault.bf.v[:] = b
        dae.x[:] = x
        dae.f[:] = f
        ss.vars_to_models()
    return rows


def _model(f, c, r, xf, setpoint, coordinated):
    case, mw, campus = split_project(c, r, f)
    pr = dict(re_bus=f["re_poi"], re_mw=mw, bess_rating=200.0, bess_mw_out=0.0)
    ev, detail = events(EVENT, c, r, f, True)
    fault, trip = (e[1] for e in ev)
    start, clear = fault["tf"], fault["tc"]
    original_xf = fault["xf"]
    fault["xf"] = xf
    ss, info = dy.build(case, r, mode="gfm", project=pr, campus=campus, events=ev)
    v0 = float(ss.PV.get("v0", "GRE"))
    if c.idx[3092] != 315 or c.idx[3088] != f["re_poi"]:
        raise ValueError("Recheck the affected generator and POI before changing the case")
    if setpoint is not None:
        # A separate control sensitivity, never substituted for the base case.
        # Both converter GSUs terminate at the faulted POI. Matching only
        # the project's PV/REECB1 leaves the existing 13.8 kV generator
        # absorbing Q during the dip. Set both voltage references explicitly.
        for tag in (("RE", "315") if coordinated else ("RE",)):
            ss.PV.set("v0", f"G{tag}", value=setpoint)
            ss.REECB1.set("Vref0", f"E{tag}", value=setpoint)
    return ss, info, detail, mw, v0, start, clear, original_xf, trip


def prefault(f, c, r):
    """Compare initial dispatch with the planning data, independently of PV limits."""
    rows = []
    for key, target, pair in [("original", None, False), ("setpoint", VSET, False),
                              ("coordinated", VSET, True)]:
        ss = _model(f, c, r, 1e-4, target, pair)[0]
        if not ss.PFlow.run():
            raise RuntimeError(f"Initial power flow failed for {key}")
        for gen, bus in [("GRE", f["re_poi"]), ("G315", c.idx[3092]), ("GBESS", None)]:
            row = dict(case=key, generator=gen, target_pu=ss.PV.get("v0", gen),
                       poi_pu=ss.Bus.get("v", f["re_poi"]),
                       p_mw=ss.PV.get("p", gen) * c.baseMVA,
                       q_mvar=ss.PV.get("q", gen) * c.baseMVA)
            if bus is not None:
                mask = c.gen[:, GBUS] == bus
                if gen == "GRE":
                    mask &= c.gen[:, PMAX] == 800
                unit, = c.gen[mask]
                row.update(plan_min_mvar=unit[QMIN], plan_max_mvar=unit[QMAX])
            rows.append(row)
    pd.DataFrame(rows).to_csv(OUT / "prefault.csv", index=False)


def simulate(f, c, r, name, xf, refinement=1, *, setpoint=None, diagnostic=False,
             refine_rotation=True, coordinated=False):
    """Run the original event with local time-step refinement at both switches."""
    import andes

    ss, info, detail, mw, v0, start, clear, original_xf, trip = _model(
        f, c, r, xf, setpoint, coordinated)
    cfg = ss.TDS.config
    cfg.method, cfg.tol, cfg.max_iter = "trapezoid", TOL, 35
    cfg.chatter_iter = cfg.max_iter + 1  # no convergence shortcut for chattering
    base_h, event_h = 1 / (120 * refinement), 0.0005 / refinement
    buses = list(ss.Bus.idx.v)
    poi = f["re_poi"]
    vi = ss.Bus.v.a[[buses.index(b) for b in (poi, 90000, 90001, 315)]]
    pre_angles = None
    seeded = cleared = False

    def before_step(t, system):
        nonlocal pre_angles, seeded, cleared
        # ANDES truncates steps at every scheduled switch. Refine before
        # inception until the fast converter transient after clearing ends.
        cfg.tstep = event_h if start - 0.01 <= t <= clear + 0.15 else base_h
        # The severe fault drives the GFM terminal close to zero 16 ms
        # after inception. Resolve its fast angle rotation on a finer grid.
        if refine_rotation and setpoint is not None and start + 0.012 <= t <= start + 0.020:
            cfg.tstep = event_h / 10
        if t <= start:
            pre_angles = system.dae.y[system.Bus.a.a].copy()
        elif not seeded:
            curve = _continuation(system, vi)
            pd.DataFrame(curve).to_csv(OUT / f"{name}_initialization.csv", index=False)
            seeded = True
            print(name, "frozen-state fault solution", curve[-1], flush=True)
        elif t > clear and not cleared:
            # ANDES restores pre-fault algebraic quantities except bus angles.
            # Supply those angles solely as Newton starting values.
            system.dae.y[system.Bus.a.a] = pre_angles
            system.vars_to_models()
            cleared = True
        if system.dae.kcount % 500 == 0:
            print(name, "solving t =", round(float(t), 5), flush=True)

    # The diagnostic solves just the first fault-on sample. A negative bus
    # magnitude invalidates that solution even if ANDES reports convergence.
    target = start + 1e-4 if diagnostic else END
    ok = dy.run(ss, target, h=base_h, hook=before_step)
    ts = ss.dae.ts
    inertia = np.array([m * s for _, s, m in info["sync"]])
    weights = inertia / inertia.sum()
    angles = ts.x[:, ss.GENROU.delta.a]
    spread = np.rad2deg(np.abs(angles - (angles @ weights)[:, None]))
    ehv = [i for i, b in enumerate(buses) if b < 90000 and c.bus[int(b), BKV] > 60]
    wave = dict(t=ts.t, f=60 * ts.x[:, ss.GENROU.omega.a] @ weights,
                vl=ts.y[:, ss.Bus.v.a[buses.index(f["load_poi"])]],
                vr=ts.y[:, vi[0]], v_re_terminal=ts.y[:, vi[1]],
                v_bess_terminal=ts.y[:, vi[2]], angle=spread.max(axis=1),
                v_ehv_min=ts.y[:, ss.Bus.v.a[ehv]].min(axis=1),
                v_min=ts.y[:, ss.Bus.v.a].min(axis=1),
                v_max=ts.y[:, ss.Bus.v.a].max(axis=1))
    if coordinated:
        # Save the full trace of the second controlled terminal as well.
        wave["v_existing_terminal"] = ts.y[:, vi[3]]
    np.savez_compressed(OUT / f"{name}.npz", **wave)
    row = dict(block=BLOCK, mode=MODE, event=EVENT, detail=detail, run=name,
               target_s=target, original_setpoint=v0, setpoint=float(ss.PV.get("v0", "GRE")),
               q_re_initial_pu=float(ss.REGCA1.get("q0", "RRE")),
               existing_setpoint=float(ss.PV.get("v0", "G315")),
               existing_q_initial_pu=float(ss.REGCA1.get("q0", "R315")),
               gsu_x_pu=float(ss.Line.get("x", "GSU_RE")),
               xf_pu=xf, original_xf_pu=original_xf, re_mw=mw, poi=int(c.ext[poi]),
               circuit=trip["dev"], fault_start=start, fault_clear=clear,
               step_limit_s=base_h, event_step_limit_s=event_h, tol=TOL,
               rotation_step_limit_s=event_h / 10 if refine_rotation and setpoint else event_h,
               method=cfg.method, andes=andes.__version__, solver_ok=bool(ok),
               initialized=bool(ss.TDS.test_ok), fault_applied=seeded,
               circuit_open=bool(cleared and not ss.Line.get("u", trip["dev"])),
               fault_cleared=bool(cleared and not ss.Fault.uf.v[0]),
               solver_message=ss.TDS.err_msg)
    row.update(metrics(wave, row))
    (OUT / f"{name}.json").write_text(json.dumps(row, indent=2, allow_nan=False) + "\n")
    print(name, row, flush=True)
    return row


def main():
    OUT.mkdir(exist_ok=True)
    f, cases = prepare()
    c, r = cases[BLOCK, True]
    prefault(f, c, r)
    intended_x = events(EVENT, c, r, f, True)[0][0][1]["xf"]
    rows = [simulate(f, c, r, "original", intended_x, diagnostic=True)]
    for name, xf, setpoint in [("retry", RETRY_X, None), ("setpoint", intended_x, VSET),
                               ("setpoint_refined", intended_x, VSET),
                               ("coordinated", intended_x, VSET)]:
        for refinement, suffix in [(1, ""), (2, "_fine")]:
            rows.append(simulate(f, c, r, name + suffix, xf, refinement, setpoint=setpoint,
                                 refine_rotation=name != "setpoint",
                                 coordinated=name == "coordinated"))
    print(json.dumps(summarize(rows), indent=2))


# Study-specific numerical tolerances, not grid-code or equipment limits.
STEP_LIMITS = {
    "f_nadir": 0.001, "f_peak": 0.001, "f_final": 0.001,
    "max_angle_deg": 0.2,
    "v_campus_min": 0.005, "v_re_fault_min": 0.005, "v_re_min": 0.005,
    "v_re_post_peak": 0.005, "v_re_end": 0.005, "v_system_min_end": 0.005,
    "v_bess_terminal_min": 0.005, "v_bess_terminal_peak": 0.005,
}


def compare(coarse, fine):
    """Do not credit a rerun without a second, independently refined solve."""
    same = ("block", "mode", "event", "poi", "circuit", "fault_start", "fault_clear",
            "xf_pu", "setpoint", "existing_setpoint", "re_mw", "method", "tol")
    if not all(coarse[k] == fine[k] for k in same):
        raise ValueError("Refinement pair does not describe the same case")
    if any(coarse[k] != 2 * fine[k] for k in
           ("step_limit_s", "event_step_limit_s", "rotation_step_limit_s")):
        raise ValueError("All step limits must be halved")
    result = dict(runs=[coarse["run"], fine["run"]], step_check=False, status="inconclusive")
    if not (coarse["finished"] and fine["finished"]):
        return result
    diff = {k: abs(coarse[k] - fine[k]) for k in STEP_LIMITS}
    result["abs_diff"] = diff
    if coarse["stable"] == fine["stable"] and all(diff[k] <= lim for k, lim in STEP_LIMITS.items()):
        result.update(step_check=True, status="pass" if fine["stable"] else "fail")
    return result


def summarize(rows):
    """Keep the original case, impedance retry and control sensitivity separate."""
    runs = {r["run"]: r for r in rows}
    first = runs["original"]
    frozen = pd.read_csv(OUT / "original_initialization.csv").iloc[-1]
    iq = first["q_re_initial_pu"] / first["setpoint"]
    # Low-voltage active current is zero in REGCA1. The absorbed reactive
    # current through the GSU then requires V_POI >= X_GSU * abs(Iq) to
    # support a positive RE voltage magnitude (even neglecting GSU R).
    diagnostic = dict(
        run=first["run"], status="inconclusive", v_re_terminal=frozen.v_re_terminal,
        v_poi=frozen.v_poi, max_g=frozen.max_g, iq_re_initial_pu=iq,
        poi_lower_bound_pu=max(0, -iq * first["gsu_x_pu"]),
        reason="Negative RE terminal voltage magnitude on the frozen-state branch"
               if frozen.v_re_terminal < 0 else "First fault sample only",
    )
    result = dict(
        original=diagnostic, step_limits=STEP_LIMITS,
        retry=compare(runs["retry"], runs["retry_fine"]),
        setpoint=compare(runs["setpoint"], runs["setpoint_fine"]),
        setpoint_refined=compare(runs["setpoint_refined"], runs["setpoint_refined_fine"]),
        coordinated=compare(runs["coordinated"], runs["coordinated_fine"]),
    )
    # These are frozen-state values at fault inception. Do not mix them
    # with the first dynamic sample or with post-clearance extrema.
    result["inception"] = {}
    for name in ("original", "retry_fine", "setpoint_refined_fine", "coordinated_fine"):
        point = pd.read_csv(OUT / f"{name}_initialization.csv").iloc[-1]
        result["inception"][name] = {
            **point.to_dict(),
            "project_q_pu": runs[name]["q_re_initial_pu"],
            "bus_3092_q_pu": runs[name]["existing_q_initial_pu"],
        }
    pd.DataFrame(rows).to_csv(OUT / "events.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result


def metrics(wave, run):
    """Apply the Stage 6 stability screen only to an admissible, complete trace."""
    t, freq, vl, vr = (wave[k] for k in ("t", "f", "vl", "vr"))
    start, clear = run["fault_start"], run["fault_clear"]
    during, post = (t > start) & (t <= clear), t > clear
    finite = all(np.isfinite(v).all() for v in wave.values())
    valid = (finite and (wave["v_min"] > 1e-6).all()
             and (np.diff(t) > 0).all() and (t <= start).any())
    complete = all(run[k] for k in ("initialized", "solver_ok", "fault_applied",
                                      "fault_cleared", "circuit_open"))
    finished = bool(complete and valid and during.any() and abs(t[-1]-END) < 1e-9
                    and ((t > 5) & (t <= 10)).any())
    row = dict(finished=finished, t_end=float(t[-1]), samples=len(t), stable=False,
               admissible=bool(valid), v_re_terminal_min=float(wave["v_re_terminal"].min()),
               v_bess_terminal_min=float(wave["v_bess_terminal"].min()),
               v_bess_terminal_peak=float(wave["v_bess_terminal"].max()),
               v_all_buses_min=float(wave["v_min"].min()),
               t_all_buses_min=float(t[wave["v_min"].argmin()]),
               v_all_buses_peak=float(wave["v_max"].max()))
    if not finished:
        return row
    tail = t > END-1
    mid, late = (t > 5) & (t <= 10), t > 10
    swing1, swing2 = np.ptp(vl[mid]), np.ptp(vl[late])
    decaying = swing2 < 0.02 or swing2 < 0.9*swing1
    settled = np.ptp(freq[tail]) < 0.1 and np.ptp(vl[tail]) < 0.02
    angle = wave["angle"].max()
    low = t[post & (wave["v_ehv_min"] < 0.80)]
    # Unity tap, no shunt. Reverse triangle inequality on the 200 MVA
    # transformer base gives a lower bound even without saved voltage angles.
    current_floor = np.abs(wave["v_bess_terminal"] - vr) / np.hypot(0.002, 0.10)
    row.update(bess_current_lower_bound_pu=current_floor.max(),
               t_current_bound=t[current_floor.argmax()])
    row.update(f_nadir=freq.min(), f_peak=freq.max(), f_final=freq[-1],
               t_nadir=t[freq.argmin()], rocof_hz_s=np.diff(np.interp([start, start+0.5], t, freq))[0]/0.5,
               max_angle_deg=angle, v_campus_min=vl[post].min(), v_campus_end=vl[-1],
               v_re_min=vr[post].min(), v_re_end=vr[-1], v_re_fault_min=vr[during].min(),
               v_re_post_peak=vr[post].max(), v_system_min_end=wave["v_ehv_min"][-1],
               t_all_above_0p8=low[-1]-clear if len(low) else 0.0,
               first_swing_ok=bool(angle < 180), settled=bool(settled),
               v_swing_5_10=swing1, v_swing_10_15=swing2, decaying=bool(decaying),
               stable=bool(angle < 180 and (settled or decaying)))
    return row


if __name__ == "__main__":
    main()
