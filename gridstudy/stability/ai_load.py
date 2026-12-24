"""Stage 6d: what an AI data center does to the grid that an ordinary load does not.

Ride-through: a data center moves to its own supply when the voltage dips. It can come back at once, stay away, or leave after counting several dips.
Power swings: training jobs move the whole site's power up and down about once a second or slower, close to the natural swing frequencies of the grid.

Published: NERC Incident Review (January 2025): dip times, 1,500 MW lost, "three disturbances in one minute" counting scheme.
           Choukse et al. (2025), Krajacic et al. (2026): swing frequency 0.05 to 3 Hz, square waves from 50 or less to 100 % of rated power.
ASSUMED:   transfer below 0.90 pu, return after 0.5 s of healthy voltage with a 1 s ramp.
           A new dip is counted only after 0.2 s of healthy voltage, so one dip that flickers around the threshold counts once.
"""
from __future__ import annotations
import sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS
from .stage_dynamics import prepare, split_project, events
from .stabilize import pss_buses, PEAK, LIGHT
from ..core import assumptions as A, smallsignal as sm
from . import dynamics as dy

OUT = RESULTS / "ai_load"
V_TRANSFER, T_HEALTHY, T_RAMP, T_REARM = 0.90, 0.5, 1.0, 0.2
COUNT, WINDOW = 3, 60.0                       # NERC: typically three disturbances in one minute
DIPS = [(0.0, 0.042), (0.532, 0.066), (15.860, 0.058)]   # NERC table 1, first three of six dips
AREA_LOSS = 1500.0                            # MW, NERC
HZ = np.unique(np.round(np.r_[np.arange(0.05, 0.4, 0.025), np.arange(0.4, 1.2, 0.01), np.arange(0.52, 0.62, 0.002), np.arange(1.2, 3.01, 0.05)], 3))
SWING = 0.5                                   # peak-to-peak swing as a share of campus power, 50 to 100 % (Krajacic et al.)


class Site:
    """Campus load as a share of its rated power, driven by its own voltage."""
    def __init__(self, behaviour):
        self.b, self.away, self.count, self.last_low, self.out, self.since, self.back = behaviour, False, [], -9.0, False, None, None

    def step(self, t, v):
        if self.b == "stays connected": return 1.0
        low = v < V_TRANSFER
        if low: self.out, self.back = True, None
        if low and t - self.last_low > T_REARM:
            self.count = [x for x in self.count if t - x < WINDOW] + [t]
            if self.b == "leaves" or (self.b == "counts dips" and len(self.count) >= COUNT): self.away = True
        if low: self.last_low = t
        if self.out:
            self.since = None if low else (self.since if self.since is not None else t)
            if not self.away and self.since is not None and t - self.since >= T_HEALTHY: self.out, self.back, self.since = False, t, None
            return 0.0
        return 1.0 if self.back is None else min(1.0, (t - self.back) / T_RAMP)


def near(c, bus, mw):
    """Loads closest to a bus, by number of lines, that add up to about mw."""
    b = c.branch[c.branch[:, BSTAT] > 0]; f, t = b[:, F].astype(int), b[:, T].astype(int)
    seen, ring, out, tot = {bus}, {bus}, [], 0.0
    while tot < mw:
        nxt = (set(t[np.isin(f, list(ring))].tolist()) | set(f[np.isin(t, list(ring))].tolist())) - seen
        if not nxt: break
        for i in sorted(nxt):
            if c.bus[i, PD] > 0 and tot < mw: out.append(int(i)); tot += c.bus[i, PD]
        seen |= nxt; ring = nxt
    return out, tot


def scaler(ss, idx):
    """Function that sets the demand of some loads to a share of their starting value."""
    u = [list(ss.PQ.idx.v).index(i) for i in idx]
    base = {}
    def put(share):
        if not base: base.update(r=ss.PQ.Req.v[u].copy(), x=ss.PQ.Xeq.v[u].copy())
        ss.PQ.Req.v[u] = share * base["r"]; ss.PQ.Xeq.v[u] = share * base["x"]
    return put


