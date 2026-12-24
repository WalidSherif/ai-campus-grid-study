"""Replay idle-off Plan F and test a committed reserve and voltage support alternative.

Use the saved economic dispatch as a starting point. The corrective screen
requires absolute limits on both grids, with no materiality exemption.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.acpf import solve
from ..core.grid import (
    BKV,
    BS,
    BSTAT,
    BTYPE,
    GBUS,
    GSTAT,
    PG,
    PMAX,
    PMIN,
    RATEA,
    RESULTS,
    VG,
    load_case,
)
from ..planning.optimize import Planner, crf, uprate_capex
from ..core.security import (
    _pool,
    balanced,
    branch_label,
    dispatchable,
    outage_flow,
    redispatch,
    slack_excess,
    violations,
)
from ..planning.stage_baseline_plan import apply, frozen_branches
from .validate import blocks, check, plan_case, vset_fix

OUT = RESULTS / "voltage_support"
# Fixed candidate at weak intact buses, then the weak areas in outages
# 814/815 and 2354. Internal bus indices. No generator shares these buses.
DEVICES = {
    472: 100,
    101: 125,
    1964: 75,
    119: 25,
    14: 15,
    1980: 75,
    376: 75,
    98: 50,
    684: 50,
    1502: 300,
    1237: 150,
    374: 200,
    1478: 200,
    387: 100,
    1855: 150,
    1375: 150,
}
REINFORCE = [576, 1773, 1853, 2451, 3200, 3202]
# Candidate switched banks. Bay City needs two equal sections, since removing
# its full bank creates undervoltage after the transformer outage.
SWITCH = {29: (15, 1.0), 535: (490, 1.0), 607: (554, 1.0), 2823: (1669, 0.5)}
RESERVE_MW = 2400.0
STRESS = ("high renewables, low load", "lightest load")


def design():
    f = json.loads((RESULTS / "validate/plan_F.json").read_text())
    if (
        f["bess_mw"]
        or f["statcom"]
        or sorted(f["final_uprates"]) != [447, 2941]
        or (f["load_poi"], f["re_poi"]) != (1502, 311)
    ):
        raise ValueError("Reassess the support package for the changed Plan F")
    return {
        "tag": "F",
        "l": f["load_poi"],
        "r": f["re_poi"],
        "upgrades": f["final_uprates"],
    }


def room(c):
    on = dispatchable(c)
    return float((c.gen[on, PMAX] - c.gen[on, PG]).sum())


def commit(c, p, target=RESERVE_MW):
    """Restore thermal minimums, then start extra units in fuel-cost order."""
    g = c.gen
    online = p.disp[g[p.disp, GSTAT] > 0]
    g[online, PMIN] = p.c.gen[online, PMIN]
    shortfall = (g[online, PMIN] - g[online, PG]).clip(0)
    g[online, PG] += shortfall
    if abs(redispatch(c, -shortfall.sum())) > 1e-5:
        raise ValueError("Insufficient downward flexibility for thermal minimums")
    starts = []
    for i in p.disp[np.argsort(p.mc)]:
        if room(c) >= target:
            break
        if g[i, GSTAT] > 0:
            continue
        g[i, GSTAT] = 1
        c.bus[int(g[i, GBUS]), BTYPE] = 2
        g[i, PMIN] = max(0.25 * g[i, PMAX], p.c.gen[i, PMIN])
        g[i, PG] = g[i, PMIN]
        if abs(redispatch(c, -g[i, PG])) > 1e-5:
            raise ValueError("Insufficient downward flexibility")
        starts.append(int(i))
    if room(c) < target:
        raise ValueError("Insufficient thermal capacity")
    return starts


def thermal_shortfall(c, p):
    """Maximum active-power deficit below a live thermal unit's minimum, MW."""
    ids = p.disp[c.gen[p.disp, GSTAT] > 0]
    floor = np.maximum(p.c.gen[ids, PMIN], c.gen[ids, PMIN])
    return float(np.max(floor - c.gen[ids, PG], initial=0))


def build(p, t, plan, reference=None):
    c = plan_case(p, t=t, **plan, idle_off=True, statcom=DEVICES)
    starts = commit(c, p)
    if reference is not None:
        c.bus[(reference.bus[:, BS] == 0) & (c.bus[:, BS] > 0), BS] = 0
    f, _ = vset_fix(c)
    if not f.converged:
        raise RuntimeError("Unsolved corrective dispatch")
    if thermal_shortfall(c, p) > 1e-5:
        raise RuntimeError("Corrective dispatch violates a thermal unit minimum")
    return c, f, starts


def corrected_flow(c, f, k, switch=SWITCH):
    """Case and flow after one outage with the prescribed bank switching, the lost generation and the Mvar switched off."""
    g, r, lost = outage_flow(c, f.V, k, f.limits, main_island=True)
    switched = 0.0
    if k in switch and r.converged:
        b, fraction = switch[k]
        if r.vm[b] > A.VPOST[1] and g.bus[b, BS] > 0:
            switched = g.bus[b, BS] * fraction
            g.bus[b, BS] -= switched
            r = solve(g, r.V, limits=r.limits)
    if r.converged and slack_excess(g, r)[0] > 1e-3:
        r = balanced(g, r.V, rounds=6)
    return g, r, lost, switched


def record(k, g, r, lost, switched):
    """One row of the outage table."""
    if not r.converged:
        return (
            k,
            "diverged",
            lost,
            r.lost_load,
            switched,
            np.nan,
            np.nan,
            np.nan,
            np.nan,
            np.nan,
            [],
        )
    v = r.vm[g.bus[:, BKV] > 60]
    return (
        k,
        r.status,
        lost,
        r.lost_load,
        switched,
        *slack_excess(g, r),
        np.nanmin(v),
        np.nanmax(v),
        r.loading(g).max(),
        violations(g, r, A.VPOST),
    )


