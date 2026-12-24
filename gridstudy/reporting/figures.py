"""Report figures, drawn from results/ only: one style, serif type, exact print size, no titles (the captions carry them).

Each figure is written as PDF (for LaTeX) and PNG (for the web and the README) to docs/report/figures.
"""
from __future__ import annotations
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from ..core.assumptions import PROJECT
from ..core.grid import RESULTS, ROOT

DOC = ROOT / "docs" / "report"
FIG = DOC / "figures"
INK, MUTED, GRID = "#1f2933", "#5b6673", "#e3e7ec"
C1, C2, C3, C4, BAD, PALE = "#2f6db5", "#d07a1f", "#1f2933", "#8a5cc2", "#c0392b", "#9aa5b1"
W = 6.3                                             # text width of the report, inches
plt.rcParams.update({"font.family": "serif", "font.serif": ["STIXGeneral"], "mathtext.fontset": "stix", "font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
                     "legend.fontsize": 8.5, "legend.frameon": False, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK, "axes.linewidth": .7,
                     "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": .7, "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "figure.dpi": 200})


def rd(p, **kw):
    f = RESULTS / p
    return pd.read_csv(f, **kw) if f.exists() else None


def new(h, n=1, **kw):
    return plt.subplots(1, n, figsize=(W, h), layout="constrained", **kw)


def tag(axes):
    for a, c in zip(np.ravel(axes), "abcdef"): a.set_title(f"({c})", loc="left", fontsize=9.5, fontweight="bold")


def save(fig, name):
    fig.savefig(FIG / f"{name}.pdf"); fig.savefig(FIG / f"{name}.png"); plt.close(fig)


def bus(n):
    """'7095 WADSWORTH 0' -> 'Wadsworth'"""
    return n.split(" ", 1)[1].rsplit(" ", 1)[0].title()


def dumbbell(a, y, sets):
    """Several results per row joined by a line: how far apart the tools are. sets = [(values, label, colour, marker)]"""
    v = np.array([s[0] for s in sets], float); a.hlines(y, np.nanmin(v, 0), np.nanmax(v, 0), color=MUTED, lw=.9, zorder=2)
    for x, lab, col, m in sets: a.scatter(x, y, s=34, color=col, marker=m, edgecolor="white", lw=.8, zorder=3, label=lab)


def siting():
    fig, ax = new(2.7, 2)
    for a, f, size in ((ax[0], "siting/candidates_load.csv", PROJECT["load_mw"]),
                       (ax[1], "siting/candidates_re.csv", PROJECT["pv_mw"] + PROJECT["wind_mw"])):
        t = rd(f).head(6); y = np.arange(len(t))[::-1]
        a.barh(y, t.dc_limit_mw.clip(upper=2500), color="#cfd6de", label="DC screen"); a.barh(y, t.ac_hosting_mw, height=.42, color=C1, label="AC check")
        for pos, mw in zip(y, t.ac_hosting_mw):
            if mw <= 10:
                a.text(45, pos, f"{mw:.0f} MW", va="center", fontsize=8, color=INK)
        a.set_yticks(y, [f"{bus(n)}, {int(k)} kV" for n, k in zip(t.name, t.kv)]); a.axvline(size, color=C2, lw=1.4, ls="--", label="project size"); a.set_xlabel("N-1 hosting screen (MW)"); a.grid(axis="y", visible=False)
    h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=3); tag(ax); save(fig, "siting")


def joint():
    d = rd("siting/joint_region.csv"); fig, a = plt.subplots(figsize=(4.6, 2.7), layout="constrained"); ok = d[d.secure]; no = d[~d.secure]
    a.scatter(ok.load_mw, ok.re_mw, s=28, color=C1, label="passes screen"); a.scatter(no.load_mw, no.re_mw, s=30, color=BAD, marker="x", label="N-1 overload")
    a.scatter([PROJECT["load_mw"]], [PROJECT["pv_mw"] + PROJECT["wind_mw"]], s=110, facecolor="none", edgecolor=INK, lw=1.4, label="project size")
    a.set_xticks(sorted(d.load_mw.unique()))
    a.set_yticks(sorted(d.re_mw.unique()))
    a.set_xlabel("campus load at Wadsworth (MW)"); a.set_ylabel("renewables at Paris 1 (MW)"); fig.legend(loc="outside right upper"); save(fig, "joint_region")


def campus_transfer():
    """Show where the load goes after losing A1, and check high-side MVA."""
    data = rd("campus/transformer_outages.csv")
    labels = ["Paired feeds", "Cross-fed, local", "Cross-fed, coordinated"]
    order = ["paired", "cross-fed, local transfer only", "cross-fed, coordinated"]
    d = data[data.main_out == "A1"].set_index("layout").loc[order]
    if not np.allclose(d[["A2_mw", "B1_mw", "B2_mw"]].sum(axis=1), PROJECT["load_mw"]):
        raise ValueError("Missing load in the A1 transformer outage")
    fig, (a,b) = new(1.95, 2, width_ratios=(1.15, 1))
    y = np.arange(len(d))[::-1]
    left = np.zeros(len(d))
    for name, color in zip(["A2", "B1", "B2"], [C1, "#79519b", C3]):
        amounts = d[f"{name}_mw"].to_numpy()
        a.barh(y, amounts, left=left, height=.60, color=color)
        for i, x, mw in zip(y, left, amounts):
            a.text(x+mw/2, i, f"{name}  {mw:.0f}", ha="center", va="center",
                   fontsize=8, fontweight="bold", color="white")
        left += amounts
    a.set(yticks=y, yticklabels=labels, xlim=(0,300), xticks=[0,100,200,300],
          xlabel="Demand carried by each surviving main (MW)")
    b.barh(y, d.main_pct, height=.60, color=[BAD, C2, C1])
    for i, value in zip(y, d.main_pct):
        b.text(5, i, f"{value:.1f}%", ha="left", va="center",
               color="white", fontweight="bold")
    b.axvline(100, color=INK, lw=1, ls="--")
    b.set(xlim=(0,155), xticks=[0,50,100,150], yticks=[],
          xlabel="Maximum transformer loading (%)")
    for axis in (a,b):
        axis.grid(axis="y", visible=False)
        axis.tick_params(axis="y", length=0)
        axis.spines["left"].set_visible(False)
    a.set_title("Load transfer after loss of A1", loc="left", fontsize=10, fontweight="bold")
    b.set_title("AC loading including losses", loc="left", fontsize=10, fontweight="bold")
    save(fig, "campus_transfer")


def alternatives():
    a = rd("optimize/alternatives.csv"); a = a[a.tag != "reference"]; b = a.sort_values("net_cost").groupby("tag").head(1).sort_values("tag"); fig, x = plt.subplots(figsize=(5.2, 2.6), layout="constrained")
    p = np.zeros(len(b)); n = np.zeros(len(b)); k = np.arange(len(b))
    for col, lab, c in (("net_grid", "wires", C1), ("net_bess", "battery", C4), ("net_fuel", "fuel", C2), ("net_curtail", "curtailment", C3), ("net_wear", "battery wear", MUTED), ("net_overload", "overload penalty", BAD)):
        v = b[col].fillna(0).to_numpy()
        if not np.any(v): continue
        x.bar(k, v, bottom=np.where(v >= 0, p, n), color=c, label=lab, width=.55); p += np.clip(v, 0, None); n += np.clip(v, None, 0)
    for i, (t, m) in enumerate(zip(b.net_cost, p)): x.text(i, m + 1.2, f"{t:.2f}", ha="center", fontweight="bold")
    x.set_xticks(k, [{"A": "A · campus only", "B": "B · with solar\nand wind", "C": "C · B with\nbattery", "F": "F · optimized"}[t] for t in b.tag]); x.axhline(0, color=INK, lw=.5); x.set_ylim(top=max(p) * 1.18); x.grid(axis="x", visible=False)
    x.set_ylabel("annual objective change ($ million)\nexcluding solar and wind capital costs"); x.legend(loc="upper right", ncol=2); save(fig, "alternatives")


def pv():
    z = np.load(RESULTS / "stability" / "pv_curves.npz"); fig, ax = new(2.6, 2, sharey=True, sharex=True)
    for k in z.files:
        case, blk, cont = k.split("|"); a = ax[0 if blk == "system_peak" else 1]; p = z[k]
        # The stored x values are increments above each case's own starting load.
        initial_mw = PROJECT["load_mw"] if case == "plan_F" else 0.0
        a.plot(initial_mw + p[:, 0], p[:, 1], lw=1.4, ls="-" if cont == "intact" else "--", color=C1 if case == "plan_F" else MUTED, label=("plan F" if case == "plan_F" else "without project") + (", intact" if cont == "intact" else ", one line out"))
    for a in ax: a.axvline(PROJECT["load_mw"], color=C2, lw=1, ls=":"); a.set_xlabel("load at Wadsworth (MW)")
    ax[0].set_ylabel("voltage at Wadsworth (pu)"); h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=2); tag(ax); save(fig, "pv_curves")


