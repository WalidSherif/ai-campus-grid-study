"""Stage 6b: small-signal (eigenvalue) and voltage-stability margin for plan F.

Eigenvalues: the ANDES state matrix of the whole grid at the operating point, for the same four project models as the
time-domain runs (grid alone, no battery, GFL battery, GFM battery). Machine and control data are TYPICAL (see dynamics).

For the voltage margin, raise load at the point of interconnection until the search ceiling or the first
failed Newton solve. Refine a failed interval to 10 MW. The last converged point is a numerical endpoint.
Voltage, branch and operating limits can bind earlier. Repeat with the most loaded local circuit open.
"""
from __future__ import annotations
import json, os, tempfile
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from ..core.grid import *
from ..core.grid import RESULTS, load_case
from ..core.acpf import solve
from ..planning.optimize import Planner
from ..core.security import redispatch
from ..planning.stage_baseline_plan import apply
from ..steady_state.validate import solved_pair, blocks
from .stage_dynamics import split_project, MODES
from . import dynamics as dy
from ..core import assumptions as A

OUT = RESULTS / "stability"


def plan_f():
    return json.loads((RESULTS / "validate" / "plan_F.json").read_text())


def operating_point(pl, f, block, with_project=True):
    """Use the AC comparison's capacitor settings for both sides of the study."""
    plan = dict(tag="F", l=f["load_poi"], r=f["re_poi"], upgrades=f["final_uprates"],
                statcom={int(k): v for k, v in f["statcom"].items()})
    base, before, _, design, after, _ = solved_pair(pl, blocks()[block], plan)
    if not (before.converged and after.converged):
        raise ValueError(f"Unsolved AC operating point for {block}")
    return (design, after) if with_project else (base, before)


# ---------------------------------------------------------------- eigenvalues
def eig_one(job):
    block, mode, f, c, r = job
    project = mode != "grid alone"
    camp = pr = None
    c2 = c
    if project:
        c2, re_mw, camp = split_project(c, r, f)
        pr = dict(re_bus=f["re_poi"], re_mw=re_mw)
        if mode in ("GFL battery", "GFM battery"): pr.update(bess_rating=200.0, bess_mw_out=0.0)
    ss, info = dy.build(c2, r, mode={"GFL battery": "gfl", "GFM battery": "gfm"}.get(mode, "none"), project=pr, campus=camp)
    cwd = os.getcwd(); os.chdir(tempfile.mkdtemp())
    try:
        if not ss.PFlow.run(): return dict(block=block, mode=mode, solved=False)
        ss.TDS.init()
        if not ss.TDS.initialized or not ss.dae.n:
            raise RuntimeError("Dynamic states did not initialize for eigenanalysis")
        # The study uses eigenvalues only. ANDES' full EIG.run also inverts
        # the eigenvector matrix for participation factors. Repeated zero
        # eigenvalues can make that separate, unused calculation ill-conditioned.
        ss.EIG.calc_As()
        mu, _ = ss.EIG.calc_eig()
        if not np.isfinite(mu).all():
            raise RuntimeError("Nonfinite eigenvalues in the stability screen")
    finally:
        os.chdir(cwd)
    hz = np.abs(mu.imag) / (2 * np.pi)
    zeta = -mu.real / np.maximum(np.abs(mu), 1e-12)
    osc = (hz > 0.05) & (hz < 3.0)                 # electromechanical and control range
    unstable = mu.real > 1e-3
    order = np.argsort(np.where(osc, zeta, np.inf))[:8]
    np.save(OUT / f"eig_{block.replace(' ', '_').replace(',', '')}__{mode.replace(' ', '_')}.npy", mu)
    return dict(block=block, mode=mode, solved=True, states=len(mu), unstable_modes=int(unstable.sum()),
                max_real=float(mu.real.max()), min_damping_pct=float(100 * zeta[osc].min()) if osc.any() else np.nan,
                modes_below_5pct=int((osc & (zeta < 0.05)).sum()), modes_below_3pct=int((osc & (zeta < 0.03)).sum()),
                least_damped=json.dumps([[round(float(hz[i]), 3), round(float(100 * zeta[i]), 2)] for i in order if osc[i]]))


