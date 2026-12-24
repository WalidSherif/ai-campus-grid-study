"""Steady-state check of the final configuration: secured dispatch, uprates, voltage support and campus demand together.

    python -m gridstudy.steady_state.integrated

Every branch outage is solved in AC for the four binding blocks, on the grid with and without the project. The limits
are absolute: 100 % of rating, 0.95 to 1.05 pu intact and 0.90 to 1.10 pu after an outage, on both grids.

A line at 99.9 % passes that screen without any margin for a different load or model. Every branch that exceeds 95 % after
an outage in either grid is therefore uprated on both, and every outage is then solved again with the new ratings. Ratings
are in MVA. The current in percent of rated current, which is higher at a voltage below 1 pu, is stored as well.
"""
from __future__ import annotations

import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.grid import BKV, BSTAT, GBUS, PD, PMAX, QD, RATEA, RESULTS
from ..core.security import branch_label, slack_excess, violations
from ..planning.optimize import crf, uprate_capex
from ..planning.stage_optimize import planner
from ..stability import frequency as fq
from ..stability.reserve_check import PLAN, secured_case, support
from . import peak_support as peak
from . import voltage_support as light
from .peak_margin import power_flow
from .validate import blocks
from ..planning.selection import chosen

OUT = RESULTS / "integrated"
DESIGN = "design points"  # where a margin uprate was found: here, or in the other blocks
MARGIN = 95.0  # %, highest loading accepted after an outage. A design choice of this study
# One more existing capacitor bank opens after an outage: 4127 Alice stays on a single line with little load after the loss
# of the line to Bishop, and the bank would lift it to 1.16 pu with high renewables
SWITCH = {**light.SWITCH, 618: (496, 1.0)}


def selected():
    """The plan with free battery size under the reserve rule, at the sites that planning/selection.py keeps."""
    b = chosen(pd.read_csv(PLAN / "alternatives.csv"), "F")
    return {"tag": "F", "l": int(b.load_poi), "r": int(b.re_poi), "bess_mw": float(b.bess_mw), "bess_mwh": float(b.bess_mwh), "uprates": sorted(map(int, json.loads(b.upgrades)))}


def wires():
    """Shared rating increases, on both grids. A line that the plan already uprates is not uprated twice."""
    return sorted(set(light.REINFORCE) | set(peak.WIRES))


def margin_ratings(found=None):
    """Final MVA rating of the branches uprated on both grids to keep outage loading at or below MARGIN.

    `main` finds them at the four main operating points and `other_blocks` adds those of the other blocks. A branch that
    already has a shared uprate gets a second step. found: only the branches of one of these two steps."""
    d = pd.read_csv(OUT / "margin_uprates.csv").set_index("branch")
    return d.revised_mva if found is None else d[d.found == found].revised_mva


def case(p, name, plan, reference=None, margin=True, statcom=None):
    s = selected()
    key = ("reference", None, None) if plan == "reference" else (s["tag"], s["l"], s["r"])
    t = name if isinstance(name, int) else blocks()[name]  # a named operating point or the number of a block
    c, f, caps = secured_case(p, *key, t, statcom=support() if statcom is None else statcom, bess=None if plan == "reference" or s["bess_mw"] < 1 else s["bess_mw"], reference=reference)
    rating = p.c.branch[:, RATEA]
    k = [i for i in wires() if c.branch[i, RATEA] == rating[i]]
    c.branch[k, RATEA] *= 1 + A.ECON["uprate"]
    if margin:
        m = margin_ratings(None if margin is True else margin)
        c.branch[m.index, RATEA] = m
    if not f.converged:
        raise RuntimeError(f"No AC solution for {plan} at {name}")
    return c, f, caps


def _batch(job):
    c, f, name, ks = job
    run = light.evaluate if name in light.STRESS else peak.evaluate
    return [run(c, f, int(k), SWITCH) for k in ks]


def _hot(job):
    """Loading of every branch after one outage, with the same corrective actions as the screen."""
    c, f, name, k = job
    ld = power_flow(c, f, int(k), name not in light.STRESS, SWITCH).loading(c)
    return int(k), ld