def frequency():
    fig, ax = new(2.7, 2)
    for blk, a in (("system_peak", ax[0]), ("high_renewables_low_load", ax[1])):
        for mode, lab, c, ls in (("grid_alone", "grid without project", PALE, "-"), ("no_battery", "no battery", C2, "-"), ("GFL_battery", "GFL battery", C1, "--"), ("GFM_battery", "GFM battery", C3, "-")):
            f = RESULTS / "dynamics" / "waves" / f"{blk}__{mode}__largest_unit_trip.npz"; g = f.with_name(f.stem + "__60s.npz"); f = g if g.exists() else f
            if f.exists(): w = np.load(f); a.plot(w["t"], w["f"], color=c, lw=1.3, ls=ls, label=lab)
        a.set_xlabel("time (s)")
    ax[0].axhline(59.3, color=BAD, lw=1, ls=(0, (6, 4))); ax[0].text(60, 59.33, "59.3 Hz reference", fontsize=8, color=BAD, ha="right", va="bottom"); ax[0].set_ylabel("grid frequency (Hz)")
    h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=4); tag(ax); save(fig, "dynamics_frequency")


def emt():
    w = np.load(RESULTS / "emt" / "waves.npz"); fig, ax = new(2.5, 2, sharey=True)
    for a, m in zip(ax, (0, 1)):
        for s, c, ls in ((2.0, C2, "-"), (3.0, C1, "-")):
            i = int(np.flatnonzero((w["mode"] == m) & (w["scr"] == s))[0]); a.plot(w["t"] - .1, w["v"][:, i], color=c, lw=1.1, ls=ls, label=f"SCR {s:.0f}")
        a.set_xlim(-.1, 1.4); a.set_xlabel("time from the start of the dip (s)")
    ax[0].set_ylabel("voltage at the plant (pu)"); ax[1].legend(loc="lower right"); tag(ax); save(fig, "emt")


