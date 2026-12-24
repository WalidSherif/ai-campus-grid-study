"""The final configuration in PowerFactory and PSS/E: secured dispatch, uprates, voltage support and campus together.

    python -m gridstudy.crosscheck.final_check [export|compare]

`export` writes the same cases that gridstudy.steady_state.integrated solves, with the Python answers, to results/pf/final
(full grid, four operating points) and results/psse/final (reduced grid, two operating points). The earlier comparisons
in results/pf/plan_F and results/psse stay as they are.
"""
from __future__ import annotations

import sys

from ..core.grid import RESULTS
from ..planning.stage_optimize import planner
from ..steady_state.integrated import case, selected
from ..steady_state.validate import blocks
from . import pf_plan, psse_check

PF, PSSE = RESULTS / "pf" / "final", RESULTS / "psse" / "final"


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
        pf_plan.export_case(c, r, pf_plan.SLUG[name], pois, PF)


def compare():
    if (PF / "peak_bus_pf.csv").exists():
        pf_plan.compare_all(PF)
    if (PSSE / "planF_peak_bus_psse.csv").exists():
        psse_check.compare_grid(PSSE)


if __name__ == "__main__":
    compare() if "compare" in sys.argv else export()