# ---------------------------------------------------------------- PV curve
def nose(c0, r0, bus, step=250.0, cap=6000.0):
    """Extra MW at `bus` (at the campus power factor) the power flow can still carry; plus the PV points."""
    tanphi = np.tan(np.arccos(A.PROJECT["load_pf"]))

    def at(extra, V):
        c = c0.copy()
        c.bus[bus, PD] += extra; c.bus[bus, QD] += extra * tanphi
        redispatch(c, extra * 1.03)
        return solve(c, V)

    pts, V, lo, hi = [(0.0, float(r0.vm[bus]))], r0.V, 0.0, None
    x = step
    while x <= cap:
        r = at(x, V)
        if not r.converged: hi = x; break
        pts.append((x, float(r.vm[bus]))); V, lo = r.V, x
        x += step
    if hi is None: return lo, pts, "search ceiling reached"
    while hi - lo > 10:
        m = 0.5 * (lo + hi)
        r = at(m, V)
        if r.converged: lo, V = m, r.V; pts.append((m, float(r.vm[bus])))
        else: hi = m
    return lo, sorted(pts), "power flow limit"


def worst_line(c, r, bus):
    on = c.branch[:, BSTAT] > 0
    ks = np.flatnonzero(on & ((c.branch[:, F] == bus) | (c.branch[:, T] == bus)))
    return int(ks[np.argmax(np.abs(r.Sf[ks]))])


def pv_job(job):
    case, block, f, c, r = job
    bus = f["load_poi"]
    rows, curves = [], {}
    for cont in ("intact", "N-1"):
        cc, rr = c, r
        label = "intact grid"
        if cont == "N-1":
            k = worst_line(c, r, bus)
            cc = c.copy(); cc.branch[k, BSTAT] = 0
            rr = solve(cc, r.V)
            label = f"outage of {c.label(int(c.branch[k, F]))} - {c.label(int(c.branch[k, T]))}"
            if not rr.converged:
                rows.append(dict(case=case, block=block, contingency=label, v_poi=np.nan, margin_mw=0.0, limit="base case does not solve")); continue
        m, pts, lim = nose(cc, rr, bus)
        rows.append(dict(case=case, block=block, contingency=label, v_poi=float(rr.vm[bus]), margin_mw=m, limit=lim))
        curves[f"{case}|{block}|{cont}"] = np.array(pts)
    return rows, curves


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    f = plan_f()
    pl = Planner(apply(load_case()))
    ops = {(b, w): operating_point(pl, f, b, w) for b in ("system peak", "high renewables, low load") for w in (False, True)}

    jobs = [("without project" if not w else "plan F", b, f, *ops[(b, w)]) for (b, w) in ops]
    rows, curves = [], {}
    with ProcessPoolExecutor(4) as ex:
        for rr, cv in ex.map(pv_job, jobs):
            rows += rr; curves.update(cv)
    pv = pd.DataFrame(rows); pv.to_csv(OUT / "voltage_margin.csv", index=False)
    np.savez_compressed(OUT / "pv_curves.npz", **{k.replace(" ", "_").replace(",", ""): v for k, v in curves.items()})
    print(pv.round(3).to_string(), flush=True)

    ej = [(b, m, f, *ops[(b, m != "grid alone")]) for b in ("system peak", "high renewables, low load") for m in MODES]
    er = []
    with ProcessPoolExecutor(4) as ex:
        for row in ex.map(eig_one, ej):
            er.append(row); print({k: v for k, v in row.items() if k != "least_damped"}, flush=True)
    pd.DataFrame(er).to_csv(OUT / "eigenvalues.csv", index=False)


if __name__ == "__main__":
    main()