def emt_check():
    """Three programs, one plant. PSCAD joins when its results exist."""
    m = rd("emt/matlab/min_scr.csv"); p = rd("emt/min_scr.csv"); s = rd("emt/pscad/min_scr.csv"); M = RESULTS / "emt" / "matlab"; P = RESULTS / "emt" / "pscad"
    c = m.merge(p, on=["pll_hz", "xr"], suffixes=("_matlab", "_python"))[["pll_hz", "xr", "min_stable_scr_python", "min_stable_scr_matlab"]]
    if s is not None: c = c.merge(s[["pll_hz", "xr", "pscad_min_scr"]].rename(columns={"pscad_min_scr": "min_stable_scr_pscad"}), on=["pll_hz", "xr"])
    c.insert(0, "control", np.where(c.pll_hz > 0, "GFL", "GFM")); c.to_csv(M / "comparison_min_scr.csv", index=False); q = c[c.pll_hz > 0].sort_values(["pll_hz", "xr"])
    fig, ax = plt.subplots(2, 2, figsize=(W, 5.0), layout="constrained"); ax = ax.ravel(); y = np.arange(len(q))[::-1]
    sets = [(q.min_stable_scr_python, "Python", C3, "o"), (q.min_stable_scr_matlab, "MATLAB", C2, "D")] + ([(q.min_stable_scr_pscad, "PSCAD", C1, "s")] if s is not None else [])
    if s is not None:                                # equal values would hide each other: set them slightly apart
        dumbbell(ax[0], y, [sets[0]]); ax[0].hlines(y, q.min_stable_scr_python, np.maximum(q.min_stable_scr_matlab, q.min_stable_scr_pscad), color=MUTED, lw=.9, zorder=1)
        ax[0].scatter(q.min_stable_scr_matlab, y + .16, s=30, color=C2, marker="D", edgecolor="white", lw=.8, zorder=3, label="MATLAB"); ax[0].scatter(q.min_stable_scr_pscad, y - .16, s=30, color=C1, marker="s", edgecolor="white", lw=.8, zorder=4, label="PSCAD")
    else: dumbbell(ax[0], y, sets)
    ax[0].set_yticks(y, [f"{int(h)} Hz, X/R {int(x)}" for h, x in zip(q.pll_hz, q.xr)]); ax[0].set_ylabel("PLL bandwidth, grid X/R"); ax[0].set_xlabel("lowest stable SCR, grid-following"); ax[0].set_xlim(2.4, 3.3)
    cols = ["t"] + [f"gfl_scr{k}" for k in (3, 5, 10)] + [f"gfm_scr{k}" for k in (2, 3, 5, 10, 20)]
    wm = {k: pd.read_csv(M / f"wave_event1_pwm{k}.csv", names=cols) for k in (0, 1)}; wp = {0: rd("emt/pscad/wave_dip.csv"), 1: rd("emt/pscad/wave_pwm.csv")}
    for a, k, col, lim in ((ax[1], 0, "gfl_scr3", (-20, 260)), (ax[2], 0, "gfm_scr20", (-100, 4000)), (ax[3], 1, "gfm_scr5", (-20, 260))):
        d = wm[k]; a.plot(1000 * (d.t - 1.9), d[col], color=C2, lw=1.7, label="MATLAB")
        if wp[k] is not None: a.plot(1000 * (wp[k].t - 1.9), wp[k][col + "_event1"], color=C1, lw=1.0, ls=(0, (4, 2)), label="PSCAD")
        a.set_xlim(*lim); a.set_ylim(0, 1.35); a.set_xlabel("time from the start of the dip (ms)"); a.set_ylabel("plant voltage (pu)")
    h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=3); tag(ax); save(fig, "emt_check")


