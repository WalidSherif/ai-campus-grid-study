"""Fast frequency model for the reserve rule: one common frequency, every governor modeled separately.

The full network simulation (dynamics.py) takes minutes per event. This model keeps the swing equation of the whole
system and the TGOV1 governor of every responsive plant, with its own droop, limits and time constants, and leaves out
the network and the voltages. The planner uses it to size the reserve in all 24 blocks. The selected plan is then
checked with the full simulation, which decides. Errors against the full simulation are saved in results/reserve.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from ..core.grid import *
from . import dynamics as dy

F0 = 60.0
T1, T2 = 0.4, 2.0           # governor and turbine lead time constants, as in dynamics.build


@dataclass
class Fleet:
    """Synchronous plants in service, one entry per bus, as dynamics.build groups them."""
    bus: np.ndarray
    fuel: np.ndarray
    p: np.ndarray           # MW
    pmax: np.ndarray        # MW
    sn: np.ndarray          # MVA
    gov: np.ndarray         # True where a governor responds

    @property
    def inertia(self): return np.array([dy.MACH[f]["M"] for f in self.fuel]) * self.sn       # MWs per pu frequency

    @property
    def room(self): return np.where(self.gov, (self.pmax - self.p).clip(0), 0.0)


def fleet(c, r=None, gov=None):
    """Read the plants from a solved case. `gov` fixes the responsive buses (default: the rule in dynamics)."""
    on, fuel, b = c.gen[:, GSTAT] > 0, np.array(c.fuel), c.gen[:, GBUS].astype(int)
    buses, kinds = dy.machine_buses(c)
    gov = dy.governors(c) if gov is None else gov
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    add = lambda col: np.array([c.gen[on & (b == x), col].sum() for x in buses])
    p, pmax, sn = add(PG), add(PMAX), add(MBASE)
    if r is not None: p[buses == ref] = r.Pg_slack
    return Fleet(buses, kinds, p, np.maximum(pmax, p), sn, np.isin(buses, list(gov)))


def trip(f: Fleet, lost_mw, lost_bus=None, bess=None, tend=60.0, h=0.01, load_damping=0.0):
    """Frequency after a loss of generation at one bus or at several. bess = dict(mw, droop, p0): a battery with a droop in pu.

    Returns time, frequency in Hz and the response in MW of thermal plants, hydro plants and the battery."""
    keep = np.ones(len(f.bus), bool) if lost_bus is None else ~np.isin(f.bus, lost_bus)
    H = f.inertia[keep].sum()
    g = keep & f.gov
    sn, p0 = f.sn[g], f.p[g]
    R = np.array([dy.MACH[k]["R"] for k in f.fuel[g]]); T3 = np.array([dy.MACH[k]["T3"] for k in f.fuel[g]])
    hydro = f.fuel[g] == "hydro"
    x0 = p0 / sn; vmax = np.maximum(f.pmax[g], p0 * 1.0001) / sn
    valve, lag, w = x0.copy(), x0.copy(), 0.0
    n = int(round(tend / h)); out = np.zeros((n + 1, 4)); batt = 0.0; tb = 0.05
    out[0, 0] = F0

    def slope(valve, lag, w, batt):
        want = x0 - w / R
        dv = (want - valve) / T1
        dv = np.where((valve >= vmax) & (dv > 0) | (valve <= 0) & (dv < 0), 0.0, dv)
        dl = (valve - lag) / T3
        pm = lag + T2 / T3 * (valve - lag)
        extra = (pm - x0) * sn
        target = 0.0
        if bess: target = np.clip(-w / bess["droop"], -1, 1) * bess["mw"]; target = np.clip(target + bess.get("p0", 0.0), -bess["mw"], bess["mw"]) - bess.get("p0", 0.0)
        db = (target - batt) / tb
        dw = (extra.sum() + batt - lost_mw - load_damping * w) / H
        return dv, dl, dw, db, extra

    for k in range(n):
        a = slope(valve, lag, w, batt)
        v1, l1 = np.clip(valve + h * a[0], 0, vmax), lag + h * a[1]
        b = slope(v1, l1, w + h * a[2], batt + h * a[3])
        valve = np.clip(valve + h / 2 * (a[0] + b[0]), 0, vmax); lag = lag + h / 2 * (a[1] + b[1])
        w += h / 2 * (a[2] + b[2]); batt += h / 2 * (a[3] + b[3])
        extra = ((lag + T2 / T3 * (valve - lag)) - x0) * sn
        out[k + 1] = F0 * (1 + w), extra[~hydro].sum(), extra[hydro].sum(), batt
    return np.arange(n + 1) * h, out[:, 0], out[:, 1], out[:, 2], out[:, 3]


def nadir(*a, **k):
    t, f, *_ = trip(*a, **k)
    i = int(f.argmin())
    return float(f[i]), float(t[i]), float(f[-1])
