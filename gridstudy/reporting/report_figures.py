"""Figures of the technical report, drawn from results/ only: one style, serif type, exact print size, no titles.

Colours: blue, orange and black for data, grey for context, dark red only for limits. Every series also has its own
line style, marker or label, so the figures can be read in greyscale. Each figure is saved as PDF and PNG.
"""
from __future__ import annotations
import sys
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ..core.assumptions import PROJECT
from ..core.grid import RESULTS, ROOT

RAW = ROOT / "docs" / "report" / "figures"
FIG = ROOT / "docs" / "report" / "latex" / "figures"

INK, MUTED, GRID, LIGHT = "#1f2933", "#7a8592", "#e3e7ec", "#cfd6de"
C1, C2, BAD = "#2f6db5", "#c8641b", "#a93226"
DASH, DOT, DASHDOT = (0, (5, 2)), (0, (1.2, 1.6)), (0, (6, 2, 1.2, 2))
W = 6.3                                             # text width of the report, inches
STYLE = {"font.family": "serif", "font.serif": ["STIXGeneral"], "mathtext.fontset": "stix", "font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
         "legend.fontsize": 8.5, "legend.frameon": False, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK, "axes.linewidth": .7,
         "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": .7, "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "figure.dpi": 200}


def rd(p, **kw): return pd.read_csv(RESULTS / p, **kw)
def new(h, n=1, **kw): return plt.subplots(1, n, figsize=(W, h), layout="constrained", **kw)
def tag(axes):
    for a, c in zip(np.ravel(axes), "abcdef"): a.set_title(f"({c})", loc="left", fontsize=9.5, fontweight="bold")
def save(fig, name): fig.savefig(FIG / f"{name}.pdf"); fig.savefig(FIG / f"{name}.png"); plt.close(fig)
def bus(n): return n.split(" ", 1)[1].rsplit(" ", 1)[0].title()          # '7095 WADSWORTH 0' -> 'Wadsworth'
def below(fig, a, n): fig.legend(*a.get_legend_handles_labels(), loc="outside lower center", ncol=n, columnspacing=1.4, handlelength=2.4)


def siting():
    fig, ax = new(2.7, 2)
    for a, f, size in ((ax[0], "siting/candidates_load.csv", PROJECT["load_mw"]), (ax[1], "siting/candidates_re.csv", PROJECT["pv_mw"] + PROJECT["wind_mw"])):
        t = rd(f).head(6); y = np.arange(len(t))[::-1]
        a.barh(y, t.dc_limit_mw.clip(upper=2500), color=LIGHT, label="DC screen"); a.barh(y, t.ac_hosting_mw, height=.42, color=C1, label="AC check")
        for pos, mw in zip(y, t.ac_hosting_mw):
            if mw <= 10: a.text(45, pos, f"{mw:.0f} MW", va="center", fontsize=8, color=INK)
        a.set_yticks(y, [f"{bus(n)}, {int(k)} kV" for n, k in zip(t.name, t.kv)]); a.axvline(size, color=C2, lw=1.4, ls="--", label="project size"); a.set_xlabel("N-1 hosting capacity (MW)"); a.grid(axis="y", visible=False)
    below(fig, ax[0], 3); tag(ax); save(fig, "siting")


def joint():
    d = rd("siting/joint_region.csv"); fig, a = plt.subplots(figsize=(4.8, 2.6), layout="constrained"); ok = d[d.secure]; no = d[~d.secure]
    a.scatter(ok.load_mw, ok.re_mw, s=30, color=C1, label="passes"); a.scatter(no.load_mw, no.re_mw, s=34, color=BAD, marker="x", label="overload after\nan outage")
    a.scatter([PROJECT["load_mw"]], [PROJECT["pv_mw"] + PROJECT["wind_mw"]], s=120, facecolor="none", edgecolor=INK, lw=1.4, label="project size")
    a.set_xticks(sorted(d.load_mw.unique())); a.set_yticks(sorted(d.re_mw.unique()))
    a.set_xlabel("campus load at Wadsworth (MW)"); a.set_ylabel("solar and wind at Paris 1 (MW)"); fig.legend(loc="outside right upper"); save(fig, "joint_region")


def voltage_range():
    after = rd("voltage_support/corrected.csv"); after = after[after.case == "F"].set_index("block"); before = rd("voltage_support/idle_off.csv").set_index("block")
    fig, a = plt.subplots(figsize=(5.2, 1.95), layout="constrained"); names, y = [], []
    for i, b in enumerate(before.index):
        for j, (r, c, m) in enumerate(((before.loc[b], C2, "o"), (after.loc[b], C1, "s"))):
            k = 3 - 2 * i - .8 * j; y.append(k); names.append(("High renewables, " if i == 0 else "Lightest load, ") + ("idle units off" if j == 0 else "with support"))
            a.plot([r.vmin, r.vmax], [k, k], color=c, marker=m, ms=4.5, lw=2.2)
            box = dict(facecolor="white", edgecolor="none", pad=.8); a.text(r.vmin - .006, k, f"{r.vmin:.3f}", ha="right", va="center", fontsize=8, bbox=box, zorder=4); a.text(r.vmax + .006, k, f"{r.vmax:.3f}", ha="left", va="center", fontsize=8, bbox=box, zorder=4)
    for v in (.95, 1.05): a.axvline(v, color=BAD, lw=1, ls=DASH, zorder=1)
    lo = min(before.vmin.min(), after.vmin.min()); hi = max(before.vmax.max(), after.vmax.max())
    a.set_yticks(y, names); a.set_xlim(lo - .04, hi + .04); a.set_ylim(-.4, 3.5); a.grid(axis="y", visible=False); a.set_xlabel("lowest and highest voltage, intact grid (pu)"); save(fig, "voltage_range")


def pv():
    z = np.load(RESULTS / "stability" / "pv_curves.npz"); fig, ax = new(2.3, 2, sharey=True, sharex=True)
    for k in z.files:
        case, blk, cont = k.split("|"); a = ax[0 if blk == "system_peak" else 1]; p = z[k]; proj = case == "plan_F"; ok = cont == "intact"
        a.plot((PROJECT["load_mw"] if proj else 0.0) + p[:, 0], p[:, 1], lw=1.4, ls=("-" if ok else "--") if proj else (DASHDOT if ok else DOT), color=C1 if proj else INK, label=("Plan F" if proj else "no project") + (", intact" if ok else ", one line out"))
    for a in ax: a.axvline(PROJECT["load_mw"], color=C2, lw=1, ls=":"); a.axhline(.90, color=BAD, lw=1, ls=DASH); a.set_xlabel("load at Wadsworth (MW)")
    ax[0].set_ylabel("voltage at Wadsworth (pu)"); below(fig, ax[0], 2); tag(ax); save(fig, "pv_curves")


def frequency():
    fig, ax = new(2.7, 2)
    for blk, a in (("system_peak", ax[0]), ("high_renewables_low_load", ax[1])):
        for mode, lab, c, ls in (("grid_alone", "no project", MUTED, "-"), ("no_battery", "no battery", C2, DASHDOT), ("GFL_battery", "GFL battery", C1, DASH), ("GFM_battery", "GFM battery", INK, "-")):
            f = RESULTS / "dynamics" / "waves" / f"{blk}__{mode}__largest_unit_trip.npz"; g = f.with_name(f.stem + "__60s.npz"); w = np.load(g if g.exists() else f); a.plot(w["t"], w["f"], color=c, lw=1.3, ls=ls, label=lab)
        a.set_xlabel("time (s)")
    ax[0].axhline(59.3, color=BAD, lw=1, ls=DASH); ax[0].text(60, 59.33, "59.3 Hz limit", fontsize=8, color=BAD, ha="right", va="bottom"); ax[0].set_ylabel("grid frequency (Hz)")
    below(fig, ax[0], 4); tag(ax); save(fig, "dynamics_frequency")


def replay_frequency():
    fig, a = plt.subplots(figsize=(5.4, 2.5), layout="constrained"); d = RESULTS / "dispatch_check" / "waves"
    for name, lab, c, ls in (("grid__as_planned", "no project", MUTED, "-"), ("project__as_planned", "with the project", C2, DASHDOT), ("project__reserve_spread", "project, same reserve spread", C1, DASH), ("project__reserve_spread_and_raised", "project, reserve raised and spread", INK, "-")):
        w = np.load(d / f"system_peak__{name}__largest_unit_trip.npz"); a.plot(w["t"], w["f"], color=c, lw=1.4, ls=ls, label=lab)
    a.axhline(59.3, color=BAD, lw=1, ls=DASH); a.text(60, 59.33, "59.3 Hz limit", fontsize=8, color=BAD, ha="right", va="bottom"); a.set_xlabel("time (s)"); a.set_ylabel("grid frequency (Hz)"); below(fig, a, 2); save(fig, "replay_frequency")


def emt():
    w = np.load(RESULTS / "emt" / "waves.npz"); fig, ax = new(2.4, 2, sharey=True)
    for a, m in zip(ax, (0, 1)):
        for s, c, ls in ((2.0, C2, DASH), (3.0, C1, "-")):
            i = int(np.flatnonzero((w["mode"] == m) & (w["scr"] == s))[0]); a.plot(w["t"] - .1, w["v"][:, i], color=c, lw=1.1, ls=ls, label=f"SCR {s:.0f}")
        a.set_xlim(-.1, 1.4); a.set_xlabel("time from the start of the dip (s)")
    ax[0].set_ylabel("voltage at the plant (pu)"); ax[1].legend(loc="lower right"); tag(ax); save(fig, "emt")


def emt_check():
    q = rd("emt/matlab/comparison_min_scr.csv"); q = q[q.control == "GFL"].sort_values(["pll_hz", "xr"]); M, P = RESULTS / "emt" / "matlab", RESULTS / "emt" / "pscad"
    fig, ax = plt.subplots(2, 2, figsize=(W, 4.8), layout="constrained"); ax = ax.ravel(); y = np.arange(len(q))[::-1]
    v = q[["min_stable_scr_python", "min_stable_scr_matlab", "min_stable_scr_pscad"]].to_numpy(); ax[0].hlines(y, v.min(1), v.max(1), color=MUTED, lw=.9, zorder=1)
    for x, dy, c, m, lab in ((v[:, 0], 0, INK, "o", "Python"), (v[:, 1], .17, C2, "D", "MATLAB"), (v[:, 2], -.17, C1, "s", "PSCAD")): ax[0].scatter(x, y + dy, s=30, color=c, marker=m, edgecolor="white", lw=.7, zorder=3, label=lab)
    ax[0].set_yticks(y, [f"{int(h)} Hz, {int(x)}" for h, x in zip(q.pll_hz, q.xr)]); ax[0].set_ylabel("PLL bandwidth, grid X/R"); ax[0].set_xlabel("lowest stable SCR, grid-following"); ax[0].set_xlim(2.4, 3.3)
    cols = ["t"] + [f"gfl_scr{k}" for k in (3, 5, 10)] + [f"gfm_scr{k}" for k in (2, 3, 5, 10, 20)]
    wm = {k: pd.read_csv(M / f"wave_event1_pwm{k}.csv", names=cols) for k in (0, 1)}; wp = {0: pd.read_csv(P / "wave_dip.csv"), 1: pd.read_csv(P / "wave_pwm.csv")}
    for a, k, col, lim in ((ax[1], 0, "gfl_scr3", (-20, 260)), (ax[2], 0, "gfm_scr20", (-100, 4000)), (ax[3], 1, "gfm_scr5", (-20, 260))):
        a.plot(1000 * (wm[k].t - 1.9), wm[k][col], color=C2, lw=1.7); a.plot(1000 * (wp[k].t - 1.9), wp[k][col + "_event1"], color=C1, lw=1.0, ls=(0, (4, 2)))
        a.set_xlim(*lim); a.set_ylim(0, 1.35); a.set_xlabel("time from the start of the dip (ms)"); a.set_ylabel("plant voltage (pu)")
    below(fig, ax[0], 3); tag(ax); save(fig, "emt_check")


def campus():
    fa = rd("campus/faults.csv"); d = rd("pf/harmonics/comparison.csv"); fig, ax = new(2.9, 2); mx = fa[fa.case == "maximum"]; y = np.arange(len(mx))[::-1]
    ax[0].barh(y, mx.breaker_ka, color=LIGHT, label="breaker rating"); ax[0].barh(y, mx.ik3_ka, height=.42, color=C1, label="fault current")
    ax[0].set_yticks(y, [b.replace(" kV ", " kV\n").replace(" V ", " V\n") for b in mx.bus]); ax[0].set_xlabel("three-phase fault current (kA)"); ax[0].grid(axis="y", visible=False)
    y = np.arange(len(d))[::-1]; ax[1].scatter(d.python_tdd_hv, y + .15, s=34, color=INK, edgecolor="white", lw=.8, zorder=3, label="Python"); ax[1].scatter(d.pf_tdd_hv, y - .15, s=30, color=C2, marker="D", edgecolor="white", lw=.8, zorder=3, label="PowerFactory"); ax[1].set_ylim(-.6, len(d) - .4); ax[1].axvline(d.tdd_limit.iloc[0], color=BAD, lw=1.1, ls=DASH, label="2.5 % limit")
    nm = lambda o: "none" if o.startswith("no") else ("plain" if "plain" in o else "detuned")
    ax[1].set_yticks(y, [f"{nm(o)},\n{s}" for o, s in zip(d.option, d.spectrum)], fontsize=8); ax[1].set_xlim(0, 12); ax[1].set_xlabel("current distortion at 500 kV (%)")
    for a in ax: a.legend(loc="upper center", bbox_to_anchor=(.36, -.2), ncol=3, fontsize=8, columnspacing=.8, handletextpad=.4, handlelength=1.6)
    tag(ax); save(fig, "campus")


def crosscheck():
    d = rd("psse/ninebus_three_tools.csv"); fig, ax = new(2.55, 2, sharey=True)
    for a, tool, model in zip(ax, ("psse", "powerfactory"), ("fixed_power", "winding")):
        t = rd(f"fault_benchmark/andes_{model}_3cycle.csv")
        a.plot(d.t, d["G2 andes"], color=INK, lw=1, ls=DOT, label="ANDES, first comparison"); a.plot(d.t, d[f"G2 {tool}"], color=C1, lw=2.4, label="vendor program"); a.plot(t.t, t["G2 angle"] - t["G2 angle"].iloc[0], color=C2, lw=1.4, ls=(0, (4, 2.2)), label="ANDES, matched")
        a.set_xlim(0, 3); a.set_xlabel("time from the start of the fault (s)")
    ax[0].set_ylabel("angle change, G2 against G1 (degrees)"); below(fig, ax[0], 3); tag(ax); save(fig, "rms_crosscheck")


def fault_recovery():
    with np.load(RESULTS / "rms_recovery/retry_fine.npz") as z: t, poi, bat = z["t"], z["vr"], z["v_bess_terminal"]
    fig, (a, b) = new(2.6, 2); clr = 1.083; a.axvspan(1, clr, color="#ebeff3", zorder=0); a.text(1.0415, 1.5, "fault", ha="center", fontsize=8)
    for y, c, ls, n in ((poi, C1, "-", "connection point"), (bat, C2, DASH, "battery terminal")):
        a.plot(t, y, color=c, ls=ls, lw=1.3, label=n); x = (t - clr) * 1000; b.plot(x, y, color=c, ls=ls, lw=1.5); k = int(np.argmax(y)); b.plot(x[k], y[k], "o", ms=4, color=c)
        b.text(34.5, 1.585 if y is bat else 1.515, f"{n} peak {y[k]:.3f} pu", fontsize=8, ha="right")
    a.set(xlim=(.96, 1.30), ylim=(0, 1.7), ylabel="voltage (pu)", xlabel="simulation time (s)"); b.set(xlim=(0, 35), ylim=(1.0, 1.65), xlabel="time after clearing (ms)")
    below(fig, a, 2); tag((a, b)); save(fig, "fault_recovery")


def agreement():
    lf, f, g = rd("pf/plan_F/comparison_loadflow_n1.csv"), rd("pf/plan_F/comparison_faults.csv"), rd("psse/comparison_grid.csv"); e, h = rd("etap/comparison_loadflow.csv"), rd("pf/harmonics/comparison.csv")
    z, s = f[f.quantity.str.contains("Z1")], f[f.quantity == "line-to-ground current"]; sc = lambda k: rd(f"etap/comparison_SC_{k}.csv").filter(regex="^diff_").abs().max().max()
    rows = [(f"PSS/E: voltage, {g.buses.min()} buses", 100 * g.max_dv_pu.max(), "pp"), (f"ETAP: voltage, {len(e)} buses", (e.etap_pct - e.python_pct).abs().max(), "pp"), (f"PowerFactory: loading, {lf.outages.sum()} outages", lf.n1_max_dloading_pct.max(), "pp"),
            (f"PowerFactory: voltage, {lf.buses.min():,} buses", 100 * lf.max_dv_pu.max(), "pp"), (f"PowerFactory: fault impedance, {z.buses.min():,} buses", z.max_pct.max(), "%"), ("ETAP: arc-flash energy, 2002 edition", rd("etap/comparison_arc_flash.csv").diff_2002_pct.abs().max(), "%"),
            ("ETAP: campus faults, ANSI", sc("ANSI"), "%"), ("ETAP: campus faults, IEC", sc("IEC_Max"), "%"), ("PowerFactory: current distortion", (100 * (h.pf_tdd_hv / h.python_tdd_hv_const_r - 1)).abs().max(), "%"), (f"PowerFactory: ground faults, {s.buses.min():,} buses", s.max_pct.max(), "%")]
    t = pd.DataFrame(rows, columns=["check", "d", "unit"]).sort_values("d"); y = np.arange(len(t))[::-1]; fig, a = plt.subplots(figsize=(W, 2.8), layout="constrained"); a.hlines(y, 1e-6, t.d, color=LIGHT, lw=2, zorder=1)
    for u, c, m, lab in (("pp", C1, "o", "percentage points"), ("%", C2, "D", "percent")): k = (t.unit == u).to_numpy(); a.scatter(t.d[k], y[k], s=34, color=c, marker=m, zorder=3, label=lab)
    for yy, r in zip(y, t.itertuples()): a.text(r.d * 1.7, yy, np.format_float_positional(r.d, precision=2, fractional=False, trim="-"), va="center", fontsize=8.5)
    a.set_xscale("log"); a.set_xlim(1e-6, 1e2); a.set_yticks(y, t.check); a.grid(axis="y", visible=False); a.set_xlabel("largest difference"); a.legend(loc="lower left", bbox_to_anchor=(.62, .72)); save(fig, "agreement")


def etap():
    """The one-line as drawn in ETAP, with names added: ETAP's import hides its own labels."""
    im = plt.imread(RAW / "etap_oneline_raw.jpg")[20:560, 90:1400].copy(); im[im.min(2) > 215] = 255; fig = plt.figure(figsize=(W, W * im.shape[0] / im.shape[1])); a = fig.add_axes([0, 0, 1, 1]); a.imshow(im); a.axis("off")
    for x, y, t in ((640, 62, "500 kV Wadsworth"), (205, 160, "34.5 kV A1"), (485, 160, "34.5 kV A2"), (765, 160, "34.5 kV B1"), (1045, 160, "34.5 kV B2"), (70, 326, "13.8 kV"), (64, 508, "480 V")): a.text(x, y, t, fontsize=8, color=INK, ha="left", va="center")
    save(fig, "etap_oneline")


def fixes():
    D = RESULTS / "stabilize" / "waves"; fig, ax = new(2.8, 2); S = (("as_planned", "as dispatched", MUTED, "-"), ("reserve_spread", "same reserve, spread", C2, DASHDOT), ("reserve_spread_and_raised", "spread and raised", C1, DASH), ("reserve_raised_and_stabilizers", "raised, with stabilizers", INK, "-"))
    for m, lab, c, ls in S: w = np.load(D / f"system_peak__project__{m}__largest_unit_trip.npz"); ax[0].plot(w["t"], w["f"], color=c, lw=1.3, ls=ls, label=lab)
    ax[0].axhline(59.3, color=BAD, lw=1, ls=DASH); ax[0].text(60, 59.27, "59.3 Hz limit", fontsize=8, color=BAD, ha="right", va="top"); ax[0].set_xlabel("time (s)"); ax[0].set_ylabel("grid frequency (Hz)")
    for m, _, c, ls in (S[0], S[3]): w = np.load(D / f"system_peak__project__{m}__fault_at_campus_POI.npz"); x = w["t"] - 1.083; k = x >= 0; ax[1].plot(x[k], w["v"][k], color=c, lw=1.2, ls=ls)
    ax[1].set_xlabel("time after fault clearing (s)"); ax[1].set_ylabel("voltage at the campus (pu)"); below(fig, ax[0], 4); tag(ax); save(fig, "dynamics_fixes")


def swings():
    d = rd("ai_load/swing_response.csv"); d = d[d.block == "system peak"]; t = rd("ai_load/swing_time.csv"); fig, ax = new(2.8, 2)
    for n, lab, c, ls in (("none", "without stabilizers", C2, "-"), ("200 MVA and above", "with stabilizers", INK, DASH)):
        g = d[d.stabilizers == n]; ax[0].plot(g.hz, g.tie_mw_per_mw, color=c, lw=1.4, ls=ls, label=lab)
        r = t[(t.stabilizers == n) & (t["shape"] == "square")].iloc[0]; w = np.load(RESULTS / "ai_load" / "waves" / f"swing__system_peak__{n}__{r.hz:.3f}__square.npz".replace(" ", "_")); ax[1].plot(w["t"], w["tie"] - w["tie"][0], color=c, lw=.8)
    ax[0].axhline(1, color=MUTED, lw=.9, ls=DOT); ax[0].set_xscale("log"); ax[0].set_xticks([.05, .1, .2, .5, 1, 2, 3], ["0.05", "0.1", "0.2", "0.5", "1", "2", "3"]); ax[0].minorticks_off(); ax[0].set_ylim(0); ax[0].set_xlabel("frequency of the campus swing (Hz)"); ax[0].set_ylabel("tie-line swing (MW per MW)")
    ax[1].set_xlabel("time (s)"); ax[1].set_ylabel("change of tie-line power (MW)"); below(fig, ax[0], 2); tag(ax); save(fig, "ai_swings")


def ride_through():
    D = RESULTS / "ai_load" / "waves"; fig, ax = new(2.8, 2)
    for m, lab, c, ls in (("returns__campus", "returns", C1, "-"), ("counts_dips__campus", "leaves at the third dip", C2, DASHDOT), ("leaves__campus", "leaves at the first dip", MUTED, DASH), ("leaves__area", "whole area leaves", INK, "-")):
        w = np.load(D / f"system_peak__{m}.npz")
        if "area" not in m: ax[0].plot(w["t"], w["p"], color=c, lw=1.4, ls=ls)
        ax[1].plot(w["t"], w["f"], color=c, lw=1.2, ls=ls, label=lab)
    ax[0].set_xlabel("time (s)"); ax[0].set_ylabel("campus demand (MW)"); ax[1].set_xlabel("time (s)"); ax[1].set_ylabel("grid frequency (Hz)"); below(fig, ax[1], 4); tag(ax); save(fig, "ai_ride_through")


ALL = (siting, joint, voltage_range, pv, frequency, replay_frequency, fault_recovery, fixes, swings, ride_through, emt, emt_check, campus, crosscheck, agreement, etap)


def main():
    plt.rcdefaults(); plt.rcParams.update(STYLE)     # gridstudy.reporting.figures sets its own style when it is imported
    from .final_figures import FIGURES                # imported here because that module uses the helpers above
    FIG.mkdir(parents=True, exist_ok=True); bad = 0; todo = ALL + FIGURES
    for f in todo:
        try: f()
        except Exception as e: bad += 1; print(f"{f.__name__}: {type(e).__name__}: {e}")
    print(len(todo) - bad, "figures drawn,", bad, "failed")
    return bad


if __name__ == "__main__":
    sys.exit(main())