def campus():
    fa = rd("campus/faults.csv"); d = rd("pf/harmonics/comparison.csv"); fig, ax = new(2.7, 2); mx = fa[fa.case == "maximum"]; y = np.arange(len(mx))[::-1]
    ax[0].barh(y, mx.breaker_ka, color="#cfd6de", label="breaker rating"); ax[0].barh(y, mx.ik3_ka, height=.42, color=C1, label="three-phase fault"); ax[0].set_yticks(y, mx.bus); ax[0].set_xlabel("utility-fed fault duty (kA)"); ax[0].grid(axis="y", visible=False)
    y = np.arange(len(d))[::-1]; ax[1].scatter(d.python_tdd_hv, y + .15, s=34, color=C3, edgecolor="white", lw=.8, zorder=3, label="Python"); ax[1].scatter(d.pf_tdd_hv, y - .15, s=30, color=C2, marker="D", edgecolor="white", lw=.8, zorder=3, label="PowerFactory"); ax[1].set_ylim(-.6, len(d) - .4); ax[1].axvline(d.tdd_limit.iloc[0], color=BAD, lw=1.1, ls=(0, (6, 4)), label="limit, 2.5 %")
    nm = lambda o: "no capacitors" if o.startswith("no") else ("plain capacitors" if "plain" in o else "detuned capacitors")
    ax[1].set_yticks(y, [f"{nm(o)},\n{s}" for o, s in zip(d.option, d.spectrum)], fontsize=7.5); ax[1].set_xlim(0, 12); ax[1].set_xlabel("current distortion at 500 kV (%)")
    for a in ax: h, l = a.get_legend_handles_labels(); a.legend(h, l, loc="upper center", bbox_to_anchor=(.4, -.22), ncol=3, fontsize=8, columnspacing=.9, handletextpad=.4)
    tag(ax); save(fig, "campus")


