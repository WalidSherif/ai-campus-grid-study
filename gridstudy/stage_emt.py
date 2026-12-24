"""Stage 7: converter ride-through and stability, grid-following versus grid-forming, matched rating and dispatch."""
import json
import numpy as np, pandas as pd
from .grid import RESULTS
from .emt import Setup, simulate, steady, eigen, metrics

OUT = RESULTS / "emt"
NAME = {0: "GFL", 1: "GFM"}


def grid(modes, scrs, xrs):
    m, s, x = np.meshgrid(modes, scrs, xrs, indexing="ij")
    return m.ravel().astype(float), s.ravel().astype(float), x.ravel().astype(float)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    m, s, x = grid([0, 1], [2, 3, 5, 10], [5, 10, 20])
    dip = lambda depth, ang=0.0: (lambda t: depth * np.exp(1j * np.deg2rad(ang)) if 0.1 <= t < 0.25 else 1 + 0j)
    rows = []
    for prio in (True, False):
        st = Setup(m, s, x, prio_q=prio); X, ok = steady(st); ev = eigen(st, X)
        for label, src in (("dip to 0.3 pu, 150 ms", dip(0.3)), ("dip to 0.5 pu with 30 deg jump, 150 ms", dip(0.5, -30))):
            t, y, _ = simulate(st, src, 2.5, dt=50e-6, x0=X, every=4)
            for k, r in enumerate(metrics(t, y, 0.1, 0.25, 1.0)):
                small = ev[k]["max_real"] < 1e-3
                rows.append(dict(control=NAME[int(m[k])], scr=s[k], xr=x[k], priority="Q" if prio else "P", event=label, equilibrium=bool(ok[k]), small_signal_stable=bool(small), osc_hz=ev[k]["freq"], damping=ev[k]["zeta"], **r))
            if prio and label.startswith("dip to 0.3"):
                keep = (x == 10)
                np.savez_compressed(OUT / "waves.npz", t=t, **{f"{c}": y[c][:, keep] for c in ("v", "i", "p", "q", "w", "iq")}, mode=m[keep], scr=s[keep])
    d = pd.DataFrame(rows); d["ride_through"] = d.small_signal_stable & d.stable
    d.to_csv(OUT / "cases.csv", index=False)
    print(d[(d.priority == "Q") & (d.xr == 10)].round(3).to_string())
    # lowest SCR that is small-signal stable, for several PLL speeds
    rr = []
    scr = np.round(np.arange(1.1, 6.01, 0.05), 2)
    for xr in (5, 10, 20):
        for mode, hz in ((0, 5.0), (0, 10.0), (0, 20.0), (1, 0.0)):
            st = Setup(np.full(len(scr), mode), scr, float(xr), pll_hz=hz or 10.0); X, ok = steady(st); e = eigen(st, X)
            good = ok & np.array([q["max_real"] < 1e-3 for q in e])
            bad = np.flatnonzero(~good)
            rr.append(dict(control=NAME[mode], pll_hz=hz, xr=xr, min_stable_scr=float(scr[bad[-1] + 1]) if len(bad) and bad[-1] + 1 < len(scr) else (float(scr[0]) if not len(bad) else np.nan), tested_down_to=float(scr[0])))
    pd.DataFrame(rr).to_csv(OUT / "min_scr.csv", index=False); print(pd.DataFrame(rr).to_string())
    # time-step check on the worst dynamic case set
    st = Setup(m, s, x); X, _ = steady(st); ref = None; chk = []
    for dt in (50e-6, 25e-6):
        t, y, _ = simulate(st, dip(0.3), 1.2, dt=dt, x0=X, every=int(round(200e-6 / dt)))
        M = pd.DataFrame(metrics(t, y, 0.1, 0.25, 1.0))
        chk.append(M)
    e = pd.DataFrame(eigen(st, X)); sel = (e.max_real < 1e-3).values
    dd = {c: float((chk[0][c][sel] - chk[1][c][sel]).abs().max()) for c in ("i_peak", "v_fault", "iq_fault", "v_peak_post")}
    print("step check", dd)
    # AI-load pulses: 0.4 pu of converter rating, 1 Hz pulses, beside a battery held at half output
    m2, s2, x2 = grid([0, 1], [2.5, 3, 5, 10], [10])
    st = Setup(m2, s2, x2, p0=0.5); X, ok = steady(st)
    def pulse(tt, ramp=0.02):            # 20 ms edges: server power supplies cannot step in zero time
        u = (tt - 0.2) % 1.0
        return 0.0 if tt < 0.2 else 0.4 * min(1.0, u / ramp, max(0.0, (0.5 + ramp - u) / ramp)) if u < 0.5 + ramp else 0.0
    t, y, _ = simulate(st, lambda _: 1 + 0j, 3.2, dt=50e-6, x0=X, load=pulse, every=4)
    w = t > 1.2
    pul = pd.DataFrame(dict(control=[NAME[int(a)] for a in m2], scr=s2, v_swing_pu=np.ptp(y["v"][w], axis=0), f_dev_hz=np.abs(y["w"][w] - 60).max(0), battery_p_swing_pu=np.ptp(y["p"][w], axis=0)))
    pul.to_csv(OUT / "pulses.csv", index=False); print(pul.round(4).to_string())
    (OUT / "summary.json").write_text(json.dumps(dict(step_check=dd, note="averaged converter, balanced, generic gains")))


if __name__ == "__main__":
    main()
