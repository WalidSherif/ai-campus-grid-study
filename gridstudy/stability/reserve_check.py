"""Check the reserve-constrained dispatch with AC power flow and the full network simulation.

    python -m gridstudy.stability.reserve_check

The planner and the frequency model decide the dispatch. This stage rebuilds it as an AC case, keeps the scheduled
reserve untouched while losses are balanced, and trips the plants that set the requirement in ANDES. A plan counts as
secure only if the full simulation stays above 59.3 Hz.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.acpf import solve
from ..core.grid import BKV, BS, GSTAT, PD, PG, PMAX, PMIN, RESULTS
from ..core.security import balanced, redispatch
from ..planning import reserve as rs
from ..planning.stage_optimize import planner
from ..steady_state.validate import blocks, plan_case, vset_fix
from . import dynamics as dy
from . import frequency as fq
from .stage_dynamics import split_project

PLAN = RESULTS / "reserve"
OUT = RESULTS / "reserve_check"


def campus_intake():
    """Power the revised campus draws at the connection point with its losses and capacitor banks, MW and Mvar."""
    t = pd.read_csv(RESULTS / "standby_options" / "revised_intake.csv")
    row = t[(t.layout == "after") & t.method.str.contains("four detuned banks")].iloc[0]
    return float(row.p_mw), float(row.q_mvar)


def secured_case(p, tag, l, r, t, *, upgrades=None, statcom=None, bess=None, folder=PLAN, reference=None):
    """AC case of one block with the committed units in service and their reserve kept while losses are settled.

    reference: the case without the project. The plan starts from its capacitor switching and changes it only for a voltage limit."""
    with np.load(folder / f"plan_{tag}_{l}_{r}.npz") as saved:
        z = dict(saved)
    c = plan_case(p, tag, l, r, t, upgrades, statcom, bess, idle_off=True, dispatch_dir=folder)
    units, live = z["gens"][z["units"]], z["commit"][:, t] > 0.5
    if (c.gen[units[live], GSTAT] <= 0).any():
        raise ValueError("A unit that holds reserve is out of service")
    c.gen[units[~live], GSTAT] = 0
    moved = float((z["dispatch"][z["units"], t][live] - c.gen[units[live], PG]).sum())
    c.gen[units[live], PG] = z["dispatch"][z["units"], t][live]
    limits = c.gen[units][:, [PMAX, PMIN]].copy()
    c.gen[units, PMAX] = c.gen[units, PMIN] = c.gen[units, PG]  # the balancing units are the ones without a governor
    extra = 0.0
    if l is not None:
        # The plan prices 300 MW. The revised campus adds its own losses. Its banks keep the reactive demand below the
        # 0.95 power factor of the plan, so the larger planned value stays in the case.
        extra = campus_intake()[0] - A.PROJECT["load_mw"]
        c.bus[l, PD] += extra
    left = redispatch(c, extra - moved)
    if left > 1:  # every running unit without a governor is at full output: start the smallest idle one that can deliver the rest
        idle = [g for g in z["gens"] if c.gen[g, GSTAT] <= 0 and g not in units and c.gen[g, PMIN] <= left <= c.gen[g, PMAX]]
        if idle:
            g = min(idle, key=lambda g: c.gen[g, PMAX])
            c.gen[g, [GSTAT, PG]] = 1, left
            left = 0.0
    if abs(left) > 1:
        raise ValueError(f"{left:.0f} MW of losses cannot be balanced without using the reserve")
    banks = c.bus[:, BS].copy()
    if reference is not None:
        n = len(reference.bus)
        c.bus[:n, BS] = np.where((reference.bus[:, BS] == 0) & (c.bus[:n, BS] > 0), 0.0, c.bus[:n, BS])
    f, caps = vset_fix(c)
    f = reclose(c, f, banks)
    c.gen[units[:, None], [PMAX, PMIN]] = limits
    return c, f, caps


def reclose(c, f, banks):
    """Close opened capacitor banks again, lowest voltage first, while a transmission bus is below 0.95 pu.

    `vset_fix` opens every bank near a high voltage at once and can go too far. `banks` holds the susceptances before that.
    A bank that would lift a bus above 1.05 pu stays open."""
    grid, barred = c.bus[:, BKV] > 60, np.zeros(len(c.bus), bool)
    low, high = A.VNORM
    while f.converged and (f.vm[grid] < low).any():
        found = np.flatnonzero((banks > 0) & (c.bus[:, BS] == 0) & ~barred)
        if not len(found):
            break
        b = found[f.vm[found].argmin()]
        c.bus[b, BS] = banks[b]
        g = solve(c, f.V, limits=f.limits)
        if not g.converged or g.vm[grid].max() > max(high, f.vm[grid].max()) + 1e-6:
            c.bus[b, BS], barred[b] = 0.0, True
        else:
            f = g
    return balanced(c, f.V) if f.converged else f


def losses(c, r, gov, n=2):
    """The plants whose loss, with their own reserve, is largest."""
    f = fq.fleet(c, r, gov)
    share = np.array([rs.droop_share(k) if g else 0.0 for k, g in zip(f.fuel, f.gov)])
    order = np.argsort(-(f.p + np.minimum(f.room, share * f.sn)))[:n]
    return [(int(f.bus[i]), float(f.p[i])) for i in order]


def network(c, r, gov, project, bess=None, events=(), pss=()):
    """ANDES model of a secured case. With the project, the plant and the battery sit behind their own transformers."""
    if project is None:
        return dy.build(c, r, events=events, gov=gov, pss=pss)
    c2, mw, campus = split_project(c, r, project)
    pr = dict(re_bus=project["re_poi"], re_mw=mw)
    if bess:
        pr.update(bess_rating=bess["mw"], bess_mw_out=bess.get("p0", 0.0))
    return dy.build(c2, r, mode="gfm" if bess else "none", project=pr, campus=campus, events=events, gov=gov, pss=pss)


def trip_job(j):
    name, block, bus, mw, tend, c, r, gov, project, bess, h = j
    ev = [("Toggle", dict(model="GENROU", dev=f"M{bus}", t=1.0))]
    ss, info = network(c, r, gov, project, bess, ev)
    t0 = time.time()
    ok = dy.run(ss, tend, h=h, every=4)  # 30 samples per second are enough for a frequency minimum
    ts = ss.dae.ts
    keep = np.array([b != bus for b, _, _ in info["sync"]])
    m = np.array([a * b for _, a, b in info["sync"]])
    f = 60 * ts.x[:, ss.GENROU.omega.a][:, keep] @ m[keep] / m[keep].sum()
    idx = list(ss.Bus.idx.v)
    v = ts.y[:, ss.Bus.v.a[[i for i, b in enumerate(idx) if b < 90000]]]
    key = f"{name}__{block}__{c.label(bus)}".replace(" ", "_").replace(",", "")
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT / "waves" / f"{key}.npz", t=ts.t, f=f, vmin=v.min(1), vmax=v.max(1))
    fast = fq.nadir(fq.fleet(c, r, gov), mw, bus, tend=tend - 1, bess=bess)
    return dict(case=name, block=block, lost=c.label(bus), lost_mw=mw, finished=bool(ok and ts.t[-1] > tend - 0.1), t_end=float(ts.t[-1]), nadir_hz=float(f.min()), t_nadir=float(ts.t[f.argmin()]),
                end_hz=float(f[-1]), fast_nadir_hz=fast[0], fast_end_hz=fast[2], model_error_hz=fast[0] - float(f.min()), vmin=float(v[-1].min()), vmax=float(v.max()),
                above_limit=bool(ok and f.min() >= rs.F_LIMIT), seconds=round(time.time() - t0))


def support():
    """Voltage support in service at every hour: the light-load package and the peak devices, Mvar by bus.

    The first design left the peak devices off at low load. The secured schedule commits other units there, and three
    outages then broke a voltage limit on both grids. The same devices prevent that when they stay in service."""
    from ..steady_state.peak_support import EXTRA
    from ..steady_state.voltage_support import DEVICES

    return {**DEVICES, **EXTRA}


def pair(p, t):
    """The two secured grids in one block, as solved AC cases."""
    from ..steady_state.integrated import selected

    s = selected()
    c0, r0, _ = secured_case(p, "reference", None, None, t, statcom=support())
    c1, r1, _ = secured_case(p, "F", s["l"], s["r"], t, statcom=support(), bess=s["bess_mw"] if s["bess_mw"] >= 1 else None, reference=c0)
    if s["bess_mw"] >= 1:
        raise NotImplementedError("The selected plan has a battery. Pass its set point and rating to trip_job.")
    return {"no project": (c0, r0), "Plan F": (c1, r1)}, s


def loss_job(j):
    """One of the largest losses of a block and grid in ANDES, rank 0 for the largest."""
    t, grid, rank, tend = j
    p = planner()
    both, s = pair(p, t)
    c, r = both[grid]
    if not r.converged:
        raise RuntimeError(f"No AC solution in block {t}, {grid}")
    gov = dy.governors(p.c)
    name = {v: k for k, v in blocks().items()}.get(t, f"block {t}")
    site = dict(load_poi=s["l"], re_poi=s["r"]) if grid == "Plan F" else None
    bus, mw = losses(c, r, gov, rank + 1)[rank]
    return dict(t=t, load_factor=float(p.prof.load.iloc[t]), **trip_job((grid, name, bus, mw, tend, c, r, gov, site, None, 1 / 120)))


def main(workers=5):
    """The two largest losses of all 24 blocks on both grids, for 60 s in the four named blocks and for 30 s in the others.

    Two losses, because the frequency model is too low for a plant whose loss also pulls down the voltage and with it the load
    around it. The second plant can then give the lower frequency in the full simulation. Every run has its own process,
    because a second long run in the same process took three times as long."""
    OUT.mkdir(parents=True, exist_ok=True)
    named = set(blocks().values())
    jobs = [(t, g, k, 60.0 if t in named else 30.0) for t in range(24) for g in ("no project", "Plan F") for k in (0, 1)]
    rows = []
    with ProcessPoolExecutor(workers, max_tasks_per_child=1) as ex:
        for x in ex.map(loss_job, jobs):
            rows.append(x)
            print({k: round(v, 3) if isinstance(v, float) else v for k, v in x.items()}, flush=True)
    save(rows)


def save(rows):
    t = pd.DataFrame(rows).sort_values(["t", "case", "lost_mw"], ascending=[True, True, False])
    t.to_csv(OUT / "trips.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(dict(
        limit_hz=rs.F_LIMIT, runs=len(t), finished=int(t.finished.sum()), above_limit=int(t.above_limit.sum()), lowest_hz={g: float(x.nadir_hz.min()) for g, x in t.groupby("case")},
        model_error_hz=dict(min=float(t.model_error_hz.min()), max=float(t.model_error_hz.max()), rms=float(np.sqrt((t.model_error_hz**2).mean())))), indent=1))


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