def crosscheck():
    d = rd("psse/ninebus_three_tools.csv")
    fig, ax = new(2.65, 2, sharey=True)
    for a, tool, model, title in zip(ax, ("psse", "powerfactory"), ("fixed_power", "winding"), ("PSS/E", "PowerFactory")):
        trace = rd(f"fault_benchmark/andes_{model}_3cycle.csv")
        a.plot(d.t, d["G2 andes"], color=MUTED, lw=1, ls=":", label="original ANDES")
        a.plot(d.t, d[f"G2 {tool}"], color=C1, lw=2.2, label="vendor record")
        a.plot(trace.t, trace["G2 angle"] - trace["G2 angle"].iloc[0], color=C2,
               lw=1.45, ls=(0, (4, 2.2)), label="matched ANDES")
        a.set_xlim(0, 3)
        a.set_xlabel("time from fault onset (s)")
        a.set_title(title, fontsize=10, color=INK)
    ax[0].set_ylabel("G2 angle change vs G1 (degrees)")
    fig.legend(*ax[0].get_legend_handles_labels(), loc="outside lower center", ncol=3)
    tag(ax)
    save(fig, "rms_crosscheck")


def fault_recovery():
    """Separate bus voltage from the voltage behind the converter transformer."""
    with np.load(RESULTS / "rms_recovery/retry_fine.npz") as data:
        t, poi, battery = data["t"], data["vr"], data["v_bess_terminal"]
    fig, (a, b) = new(2.7, 2)
    clearing = 1.083
    a.axvspan(1, clearing, color="#ebeff3", zorder=0)
    a.text(1.0415, 1.47, "fault", ha="center", fontsize=8)
    for y, color, name in ((poi, C1, "Renewable connection"), (battery, C2, "Battery terminal")):
        a.plot(t, y, color=color, lw=1.3, label=name)
        offset = (t - clearing) * 1000
        b.plot(offset, y, color=color, lw=1.5)
        peak = int(np.argmax(y))
        b.plot(offset[peak], y[peak], "o", ms=4, color=color)
        b.annotate(f"{y[peak]:.3f} pu", (offset[peak], y[peak]), xytext=(7, 3),
                   textcoords="offset points", color=INK, fontsize=8)
    a.set(xlim=(.96, 1.30), ylim=(0, 1.7), ylabel="RMS voltage (pu)", xlabel="simulation time (s)")
    b.set(xlim=(0, 35), ylim=(1.0, 1.65), xlabel="time after clearing (ms)")
    a.set_title("Five-cycle fault", fontsize=10)
    b.set_title("Clearing transient", fontsize=10)
    fig.legend(*a.get_legend_handles_labels(), loc="outside lower center", ncol=2)
    tag((a,b))
    save(fig, "fault_recovery")


