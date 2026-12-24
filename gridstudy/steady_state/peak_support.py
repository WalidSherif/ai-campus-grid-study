"""Shared peak corrective screen for the reference and Plan F.

Uses the light-load support as a starting point, restores live thermal minima,
disconnects idle machines and tests the two peak hours with absolute AC limits.
"""

from __future__ import annotations

import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import json
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from . import validate
from . import voltage_support as light
from ..core.grid import BKV, BS, BSTAT, GBUS, PG, PMAX, RATEA, RESULTS, VG
from ..core.security import branch_label, incremental, n1, slack_excess, violations

OUT = RESULTS / "peak_support"
PEAKS = ("system peak", "evening peak")
REFERENCE = {"tag": "reference", "l": None, "r": None}
# Internal indices. The same devices are connected to both grids during both
# peaks. Sonora replaces the small standalone evening sensitivity in this test.
EXTRA = {
    253: 100,
    289: 30,
    298: 25,
    26: 75,
    28: 75,
    55: 20,
    232: 5,
    626: 25,
    384: 50,
    558: 75,
    405: 50,
    342: 50,
    67: 25,
    346: 35,
    401: 30,
    498: 25,
    548: 25,
    926: 30,
}
WIRES = (577, 579, 742, 1311, 1312, 1591, 1906, 2089, 3032)
# Fixed post-outage responses, identical for both grids and both peaks.
# Sectionalization, switching times and control feasibility are unverified.
SETPOINT = {296: (346, 0.98)}
SWITCH = {891: (662, 0.25)}


def build(p, name, plan, reference=None):
    if set(light.DEVICES) & set(EXTRA) or set(EXTRA) & set(p.c.gen[:, GBUS]):
        raise ValueError("A peak device would duplicate an existing voltage control")
    c = validate.plan_case(
        p,
        t=validate.blocks()[name],
        **plan,
        idle_off=True,
        statcom={**light.DEVICES, **EXTRA},
    )
    starts = light.commit(c, p)
    if reference is not None:
        c.bus[(reference.bus[:, BS] == 0) & (c.bus[:, BS] > 0), BS] = 0
    f, _ = validate.vset_fix(c)
    if not f.converged or light.thermal_shortfall(c, p) > 1e-5:
        raise RuntimeError("Unable to establish a peak dispatch within unit minima")
    branches = list(light.REINFORCE) + list(WIRES)
    if (
        len(set(branches)) != len(branches)
        or set(branches) & set(light.frozen_branches())
        or (c.branch[branches, RATEA] != p.c.branch[branches, RATEA]).any()
    ):
        raise ValueError("Duplicate rating increase")
    c.branch[branches, RATEA] *= 1 + A.ECON["uprate"]
    return c, f, starts


def controlled_case(c, k):
    """Apply event-specific controls to a copy, keeping the intact case unchanged."""
    if k not in SWITCH and k not in SETPOINT:
        return c, 0.0
    changed = c.copy()
    removed = 0.0
    if k in SWITCH:
        b, fraction = SWITCH[k]
        if c.bus[b, BS] <= 0:
            raise RuntimeError("Expected the local shunt to be in service")
        removed = c.bus[b, BS] * fraction
        changed.bus[b, BS] -= removed
    if k in SETPOINT:
        b, target = SETPOINT[k]
        if b not in EXTRA or (c.gen[:, GBUS] == b).sum() != 1:
            raise RuntimeError("Expected one independent voltage controller")
        changed.gen[c.gen[:, GBUS] == b, VG] = target
    return changed, removed


def evaluate(c, f, k, switch=light.SWITCH):
    """Evaluate the post-switching steady state using the intact initial voltage."""
    changed, removed = controlled_case(c, k)
    z = light.evaluate(changed, f, k, switch)
    return (*z[:4], removed + z[4], *z[5:])


def responses(c, f):
    """Show the counterfactual outcome before each peak-specific action."""
    rows = []
    for k in sorted(SETPOINT.keys() | SWITCH.keys()):
        before = light.evaluate(c, f, k)
        after = evaluate(c, f, k)
        b = SETPOINT[k][0] if k in SETPOINT else SWITCH[k][0]
        rows.append(
            {
                "outage": k,
                "bus": b,
                "label": c.label(b),
                "outage_label": branch_label(c, k),
                "statcom_target_pu": SETPOINT[k][1] if k in SETPOINT else None,
                "removed_mvar": after[4],
                "loading_before_pct": before[9],
                "loading_after_pct": after[9],
                "max_before_pu": before[8],
                "max_after_pu": after[8],
                "n1_before": len(before[-1]),
                "n1_after": len(after[-1]),
            }
        )
    return pd.DataFrame(rows)


