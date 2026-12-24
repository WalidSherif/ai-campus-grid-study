"""Figures of the report chapters on the improved design. Same style and rules as report_figures, which runs these."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..planning.selection import cheapest, chosen
from .report_figures import BAD, C1, C2, DASH, DASHDOT, DOT, GRID, INK, LIGHT, MUTED, RESULTS, below, new, plt, rd, save, tag

DAYS = {"summer peak": "summer peak", "winter": "winter", "mild, high renewables": "mild, windy"}


def _days(a):
    """Mark the three representative days of eight three-hour blocks."""
    for x in (7.5, 15.5):
        a.axvline(x, color=GRID, lw=1.2, zorder=0)
    a.set_xticks([3.5, 11.5, 19.5], DAYS.values())
    a.tick_params(axis="x", length=0)
    a.set_xlim(-0.7, 23.7)
    a.grid(axis="x", visible=False)


def reserve_blocks():
    t = rd("reserve/alternatives.csv")
    best = chosen(t, "F")
    with np.load(RESULTS / "reserve" / f"plan_F_{int(best.load_poi)}_{int(best.re_poi)}.npz") as z:
        reserve, loss, low = z["reserve"], z["loss"], z["nadir"]
    full = rd("reserve_check/trips.csv")
    full = full[full.case == "Plan F"].groupby("t").nadir_hz.min()
    fig, ax = new(2.8, 2)
    x = np.arange(24)
    ax[0].bar(x, reserve / 1e3, color=LIGHT, width=0.8, label="reserve held")
    ax[0].plot(x, loss / 1e3, "_", color=INK, ms=8, mew=1.6, label="largest loss")
    ax[0].set_ylabel("power (GW)")
    ax[0].legend(loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.02), columnspacing=1.2, handlelength=1.4)
    ax[0].set_ylim(0, 1.25 * reserve.max() / 1e3)
    ax[1].plot(x, low, "o", mfc="white", color=MUTED, ms=5, label="simple model")
    ax[1].plot(full.index, full.values, "x", color=C1, ms=5, mew=1.5, label="full simulation")
    ax[1].axhline(59.3, color=BAD, lw=1, ls=DASH)
    top = max(low.max(), full.max())
    ax[1].text(23.5, 59.302, "59.3 Hz limit", color=BAD, fontsize=8, ha="right", va="bottom")
    ax[1].set_ylim(59.28, top + 0.35 * (top - 59.28))
    ax[1].set_ylabel("lowest frequency (Hz)")
    ax[1].legend(loc="upper left", ncol=2, columnspacing=1.2, handletextpad=0.4)
    for a in ax:
        _days(a)
    tag(ax)
    save(fig, "reserve_blocks")


def reserve_frequency():
    fig, ax = new(2.7, 2, sharey=True)
    trips = rd("reserve_check/trips.csv")
    for a, grid, old in ((ax[0], "no project", "grid"), (ax[1], "Plan F", "project")):
        w = np.load(RESULTS / "dispatch_check" / "waves" / f"system_peak__{old}__as_planned__largest_unit_trip.npz")
        a.plot(w["t"], w["f"], color=C2, lw=1.4, ls=DASHDOT, label="first schedule, chosen on cost")
        r = trips[(trips.case == grid) & (trips.block == "system peak")].sort_values("nadir_hz").iloc[0]
        key = f"{grid}__{r.block}__{r.lost}".replace(" ", "_").replace(",", "")
        w = np.load(RESULTS / "reserve_check" / "waves" / f"{key}.npz")
        a.plot(w["t"], w["f"], color=C1, lw=1.5, label="secured schedule")
        a.axhline(59.3, color=BAD, lw=1, ls=DASH)
        a.set_xlabel("time (s)")
        a.set_xlim(0, 60)
    ax[0].set_ylabel("grid frequency (Hz)")
    ax[0].text(59, 59.34, "59.3 Hz limit", color=BAD, fontsize=8, ha="right", va="bottom")
    below(fig, ax[0], 2)
    tag(ax)
    save(fig, "reserve_frequency")


def cost_comparison():
    new_, old = rd("reserve/alternatives.csv"), rd("optimize/alternatives.csv")
    s = json.loads((RESULTS / "economics" / "summary.json").read_text())
    fig, ax = new(2.9, 2, gridspec_kw=dict(width_ratios=(1.15, 1)))
    names = {"A": "A, campus only", "C": "C, full battery", "B": "B, solar and wind", "F": "F, optimized"}
    y = np.arange(len(names))[::-1]
    for off, t, pick, c, lab in ((0.2, old, cheapest, LIGHT, "first study"), (-0.2, new_, chosen, C1, "with the reserve rule")):
        v = [pick(t, k).net_cost for k in names]
        ax[0].barh(y + off, v, height=0.36, color=c, label=lab)
        for i, x in zip(y + off, v):
            ax[0].text(x + 0.7, i, f"{x:.2f}", va="center", fontsize=8)
    ax[0].set_yticks(y, names.values())
    ax[0].set_xlim(0, 54)
    ax[0].set_xlabel("million USD per year")
    ax[0].grid(axis="y", visible=False)
    ax[0].legend(loc="lower right")
    f, a, p = s["plan_f"]["net_musd_yr"], s["campus_only"]["net_musd_yr"], s["plants"]
    parts = (("fuel, commitment, wires", (a, f), LIGHT), ("plant capital", (0, p["capital_musd_yr"]), C1), ("plant maintenance", (0, p["om_musd_yr"]), INK))
    left = np.zeros(2)
    for lab, v, c in parts:
        ax[1].barh([1, 0], v, left=left, height=0.5, color=c, label=lab, edgecolor="white", lw=1)
        left += v
    for i, x in zip((1, 0), left):
        ax[1].text(x + 1.5, i, f"{x:.1f}", va="center", fontsize=8.5)
    ax[1].set_yticks([1, 0], ["campus only", "with solar\nand wind"])
    ax[1].set_xlim(0, 1.2 * left.max())
    ax[1].set_ylim(-0.6, 2.3)
    ax[1].set_xlabel("million USD per year")
    ax[1].grid(axis="y", visible=False)
    ax[1].legend(loc="upper left", fontsize=8)
    tag(ax)
    save(fig, "cost_comparison")


def cost_sensitivity():
    s, base = rd("economics/sensitivity.csv"), json.loads((RESULTS / "economics" / "summary.json").read_text())["plan_f"]["net_musd_yr"]
    s = s.assign(change=s.net_cost - base).sort_values("change", key=abs, ascending=True)
    fig, a = plt.subplots(figsize=(5.8, 4.1), layout="constrained")
    y = np.arange(len(s))
    a.barh(y, s.change, height=0.62, color=[C2 if v > 0 else C1 for v in s.change])
    a.axvline(0, color=INK, lw=0.8)
    span = s.change.abs().max()
    for i, v in zip(y, s.change):
        a.text(v + np.sign(v or 1) * 0.015 * span, i, f"{v:+.2f}".replace("-", "\N{MINUS SIGN}") if abs(v) >= 0.005 else "0.00", va="center", ha="left" if v >= 0 else "right", fontsize=8)
    a.set_yticks(y, [c.replace(" %", "%").replace("+", "+").replace(" -", " \N{MINUS SIGN}") for c in s.case])
    a.set_xlim(min(s.change.min(), 0) - 0.30 * span, max(s.change.max(), 0) + 0.17 * span)
    a.set_xlabel(f"change from the base case of {base:.2f} million USD per year")
    a.grid(axis="y", visible=False)
    save(fig, "cost_sensitivity")


def _wave(p):
    with np.load(RESULTS / p) as z:
        return {k: z[k] for k in z}


def fault_cause():
    """Smallest fault reactance for which the original converter model has a network solution."""
    e = rd("fault_study/existence_boundary.csv")
    fig, a = plt.subplots(figsize=(5.2, 2.7), layout="constrained")
    for plant, c, m, lab in (("project plant", C1, "o", "project plant, 880 MVA"), ("bus 3092 plant", C2, "s", "neighboring wind plant, 288 MVA")):
        d = e[(e.plant == plant) & (e.q_mvar < 0)].sort_values("q_mvar")
        a.plot(-d.q_mvar, d.xf_min_formula, "-", color=c, lw=1.2)
        a.plot(-d.q_mvar, d.xf_min_solver, m, color=c, ms=4.5, label=lab)
    a.axhline(1e-4, color=BAD, lw=1, ls=DASH)
    a.text(168, 0.93e-4, "benchmark fault, 0.0001 pu", color=BAD, fontsize=8, ha="right", va="top")
    a.set_ylim(0, 6e-4)
    a.set_yticks(np.arange(0, 7) * 1e-4, [f"{i / 1e4:.4f}" for i in range(7)])
    a.set_xlim(0, 172)
    a.set_xlabel("reactive power absorbed before the fault (Mvar)")
    a.set_ylabel("smallest fault reactance\nwith a solution (pu)")
    a.legend(loc="lower right", bbox_to_anchor=(1.0, 0.66))
    save(fig, "fault_cause")


def _shade(axes):
    for a in np.ravel(axes):
        a.axvspan(0, 83, color=GRID, alpha=0.7, lw=0, zorder=0)
        a.set_xlabel("time after the fault starts (ms)")


CONTROLS = (("improved", C2, DASHDOT, "original settings"), ("once_1ms", C1, "-", "selected control"))


def fault_waveforms():
    fig, ax = new(2.8, 2)
    for k, c, ls, lab in CONTROLS:
        w = _wave(f"integrated/waves/fault__{k}.npz")
        t = 1e3 * (w["t"] - 1)
        ax[0].plot(t, w["v_poi"], color=c, lw=1.4, ls=ls, label=lab)
        ax[1].plot(t, w["i_re"], color=c, lw=1.4, ls=ls)
    for a, y, lab in ((ax[0], 1.2, "1.20 pu limit"), (ax[1], 1.3, "1.30 pu limit")):
        a.axhline(y, color=BAD, lw=1, ls=DASH)
        a.text(198, y + 0.012, lab, color=BAD, fontsize=8, ha="right", va="bottom")
        a.set_xlim(-20, 200)
        a.set_ylim(0, 1.5)
    ax[0].set_ylabel("voltage at the connection (pu)")
    ax[1].set_ylabel("plant current (pu of 880 MVA)")
    _shade(ax)
    below(fig, ax[0], 2)
    tag(ax)
    save(fig, "fault_waveforms")


def fault_power():
    fig, ax = new(2.8, 2)
    for k, c, ls, lab in CONTROLS:
        w = _wave(f"integrated/waves/fault__{k}.npz")
        t = 1e3 * (w["t"] - 1)
        ax[0].plot(t, w["p_re"], color=c, lw=1.4, ls=ls, label=lab)
        ax[1].plot(t, w["q_re"], color=c, lw=1.4, ls=ls)
    before = w["p_re"][w["t"] < 1][-1]
    ax[0].axhline(0.95 * before, color=MUTED, lw=1, ls=DOT)
    ax[0].text(2, 0.95 * before - 14, "95 % of prior power", fontsize=8, va="top", color=INK)
    ax[0].set_ylabel("active power (MW)")
    ax[1].set_ylabel("reactive power (Mvar)")
    for a in ax:
        a.set_xlim(-20, 200)
    _shade(ax)
    below(fig, ax[0], 2)
    tag(ax)
    save(fig, "fault_power")


def fault_limiter():
    """Current the control asks for against the current the limiter lets through."""
    w = _wave("integrated/waves/fault__battery.npz")
    t = 1e3 * (w["t"] - 1)
    fig, ax = new(2.7, 2)
    for a, k, cap, end, lab in ((ax[0], "re", 1.3, 20, "1.30 pu"), (ax[1], "bess", 1.5, 200, "1.50 pu")):
        a.plot(t, w[f"demand_{k}"], color=C2, lw=1.4, ls=DASHDOT, label="requested by the control")
        a.plot(t, w[f"i_{k}"], color=C1, lw=1.6, label="after the limiter")
        a.axhline(cap, color=BAD, lw=1, ls=DASH)
        a.text(0.98 * end, cap + 0.12, f"limit {lab}", color=BAD, fontsize=8, ha="right", va="bottom")
        a.set_xlim(-0.1 * end, end)
        a.set_ylim(0, 6.3)
    ax[0].set_ylabel("current, solar and wind (pu)")
    ax[1].set_ylabel("current, battery (pu)")
    _shade(ax)
    below(fig, ax[0], 2)
    tag(ax)
    save(fig, "fault_limiter")


def fault_programs():
    w = _wave("emt/fault_plant/waves.npz")
    t = 1e3 * (w["t"] - 1)
    fig, ax = new(2.8, 2)
    for k, c, ls, lw, lab in (("python", C2, "-", 1.2, "Python, averaged circuit"), ("matlab", C1, "-", 2.0, "MATLAB, three phases"), ("pscad", INK, DASH, 1.0, "PSCAD, three phases")):
        ax[0].plot(t, w[f"{k}__selected__v"], color=c, lw=lw, ls=ls, label=lab)
        ax[1].plot(t, w[f"{k}__selected__i"], color=c, lw=lw, ls=ls)
    ax[0].set_ylabel("terminal voltage (pu)")
    ax[1].set_ylabel("plant current (pu of 880 MVA)")
    for a in ax:
        a.set_xlim(-20, 200)
        a.set_ylim(0, None)
    _shade(ax)
    below(fig, ax[0], 3)
    tag(ax)
    save(fig, "fault_programs")


def fault_damping():
    """First against retuned current loop: terminal voltage on a weaker network, and damping of the fast mode with one and two plants."""
    w, s = _wave("emt/fault_plant/waves.npz"), rd("integrated/fault_strength.csv")
    t = 1e3 * (w["t"] - 1)
    fig, ax = new(2.8, 2)
    s = s[s.name == "once_1ms"]
    for k, n, loop, c, ls, m, lab in (("selected_first_loop", 2, "original", C2, DASHDOT, "s", "first loop, both plants"), (None, 1, "original", MUTED, DASH, "^", "first loop, project plant alone"),
                                      ("selected_weaker", 2, "retuned", C1, "-", "o", "retuned loop, both plants")):
        if k:
            ax[0].plot(t, w[f"pscad__{k}__v"], color=c, lw=1.3, ls=ls)
        d = s[(s.plants == n) & (s.current_loop == loop)].sort_values("network_impedance")
        ax[1].plot(d.network_impedance, d.mode_damping_pct, m, color=c, ms=4.5, ls=ls, lw=1.3, label=lab)
    ax[0].set_xlim(60, 200)
    ax[0].set_ylim(0, 1.5)
    ax[0].axvspan(60, 83, color=GRID, alpha=0.7, lw=0, zorder=0)
    ax[0].set_xlabel("time after the fault starts (ms)")
    ax[0].set_ylabel("terminal voltage in PSCAD (pu)")
    ax[1].axhline(0, color=BAD, lw=1, ls=DASH)
    ax[1].text(0.5, -0.8, "stability limit", color=BAD, fontsize=8, ha="left", va="top")
    ax[1].set_xlabel("network impedance (multiple of the study value)")
    ax[1].set_ylabel("damping of the fast mode (%)")
    below(fig, ax[1], 3)
    tag(ax)
    save(fig, "fault_damping")


BLOCKS = ("system peak", "evening peak", "high renewables, low load", "lightest load")
SHORT = ("system\npeak", "evening\npeak", "high\nrenewables", "lightest\nload")


def integrated_security():
    old, new_ = (rd(f"integrated/{f}.csv").query("case == 'F'").set_index("block").loc[list(BLOCKS)] for f in ("security_before_margin", "security"))
    fig, ax = new(2.7, 2)
    x = np.arange(4)
    ax[0].plot(x - 0.12, old.n1_loading_pct, "o", mfc="white", color=C2, ms=6, label="before the rating margin")
    ax[0].plot(x + 0.12, new_.n1_loading_pct, "o", color=C1, ms=6, label="final")
    ax[0].axhline(100, color=BAD, lw=1, ls=DASH)
    ax[0].axhline(95, color=MUTED, lw=1, ls=DOT)
    ax[0].text(3.45, 100.4, "rating", color=BAD, fontsize=8, ha="right", va="bottom")
    ax[0].text(3.45, 95.4, "target", fontsize=8, ha="right", va="bottom")
    ax[0].set_ylim(90, 5 * np.ceil(old.n1_loading_pct.max() / 5) + 4)
    ax[0].set_ylabel("highest loading after\nan outage (% of rating)")
    ax[0].legend(loc="upper right", ncol=2, columnspacing=1, handletextpad=0.3, bbox_to_anchor=(1.03, 1.06))
    ax[1].vlines(x, new_.n1_vmin, new_.n1_vmax, color=C1, lw=5)
    for y in (0.9, 1.1):
        ax[1].axhline(y, color=BAD, lw=1, ls=DASH)
    for i, lo, hi in zip(x, new_.n1_vmin, new_.n1_vmax):
        ax[1].text(i + 0.12, lo, f"{lo:.3f}", fontsize=8, va="bottom")
        ax[1].text(i + 0.12, hi, f"{hi:.3f}", fontsize=8, va="top")
    ax[1].set_ylim(0.88, 1.12)
    ax[1].set_ylabel("voltage range after\noutages (pu)")
    for a in ax:
        a.set_xticks(x, SHORT)
        a.set_xlim(-0.5, 3.6)
        a.grid(axis="x", visible=False)
    tag(ax)
    save(fig, "integrated_security")


def integrated_swings():
    s = rd("integrated/swing_response.csv")
    fig, ax = new(2.7, 2, sharey=True)
    for a, b in ((ax[0], BLOCKS[0]), (ax[1], BLOCKS[2])):
        for k, c, ls, lab in (("none", C2, DASHDOT, "without stabilizers"), ("200 MVA and above", C1, "-", "with stabilizers")):
            d = s[(s.block == b) & (s.stabilizers == k)].sort_values("hz")
            a.plot(d.hz, d.mhz_per_mw, color=c, lw=1.5, ls=ls, label=lab)
        a.set_yscale("log")
        a.set_xscale("log")
        a.set_xticks([0.05, 0.1, 0.2, 0.5, 1, 2], ["0.05", "0.1", "0.2", "0.5", "1", "2"])
        a.minorticks_off()
        a.set_xlabel("frequency of the campus swing (Hz)")
    ax[0].set_ylabel("largest frequency swing (mHz/MW)")
    below(fig, ax[0], 2)
    tag(ax)
    save(fig, "integrated_swings")


def integrated_events():
    fig, ax = new(2.8, 2)
    cases = (("project__final__fault_at_campus_POI", INK, "-", "fault at the campus"), ("project__final__campus_load_rejection", C1, "-", "loss of the campus"),
             ("project__final__renewable_plant_trip", C2, DASHDOT, "loss of solar and wind"), ("leaves__area", MUTED, DASH, "loss of the load area"))
    for a, b in ((ax[0], "system_peak"), (ax[1], "high_renewables_low_load")):
        for k, c, ls, lab in cases:
            w = _wave(f"integrated/waves/{b}__{k}.npz")
            a.plot(w["t"], w["f"], color=c, lw=1.3, ls=ls, label=lab)
        a.set_xlim(0, 20)
        a.set_xlabel("time (s)")
    ax[0].set_ylabel("grid frequency (Hz)")
    below(fig, ax[0], 4)
    tag(ax)
    save(fig, "integrated_events")


FIGURES = (reserve_blocks, reserve_frequency, fault_cause, fault_waveforms, fault_power, fault_limiter, fault_damping, fault_programs, integrated_security, integrated_swings, integrated_events, cost_comparison, cost_sensitivity)
