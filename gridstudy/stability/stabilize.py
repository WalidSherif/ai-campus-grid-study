"""Stage 6c: correct the two weaknesses the dynamic study found in the grid itself.

Damping:   stabilizers on the large synchronous units (dynamics.PSS), and how many units it takes.
Frequency: spare capacity spread evenly over the units that respond, instead of left where the cheapest dispatch puts it.
           Two levels: the room those units already have ("spread"), and more, by letting the other units run full ("spread and raised").

Both are measures of the grid operator, not of the project. Machine data are TYPICAL, so sizes are indicative.
"""
from __future__ import annotations
import json, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS
from ..core.security import balanced
from .stage_dynamics import prepare, split_project, events
from . import dynamics as dy
from ..core import smallsignal as sm

OUT = RESULTS / "stabilize"
PEAK, LIGHT = "system peak", "high renewables, low load"
PSS_MVA = 200.0                 # units at least this large get a stabilizer


def pss_buses(c, mva=PSS_MVA, area=None):
    b, _ = dy.machine_buses(c)
    on = c.gen[:, GSTAT] > 0
    size = np.bincount(c.gen[on, GBUS].astype(int), c.gen[on, MBASE], len(c.bus))
    return {int(x) for x in b if size[x] >= mva and (area is None or int(c.bus[x, AREA]) == area)}


def overloads(c, r):
    """Lines and transformers above their normal rating."""
    k = (c.branch[:, BSTAT] > 0) & (c.branch[:, RATEA] > 0)
    s = np.maximum(np.abs(r.Sf), np.abs(r.St))[k]
    return int((s > 1.0005 * c.branch[k, RATEA]).sum())


def spread_reserve(c, r, raised=True):
    """Same total generation, but the room on the responsive units is the same share of every unit's rating.

    If raised, the other units first run at full output, and the responsive units give up as much as they take over."""
    c0 = c; c = c.copy(); g = c.gen; b = g[:, GBUS].astype(int); on = g[:, GSTAT] > 0
    mach = np.isin(np.array(c.fuel), list(dy.MACH)) & on
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    fuel = np.array(c.fuel); water = fuel == "hydro"          # hydro keeps its schedule: its water is limited, so its room cannot be traded
    gov = mach & np.isin(b, list(dy.governors(c))) & (b != ref) & ~water
    rest = mach & ~gov & ~water & (fuel != "nuclear") & (b != ref)
    before = (g[gov, PMAX] - g[gov, PG]).clip(0)
    shift = (g[rest, PMAX] - g[rest, PG]).clip(0) * raised
    g[rest, PG] += shift
    room = before.sum() + shift.sum()
    share = room / g[gov, PMAX].sum()
    g[gov, PG] = (1 - share) * g[gov, PMAX]
    r2 = balanced(c, r.V)
    if not r2.converged: raise RuntimeError("the redistributed dispatch does not solve")
    after = (g[gov, PMAX] - g[gov, PG]).clip(0)
    price = (c.gencost[:, 5] + c.gencost[:, 4] * g[:, PMAX]) * on          # the fuel price of each unit used by the optimizer
    extra = float(price @ (g[:, PG] - c0.gen[:, PG]) + price[g[:, GBUS] == ref].mean() * (r2.Pg_slack - r.Pg_slack))
    return c, r2, dict(responsive_units=int(gov.sum()), hydro_room_mw=float((g[water & on, PMAX] - g[water & on, PG]).sum()), room_before_mw=float(before.sum()), units_with_room_before=int((before > 0.05 * g[gov, PMAX]).sum()), room_after_mw=float(after.sum()),
                       share_of_rating=float(share), extra_fuel_usd_per_h=extra, overloads_before=overloads(c0, r), overloads_after=overloads(c, r2))


def system(c, r, f, project, pss=(), ev=()):
    if not project: return dy.build(c, r, pss=pss, events=ev, gov=f.get("gov"))
    c2, re_mw, camp = split_project(c, r, f)
    return dy.build(c2, r, project=dict(re_bus=f["re_poi"], re_mw=re_mw), campus=camp, pss=pss, events=ev, gov=f.get("gov"))


def damping_job(j):
    block, project, name, buses, f, c, r = j
    ss, _ = system(c, r, f, project, buses); sm.init(ss)
    lam, _ = sm.modes(*sm.linear(ss), hz=(0.4, 0.7, 1.0, 1.4, 2.0)); hz, z = sm.damping(lam); k = hz > 0.1; hz, z = hz[k], z[k]; i = int(z.argmin())
    return dict(block=block, project=project, stabilizers=name, units=len(buses), min_damping_pct=float(z[i]), at_hz=float(hz[i]), modes_below_5pct=int((z < 5).sum()),
                slowest_hz=float(hz[hz.argmin()]), slowest_damping_pct=float(z[hz.argmin()]))