def evaluate(c, f, k, switch=SWITCH):
    return record(k, *corrected_flow(c, f, k, switch))


def _batch(job):
    c, r, ks = job
    return [evaluate(c, r, int(k)) for k in ks]


def screen(c, r):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0)
    runs = _pool().map(_batch, ((c, r, ks[i : i + 32]) for i in range(0, len(ks), 32)))
    cols = [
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
    ]
    return pd.DataFrame([row for batch in runs for row in batch], columns=cols)


def corrected(p):
    rows, actions, outputs = [], [], []
    if set(REINFORCE).intersection(frozen_branches()):
        raise ValueError("A shared reinforcement is already included in the baseline")
    for name in STRESS:
        t = blocks()[name]
        ref = None
        for label, plan in (
            ("reference", {"tag": "reference", "l": None, "r": None}),
            ("F", design()),
        ):
            c, f, starts = build(p, t, plan, ref)
            if ref is None:
                ref = c
            for k in REINFORCE:
                if c.branch[k, RATEA] != p.c.branch[k, RATEA]:
                    raise ValueError(f"Branch {k} already upgraded in the economic dispatch")
                c.branch[k, RATEA] *= 1 + A.ECON["uprate"]
            event = screen(c, f)
            n0 = violations(c, f, A.VNORM)
            unresolved = int(event.status.eq("diverged").sum())
            limits = int((event[["excess_mw", "excess_mvar"]] > 1e-3).any(axis=1).sum())
            n1 = int(event.violations.map(len).sum())
            passed = (
                not (n0 or n1 or unresolved or limits)
                and max(slack_excess(c, f)) <= 1e-3
                and room(c) >= RESERVE_MW
            )
            row = {
                "block": name,
                "case": label,
                "starts": len(starts),
                "pmin_shortfall_mw": thermal_shortfall(c, p),
                "reserve_mw": room(c),
                "vmin": f.vm[c.bus[:, BKV] > 60].min(),
                "vmax": f.vm[c.bus[:, BKV] > 60].max(),
                "n0": len(n0),
                "n1": n1,
                "outages": len(event),
                "unsolved": unresolved,
                "slack_limit_cases": limits,
                "islanded": int(event.status.eq("islanded").sum()),
                "status": "pass" if passed else "FAIL",
            }
            print(row, flush=True)
            if not passed:
                print(
                    event[
                        (event.violations.map(len) > 0)
                        | event.status.eq("diverged")
                        | (event.excess_mw > 1e-3)
                        | (event.excess_mvar > 1e-3)
                    ]
                    .head(10)
                    .to_string(),
                    flush=True,
                )
            rows.append(row)
            for b, q in DEVICES.items():
                gen = c.gen[c.gen[:, GBUS] == b]
                if len(gen) != 1 or abs(f.Qg[b]) > q + 1e-3:
                    raise ValueError(f"Invalid reactive dispatch at {b}")
                actions.append(
                    {
                        "block": name,
                        "case": label,
                        "device": "STATCOM",
                        "bus": c.label(b),
                        "rating": q,
                        "setpoint_pu": gen[0, VG],
                        "mvar": f.Qg[b],
                        "mw": 0,
                    }
                )
            for i in starts:
                actions.append(
                    {
                        "block": name,
                        "case": label,
                        "device": f"generator {i}",
                        "bus": c.label(int(c.gen[i, GBUS])),
                        "rating": c.gen[i, PMAX],
                        "mw": c.gen[i, PG],
                    }
                )
            outputs.append(event.assign(block=name, case=label))
    pd.DataFrame(rows).to_csv(OUT / "corrected.csv", index=False)
    pd.DataFrame(actions).to_csv(OUT / "actions.csv", index=False)
    pd.concat(outputs, ignore_index=True).to_csv(OUT / "outages.csv", index=False)


def price(c):
    e = A.ECON
    cost = sum(DEVICES.values()) * e["statcom_per_mvar"]
    upgrades = [
        {"branch": k, "label": branch_label(c, k), "capex_usd": uprate_capex(c, k)}
        for k in REINFORCE
    ]
    wires = sum(u["capex_usd"] for u in upgrades)
    return {
        "statcom_mvar": sum(DEVICES.values()),
        "locations": len(DEVICES),
        "statcom_usd": cost,
        "grid_usd": wires,
        "capital_usd": cost + wires,
        "annual_usd": cost * crf(e["life_statcom"]) + wires * crf(e["life_grid"]),
        "reserve_target_mw": RESERVE_MW,
        "uprates": upgrades,
    }


def replay(p):
    rows, detail = [], []
    for name, t in blocks().items():
        row, bad, _, _ = check(p, name, t, design(), idle_off=True)
        rows.append(row)
        print(row, flush=True)
        if name in STRESS and bad is not None and len(bad):
            detail.append(bad)
    results = pd.DataFrame(rows)
    results.assign(tag="F", iteration=0).to_csv(
        RESULTS / "validate/summary_idle_units_off.csv", index=False
    )
    results[results.block.isin(STRESS)].to_csv(OUT / "idle_off.csv", index=False)
    evidence = pd.concat(detail, ignore_index=True) if detail else pd.DataFrame(
        columns=["outage", "type", "element", "value", "value_before", "origin", "label", "block"]
    )
    evidence.to_csv(OUT / "idle_off_violations.csv", index=False)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    p = Planner(apply(load_case()))
    corrected(p)
    (OUT / "capital.json").write_text(json.dumps(price(p.c), indent=2, default=float))
    replay(p)


if __name__ == "__main__":
    main()
