"""Compare the two nominal Plan B results with reruns using identical site resources.

python -m gridstudy.planning.site_check   -> results/optimize/site_equal_resource.csv
"""

import json
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from ..core.grid import RESULTS
from .stage_optimize import OUT, PLAN_GAP, planner


def solve(j):
    load, re, equal = j
    p = planner()
    # A worker may serve several jobs, so do not leak a sensitivity into the next solve.
    prior = p.res[re].copy()
    try:
        if equal:
            p.res[re] = 1.0
        s = p.solve([load], [re], bess="none", gap=PLAN_GAP)
    finally:
        p.res[re] = prior
    if s.dispatch is None:
        raise RuntimeError(f"Cannot compare site {re}: {s.status}")
    return {
        "load_poi": load,
        "re_poi": re,
        "re_name": p.c.label(re),
        "equal_resource": equal,
        "status": s.status,
        "n_upgrades": len(s.upgrades),
        "re_gwh": float((s.plant.re_mw * s.plant.weight).sum() / 1e3),
        "gap_usd": max(0, s.log[-1]["objective"] - s.log[-1]["mip_dual_bound"]),
        "cost_musd": sum(v for k, v in s.cost.items() if k != "capex_grid") / 1e6,
    }


def main():
    short = json.loads((RESULTS / "siting" / "shortlist.json").read_text())
    load, sites = short["load"][0], (311, 111)
    nominal = pd.read_csv(OUT / "alternatives.csv")
    nominal = nominal[(nominal.tag == "B") & (nominal.load_poi == load)].set_index(
        "re_poi"
    )
    nominal = nominal.loc[list(sites)].reset_index()
    if (
        len(nominal) != len(sites)
        or not nominal.mip_gap.between(0, PLAN_GAP + 1e-10).all()
    ):
        raise ValueError("Expected one converged nominal Plan B run per site")
    charges = [
        f"cost_{k}" for k in ("grid", "bess", "fuel", "wear", "curtail", "overload")
    ]
    nominal["cost_musd"] = nominal[charges].sum(axis=1, skipna=False) / 1e6
    nominal["equal_resource"] = False
    with ProcessPoolExecutor(2) as ex:
        equal = pd.DataFrame(ex.map(solve, [(load, site, True) for site in sites]))
    d = pd.concat([nominal[equal.columns], equal], ignore_index=True)
    d[["load_poi", "re_poi"]] = d[["load_poi", "re_poi"]].astype(int)
    d["above_cheapest_musd"] = d.cost_musd - d.groupby(
        "equal_resource"
    ).cost_musd.transform("min")
    d["lower_bound_musd"] = d.cost_musd - d.gap_usd / 1e6
    d["separated"] = d.above_cheapest_musd * 1e6 > d.gap_usd + 0.01
    d.to_csv(OUT / "site_equal_resource.csv", index=False)
    print(d.round(3).to_string())


if __name__ == "__main__":
    main()
