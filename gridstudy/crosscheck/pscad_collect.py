"""Judge the PSCAD runs with the same rules as gridstudy/crosscheck/matlab/run_emt.m and compare them with MATLAB."""
from pathlib import Path
import numpy as np, pandas as pd
from .pscad_run import OUT, MAT, SETS, parts

COLS = ["t", "v", "i", "p", "ipk"]
mm = lambda x, k: pd.Series(x).rolling(k, center=True, min_periods=1).mean().to_numpy()


def runs(folder, kind):
    return [r for n, c in enumerate(parts(kind), 1) for r in part(Path(folder) / f"{kind}{n}" / f"bess_{kind}.gf42", c, f"{kind}{n}")]


def paired_results(left, right, keys):
    """A missing or duplicated vendor case must never disappear in an inner join."""
    paired = left.merge(right, on=keys, how="outer", validate="one_to_one",
                        indicator=True, suffixes=("_pscad", "_matlab"))
    if paired.empty or not paired._merge.eq("both").all():
        raise ValueError(f"Unmatched PSCAD and MATLAB cases on {keys}")
    return paired.drop(columns="_merge")


def part(d, c, kind):
    f = [d / f"run_{k+1:04d}.csv" for k in range(len(c))]
    lost = [p.name for p in f if not p.exists()]
    if lost: raise SystemExit(f"{kind}: {len(lost)} runs missing, first {lost[0]}")
    g = pd.read_csv(d / "grid.csv", names=["run", "scr", "xr", "r", "l"]).drop_duplicates()     # the grid each run really had
    for k, a in enumerate(c):
        u = g[g.run == k + 1]
        if len(u) != 1 or abs(u.scr.iloc[0] - a[1]) > 1e-6 or abs(u.xr.iloc[0] - a[2]) > 1e-6: raise SystemExit(f"{kind} run {k + 1}: grid does not match bess.in")
    out = [(a, pd.read_csv(p, names=COLS)) for a, p in zip(c, f)]
    stop, _ = SETS[kind.rstrip("0123456789")]
    for _, r in out:
        if (r.empty or not np.isfinite(r.to_numpy()).all() or r.t.iloc[0] > 1.001
                or r.t.iloc[-1] < stop - 0.001 or not r.t.is_monotonic_increasing
                or not np.array_equal(r.t.to_numpy(), out[0][1].t.to_numpy())):
            raise SystemExit(f"{kind}: incomplete or inconsistent time series")
    return out


def collect(folder):
    OUT.mkdir(parents=True, exist_ok=True); rows = []
    for (m, s, xr, pll, *_), r in runs(folder, "scr"):
        b = (r.t > 2.1) & (r.t < 2.35); hp = r.v - mm(r.v, 500)
        rows.append((m, pll * (1 - m), xr, s, np.ptp(hp[b]), r.p[b].mean(), np.ptp(hp[b]) < .004 and abs(r.p[b].mean() - 1) < .05))
    a = pd.DataFrame(rows, columns=["gfm", "pll_hz", "xr", "scr", "ripple", "p", "stable"]); a.to_csv(OUT / "scr_runs.csv", index=False); lim = []
    for (h, xr), g in a.groupby(["pll_hz", "xr"]):
        g = g.sort_values("scr"); bad = g[~g.stable].scr.max(); ok = g[g.scr > bad] if bad == bad else g
        lim.append((h, xr, ok.scr.min() if len(ok) else np.nan, g.scr.min()))
    lim = pd.DataFrame(lim, columns=["pll_hz", "xr", "pscad_min_scr", "tested_down_to"])
    other = pd.read_csv(MAT / "min_scr.csv")[["pll_hz", "xr", "min_stable_scr"]]
    lim = paired_results(lim, other.rename(columns={"min_stable_scr": "matlab_min_scr"}), ["pll_hz", "xr"])
    lim.to_csv(OUT / "min_scr.csv", index=False)
    print(lim)
    D = []; t1, t2 = 1.9, 2.05
    for kind in ("dip", "pwm"):
        waves = {}
        for (m, s, xr, pll, pwm, ev, *_), r in runs(folder, kind):
            vs, ps = mm(r.v, 167), mm(r.p, 167); po = (r.t >= t2).to_numpy(); tp = r.t[po].to_numpy() - t2; f = (r.t >= t1 + .02) & (r.t < t2); l = (r.t > 5.85).to_numpy()
            last = lambda bad: 1000 * tp[min(np.flatnonzero(bad)[-1] + 1, len(tp) - 1)] if bad.any() else 0.0
            D.append((["three-phase dip to 0.3 pu", "phase a to ground at the source"][ev - 1], pwm, m, s, int(np.ptp(vs[l]) < .01 and abs(ps[l].mean() - 1) < .03), r.ipk[r.t > 1.8].max(), r.v[f].mean(), ps[po].min(), last(~(r.v[po].to_numpy() > .9)), last(~(np.abs(ps[po] - 1) < .05))))
            waves[f"{'gfm' if m else 'gfl'}_scr{s}_event{ev}"] = r.v
        w = pd.DataFrame(waves); w.insert(0, "t", r.t); w[(w.t > 1.8) & (w.t < 6)].round(5).to_csv(OUT / f"wave_{kind}.csv", index=False)
    D = pd.DataFrame(D, columns=["event", "switching", "gfm", "scr", "rides_through", "phase_i_peak", "v_fault", "p_min_after", "t_v90_ms", "t_p95_ms"])
    j = paired_results(D, pd.read_csv(MAT / "dips.csv"), ["event", "switching", "gfm", "scr"])
    j.to_csv(OUT / "comparison_dips.csv", index=False)
    print(j[["event", "switching", "gfm", "scr", "rides_through_pscad", "rides_through_matlab", "v_fault_pscad", "v_fault_matlab", "p_min_after_pscad", "p_min_after_matlab", "t_p95_ms_pscad", "t_p95_ms_matlab"]].round(3).to_string())