def _batch(job):
    c, f, ks = job
    return [evaluate(c, f, int(k)) for k in ks]


def screen(pool, c, f, ks=None):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0) if ks is None else np.asarray(ks)
    # Complete the known critical cases first, then cover the whole network.
    priority = [
        353,
        814,
        815,
        2448,
        2354,
        29,
        535,
        607,
        2823,
        30,
        423,
        566,
        710,
        748,
        749,
        891,
        1311,
        1312,
        1515,
        1949,
        1959,
        2035,
        3011,
    ]
    ks = np.r_[[k for k in priority if k in ks], ks[~np.isin(ks, priority)]].astype(int)
    jobs = ((c, f, ks[i : i + 16]) for i in range(0, len(ks), 16))
    start = time.monotonic()
    data = []
    for batch in pool.map(_batch, jobs):
        for z in batch:
            if z[-1] or z[1] == "diverged" or max(z[5:7]) > 1e-3:
                print("exception", z, flush=True)
        data.extend(batch)
        if len(data) % 512 == 0:
            print(
                len(data),
                "outages",
                round(time.monotonic() - start, 1),
                "s",
                flush=True,
            )
    return pd.DataFrame(
        data,
        columns=[
            "outage",
            "status",
            "lost_gen_mw",
            "isolated_load_mw",
            "shunt_removed_mvar",
            "excess_mw",
            "excess_mvar",
            "min_voltage",
            "max_voltage",
            "max_loading_pct",
            "violations",
        ],
    ).sort_values("outage")


def price(c):
    """Charge the existing light package once and show peak additions separately."""
    e = A.ECON
    prior = light.price(c)
    changes = [
        {
            "branch": k,
            "label": branch_label(c, k),
            "capex_usd": light.uprate_capex(c, k),
        }
        for k in WIRES
    ]
    grid = sum(row["capex_usd"] for row in changes)
    units = sum(EXTRA.values()) * e["statcom_per_mvar"]
    annual = units * light.crf(e["life_statcom"]) + grid * light.crf(e["life_grid"])
    return {
        "statcom_mvar": sum(EXTRA.values()),
        "locations": len(EXTRA),
        "statcom_usd": units,
        "grid_usd": grid,
        "capital_usd": units + grid,
        "annual_usd": annual,
        "uprates": changes,
        "combined_statcom_mvar": sum(EXTRA.values()) + prior["statcom_mvar"],
        "combined_locations": len(EXTRA) + prior["locations"],
        "combined_uprates": len(WIRES) + len(prior["uprates"]),
        "combined_capital_usd": prior["capital_usd"] + units + grid,
        "combined_annual_usd": prior["annual_usd"] + annual,
        "scope": [
            "Peak additions are common to the no-project and F grids. The combined cost includes the light-load package once.",
            "The Sonora device is included here. Do not add the standalone Sonora sensitivity again.",
            "Peak-only devices are unavailable in the two light-load simulations. Additional line ratings at unchanged impedance cannot worsen those thermal margins.",
            "Installed capital and annual capital recovery only. Reserve, starts, switching and revised fuel costs are outside this screen.",
        ],
    }


def original_oilton(p):
    """Reproduce the two idle-off project exposures before adding support or enforcing PMIN."""
    ref, rf, _, c, f, _ = validate.solved_pair(
        p, validate.blocks()[PEAKS[0]], light.design(), idle_off=True
    )
    if not (rf.converged and f.converged):
        raise RuntimeError("Original peak dispatch failed to converge")
    uncorrected, status = n1(c, f, outages=[814, 815], workers=1)
    if status.status.eq("diverged").any():
        raise RuntimeError("Original Oilton check failed to converge")
    raw = incremental(uncorrected, ref, rf, 1000.0)
    raw["label"] = [
        c.label(i) if kind != "thermal" else branch_label(c, i)
        for i, kind in zip(raw.element, raw.type)
    ]
    return raw


