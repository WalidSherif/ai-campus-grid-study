"""Reprice every archived schedule from nodal DC flows and all non-islanding outages.

Run with `python -m gridstudy.planning.flow_audit`. The calculation bypasses the optimizer's
generator sensitivity matrix, active cuts, slack variables and screening bound.
Each line/block contributes its maximum excess once, even if many outages bind.
"""

import json

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.grid import PMAX, RATEA
from .optimize import FLOW_TOL_MW, OVERLOAD_PRICE, crf, uprate_capex
from .stage_optimize import OUT, planner


def evaluate(p, tag, load, site):
    path = OUT / f"plan_{tag}_{load}_{site}.npz"
    with np.load(path) as archive:
        data = dict(archive)
    if not np.array_equal(data["gens"], p.disp):
        raise ValueError(f"Unexpected generator ordering in {path.name}")
    uprates = data["upgrades"]
    if p.frozen.intersection(uprates) or len(set(uprates)) != len(uprates):
        raise ValueError(f"Duplicate or repeated baseline upgrade in {path.name}")
    limits = p.cap.copy()
    limits[uprates] *= 1 + A.ECON["uprate"]
    injections = p.fixed.copy()
    np.add.at(injections, p.gb, data["dispatch"])
    if load is not None:
        injections[load] -= A.PROJECT["load_mw"]
    if site is not None:
        injections[site] += data["re_mw"] + data["discharge"] - data["charge"]
    imbalance = np.abs(injections.sum(axis=0)).max()
    if imbalance > 1e-5:
        raise ValueError(f"Power balance error of {imbalance} MW in {path.name}")
    base = p.L.flows(injections)
    worst = np.abs(base)
    # Check all pairs in small row groups. Reuse an array to keep memory bounded.
    for start in range(0, len(limits), 128):
        rows = slice(start, start + 128)
        shifts = p.D[rows]
        post = np.empty_like(shifts)
        local = np.arange(len(shifts))
        for t, f in enumerate(base.T):
            np.multiply(shifts, f, out=post)
            post += f[rows, None]
            post[local, start + local] = 0
            np.abs(post, out=post)
            np.maximum(worst[rows, t], post.max(axis=1), out=worst[rows, t])
    excess = np.maximum(worst - limits[:, None], 0)
    ratings = p.c.branch[:, RATEA].copy()
    ratings[uprates] *= 1 + A.ECON["uprate"]
    rated = ratings > 0
    peak_line, peak_outage, peak_block = None, None, None
    if excess.max() > FLOW_TOL_MW:
        peak_line, peak_block = np.unravel_index(excess.argmax(), excess.shape)
        f = base[:, peak_block]
        contingency = np.abs(f[peak_line] + p.D[peak_line] * f)
        contingency[peak_line] = 0
        peak_outage = (
            int(contingency.argmax()) if contingency.max() > abs(f[peak_line]) else -1
        )
    weights = p.prof.weight.to_numpy()
    weighted = excess.sum(axis=0) @ weights
    return {
        "tag": tag,
        "load_poi": load,
        "re_poi": site,
        "upgrades": json.dumps(uprates.tolist()),
        "max_imbalance_mw": imbalance,
        "peak_excess_mw": excess.max(),
        "peak_branch": peak_line,
        "peak_outage": peak_outage,
        "peak_block": peak_block,
        "max_dc_mw_pct_rating": 100 * (worst[rated] / ratings[rated, None]).max(),
        "overload_mwh": weighted,
        "cost_overload": weighted * OVERLOAD_PRICE,
        "cost_grid": sum(uprate_capex(p.c, k) for k in uprates)
        * crf(A.ECON["life_grid"]),
        "cost_fuel": p.mc @ data["dispatch"] @ weights,
    }


def merit_cost(price, size, demand):
    """Fuel cost per hour of serving demand from the cheapest units, without a network."""
    order = np.argsort(price)
    before = np.r_[0, np.cumsum(size[order])[:-1]]
    if demand > size.sum():
        raise ValueError("Demand exceeds the dispatchable capacity")
    return float(np.clip(demand - before, 0, size[order]) @ price[order])


def fuel_value(p):
    """Fuel price paid for the campus and saved by the plants, per time block.

    The last two columns repeat the calculation without line limits, which shows
    how much of the low fuel cost of Plan F comes from congestion.
    """
    names = ("plan_reference_None_None", "plan_A_1502_None", "plan_F_1502_311")
    reference, campus, plan = (dict(np.load(OUT / f"{name}.npz")) for name in names)
    size = p.c.gen[p.disp, PMAX]
    need = reference["dispatch"].sum(axis=0)
    rows = []
    for t, block in p.prof.iterrows():
        fuel = [float(p.mc @ x["dispatch"][:, t]) for x in (reference, campus, plan)]
        load, output = A.PROJECT["load_mw"], float(plan["re_mw"][t])
        free = [merit_cost(p.mc, size, need[t] + x) for x in (0, load, load - output)]
        rows.append({
            "day": block.day, "hour": block.hour, "weight": block.weight,
            "campus_mw": load, "plant_mw": output,
            "campus_price_usd_mwh": (fuel[1] - fuel[0]) / load,
            "plant_value_usd_mwh": (fuel[1] - fuel[2]) / output,
            "campus_fuel_usd_h": fuel[1] - fuel[0], "plan_fuel_usd_h": fuel[2] - fuel[0],
            "campus_fuel_no_limits_usd_h": free[1] - free[0],
            "plan_fuel_no_limits_usd_h": free[2] - free[0],
        })
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "fuel_value.csv", index=False)
    return table


def main():
    p = planner()
    alternatives = pd.read_csv(OUT / "alternatives.csv")
    records = []
    for row in alternatives.itertuples():
        load = None if pd.isna(row.load_poi) else int(row.load_poi)
        site = None if pd.isna(row.re_poi) else int(row.re_poi)
        result = evaluate(p, row.tag, load, site)
        if json.loads(result["upgrades"]) != sorted(map(int, json.loads(row.upgrades))):
            raise ValueError(f"Upgrade mismatch for {row.tag}, {load}, {site}")
        for key in ("cost_overload", "cost_grid", "cost_fuel"):
            error = result[key] - getattr(row, key)
            result[f"{key}_error_usd"] = error
            if abs(error) > 1:
                raise ValueError(
                    f"{key} differs by USD {error:.2f} for {row.tag}, {load}, {site}"
                )
        records.append(result)
    audit = pd.DataFrame(records)
    audit.to_csv(OUT / "flow_audit.csv", index=False)
    fuel_value(p)
    print(
        f"Reconciled {len(audit)} schedules. Largest annual charge difference "
        f"USD {audit.filter(like='_error_usd').abs().max().max():.5f}"
    )


if __name__ == "__main__":
    main()