def ride_job(j):
    block, behaviour, others, tend, f, c, r = j
    c2, re_mw, camp = split_project(c, r, f)
    k = events("fault at campus POI", c, r, f, True)[0][1][1]["dev"]
    ev = []
    dips = DIPS if behaviour == "counts dips" else [(0.0, 0.083)]
    for n, (a, d) in enumerate(dips):
        if n: ev.append(("Toggle", dict(model="Line", dev=k, t=1 + a)))         # recloses onto the fault
        ev += [("Fault", dict(bus=int(f["load_poi"]), tf=1 + a, tc=1 + a + d, xf=5e-3, rf=0.0)), ("Toggle", dict(model="Line", dev=k, t=1 + a + d))]
    ss, info = dy.build(c2, r, project=dict(re_bus=f["re_poi"], re_mw=re_mw), campus=camp, events=ev, gov=f.get("gov"), pss=f.get("pss", ()))
    loads, extra = near(c2, f["load_poi"], others) if others else ([], 0.0)
    put, site = scaler(ss, ["CAMPUS"] + [f"D{i}" for i in loads]), Site(behaviour)
    va = ss.Bus.v.a[list(ss.Bus.idx.v).index(f["load_poi"])]
    share = []
    def hook(t, s):
        x = site.step(float(t), float(s.dae.y[va])) if t > 0 else 1.0
        put(x); share.append((float(t), x))
    ok = dy.run(ss, tend, hook=hook)
    ts = ss.dae.ts; t = ts.t; M = np.array([m * s for _, s, m in info["sync"]])
    fr = 60 * ts.x[:, ss.GENROU.omega.a] @ M / M.sum()
    idx = list(ss.Bus.idx.v); V = ts.y[:, ss.Bus.v.a]; hv = [i for i, b in enumerate(idx) if b < 90000 and c.bus[int(b), BKV] > 60]
    near_ = [idx.index(b) for b in {int(x) for e in c.branch if e[BSTAT] > 0 and f["load_poi"] in (int(e[F]), int(e[T])) for x in (e[F], e[T])}]
    last = 1 + dips[-1][0] + dips[-1][1]; post = t > last + 0.05
    s = np.array(share); p = 300 * np.interp(t, s[:, 0], s[:, 1])
    key = f"{block}__{behaviour}__{'area' if others else 'campus'}".replace(" ", "_").replace(",", "")
    np.savez_compressed(OUT / "waves" / f"{key}.npz", t=t[::2], f=fr[::2], v=V[::2, idx.index(f["load_poi"])], p=p[::2])
    v0 = V[0]
    return dict(block=block, behaviour=behaviour, load_lost_mw=(300 + extra) if behaviour != "stays connected" else 0.0, finished=bool(ok and t[-1] > tend - 0.1), v_dip=float(V[:, idx.index(f["load_poi"])].min()),
                f_peak=float(fr.max()), f_min=float(fr.min()), f_end=float(fr[-1]), v_campus_before=float(v0[idx.index(f["load_poi"])]), v_campus_peak=float(V[post][:, idx.index(f["load_poi"])].max()), v_campus_end=float(V[-1, idx.index(f["load_poi"])]),
                v_near_peak=float(V[post][:, near_].max()), v_grid_peak=float(V[post][:, hv].max()), v_grid_before=float(v0[hv].max()), share_end=float(s[-1, 1]), away=site.away, dips=len(site.count),
                v_swing_last_5s=float(np.ptp(V[t > t[-1] - 5][:, idx.index(f["load_poi"])])))


def flows(ss, z, n):
    """Change of active power into every line (MW per 100 MW at the campus), from the change of voltage magnitude and angle."""
    L = ss.Line; i1, i2 = L.a1.a, L.a2.a; j1, j2 = L.v1.a, L.v2.a; y = ss.dae.y
    tap, ph = L.tap.v, L.phi.v; y12 = L.u.v / (L.r.v + 1j * L.x.v)
    v1, v2, d = y[j1], y[j2], y[i1] - y[i2] - ph
    g, b = y12.real, y12.imag
    dpd = -v1 * v2 / tap * (-g * np.sin(d) + b * np.cos(d))
    dp1 = 2 * v1 * g / tap ** 2 - v2 / tap * (g * np.cos(d) + b * np.sin(d))
    dp2 = -v1 / tap * (g * np.cos(d) + b * np.sin(d))
    return 100 * (dpd * (z[:, n + i1] - z[:, n + i2]) + dp1 * z[:, n + j1] + dp2 * z[:, n + j2])


def ties(ss, c, bus):
    """+1 or -1 for every line that joins the campus's area to the rest of the grid, by direction; 0 for the others."""
    area = c.bus[:, AREA].astype(int); i1, i2 = np.array(ss.Line.bus1.v), np.array(ss.Line.bus2.v); ok = (i1 < 90000) & (i2 < 90000)
    a1, a2 = (np.where(ok, area[np.where(ok, i, 0).astype(int)], 0) for i in (i1, i2)); home = area[bus]
    return np.where(ok & (a1 == home) & (a2 != home), 1.0, 0.0) - np.where(ok & (a2 == home) & (a1 != home), 1.0, 0.0), ok, i1, i2


def tie_power(ss, y, sign):
    """Active power leaving the campus's area over all its tie lines at each time step, MW."""
    k = np.flatnonzero(sign); L = ss.Line; tap = L.tap.v[k]; g = 1 / (L.r.v[k] + 1j * L.x.v[k])
    v1, v2, d = y[:, L.v1.a[k]], y[:, L.v2.a[k]], y[:, L.a1.a[k]] - y[:, L.a2.a[k]] - L.phi.v[k]
    return 100 * ((v1 ** 2 * g.real / tap ** 2 - v1 * v2 / tap * (g.real * np.cos(d) + g.imag * np.sin(d))) @ sign[k])


def swing_system(f, c, r, pss):
    c2, re_mw, camp = split_project(c, r, f)
    return dy.build(c2, r, project=dict(re_bus=f["re_poi"], re_mw=re_mw), campus=camp, pss=pss, gov=f.get("gov"))


