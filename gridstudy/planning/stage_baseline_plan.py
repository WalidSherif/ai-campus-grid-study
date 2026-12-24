"""Stage 2: least-cost reinforcement the existing grid wants before any project. Frozen for all alternatives."""

import json

from ..core.assumptions import ECON
from ..core.grid import RATEA, RESULTS, load_case
from .optimize import Planner
from ..core.security import branch_label

PATH = RESULTS / "optimize" / "baseline_plan.json"


def frozen_branches():
    return tuple(map(int, json.loads(PATH.read_text())["upgrades"]))


def apply(c):
    """Case with the frozen baseline uprates."""
    for k in frozen_branches():
        c.branch[k, RATEA] *= 1 + ECON["uprate"]
    c.name += "+baseline"
    return c


def main():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    c = load_case()
    p = Planner(c).solve(gap=5e-3, verbose=True)
    if p.dispatch is None:
        raise RuntimeError(f"Cannot freeze an incomplete baseline: {p.status}")
    PATH.write_text(
        json.dumps(
            {
                "status": p.status,
                "upgrades": {str(k): v for k, v in p.upgrades.items()},
                "cost": p.cost,
                "overload_mwh": p.overload_mwh,
                "labels": {str(k): branch_label(c, k) for k in p.upgrades},
                "log": p.log,
            },
            indent=1,
            default=float,
        )
    )
    print(p.status, len(p.upgrades), p.cost)


if __name__ == "__main__":
    main()
