"""Outage screen of the final configuration in the 20 blocks that are not one of the four main operating points.

    python -m gridstudy.steady_state.other_blocks

`integrated` designs the uprates and the voltage support at the four binding points. The 20 other blocks test a design that
never saw them. Each connected branch opens once on each grid.

A branch above 95 % of its rating after an outage gets one rating step on both grids, as at the four points. A rating changes no
flow, so only the outages in which such a branch carried the highest loading or current are repeated.

At the four points a few outages switch one named capacitor bank or move one set point. Those actions were chosen for the
load of these points. Where they do not hold the voltage in another block, existing banks switch in sections after the
outage, the one with the largest effect on the worst bus first (`sections`). The result keeps the violations before this step.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse.linalg import splu

from ..core import assumptions as A
from ..core.acpf import admittance, solve
from ..core.grid import BKV, BS, BSTAT, BTYPE, GBUS, GSTAT, RATEA
from ..core.security import balanced, branch_label, outage_flow, slack_excess, violations
from ..planning.stage_optimize import planner
from . import integrated as final
from . import peak_support as peak
from . import voltage_support as light
from .validate import blocks

OUT = final.OUT
SECTION = 0.25  # part of a bank that switches at once, the smallest section used at the four main points
EFFECT = 1e-3  # pu, a section has to move the voltage of the worst bus by at least this much
MOVES = 16  # sections that may switch after one outage, four full banks


def effect(g, r, b):
    """Change of the voltage at bus b in pu for one Mvar at every bus, from the power flow equations at the solution r."""
    live, kind = np.isfinite(r.vm), g.bus[:, BTYPE]
    held = np.zeros(len(g.bus), bool)
    held[g.gen[g.gen[:, GSTAT] > 0, GBUS].astype(int)] = True
    held &= (kind == 2) & live & ~r.limits[0] & ~r.limits[1]  # units that still regulate their voltage
    angle, volt = np.flatnonzero(live & (kind != 3)), np.flatnonzero(live & (kind != 3) & ~held)
    out = np.zeros(len(g.bus))
    if b not in volt:
        return out
    V = np.where(live, r.V, 1.0)
    Y = admittance(g)[0]
    dv, unit = sp.diags(V), sp.diags(V / np.abs(V))
    current = Y @ V
    m = (dv @ (Y @ unit).conj() + sp.diags(current.conj()) @ unit).tocsr()
    a = (1j * dv @ (sp.diags(current) - Y @ dv).conj()).tocsr()
    J = sp.bmat([[a[angle][:, angle].real, m[angle][:, volt].real], [a[volt][:, angle].imag, m[volt][:, volt].imag]], "csc")
    row = np.zeros(J.shape[0])
    row[len(angle) + np.searchsorted(volt, b)] = 1.0
    out[volt] = splu(J.T.tocsc()).solve(row)[len(angle) :] / g.baseMVA
    return out


def sections(g, r, full):
    """Switch existing capacitor banks after the outage until every voltage is back inside its limits.

    The bus furthest outside a limit is treated first, one section at a time, each time by the bank whose section moves its
    voltage most. A section that makes the worst voltage of the grid worse is taken back.
    `full` holds the size of every bank. Returns the case, its flow and the change in Mvar at each bus."""
    grid, low, high = g.bus[:, BKV] > 60, *A.VPOST
    start, barred = g.bus[:, BS].copy(), np.zeros(len(g.bus), bool)
    for _ in range(MOVES):
        v = np.where(grid & np.isfinite(r.vm), r.vm, 1.0)
        under, over = low - v.min(), v.max() - high
        if max(under, over) <= 1e-6:
            break
        up = under >= over
        room = np.where(up, full - g.bus[:, BS], g.bus[:, BS])
        section = np.where((full > 0) & (room > 1e-6) & ~barred, np.minimum(SECTION * full, room), 0.0)
        gain = effect(g, r, int(v.argmin() if up else v.argmax())) * section
        b = int(gain.argmax())
        if gain[b] < EFFECT:
            break
        step = section[b] * (1 if up else -1)
        g.bus[b, BS] += step
        q = solve(g, r.V, limits=r.limits)
        w = q.vm[grid & np.isfinite(q.vm)] if q.converged else [0.0]
        if max(low - np.min(w), np.max(w) - high) > max(under, over) + 1e-6:  # the step makes the worst voltage worse
            g.bus[b, BS] -= step
            barred[b] = True
        else:
            r = q
    return g, r, g.bus[:, BS] - start


COLS = [*final.COLS, "violations_before_switching", "first_vmin", "first_vmax", "banks_mvar", "loading_branch", "current_branch", "max_current_pct", "above_margin"]


def evaluate(c, f, k, full):
    """One outage with the actions of the four main points, and with switched bank sections if those are not enough."""
    run = light.corrected_flow(c, f, k, final.SWITCH)
    e = light.record(k, *run)
    bank = k not in peak.SWITCH or c.bus[peak.SWITCH[k][0], BS] > 0
    if (e[1] == "diverged" or e[-1]) and bank and (k in peak.SETPOINT or k in peak.SWITCH):
        changed, removed = peak.controlled_case(c, k)
        g, r, lost, switched = light.corrected_flow(changed, f, k, final.SWITCH)
        run = g, r, lost, removed + switched
        e = light.record(k, *run)
    first, steps = (len(e[-1]), e[7], e[8]), {}
    if e[1] != "diverged" and any(kind != "thermal" for kind, _, _ in e[-1]):
        g, r, lost = outage_flow(c, f.V, k, f.limits, main_island=True)
        g, r, moved = sections(g, r, full)
        if slack_excess(g, r)[0] > 1e-3:
            r = balanced(g, r.V, rounds=6)
        steps = {int(b): round(float(moved[b]), 2) for b in np.flatnonzero(moved)}
        run = g, r, lost, -sum(steps.values())
        e = light.record(k, *run)
    g, r = run[:2]
    if e[1] == "diverged":
        return (*e, *first, "", -1, -1, np.nan, "")
    load, amps = r.loading(g), final.currents(g, r)
    above = {int(b): round(float(load[b]), 4) for b in np.flatnonzero(load > final.MARGIN)}
    return (*e, *first, json.dumps(steps) if steps else "", int(load.argmax()), int(amps.argmax()), float(amps.max()), json.dumps(above) if above else "")


def _batch(job):
    c, f, ks, full = job
    return [evaluate(c, f, int(k), full) for k in ks]


def screen(pool, c, f, full, ks=None):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0) if ks is None else np.asarray(ks)
    jobs = [(c, f, ks[i : i + 40], full) for i in range(0, len(ks), 40)]
    return pd.DataFrame([z for b in pool.map(_batch, jobs) for z in b], columns=COLS)


def extend(p, runs):
    """Add the branches above MARGIN in these blocks to the uprates of the design and return the new rows."""
    kept = []
    for c, f, t, plan, _, e in runs:
        hot = {}
        for z in e[e.above_margin != ""].itertuples():
            load = np.zeros(len(c.branch))
            for b, x in json.loads(z.above_margin).items():
                load[int(b)] = x
            hot[z.outage] = load
        kept.append((c, f, t, plan, hot))
    d = pd.read_csv(OUT / "margin_uprates.csv")
    d = d[d.found == final.DESIGN]
    new = final.uprates(p, kept).assign(found="other blocks")
    if set(new.branch) & set(d.branch):
        raise RuntimeError("A branch would need a second margin step")
    (pd.concat([d, new], ignore_index=True) if len(new) else d).to_csv(OUT / "margin_uprates.csv", index=False)
    return new


def main(ts=None):
    p, runs, rows, kept = planner(), [], [], []
    ts = [t for t in range(len(p.prof)) if t not in blocks().values()] if ts is None else ts
    with ProcessPoolExecutor(int(os.environ.get("STUDY_WORKERS", 5))) as pool:
        for t in ts:
            ref = None
            for plan in ("reference", "F"):
                c, f, _ = final.case(p, int(t), plan, ref, margin=final.DESIGN)
                ref = c if ref is None else ref
                full = np.maximum(np.r_[p.c.bus[:, BS], np.zeros(len(c.bus) - len(p.c.bus))], c.bus[:, BS])
                runs.append((c, f, int(t), plan, full, screen(pool, c, f, full)))
                e = runs[-1][-1]
                print(t, plan, "highest loading", round(e.max_loading_pct.max(), 2), "voltage", round(e.min_voltage.min(), 4), round(e.max_voltage.max(), 4), "violations", int(e.violations.map(len).sum()), flush=True)
        new = extend(p, runs)
        print(new.round(3).to_string(), flush=True)
        for c, f, t, plan, full, e in runs:
            before = e.max_loading_pct.max()
            c.branch[new.branch, RATEA] = new.revised_mva
            again = e[e.loading_branch.isin(new.branch) | e.current_branch.isin(new.branch)].outage
            if len(again):
                e = pd.concat([e[~e.outage.isin(again)], screen(pool, c, f, full, again)]).sort_values("outage", ignore_index=True)
            first = e.violations_before_switching > 0
            rows.append(final.summary(p, c, f, t, plan, e) | dict(n1_current_pct=e.max_current_pct.max(), loading_before_added_uprates_pct=before, outages_with_switching=int(e.banks_mvar.ne("").sum()), outages_beyond_limits_before=int(first.sum()), violations_before=int(e.violations_before_switching.sum())))
            print(rows[-1], flush=True)
            near = e[(e.violations.map(len) > 0) | ~e.status.isin(["ok", "islanded"]) | (e.max_loading_pct > final.MARGIN) | first]
            kept.append(near.assign(block=t, case=plan, label=[branch_label(c, int(k)) for k in near.outage]))
            for z in near[near.violations.map(len) > 0].itertuples():
                print("  outage", z.outage, [(a, branch_label(c, b) if a == "thermal" else c.label(b), round(v, 3)) for a, b, v in z.violations[:4]], flush=True)
    return pd.DataFrame(rows), pd.concat(kept, ignore_index=True)


if __name__ == "__main__":
    a, b = main([int(x) for x in sys.argv[1:]] or None)
    a.to_csv(OUT / "other_blocks.csv", index=False)
    b.to_csv(OUT / "other_blocks_near_limit.csv", index=False)