def decision_checks():
    """Two independent sensitivities. The weather schedules do not feed the AC rerun."""
    w = rd("weather/comparison.csv").pivot(index="year", columns="site", values="cost_usd")
    v = rd("voltage_support/corrected.csv")
    before = rd("voltage_support/idle_off.csv").set_index("block")
    after = v[v.case == "F"].set_index("block").loc[before.index]
    fig, (a, b) = new(2.45, 2)
    gap = (w[111] - w[311]) / 1e6
    a.bar(w.index, gap, color=C1, width=.68)
    for year, value in gap.items():
        a.text(year, value+.22, f"{value:.2f}", ha="center", va="bottom", fontsize=8)
    a.set_ylim(0, gap.max()*1.19)
    a.set_xticks(w.index)
    a.set_xlabel("weather year")
    a.set_ylabel("Paris 2 minus Abilene ($ million/yr)")
    a.grid(axis="x", visible=False)
    a.set_title("Site objective difference", fontsize=10)
    b.axvspan(.95, 1.05, color="#ebeff3")
    for i, (name, original) in enumerate(before.iterrows()):
        for j, (sample, color) in enumerate([(original, C2), (after.loc[name], C3)]):
            y = 3 - 2*i - j*.70
            b.plot([sample.vmin, sample.vmax], [y, y], color=color, marker="o", ms=4, lw=2.3)
            b.text(sample.vmin-.004, y, f"{sample.vmin:.3f}", ha="right", va="center", fontsize=8)
            b.text(sample.vmax+.004, y, f"{sample.vmax:.3f}", ha="left", va="center", fontsize=8)
        b.text(.787, 3.44-2*i, ("High renewables", "Lightest load")[i], fontsize=8, weight="bold")
    b.set_yticks([3, 2.3, 1, .3], ["Offline", "Revised"]*2, fontsize=8)
    b.set(xlim=(.78, 1.15), ylim=(-.35, 3.90), xlabel="intact voltage range (pu)")
    b.set_xticks([.80,.90,.95,1,1.05,1.10])
    b.set_title("Plan F voltages", fontsize=10)
    b.grid(axis="y", visible=False)
    tag((a,b))
    save(fig, "decision_checks")


def agreement_table():
    """Keep absolute percentage-point differences separate from relative errors."""
    lf = rd("pf/plan_F/comparison_loadflow_n1.csv")
    faults = rd("pf/plan_F/comparison_faults.csv")
    z1 = faults[faults.quantity == "fault impedance Z1"]
    ground = faults[faults.quantity == "line-to-ground current"]
    grid = rd("psse/comparison_grid.csv")
    campus_lf = rd("etap/comparison_loadflow.csv")
    harmonics = rd("pf/harmonics/comparison.csv")

    def fault_error(study):
        values = rd(f"etap/comparison_SC_{study}.csv")
        return values.filter(regex="^diff_").abs().max().max()

    rows = [
        (f"PSS/E · voltage, {grid.buses.min()}-bus equivalent", 100 * grid.max_dv_pu.max(), "pp"),
        (f"ETAP · voltage, {len(campus_lf)} buses", (campus_lf.etap_pct - campus_lf.python_pct).abs().max(), "pp"),
        (f"PowerFactory · loading, {lf.outages.sum()} outage checks", lf.n1_max_dloading_pct.max(), "pp"),
        (f"PowerFactory · voltage, {lf.buses.min():,} buses", 100 * lf.max_dv_pu.max(), "pp"),
        (f"PowerFactory · |Z1|, {z1.buses.min():,} buses", z1.max_pct.max(), "%"),
        ("ETAP · arc energy, IEEE 1584-2002", rd("etap/comparison_arc_flash.csv").diff_2002_pct.abs().max(), "%"),
        ("ETAP · campus faults, ANSI", fault_error("ANSI"), "%"),
        ("ETAP · campus faults, IEC 60909", fault_error("IEC_Max"), "%"),
        ("PowerFactory · TDD, constant resistance",
         (100 * (harmonics.pf_tdd_hv / harmonics.python_tdd_hv_const_r - 1)).abs().max(), "%"),
        (f"PowerFactory · ground faults, {ground.buses.min():,} buses", ground.max_pct.max(), "%"),
    ]
    return pd.DataFrame(rows, columns=["check", "largest_difference", "unit"]).sort_values("largest_difference")


