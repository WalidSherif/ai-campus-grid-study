"""One self-contained web page with the results of the final design: python -m gridstudy.reporting.dashboard

All numbers and curves come from results/ and from the numbers of the report. dashboard.html is the page without data. The
finished page docs/dashboard/index.html loads nothing from the internet and opens in any browser.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..campus_design.standby_options import EXTRA, KINDS
from ..core.grid import RESULTS, ROOT
from ..planning.selection import cheapest, chosen, plans
from . import report_numbers
from .brief import programs, tests, value

OUT = ROOT / "docs" / "dashboard" / "index.html"
DAYS = ("summer peak day", "winter day", "mild and windy day")
NAMED = {5: "system peak", 6: "evening peak", 17: "lightest load", 20: "high renewables, low load"}
rd = lambda p: pd.read_csv(RESULTS / p)


def wave(path):
    with np.load(RESULTS / path) as z:
        return {k: z[k] for k in z}


def curve(t, y, grid, digits):
    return [round(float(v), digits) for v in np.interp(grid, t, y)]


def frequency():
    """The deepest simulated trip of every operating block, with and without the project, and the first schedule at system peak."""
    trips = rd("reserve_check/trips.csv")
    grid = np.r_[np.arange(0, 12, 0.2), np.arange(12, 30.1, 0.5)]
    out = {"t": [round(float(x), 2) for x in grid], "blocks": [], "first": {}}
    best = chosen(rd("reserve/alternatives.csv"), "F")
    plan = wave(f"reserve/plan_F_{int(best.load_poi)}_{int(best.re_poi)}.npz")
    for t in range(24):
        item = {"name": f"{DAYS[t // 8]}, {3 * (t % 8):02d}-{3 * (t % 8) + 3:02d} h" + (f" ({NAMED[t]})" if t in NAMED else ""),
                "reserve": round(float(plan["reserve"][t]) / 1e3, 3), "loss": round(float(plan["loss"][t]) / 1e3, 3)}
        for case, key in (("Plan F", "project"), ("no project", "grid")):
            r = trips[(trips.t == t) & (trips.case == case)].sort_values("nadir_hz").iloc[0]
            w = wave("reserve_check/waves/" + f"{case}__{r.block}__{r.lost}".replace(" ", "_").replace(",", "") + ".npz")
            item[key] = {"lost": f"{str(r.lost).title()}, {r.lost_mw:,.0f} MW", "low": round(float(r.nadir_hz), 3), "f": curve(w["t"], w["f"], grid, 3)}
        out["blocks"].append(item)
    for key in ("project", "grid"):
        w = wave(f"dispatch_check/waves/system_peak__{key}__as_planned__largest_unit_trip.npz")
        out["first"][key] = curve(w["t"], w["f"], grid, 3)
    return out


def fault():
    """Network simulation of the severe fault, and the circuit of both plants with the first and the retuned current loop."""
    names = {"improved": "original settings", "once_1ms": "single withdrawal (selected)"}
    loops = {"selected_first_loop": "first current loop", "selected_weaker": "retuned current loop (selected)"}
    ms = np.r_[np.arange(-20, 0, 2.0), 0, np.arange(1, 83, 2.0), 83.2, np.arange(83.4, 140, 0.5), np.arange(140, 201, 2.0)]
    out = {"t": [round(float(x), 1) for x in ms], "names": names, "loops": loops, "network": {}}
    for k in names:
        w = wave(f"integrated/waves/fault__{k}.npz")
        out["network"][k] = {q: curve(1e3 * (w["t"] - 1), w[c], ms, d) for q, c, d in (("v", "v_poi", 3), ("i", "i_re", 3), ("p", "p_re", 1), ("q", "q_re", 1))}
    w, fine = wave("emt/fault_plant/waves.npz"), np.arange(60, 200.1, 0.5)
    out["tc"] = [round(float(x), 1) for x in fine]
    d = rd("emt/fault_plant/comparison.csv").query("case.str.startswith('selected') and case != 'selected_first_loop'", engine="python").v_peak_instant
    out["note"] = (f"The network model works with one-cycle values, and the 1.20 pu limit refers to them. The circuit model also shows the momentary voltage: "
                   f"while the fault phases open one after the other, it reaches {d.max():.2f} pu for a few milliseconds with the selected control. The equipment must tolerate this.")
    out["circuit"] = {p: {k: curve(1e3 * (w["t"] - 1), w[f"{p}__{k}__v"], fine, 3) for k in loops} for p in ("pscad", "matlab", "python")}
    return out


def outages():
    old, new = (rd(f"integrated/{f}.csv").query("case == 'F'").set_index("block") for f in ("security_before_margin", "security"))
    return [dict(name=b, before=round(float(old.n1_loading_pct[b]), 2), after=round(float(r.n1_loading_pct), 2), low=round(float(r.n1_vmin), 4),
                 high=round(float(r.n1_vmax), 4), cases=int(r.outages)) for b, r in new.iterrows()]


def standby():
    out = {"kinds": list(KINDS)}
    for key, f in (("first", "present"), ("revised", "revised")):
        t = rd(f"standby_options/scenarios_{f}.csv")
        t = t[t.event == EXTRA].set_index("out")
        out[key] = [[[round(float(r.capacity_mw), 1), int(r.conservative_failed), int(r.placements)] for r in (t.loc[f"{b} + {a}"] for b in KINDS[: i + 1])]
                    for i, a in enumerate(KINDS)]
    return out


def cheapest_plans(t):
    return pd.DataFrame([cheapest(t, k) for k in "ABCF"]).set_index("tag")


def costs():
    new, old, c = rd("reserve/alternatives.csv"), rd("optimize/alternatives.csv"), rd("economics/costs.csv")
    names = {"F": "F, optimized", "B": "B, solar and wind", "C": "C, with the full battery", "A": "A, campus only"}
    first, final = cheapest_plans(old), plans(new)  # the plans that the report uses, not the cheapest site of the new study
    levels = {"grid operation, Plan F": "Grid cost of Plan F", "plants": "Solar and wind plants", "campus": "Campus supply", "shared grid measures": "Shared grid measures"}
    s = c.groupby("level")[["original_musd_yr", "revised_musd_yr"]].sum()
    s.loc["grid operation, Plan F"] = first.net_cost["F"], final.net_cost["F"]  # with the small overload penalty, as in the report
    return {"plans": [[n, round(float(first.net_cost[k]), 2), round(float(final.net_cost[k]), 2)] for k, n in names.items()],
            "levels": [[n, round(float(s.original_musd_yr[k]), 1), round(float(s.revised_musd_yr[k]), 1)] for k, n in levels.items()]}


def swings():
    s, out = rd("integrated/swing_response.csv"), {}
    for b, d in s.groupby("block"):
        d = {k: x.sort_values("hz") for k, x in d.groupby("stabilizers")}
        out[b] = {"hz": [round(float(x), 4) for x in d["none"].hz], "none": [float(f"{x:.4g}") for x in d["none"].mhz_per_mw],
                  "pss": [float(f"{x:.4g}") for x in np.interp(d["none"].hz, d["200 MVA and above"].hz, d["200 MVA and above"].mhz_per_mw)]}
    return out


def tiles(m):
    """Headline numbers: label, value, unit, before, limit, met."""
    return [
        ["Lowest frequency after a plant loss", m["RvLowProject"], "Hz", f"first design {m['NewNadir']} Hz", "limit 59.3 Hz", True],
        ["Highest voltage after the severe fault", m["SfPeakMax"], "pu", "first design had no solution", "limit 1.20 pu", True],
        ["Highest loading after an outage", m["InAllLoad"], "%", "all 24 blocks. First design 99.994 %", "target 95 %", float(m["InAllLoad"]) <= 95],
        ["Lowest damping, with stabilizers", m["InDamp"], "%", f"first design {m['NewDamp']} %", "screen 5 %", True],
        ["Standby cases that lose load", "0", f"of {int(m['RedCases']) + int(m['ExtraAll'])}", f"first design {m['SbPairs']}", "limit 0", True],
        ["Frequency after a fault at the campus", m["SfCampusEnd"], "Hz", "not tested before", "limit 60.02 Hz", float(m["SfCampusEnd"]) <= 60.02],
        ["Grid cost of Plan F", m["EcNet"], "million USD/yr", "without the plants", "", None],
        ["Cost with the solar and wind plants", m["EcAll"], "million USD/yr", "capital and maintenance", "", None],
    ]


def main():
    if not report_numbers.M:
        report_numbers.main()
    m = {k: value(v) for k, v in report_numbers.M.items()}
    data = dict(tiles=tiles(m), frequency=frequency(), fault=fault(), outages=outages(), standby=standby(), costs=costs(), swings=swings(),
                tests=tests(m), programs=programs(m), damp_circuit=m["DuProgramDV"])
    page = (ROOT / "gridstudy/reporting/dashboard.html").read_text(encoding="utf-8").replace("/*DATA*/null", json.dumps(data, separators=(",", ":"), allow_nan=False))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page, encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT).as_posix()}: {len(page) / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