def currents(c, f):
    """Branch current in percent of rated current: the larger end, MVA loading divided by the voltage there."""
    a, b = c.branch[:, 0].astype(int), c.branch[:, 1].astype(int)
    with np.errstate(divide="ignore", invalid="ignore"):
        i = np.maximum(np.abs(f.Sf) / f.vm[a], np.abs(f.St) / f.vm[b]) / c.branch[:, RATEA] * 100
    return np.where((c.branch[:, BSTAT] > 0) & (c.branch[:, RATEA] > 0), np.nan_to_num(i), 0.0)


def _current(job):
    c, f, name, k = job
    i = currents(c, power_flow(c, f, int(k), name not in light.STRESS, SWITCH))
    return int(k), int(i.argmax()), float(i.max())


COLS = ["outage", "status", "lost_gen_mw", "isolated_load_mw", "shunt_removed_mvar", "excess_mw", "excess_mvar", "min_voltage", "max_voltage", "max_loading_pct", "violations"]


def screen(pool, c, f, name):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0)
    jobs = [(c, f, name, ks[i : i + 16]) for i in range(0, len(ks), 16)]
    return pd.DataFrame([z for b in pool.map(_batch, jobs) for z in b], columns=COLS)


def summary(p, c, f, name, plan, event):
    n0, v = violations(c, f, A.VNORM), f.vm[c.bus[:, BKV] > 60]
    bad = event[(event.violations.map(len) > 0) | ~event.status.isin(["ok", "islanded"]) | (event[["excess_mw", "excess_mvar"]] > 1e-3).any(axis=1)]
    from ..stability import dynamics as dy

    fl = fq.fleet(c, f, dy.governors(p.c))
    return dict(block=name, case=plan, load_mw=c.bus[:, PD].sum(), losses_mw=f.losses, plants=len(fl.bus), governor_room_mw=fl.room.sum(), vmin=v.min(), vmax=v.max(), loading_pct=f.loading(c).max(),
                n0=len(n0), n1=int(event.violations.map(len).sum()), outages=len(event), unsolved=int(event.status.eq("diverged").sum()), slack_limit_cases=int((event[["excess_mw", "excess_mvar"]] > 1e-3).any(axis=1).sum()),
                islanded=int(event.status.eq("islanded").sum()), isolated_load_cases=int((event.isolated_load_mw > 1e-6).sum()), max_isolated_load_mw=event.isolated_load_mw.max(),
                n1_vmin=event.min_voltage.min(), n1_vmax=event.max_voltage.max(), n1_loading_pct=event.max_loading_pct.max(), above_margin=int((event.max_loading_pct > MARGIN + 1e-6).sum()),
                status="pass" if not len(bad) and not n0 and max(slack_excess(c, f)) <= 1e-3 else "FAIL")


def main(names=None):
    """Screen without the margin uprates and choose them."""
    OUT.mkdir(parents=True, exist_ok=True)
    p, rows, events, kept = planner(), [], [], []
    names = names or list(blocks())
    with ProcessPoolExecutor(int(os.environ.get("STUDY_WORKERS", 5))) as pool:
        for name in names:
            ref = None
            for plan in ("reference", "F"):
                c, f, _ = case(p, name, plan, ref, margin=False)
                ref = c if ref is None else ref
                e = screen(pool, c, f, name)
                rows.append(summary(p, c, f, name, plan, e))
                print(rows[-1], flush=True)
                kept.append((c, f, name, plan, dict(pool.map(_hot, [(c, f, name, k) for k in e[e.max_loading_pct > MARGIN].outage]))))
                for x in violations(c, f, A.VNORM):
                    print("  intact", x[0], branch_label(c, x[1]) if x[0] == "thermal" else c.label(x[1]), round(x[2], 4), flush=True)
                for z in e[e.violations.map(len) > 0].itertuples():
                    print("  outage", z.outage, branch_label(c, z.outage), [(a, branch_label(c, b) if a == "thermal" else c.label(b), round(v, 3)) for a, b, v in z.violations[:4]], flush=True)
                events.append(e.assign(block=name, case=plan))
        before = pd.concat(events, ignore_index=True)
        pd.DataFrame(rows).to_csv(OUT / "security_before_margin.csv", index=False)
        before.to_csv(OUT / "outages_before_margin.csv", index=False)
        found = uprates(p, kept).assign(found=DESIGN)
        found.to_csv(OUT / "margin_uprates.csv", index=False)
        print(found.round(3).to_string(), flush=True)


