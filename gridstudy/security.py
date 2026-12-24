"""N-1 security: every single branch outage solved in AC, compared with the pre-project grid."""
from __future__ import annotations
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")         # inherited by workers; avoids 12 x 16 threads
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from .grid import *
from .grid import Case
from .acpf import solve, components
from . import assumptions as A


def dispatchable(c: Case):
    online = c.gen[:, GSTAT] > 0
    return online & np.isin(np.array(c.fuel), A.DISPATCHABLE) if c.fuel else online


def redispatch(c: Case, mw: float) -> float:
    """Raise (mw > 0) or lower balancing units pro rata to headroom. Returns MW not covered."""
    g, d = c.gen, dispatchable(c)
    room = np.where(d, g[:, PMAX] - g[:, PG] if mw > 0 else g[:, PG] - g[:, PMIN], 0).clip(0)
    if room.sum() <= 0:
        return mw
    use = min(abs(mw), room.sum())
    g[:, PG] += np.sign(mw) * room * use / room.sum()
    return float(np.sign(mw) * (abs(mw) - use))


def balanced(c: Case, V0=None, rounds=3):
    """Solve and share the loss change so the reference unit stays at its scheduled output."""
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    r = solve(c, V0)
    for _ in range(rounds):
        if not r.converged:
            break
        at_ref = (c.gen[:, GBUS] == ref) & (c.gen[:, GSTAT] > 0)
        extra = r.Pg_slack - c.gen[at_ref, PG].sum()
        if abs(extra) < 1:
            break
        redispatch(c, extra)
        r = solve(c, r.V, limits=r.limits)
    return r


def violations(c: Case, r, vlim, bus_ok=None):
    ld, vm = r.loading(c), r.vm
    trans = c.bus[:, BKV] > 60                 # voltage criteria apply to transmission buses
    over = np.flatnonzero(ld > A.LOADMAX)
    low = np.flatnonzero(trans & (vm < vlim[0] - 1e-6))
    high = np.flatnonzero(trans & (vm > vlim[1] + 1e-6))
    return ([("thermal", int(k), float(ld[k])) for k in over] + [("low V", int(i), float(vm[i])) for i in low]
            + [("high V", int(i), float(vm[i])) for i in high])


_POOL = None


def _pool():
    """One shared pool: starting Windows processes costs more than the outages themselves."""
    global _POOL
    if _POOL is None:
        _POOL = ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 4))
    return _POOL


def _chunk(job):
    c, V, lim, ks = job
    return [outage(c, V, int(k), lim) for k in ks]


def slack_excess(c, r):
    """MW and Mvar outside the aggregate capability of the live reference bus."""
    bus = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    g = c.gen[(c.gen[:, GSTAT] > 0) & (c.gen[:, GBUS] == bus)]
    return (
        max(0.0, r.Pg_slack - g[:, PMAX].sum(), g[:, PMIN].sum() - r.Pg_slack),
        max(0.0, r.Qg[bus] - g[:, QMAX].sum(), g[:, QMIN].sum() - r.Qg[bus]),
    )


def _reference_candidates(c):
    """Online voltage-controlling units capable of balancing a separated grid."""
    g = c.gen
    bus = g[:, GBUS].astype(int)
    return np.flatnonzero(dispatchable(c) & (g[:, PMAX] > 0) & (c.bus[bus, BTYPE] == 2))


def _replacement_flow(c, V, limits):
    """Select a feasible angle reference after the original machine has separated.

    Try active balancing units in descending order of bidirectional MW reserve.
    A generator at a reactive limit cannot regulate the new reference voltage.
    Recheck actual P and Q after solution rather than assuming nameplate capacity
    is usable. A rejected trial must never modify the next candidate's dispatch.
    """
    g = c.gen
    bus = g[:, GBUS].astype(int)
    candidates = _reference_candidates(c)
    if not len(candidates):
        raise ValueError("No online balancing generator on the main island")
    margin = np.minimum(g[:, PMAX] - g[:, PG], g[:, PG] - g[:, PMIN])
    if limits is not None:
        margin[(limits[0] | limits[1])[bus]] = -np.inf
    tried = set()
    for k in candidates[np.argsort(-margin[candidates], kind="stable")]:
        b = int(bus[k])
        if b in tried:
            continue
        tried.add(b)
        trial = c.copy()
        trial.bus[b, BTYPE] = 3
        r = solve(trial, V, tol=1e-6, limits=limits)
        if not r.converged:
            r = solve(trial)
        if r.converged and slack_excess(trial, r)[0] > 1e-3:
            r = balanced(trial, r.V, rounds=6)
        if r.converged and max(slack_excess(trial, r)) <= 1e-3:
            return trial, r
    r.converged, r.status = False, "diverged"
    return trial, r


