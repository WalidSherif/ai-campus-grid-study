"""Stage 4: enumerate POI pairs and alternatives; report cost relative to the frozen baseline."""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.grid import RESULTS, load_case
from .optimize import Planner, crf
from ..core.security import branch_label
from .stage_baseline_plan import apply, frozen_branches

OUT = RESULTS / "optimize"
_P = {}
PLAN_GAP = 1e-6


def planner():
    if "p" not in _P:
        _P["p"] = Planner(apply(load_case()), frozen=frozen_branches())
    return _P["p"]


def job(j):
    p = planner()
    kw = {k: v for k, v in j.items() if k not in ("tag", "load", "re")}
    s = p.solve(
        [j["load"]] if j["load"] is not None else [],
        [j["re"]] if j["re"] is not None else [],
        gap=PLAN_GAP,
        **kw,
    )
    if s.dispatch is None:
        raise RuntimeError(
            f"Cannot rank {j['tag']} (load={j['load']}, renewables={j['re']}): {s.status}"
        )
    c = p.c
    row = dict(
        tag=j["tag"],
        load_poi=j["load"],
        re_poi=j["re"],
        load_name=None if j["load"] is None else c.label(j["load"]),
        re_name=None if j["re"] is None else c.label(j["re"]),
        status=s.status,
        bess_mw=s.bess_mw,
        n_upgrades=len(s.upgrades),
        overload_mwh=s.overload_mwh,
        **{f"cost_{k}": v for k, v in s.cost.items()},
    )
    row["upgrades"] = json.dumps(
        {str(k): [v, branch_label(c, k)] for k, v in s.upgrades.items()}, default=float
    )
    row["gap_usd"] = max(0, s.log[-1]["objective"] - s.log[-1]["mip_dual_bound"])
    row["mip_gap"] = s.log[-1]["mip_gap"]
    row["rounds"] = len(s.log)
    if s.plant is not None and j["re"] is not None and "re_mw" in s.plant:
        w = s.plant.weight
        row["re_gwh"] = float((s.plant.re_mw * w).sum() / 1e3)
        row["curtailed_pct"] = float(
            100 * (1 - (s.plant.re_mw * w).sum() / (s.plant.available * w).sum())
        )
        row["bess_gwh"] = float((s.plant.discharge * w).sum() / 1e3)
    if s.dispatch is not None and j["tag"] in ("reference", "A", "B", "C", "F"):
        np.savez_compressed(
            OUT / f"plan_{j['tag']}_{j['load']}_{j['re']}.npz",
            dispatch=s.dispatch,
            gens=s.gens,
            upgrades=np.array(sorted(s.upgrades), dtype=int),
            **{
                k: s.plant[k].values
                for k in ("re_mw", "charge", "discharge", "soc")
                if k in s.plant
            },
        )
    return row


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    short = json.loads((RESULTS / "siting" / "shortlist.json").read_text())
    L, R = short["load"], short["re"]
    jobs = [{"tag": "reference", "load": None, "re": None}]
    jobs += [{"tag": "A", "load": l, "re": None} for l in L]
    jobs += [
        {"tag": t, "load": l, "re": r, "bess": b}
        for l in L
        for r in R
        for t, b in (("B", "none"), ("C", "fixed"), ("F", "free"))
    ]
    with ProcessPoolExecutor(5) as ex:
        # Schedule the western candidate first, retaining shortlist order in the CSV.
        order = sorted(
            range(len(jobs)),
            key=lambda i: (
                jobs[i]["load"] not in (None, L[0]),
                jobs[i]["re"] not in (None, R[-1]),
            ),
        )
        rows = [None] * len(jobs)
        for i, row in zip(order, ex.map(job, [jobs[i] for i in order])):
            rows[i] = row
            print(
                row["tag"],
                row["load_name"],
                row["re_name"],
                row["status"],
                "upg",
                row["upgrades"],
                "bess",
                row["bess_mw"],
                "cost",
                sum(
                    row["cost_" + k]
                    for k in ("grid", "bess", "fuel", "wear", "curtail", "overload")
                ),
                flush=True,
            )
        t = total(pd.DataFrame(rows))
        t.to_csv(OUT / "alternatives.csv", index=False)
        (OUT / "plant_cost.json").write_text(
            json.dumps(plant_cost(t), indent=1, default=float)
        )
        best = t[t.tag == "F"].sort_values("net_cost").iloc[0]
        l, r = int(best.load_poi), int(best.re_poi)
        sens = [
            ("capital cost of wires +50 %", {"econ": {"grid_cost_mult": 1.5}}),
            ("capital cost of wires -30 %", {"econ": {"grid_cost_mult": 0.7}}),
            (
                "battery cost -40 %",
                {"econ": {"bess_per_kwh": 138.0, "bess_per_kw": 72.0}},
            ),
            (
                "battery cost -60 %",
                {"econ": {"bess_per_kwh": 92.0, "bess_per_kw": 48.0}},
            ),
            ("discount rate 6 %", {"econ": {"rate": 0.06}}),
            ("discount rate 10 %", {"econ": {"rate": 0.10}}),
            ("campus 150 MW", {"load_mw": 150.0}),
            ("campus 450 MW", {"load_mw": 450.0}),
            ("renewables -25 %", {"re_scale": 0.75}),
            ("renewables +25 %", {"re_scale": 1.25}),
        ]
        sj = [
            dict(
                tag=f"S:{n}|{w}",
                load=ll,
                re=rr,
                bess="free" if ll is not None else "none",
                **kw,
            )
            for n, kw in sens
            for w, ll, rr in (
                [("F", l, r), ("ref", None, None)]
                if "wires" in n or "rate" in n
                else [("F", l, r)]
            )
        ]
        sr = []
        for row in ex.map(job, sj):
            sr.append(row)
            print(
                row["tag"], row["status"], row["n_upgrades"], row["bess_mw"], flush=True
            )
    s = total(pd.DataFrame(sr + [rows[0]]))
    s.to_csv(OUT / "sensitivity.csv", index=False)
    print(
        t[
            [
                "tag",
                "load_name",
                "re_name",
                "status",
                "bess_mw",
                "n_upgrades",
                "net_cost",
                "net_grid",
                "net_bess",
                "net_fuel",
                "curtailed_pct",
            ]
        ]
        .round(2)
        .to_string()
    )