def agreement():
    table = agreement_table()
    table.to_csv(DOC / "agreement.csv", index=False)
    y = np.arange(len(table))[::-1]
    fig, a = plt.subplots(figsize=(W, 2.8), layout="constrained")
    a.hlines(y, 1e-6, table.largest_difference, color="#cfd6de", lw=2, zorder=1)
    a.scatter(table.largest_difference, y, s=34, color=np.where(table.unit == "pp", C1, C4), zorder=3)
    for yy, row in zip(y, table.itertuples()):
        value = row.largest_difference
        label = np.format_float_positional(value, precision=2, fractional=False, trim="-")
        a.text(value * 1.65, yy, f"{label} {row.unit}", va="center", fontsize=8.5)
    a.set_xscale("log")
    a.set_xlim(1e-6, 1e2)
    a.set_yticks(y, table.check)
    a.grid(axis="y", visible=False)
    a.set_xlabel("maximum difference · percentage points (pp) or relative error (%)")
    save(fig, "agreement")


def etap():
    """The one-line as drawn in ETAP, with names added: ETAP's import hides its own labels."""
    im = plt.imread(FIG / "etap_oneline_raw.jpg")[20:560, 90:1400]; fig = plt.figure(figsize=(W, W * im.shape[0] / im.shape[1])); a = fig.add_axes([0, 0, 1, 1]); a.imshow(im); a.axis("off")
    for x, y, t in ((640, 62, "500 kV Wadsworth"), (205, 160, "34.5 kV A1"), (485, 160, "34.5 kV A2"), (765, 160, "34.5 kV B1"), (1045, 160, "34.5 kV B2"), (72, 326, "13.8 kV"), (64, 508, "480 V")): a.text(x, y, t, fontsize=7 if t == "13.8 kV" else 8.5, color=C1, ha="left", va="center")
    save(fig, "etap_oneline")


def fixes():
    """Frequency and post-fault voltage with the reserve and stabilizer measures."""
    W_ = RESULTS / "stabilize" / "waves"; fig, ax = new(2.8, 2)
    for m, lab, c, ls in (("as_planned", "as dispatched", PALE, "-"), ("reserve_spread", "same reserve, spread", C2, "-"), ("reserve_spread_and_raised", "spread and raised", C1, "-"), ("reserve_raised_and_stabilizers", "raised, with stabilizers", C3, "-")):
        w = np.load(W_ / f"system_peak__project__{m}__largest_unit_trip.npz"); ax[0].plot(w["t"], w["f"], color=c, lw=1.3, ls=ls, label=lab)
    ax[0].axhline(59.3, color=BAD, lw=1, ls=(0, (6, 4))); ax[0].text(60, 59.27, "59.3 Hz reference", fontsize=8, color=BAD, ha="right", va="top"); ax[0].set_xlabel("time (s)"); ax[0].set_ylabel("grid frequency (Hz)")
    for m, c in (("as_planned", PALE), ("reserve_raised_and_stabilizers", C3)):
        w = np.load(W_ / f"system_peak__project__{m}__fault_at_campus_POI.npz")
        elapsed = w["t"] - 1.083  # Scheduled clearing timestamp in stage_dynamics.
        post = elapsed >= 0
        ax[1].plot(elapsed[post], w["v"][post], color=c, lw=1.2)
    ax[1].set_xlabel("time after fault clearing (s)"); ax[1].set_ylabel("voltage at the campus (pu)")
    h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=4); tag(ax); save(fig, "dynamics_fixes")