def freq_job(j):
    """Answer of the grid to 1 MW of campus swing at each frequency."""
    block, name, pss, f, c, r = j
    ss, info = swing_system(f, c, r, pss); sm.init(ss); J, E = sm.linear(ss); n = ss.dae.n
    k = list(ss.Bus.idx.v).index(f["load_poi"]); b = np.zeros(J.shape[0]); b[n + ss.Bus.a.a[k]] = -1.0     # 100 MW less taken from the campus bus
    z = sm.response(J, E, b, HZ)
    w = np.abs(60 * z[:, ss.GENROU.omega.a]) / 100
    P = np.abs(flows(ss, z, n)) / 100
    sign, ok, i1, i2 = ties(ss, c, f["load_poi"]); tie = np.abs(flows(ss, z, n) @ sign) / 100
    top = w.argmax(1); gb = np.array(ss.GENROU.bus.v)
    far = [i for i in range(P.shape[1]) if ok[i] and f["load_poi"] not in (i1[i], i2[i])]
    return pd.DataFrame(dict(block=block, stabilizers=name, hz=HZ, mhz_per_mw=1000 * w.max(1), at=[c.label(int(gb[i])) for i in top], volt_pct_per_mw=100 * np.abs(z[:, n + ss.Bus.v.a[k]]) / 100, tie_mw_per_mw=tie, line_mw_per_mw=P[:, far].max(1)))


def time_job(j):
    """The same swing in the full nonlinear simulation: a sine for comparison with the linear result, or a square wave as a training job makes."""
    block, name, pss, hz, shape, tend, f, c, r = j
    ss, info = swing_system(f, c, r, pss); put = scaler(ss, ["CAMPUS"]); t0 = time.time()
    def hook(t, s):
        if t <= 1: return
        x = np.sin(2 * np.pi * hz * (t - 1)); x = np.sign(x) if shape == "square" else x
        put(1 - SWING / 2 + SWING / 2 * x)
    ok = dy.run(ss, tend, hook=hook)
    ts = ss.dae.ts; t = ts.t; W = 60 * ts.x[:, ss.GENROU.omega.a]; late = t > t[-1] - 2 / hz
    M = np.array([m * s for _, s, m in info["sync"]]); rel = W[late] - W[late].mean(0)
    amp = np.ptp(rel, axis=0) / 2; i = int(amp.argmax()); k = list(ss.Bus.idx.v).index(f["load_poi"]); v = ts.y[:, ss.Bus.v.a[k]]
    tie = tie_power(ss, ts.y, ties(ss, c, f["load_poi"])[0])
    np.savez_compressed(OUT / "waves" / f"swing__{block}__{name}__{hz:.3f}__{shape}.npz".replace(" ", "_").replace(",", ""), t=t[::4], f=W[::4, i], v=v[::4], tie=tie[::4])
    return dict(block=block, stabilizers=name, hz=hz, shape=shape, swing_mw=300 * SWING, finished=bool(ok and t[-1] > tend - 0.1), t_end=float(t[-1]), amp_mhz=1000 * float(amp[i]), at=c.label(int(ss.GENROU.bus.v[i])), tie_amp_mw=float(np.ptp(tie[late])) / 2, tie_mw=float(tie[0]), v_pp_pct=100 * float(np.ptp(v[late])), seconds=round(time.time() - t0))


def main():
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    f, cases = prepare(); R, H = [], []
    for b in (PEAK, LIGHT):
        c, r = cases[(b, True)]
        R += [(b, k, 0.0, 20.0, f, c, r) for k in ("stays connected", "returns", "leaves")] + [(b, "leaves", AREA_LOSS - 300, 20.0, f, c, r), (b, "counts dips", 0.0, 25.0, f, c, r)]
        H += [(b, "none", set(), f, c, r), (b, "200 MVA and above", pss_buses(c), f, c, r)]
    with ProcessPoolExecutor(6) as ex:
        h = [ex.submit(freq_job, j) for j in H]
        a = [ex.submit(ride_job, j) for j in R]
        d = pd.concat([x.result() for x in h], ignore_index=True); d.to_csv(OUT / "swing_response.csv", index=False)
        g = d.loc[d.groupby(["block", "stabilizers"]).tie_mw_per_mw.idxmax()]; print(g.round(4).to_string(), flush=True)
        worst = float(g[(g.block == PEAK) & (g.stabilizers == "none")].hz.iloc[0]); c, r = cases[(PEAK, True)]; fix = ("200 MVA and above", pss_buses(c))
        T = [(PEAK, "none", set(), worst, "sine", 60.0), (PEAK, "none", set(), worst, "square", 60.0), (PEAK, "none", set(), 0.2, "sine", 40.0), (PEAK, *fix, worst, "sine", 40.0), (PEAK, *fix, worst, "square", 40.0)]
        b = [ex.submit(time_job, (*x, f, c, r)) for x in T]
        w = pd.DataFrame([x.result() for x in a]); w.to_csv(OUT / "ride_through.csv", index=False); print(w.round(4).to_string(), flush=True)
        s = pd.DataFrame([x.result() for x in b]); s.to_csv(OUT / "swing_time.csv", index=False); print(s.round(4).to_string(), flush=True)


if __name__ == "__main__":
    main()