def outage_flow(c0, V, k, limits=None, *, main_island=True):
    """Solve the island carrying the most demand, even if the slack has separated."""
    c = c0.copy()
    c.branch[k, BSTAT] = 0
    comp = components(c)
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    main = comp[ref]
    if main_island and comp.min() != comp.max():
        demand = np.bincount(comp, weights=c.bus[:, PD])
        if demand[main] < demand.max():
            # A severed radial load without a balancing generator cannot be
            # energized merely by assigning an angle reference on its side.
            buses = c.gen[_reference_candidates(c), GBUS].astype(int)
            eligible = np.r_[main, comp[buses]]
            main = eligible[demand[eligible].argmax()]
    live = comp == main
    lost_g = 0.0
    if not live.all():
        g_dead = (c.gen[:, GSTAT] > 0) & ~live[c.gen[:, GBUS].astype(int)]
        lost_g = float(c.gen[g_dead, PG].sum())
        c.gen[g_dead, GSTAT] = 0
        redispatch(c, lost_g - float(c.bus[~live, PD].sum()))
    start = np.where(np.isfinite(V), V, 1.0)
    if not live[ref]:
        c.bus[ref, BTYPE] = 2
        c, r = _replacement_flow(c, start, limits)
        return c, r, lost_g
    r = solve(c, start, tol=1e-6, limits=limits)
    if not r.converged:
        r = solve(c)                           # retry from the stored start before calling it unresolved
    if not r.converged:
        r.status = "diverged"
    return c, r, lost_g


def outage(c0, V, k, limits=None):
    c, r, lost_g = outage_flow(c0, V, k, limits)
    return k, r.status, lost_g, r.lost_load, violations(c, r, A.VPOST) if r.converged else []


def n1(c: Case, base, outages=None, workers=None):
    """DataFrame of violations plus a per-outage status table."""
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0) if outages is None else np.asarray(outages)
    if len(ks) < 40 or workers == 1:
        res = _chunk((c, base.V, base.limits, ks))
    else:
        size = max(5, min(40, len(ks) // 24))
        res = [x for part in _pool().map(_chunk, [(c, base.V, base.limits, ks[i:i + size]) for i in range(0, len(ks), size)]) for x in part]
    stat = pd.DataFrame([(k, s, lg, ll, len(v)) for k, s, lg, ll, v in res],
                        columns=["outage", "status", "lost_gen_mw", "lost_load_mw", "n_viol"])
    viol = pd.DataFrame([(k, t, e, val) for k, _, _, _, v in res for t, e, val in v],
                        columns=["outage", "type", "element", "value"])
    return viol, stat


def _attribute_chunk(job):
    return incremental(*job)


def incremental(viol: pd.DataFrame, c0: Case, base0, project_mw: float, dv=0.005, cache=None, *, parallel=False):
    """Attribute violations by re-solving the same outages without the project.

    new        not violated before, and the project moved it materially
    worsened   violated before, and the project moved it materially further
    pre-existing / marginal   the project's effect is below SENS_CUT of its MW (thermal) or 0.005 pu
    """
    if parallel and cache is None and viol.outage.nunique() >= 80:
        # Keep all elements for each outage together. Only send rows to workers,
        # not a full branch/bus result cache for thousands of outages.
        groups = viol.reset_index(drop=True).groupby(viol.outage.to_numpy() % 48)
        parts = _pool().map(_attribute_chunk, ((g, c0, base0, project_mw, dv) for _, g in groups))
        return pd.concat(parts).sort_index().set_axis(viol.index)
    cache = {} if cache is None else cache
    before = []
    for k, typ, e in zip(viol.outage, viol.type, viol.element):
        k = int(k)
        if k not in cache:
            c, r, _ = outage_flow(c0, base0.V, k, base0.limits)
            cache[k] = (r.loading(c), r.vm) if r.converged else (np.full(len(c.branch), np.nan), np.full(len(c.bus), np.nan))
        before.append(cache[k][0 if typ == "thermal" else 1][int(e)])
    m = viol.assign(value_before=np.array(before, float))
    th = m.type == "thermal"
    rate = np.where(th, c0.branch[np.where(th, m.element, 0).astype(int), RATEA], 1.0)
    delta = (m.value - m.value_before) * np.where(m.type == "low V", -1, 1)
    tol = np.where(th, 100 * A.SENS_CUT * project_mw / rate, dv)
    was = np.where(th, m.value_before > A.LOADMAX, np.where(m.type == "low V", m.value_before < A.VPOST[0], m.value_before > A.VPOST[1]))
    material = ~(delta < tol)                      # an unresolved "before" counts as material
    m["origin"] = np.select([was & material, material, was], ["worsened", "new", "pre-existing"], "marginal")
    return m


def branch_label(c: Case, k: int) -> str:
    b = c.branch[k]
    f, t = int(b[F]), int(b[T])
    kind = "Transformer" if c.bus[f, BKV] != c.bus[t, BKV] or b[TAP] != 0 else "Line"
    return f"{kind} {c.label(f)} - {c.label(t)} ({c.bus[f, BKV]:g}/{c.bus[t, BKV]:g} kV, {b[RATEA]:.0f} MVA)"