def swings(study="ai_load", output="ai_swings"):
    """Power on the ties for every MW of campus swing, and the same swing in the time simulation."""
    d = rd(f"{study}/swing_response.csv"); d = d[d.block == "system peak"]; t = rd(f"{study}/swing_time.csv"); fig, ax = new(2.8, 2)
    for n, lab, c in (("none", "without stabilizers", C2), ("200 MVA and above", "with stabilizers", C3)):
        g = d[d.stabilizers == n]; ax[0].plot(g.hz, g.tie_mw_per_mw, color=c, lw=1.4, label=lab)
        r = t[(t.stabilizers == n) & (t["shape"] == "square")].iloc[0]; w = np.load(RESULTS / study / "waves" / f"swing__system_peak__{n}__{r.hz:.3f}__square.npz".replace(" ", "_")); ax[1].plot(w["t"], w["tie"] - w["tie"][0], color=c, lw=.8)
    ax[0].set_xscale("log"); ax[0].set_xticks([.05, .1, .2, .5, 1, 2, 3], ["0.05", "0.1", "0.2", "0.5", "1", "2", "3"]); ax[0].minorticks_off(); ax[0].set_ylim(0); ax[0].set_xlabel("frequency of the campus swing (Hz)"); ax[0].set_ylabel("swing on the tie lines (MW per MW)")
    ax[1].set_xlabel("time (s)"); ax[1].set_ylabel("change of tie-line power (MW)"); h, l = ax[0].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=2); tag(ax); save(fig, output)


def dispatch_swings():
    swings("dispatch_check", "dispatch_swings")


def reserve_replay():
    """Plot the actual 60 s trajectories under the revised economic dispatch."""
    fig, ax = new(2.25)
    cases = [
        ("grid__as_planned", "no project", PALE, "--"),
        ("project__as_planned", "as dispatched", C2, "-"),
        ("project__reserve_spread", "redistributed", C1, "-"),
        ("project__reserve_spread_and_raised", "raised and redistributed", C3, "-"),
    ]
    folder = RESULTS / "dispatch_check/waves"
    for key, label, color, style in cases:
        with np.load(folder / f"system_peak__{key}__largest_unit_trip.npz") as wave:
            ax.plot(wave["t"], wave["f"], color=color, ls=style, lw=1.25, label=label)
    ax.axhline(59.3, lw=.95, color=BAD, ls=(0, (4, 4)))
    ax.text(59.6, 59.26, "59.3 Hz screen", color=BAD, va="top", ha="right", fontsize=8)
    ax.set(xlim=(0, 60), xlabel="time (s)", ylabel="grid frequency (Hz)")
    fig.legend(loc="outside lower center", ncol=4)
    save(fig, "reserve_replay")


def ride_through():
    W_ = RESULTS / "ai_load" / "waves"; fig, ax = new(2.8, 2)
    for m, lab, c, ls in (("returns__campus", "ramps back", C1, "-"), ("counts_dips__campus", "leaves at the third dip", C2, "-"), ("leaves__campus", "leaves at the first dip", C4, "--"), ("leaves__area", "whole area leaves, 1,550 MW", BAD, "-")):
        w = np.load(W_ / f"system_peak__{m}.npz")
        if "area" not in m: ax[0].plot(w["t"], w["p"], color=c, lw=1.3, ls=ls)
        ax[1].plot(w["t"], w["f"], color=c, lw=1.2, ls=ls, label=lab)
    ax[0].set_xlabel("time (s)"); ax[0].set_ylabel("campus demand from the grid (MW)"); ax[1].set_xlabel("time (s)"); ax[1].set_ylabel("grid frequency (Hz)")
    h, l = ax[1].get_legend_handles_labels(); fig.legend(h, l, loc="outside lower center", ncol=4, columnspacing=1.2, handlelength=1.6); tag(ax); save(fig, "ai_ride_through")


ALL = (siting, joint, alternatives, decision_checks, pv, frequency, fault_recovery, fixes, swings, dispatch_swings, reserve_replay, ride_through, emt, emt_check, campus, campus_transfer, crosscheck, agreement, etap)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    for f in ALL: f(); print("drew", f.__name__)


if __name__ == "__main__":
    main()