def trip_job(j):
    block, project, name, kind, buses, tend, f, c, r = j
    ev = events(kind, c, r, f, project)
    ss, info = system(c, r, f, project, buses, ev[0])
    every = 4 if tend > 60 else 1                 # a long run fills the memory with 120 samples per second
    t0 = time.time(); ok = dy.run(ss, tend, every=every); t = ss.dae.ts.t
    out = [e[1]["dev"] for e in ev[0] if e[1].get("model") == "GENROU"]
    keep = np.array([f"M{b}" not in out for b, _, _ in info["sync"]]); M = np.array([m * s for _, s, m in info["sync"]])
    fr = 60 * ss.dae.ts.x[:, ss.GENROU.omega.a][:, keep] @ M[keep] / M[keep].sum()
    v = ss.dae.ts.y[:, ss.Bus.v.a[list(ss.Bus.idx.v).index(f["load_poi"])]]
    key = f"{block}__{'project' if project else 'grid'}__{name}__{kind}".replace(" ", "_").replace(",", "")
    np.savez_compressed(OUT / "waves" / f"{key}.npz", t=t[::4 // every], f=fr[::4 // every], v=v[::4 // every])
    late = (t > t[-1] - 5)
    return dict(block=block, project=project, measure=name, event=kind, detail=ev[1], finished=bool(ok and t[-1] > tend - 0.1), t_end=float(t[-1]), f_nadir=float(fr.min()), t_nadir=float(t[fr.argmin()]), f_end=float(fr[-1]),
                v_swing_last_5s=float(np.ptp(v[late])), seconds=round(time.time() - t0))


def cases():
    """Operating points, as planned and with the reserve spread."""
    f, base = prepare(); new, same, info = {}, {}, []
    for (b, p), (c, r) in base.items():
        if b == PEAK:
            for name, keep, up in (("reserve spread", same, False), ("reserve spread and raised", new, True)):
                c2, r2, d = spread_reserve(c, r, up); keep[(b, p)] = (c2, r2); info.append(dict(block=b, project=p, measure=name, **d))
    return f, base, same, new, info


def main():
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    f, base, same, new, info = cases()
    pd.DataFrame(info).to_csv(OUT / "reserve.csv", index=False); print(pd.DataFrame(info).round(3).to_string(), flush=True)
    home = lambda c: int(c.bus[f["load_poi"], AREA])
    D = []
    for (b, p), (c, r) in base.items():
        sets = [("none", set()), ("200 MVA and above", pss_buses(c))]
        if p: sets[1:1] = [("coast area only", pss_buses(c, area=home(c))), ("500 MVA and above", pss_buses(c, 500.0)), ("300 MVA and above", pss_buses(c, 300.0))]
        D += [(b, p, n, s, f, c, r) for n, s in sets]
    D += [(b, p, "200 MVA and above, reserve raised", pss_buses(c), f, c, r) for (b, p), (c, r) in new.items()]
    T = []
    for p in (False, True):
        c, r = base[(PEAK, p)]; n, q = new[(PEAK, p)]; m, u = same[(PEAK, p)]
        T += [(PEAK, p, "as planned", "largest unit trip", set(), 60.0, f, c, r), (PEAK, p, "reserve spread", "largest unit trip", set(), 60.0, f, m, u), (PEAK, p, "reserve spread and raised", "largest unit trip", set(), 60.0, f, n, q),
              (PEAK, p, "reserve raised and stabilizers", "largest unit trip", pss_buses(n), 60.0, f, n, q)]
    c, r = base[(PEAK, True)]; n, q = new[(PEAK, True)]
    T += [(PEAK, True, "as planned", "fault at campus POI", set(), 20.0, f, c, r), (PEAK, True, "reserve raised and stabilizers", "fault at campus POI", pss_buses(n), 20.0, f, n, q)]
    with ProcessPoolExecutor(6) as ex:
        a, b = [ex.submit(trip_job, j) for j in T], [ex.submit(damping_job, j) for j in D]
        d = pd.DataFrame([x.result() for x in b]); d.to_csv(OUT / "damping.csv", index=False); print(d.round(2).to_string(), flush=True)
        t = pd.DataFrame([x.result() for x in a]); t.to_csv(OUT / "trips.csv", index=False); print(t.drop(columns="detail").round(3).to_string(), flush=True)


if __name__ == "__main__":
    main()