def plant_cost(t):
    """What the solar and wind save, and what building them costs. The optimizer takes the plants as given and does not price them."""
    best = lambda tag: t[t.tag == tag].sort_values("net_cost").iloc[0]
    a, f = best("A"), best("F")
    kw = 1e3 * (A.PROJECT["pv_mw"] + A.PROJECT["wind_mw"])
    r = crf(A.PLANT["life"], A.ECON["rate"])
    saving = a.net_cost - f.net_cost  # million USD per year
    capital = kw * A.PLANT["usd_per_kw"] / 1e6
    return {
        "saving_musd_yr": saving,
        "re_gwh": f.re_gwh,
        "saving_usd_per_mwh": 1e3 * saving / f.re_gwh,
        "breakeven_usd_per_kw": 1e6 * saving / r / kw,
        "plant_usd_per_kw": A.PLANT["usd_per_kw"],
        "plant_capital_musd": capital,
        "plant_musd_yr": capital * r,
        "net_with_plants_musd_yr": f.net_cost + capital * r,
        "net_campus_only_musd_yr": a.net_cost,
    }


def total(t):
    """Annual cost of each alternative minus the matching reference, in million USD."""
    cols = ("grid", "bess", "fuel", "wear", "curtail", "overload")
    # A failed solve previously inherited an apparent zero cost through pandas'
    # default NA-skipping sum, potentially winning the site comparison.
    costs = t[[f"cost_{c}" for c in cols]]
    invalid = ~np.isfinite(costs).all(axis=1)
    if invalid.any():
        raise ValueError(f"Incomplete costs for {', '.join(t.loc[invalid, 'tag'])}")
    if (t.tag == "reference").sum() != 1:
        raise ValueError("Expected one no-project reference")
    # Keep the raw dispatch in each NPZ. Near-zero solver roundoff should not
    # appear in the cost table as negative battery throughput or wear credits.
    if "bess_gwh" in t:
        noise = (t.bess_gwh.abs() < 1e-9) & (t.cost_wear.abs() < 1e-5)
        t.loc[noise, ["bess_gwh", "cost_wear"]] = 0.0
    ref0 = t[t.tag == "reference"].iloc[0]
    refs = {r.tag.split("|")[0]: r for _, r in t[t.tag.str.endswith("|ref")].iterrows()}
    for c in cols:
        t[f"net_{c}"] = [
            (r[f"cost_{c}"] - refs.get(r.tag.split("|")[0], ref0)[f"cost_{c}"]) / 1e6
            for _, r in t.iterrows()
        ]
    t["net_cost"] = t[[f"net_{c}" for c in cols]].sum(axis=1, skipna=False)
    return t


if __name__ == "__main__":
    main()
