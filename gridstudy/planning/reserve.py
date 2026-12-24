"""Primary reserve rule for the planning model: what each plant can really deliver after a loss of generation.

Free capacity alone is not reserve. A plant counts only if its governor responds (the same plants as in dynamics.py),
only while committed, only up to its free capacity and only up to what its droop delivers at the frequency limit.
The rule covers the loss of any plant, with that plant's own reserve removed. Battery power counts only for a
grid-forming battery, up to its droop, its free power and its stored energy.
"""
from __future__ import annotations

import numpy as np

from ..core import assumptions as A
from ..core.grid import GBUS, GSTAT, MBASE, PG, PMAX, PMIN
from ..stability import dynamics as dy
from .optimize import Planner, Reserve

F_LIMIT = 59.3  # Hz, the first underfrequency load shedding step used as the screen in the dynamic study
BESS_DROOP = 0.02  # pu, the grid-forming battery setting used in dynamics.py
BESS_HOURS = 1.0  # stored energy behind each credited battery megawatt


def droop_share(fuel, f_limit=F_LIMIT):
    """Power a governor adds at the limit, as a share of the machine rating."""
    r = dy.MACH[fuel]["R"]
    return 0.0 if r is None else (60 - f_limit) / 60 / r


def hydro_credit(p: Planner, gov, f_limit=F_LIMIT):
    """MW per block from the hydro plants, which follow a fixed schedule of 45 % of rating times the load factor."""
    c, on, fuel = p.c, p.c.gen[:, GSTAT] > 0, np.array(p.c.fuel)
    out = np.zeros(len(p.prof))
    for g in np.flatnonzero(on & (fuel == "hydro") & np.isin(c.gen[:, GBUS].astype(int), list(gov))):
        room = c.gen[g, PMAX] * (1 - 0.45 * p.prof.load.values)
        out += np.minimum(room.clip(0), droop_share("hydro", f_limit) * c.gen[g, MBASE])
    return out


def nuclear_station(p: Planner):
    """The two largest nuclear units on separate buses of one station: both units at Wadsworth, 2,587 MW."""
    c = p.c
    at = [int(c.gen[g, GBUS]) for g in np.flatnonzero((c.gen[:, GSTAT] > 0) & (np.array(c.fuel) == "nuclear"))]
    name = lambda b: c.label(b).split(" ", 1)[1].rsplit(" ", 1)[0]
    out = {b: c.gen[(c.gen[:, GBUS].astype(int) == b) & (c.gen[:, GSTAT] > 0), PG].sum() for b in at}
    groups = {}
    for b in at:
        groups.setdefault(name(b), []).append(b)
    return max((tuple(g) for g in groups.values()), key=lambda g: sum(out[b] for b in g))


def rule(p: Planner, *, margin=1.0, f_limit=F_LIMIT, bess_droop=BESS_DROOP, commit=None, price=0.0, gov=None, station=False):
    """Build the `Reserve` rule for a planner. The loss to cover is everything connected to one generator bus.

    `gov` replaces the responsive plants and `station` covers both units of the largest nuclear station, for sensitivities."""
    c, fuel = p.c, np.array(p.c.fuel)
    gov = dy.governors(c) if gov is None else gov
    units = np.flatnonzero([b in gov for b in p.gb])
    g = p.disp[units]
    cap = np.array([droop_share(fuel[i], f_limit) * c.gen[i, MBASE] for i in g])
    on = c.gen[:, GSTAT] > 0
    fixed = on & (fuel == "nuclear")
    buses = c.gen[:, GBUS].astype(int)
    floor = max((c.gen[fixed & (buses == b), PG].sum() for b in set(buses[fixed])), default=0.0)
    both = nuclear_station(p) if station else ()
    if station:
        floor = float(c.gen[fixed & np.isin(buses, both), PG].sum())
    plants = [np.flatnonzero(p.gb == b) for b in np.unique(p.gb)]
    plants = tuple(k for k in plants if c.gen[p.disp[k], PMAX].sum() > floor)
    n = len(p.prof)
    return Reserve(
        units=units,
        cap=np.minimum(cap, c.gen[g, PMAX] - c.gen[g, PMIN]),
        pmin=c.gen[g, PMIN].copy(),
        no_load=c.gencost[g, 6].copy(),
        full_load=c.gencost[p.disp, 6] / c.gen[p.disp, PMAX],
        floor=np.full(n, floor),
        fixed=hydro_credit(p, gov, f_limit),
        plants=plants,
        margin=np.broadcast_to(np.asarray(margin, float), n).copy(),
        commit=commit,
        price=price,
        bess_share=min(1.0, (60 - f_limit) / 60 / bess_droop) if bess_droop else 0.0,
        bess_hours=BESS_HOURS,
        station=both,
    )