def actions(c, f, starts):
    rows = []
    for b, rating in {**light.DEVICES, **EXTRA}.items():
        g = c.gen[c.gen[:, GBUS] == b]
        if len(g) != 1 or abs(f.Qg[b]) > rating + 1e-3:
            raise ValueError(f"Invalid reactive output at {b}")
        rows.append(
            {
                "device": "STATCOM",
                "bus": b,
                "label": c.label(b),
                "scope": "peak" if b in EXTRA else "light package",
                "mvar_rating": rating,
                "setpoint_pu": g[0, VG],
                "mvar": f.Qg[b],
                "mw": 0,
            }
        )
    for i in starts:
        bus = int(c.gen[i, GBUS])
        rows.append(
            {
                "device": f"generator {i}",
                "bus": bus,
                "label": c.label(bus),
                "scope": "commitment",
                "mw_rating": c.gen[i, PMAX],
                "mw": c.gen[i, PG],
            }
        )
    return pd.DataFrame(rows)


def summarize(c, f, p, starts, event):
    active = np.flatnonzero(c.branch[:, BSTAT] > 0)
    if not np.array_equal(np.sort(event.outage), active):
        raise ValueError("Peak screen requires every live branch exactly once")
    n0 = violations(c, f, A.VNORM)
    bad = int(event.violations.map(len).sum())
    metrics = event[
        ["min_voltage", "max_voltage", "max_loading_pct", "excess_mw", "excess_mvar"]
    ]
    unresolved = (
        ~event.status.isin(["ok", "islanded"]) | ~np.isfinite(metrics).all(axis=1)
    ).sum()
    slack = int(event[["excess_mw", "excess_mvar"]].gt(1e-3).any(axis=1).sum())
    reserve = light.room(c)
    shortfall = light.thermal_shortfall(c, p)
    ok = (
        not (n0 or bad or unresolved or slack)
        and max(slack_excess(c, f)) <= 1e-3
        and shortfall <= 1e-5
        and reserve >= light.RESERVE_MW
    )
    v = f.vm[c.bus[:, BKV] > 60]
    return {
        "starts": len(starts),
        "pmin_shortfall_mw": shortfall,
        "reserve_mw": reserve,
        "vmin": v.min(),
        "vmax": v.max(),
        "intact_max_loading_pct": f.loading(c).max(),
        "n0": len(n0),
        "n1": bad,
        "outages": len(event),
        "unsolved": unresolved,
        "slack_limit_cases": slack,
        "islanded": event.status.eq("islanded").sum(),
        "isolated_load_cases": event.isolated_load_mw.gt(1e-6).sum(),
        "max_isolated_load_mw": event.isolated_load_mw.max(),
        "min_n1_pu": event.min_voltage.min(),
        "max_n1_pu": event.max_voltage.max(),
        "max_n1_loading_pct": event.max_loading_pct.max(),
        "status": "pass" if ok else "FAIL",
    }


def main(workers=4):
    OUT.mkdir(parents=True, exist_ok=True)
    p = light.Planner(light.apply(light.load_case()))
    summary, tables, controls, reactive = [], [], [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for name in PEAKS:
            reference = None
            for plan in (REFERENCE, light.design()):
                c, f, starts = build(p, name, plan, reference)
                if reference is None:
                    reference = c
                fields = {"block": name, "case": plan["tag"]}
                print(
                    name,
                    plan["tag"],
                    light.room(c),
                    starts,
                    violations(c, f, A.VNORM),
                    flush=True,
                )
                event = screen(pool, c, f)
                summary.append({**fields, **summarize(c, f, p, starts, event)})
                print(summary[-1], flush=True)
                controls.append(actions(c, f, starts).assign(**fields))
                reactive.append(responses(c, f).assign(**fields))
                tables.append(event.assign(**fields))
    original_oilton(p).to_csv(OUT / "oilton_before.csv", index=False)
    pd.DataFrame(summary).to_csv(OUT / "corrected.csv", index=False)
    pd.concat(controls, ignore_index=True).to_csv(OUT / "actions.csv", index=False)
    pd.concat(reactive, ignore_index=True).to_csv(OUT / "responses.csv", index=False)
    pd.concat(tables, ignore_index=True).to_csv(OUT / "outages.csv", index=False)
    (OUT / "capital.json").write_text(
        json.dumps(price(p.c), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    main(parser.parse_args().workers)
