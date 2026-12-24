"""The final configuration in PowerFactory and PSS/E: secured dispatch, uprates, voltage support and campus together.

    python -m gridstudy.crosscheck.final_check [export|compare|ground]

`export` writes the same cases that gridstudy.steady_state.integrated solves, with the Python answers, to results/pf/final
(full grid, four operating points) and results/psse/final (reduced grid, two operating points). The earlier comparisons
in results/pf/plan_F and results/psse stay as they are. `ground` explains the remaining difference in the ground faults.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from ..core.grid import RESULTS
from ..planning.stage_optimize import planner
from ..steady_state.integrated import OUT as SCREEN, case, selected
from ..steady_state.validate import blocks
from . import pf_plan, psse_check

PF, PSSE = RESULTS / "pf" / "final", RESULTS / "psse" / "final"
SEVERE = 20  # outages with the highest loading in the full screen, added to the 60 of pf_plan.pick_outages


def severe(name, known):
    """The most severe outages of one operating point that leave the grid in one piece and are not on the list yet."""
    e = pd.read_csv(SCREEN / "outages.csv").query("case == 'F' and status == 'ok' and block == @name")
    return [k for k in e.sort_values("max_loading_pct", ascending=False).outage if k not in known][:SEVERE]


def export():
    PF.mkdir(parents=True, exist_ok=True)
    PSSE.mkdir(parents=True, exist_ok=True)
    p, s = planner(), selected()
    pois = [s["l"], s["r"]]
    for name in blocks():
        ref, _, _ = case(p, name, "reference")
        c, r, _ = case(p, name, "F", ref)
        if name in psse_check.SLUG:
            psse_check.export_reduced(c.copy(), r, psse_check.SLUG[name], pois, PSSE)
        pf_plan.export_case(c, r, pf_plan.SLUG[name], pois, PF, more=severe(name, pf_plan.pick_outages(c, r, pois)))


def ground_faults():
    """Repeats the ground-fault comparison with the zero-sequence magnetizing branch that PowerFactory adds by default."""
    p, name = planner(), "system peak"
    c = case(p, name, "F", case(p, name, "reference")[0])[0]
    kv, rows = c.bus[:, pf_plan.BKV], []
    for tag in ("sync", "ibr"):
        rd = lambda k: pd.read_csv(PF / f"peak_sc_pf_{k}_{tag}.csv").set_index("bus").loc[c.ext.astype(int)]
        k3 = rd("k3"); v0 = k3.ka.to_numpy() * np.hypot(k3.r, k3.x).to_numpy() * np.sqrt(3) / kv      # PowerFactory's voltage before the fault
        for m in (None, 100):
            q = pf_plan.fault_currents(c, tag == "ibr", m)
            for k, n in (("k1", "line-to-ground current"), ("k2e", "double line-to-ground current")):
                e = 100 * np.abs(rd(k).ka.to_numpy() / v0 / q[k] - 1)[kv >= pf_plan.KV_GEN]
                rows.append(dict(converters=tag == "ibr", quantity=n, magnetizing_times_leakage=m or 0, buses=len(e), median_pct=np.median(e), p99_pct=np.quantile(e, 0.99), max_pct=e.max()))
    d = pd.DataFrame(rows); d.to_csv(PF / "ground_fault_cause.csv", index=False, float_format="%.6g"); print(d.to_string())


def compare():
    if (PF / "peak_bus_pf.csv").exists():
        pf_plan.compare_all(PF)
    if (PSSE / "planF_peak_bus_psse.csv").exists():
        psse_check.compare_grid(PSSE)


if __name__ == "__main__":
    ground_faults() if "ground" in sys.argv else compare() if "compare" in sys.argv else export()