def held(p: Planner, rv: Reserve, dispatch, commit, bess_mw=None):
    """Reserve a schedule really holds per block, and the largest loss it must cover. Independent of the solver's own reserve variables."""
    full = p.c.gen[p.disp[rv.units], PMAX][:, None]
    out = dispatch[rv.units]
    r = np.minimum(full * commit - out, rv.cap[:, None] * commit).clip(0)
    total = r.sum(0) + rv.fixed + (0 if bess_mw is None else bess_mw)
    worst, short = rv.floor.copy(), total - rv.floor
    for k in rv.plants:
        loss = dispatch[k].sum(0)
        left = total - r[np.isin(rv.units, k)].sum(0)
        worst = np.maximum(worst, loss)
        short = np.minimum(short, left - loss)
    return {"reserve_mw": total, "largest_loss_mw": worst, "spare_mw": short, "unit_mw": r}


def schedule_fleet(p: Planner, t, dispatch, commit, rv: Reserve):
    """Synchronous plants in service in one block, for the frequency model. Uncommitted and idle units give no inertia."""
    from ..stability.frequency import Fleet

    c, fuel = p.c, np.array(p.c.fuel)
    on, pg = c.gen[:, GSTAT] > 0, c.gen[:, PG].copy()
    hydro = fuel == "hydro"
    pg[hydro] = 0.45 * c.gen[hydro, PMAX] * p.prof.load.iloc[t]
    pg[p.disp] = dispatch[:, t]
    live = on.copy()
    live[p.disp] = dispatch[:, t] >= 0.02 * c.gen[p.disp, PMAX]
    live[p.disp[rv.units]] = commit[:, t] > 0.5
    use = live & np.isin(fuel, [f for f in dy.MACH])
    buses, bus = np.unique(c.gen[use, GBUS].astype(int)), c.gen[:, GBUS].astype(int)
    add = lambda v: np.array([v[use & (bus == b)].sum() for b in buses])
    kinds = np.array([fuel[np.flatnonzero(use & (bus == b))[0]] for b in buses])
    responsive = set(c.gen[p.disp[rv.units], GBUS].astype(int)) | {b for b in dy.governors(c) if (fuel[bus == b] == "hydro").any()}
    return Fleet(buses, kinds, add(pg), np.maximum(add(c.gen[:, PMAX]), add(pg)), add(c.gen[:, MBASE]), np.isin(buses, list(responsive)))


def worst_nadir(p: Planner, t, dispatch, commit, rv: Reserve, bess=None, tend=60.0, losses=3):
    """Lowest frequency over the largest plant losses. Returns (Hz, time, end, bus, MW)."""
    from ..stability import frequency as fq

    f = schedule_fleet(p, t, dispatch, commit, rv)
    # A smaller plant can be the worst loss, because its own reserve goes with it. Rank by the two together.
    share = np.array([droop_share(k) if g else 0.0 for k, g in zip(f.fuel, f.gov)])
    rows = []
    for b in f.bus[np.argsort(-(f.p + np.minimum(f.room, share * f.sn)))][:losses]:
        b = int(b)
        mw = float(f.p[f.bus == b][0])
        if mw > 0:
            rows.append((*fq.nadir(f, mw, b, bess=bess, tend=tend), b, mw))
    if rv.station:
        mw = float(f.p[np.isin(f.bus, rv.station)].sum())
        rows.append((*fq.nadir(f, mw, rv.station, bess=bess, tend=tend), rv.station[0], mw))
    return min(rows)