def final(names=None):
    """The screen at the four main operating points with every uprate, including those that `other_blocks` adds."""
    p, rows, events = planner(), [], []
    with ProcessPoolExecutor(int(os.environ.get("STUDY_WORKERS", 5))) as pool:
        for name in names or list(blocks()):
            ref = None
            for plan in ("reference", "F"):
                c, f, _ = case(p, name, plan, ref)
                ref = c if ref is None else ref
                e = screen(pool, c, f, name)
                # At 0.90 pu or more, only an outage above 85 % of the MVA rating can reach MARGIN in current
                amps = pd.DataFrame(list(pool.map(_current, [(c, f, name, k) for k in e[e.max_loading_pct > 85].outage])), columns=["outage", "current_branch", "max_current_pct"])
                e = e.merge(amps, on="outage", how="left").astype({"current_branch": "Int64"})
                rows.append(summary(p, c, f, name, plan, e) | dict(n1_current_pct=e.max_current_pct.max(), above_margin_in_current=int((e.max_current_pct > MARGIN).sum()), max_lost_generation_mw=e.lost_gen_mw.max()))
                print(rows[-1], flush=True)
                events.append(e.assign(block=name, case=plan))
    return pd.DataFrame(rows), pd.concat(events, ignore_index=True)


LOW_LOAD = (748, 63, 607, 618)  # the outages that break a voltage limit at low load unless all support is in service


def low_load(p):
    """Those outages with the peak devices off, as in the first design, with all devices on, and with the added bank switching."""
    rows = []
    for name in light.STRESS:
        ref = {}
        for plan in ("reference", "F"):
            for step, sets, switch in (("peak devices off", light.DEVICES, light.SWITCH), ("all devices on", support(), light.SWITCH), ("all devices on, bank at Alice switched", support(), SWITCH)):
                c, f, _ = case(p, name, plan, ref.get(step), statcom=sets)
                ref.setdefault(step, c)
                for k in LOW_LOAD:
                    e = dict(zip(COLS, light.evaluate(c, f, k, switch)))
                    rows.append(dict(block=name, case=plan, support=step, outage=k, label=branch_label(c, k), min_voltage=e["min_voltage"], max_voltage=e["max_voltage"], bank_opened_mvar=e["shunt_removed_mvar"], violations=len(e["violations"])))
    return pd.DataFrame(rows)


def uprates(p, kept):
    """One rating step for each branch above MARGIN, with its cost. A branch that already has the step gets a second one."""
    rows, step = {}, 1 + A.ECON["uprate"]
    for c, _, _, _, hot in kept:
        for k, ld in hot.items():
            for i in np.flatnonzero(ld > MARGIN):
                r = rows.setdefault(int(i), dict(branch=int(i), label=branch_label(p.c, int(i)), original_mva=p.c.branch[i, RATEA], present_mva=0.0, highest_pct=0.0, outages=0))
                r["present_mva"] = max(r["present_mva"], c.branch[i, RATEA])
                r["highest_pct"], r["outages"] = max(r["highest_pct"], ld[i]), r["outages"] + 1
    for r in rows.values():
        r["revised_mva"] = r["present_mva"] + r["original_mva"] * (step - 1)
        r["capital_usd"] = uprate_capex(p.c, r["branch"])
        r["annual_usd"] = r["capital_usd"] * crf(A.ECON["life_grid"])
    return pd.DataFrame(sorted(rows.values(), key=lambda r: -r["highest_pct"]), columns=["branch", "label", "original_mva", "present_mva", "revised_mva", "highest_pct", "outages", "capital_usd", "annual_usd"])


if __name__ == "__main__":
    if sys.argv[1:] == ["final"]:
        a, b = final()
        a.to_csv(OUT / "security.csv", index=False)
        b.to_csv(OUT / "outages.csv", index=False)
        print(a.T.to_string())
    else:
        main()
        low_load(planner()).to_csv(OUT / "low_load_voltage.csv", index=False)
