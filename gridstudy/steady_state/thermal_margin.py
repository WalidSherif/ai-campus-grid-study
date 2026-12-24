"""Test a rating-only sensitivity for the binding light-load contingency.

No impedance or operating-point change is assumed, so uprating a branch can
only reduce the loading percentages in cases where that branch is in service.
Recalculate every event above 95% and bound all the others using their saved
maxima. A check on the original loading guards against mixing dispatches.
"""

import json

import numpy as np
import pandas as pd

from . import voltage_support as vs
from ..core.assumptions import ECON
from ..planning.stage_baseline_plan import frozen_branches

OUT = vs.OUT
LINE = 2010
SCREEN = 95.0


def assess():
    details = pd.read_csv(OUT / "outages.csv")
    if (
        len(details) != 4 * 3206
        or details.duplicated(["case", "block", "outage"]).any()
        or not details.status.isin(["ok", "islanded"]).all()
        or not np.isfinite(details.max_loading_pct).all()
    ):
        raise ValueError("Need the complete solved support screen")
    p = vs.Planner(vs.apply(vs.load_case()))
    if LINE in set(frozen_branches()).union(vs.REINFORCE):
        raise ValueError("Candidate is already reinforced")
    selected = details[details.max_loading_pct > SCREEN]
    rows = []
    for name in vs.STRESS:
        ref = None
        for plan in ({"tag": "reference", "l": None, "r": None}, vs.design()):
            c, f, _ = vs.build(p, vs.blocks()[name], plan, ref)
            if ref is None:
                ref = c
            if c.branch[LINE, vs.RATEA] != p.c.branch[LINE, vs.RATEA]:
                raise ValueError("Candidate already included in a costed dispatch")
            c.branch[vs.REINFORCE, vs.RATEA] *= 1 + ECON["uprate"]
            group = selected[(selected.block == name) & (selected.case == plan["tag"])]
            for event in group.itertuples():
                old = vs.evaluate(c, f, event.outage)
                if not np.isclose(old[9], event.max_loading_pct, atol=1e-5, rtol=0):
                    raise ValueError("Support dispatch has changed")
                u = c.copy()
                u.branch[LINE, vs.RATEA] *= 1 + ECON["uprate"]
                new = vs.evaluate(u, f, event.outage)
                if new[1] != old[1] or new[-1] or new[9] > old[9] + 1e-6:
                    raise ValueError("Unexpected change in rating-only test")
                rows.append(
                    {
                        "block": name,
                        "case": plan["tag"],
                        "outage": event.outage,
                        "outage_label": vs.branch_label(c, event.outage),
                        "before_pct": old[9],
                        "after_pct": new[9],
                    }
                )
    replay = pd.DataFrame(rows)
    if len(replay) != len(selected) or replay.empty:
        raise ValueError("Review candidate selection")
    cost = vs.uprate_capex(p.c, LINE)
    rate = p.c.branch[LINE, vs.RATEA]
    bound = max(SCREEN, float(replay.after_pct.max()))
    summary = {
        "branch": LINE,
        "label": vs.branch_label(p.c, LINE),
        "original_mva": rate,
        "revised_mva": rate * (1 + ECON["uprate"]),
        "events": len(details),
        "threshold_pct": SCREEN,
        "rechecked": len(replay),
        "capital_usd": cost,
        "annual_usd": cost * vs.crf(ECON["life_grid"]),
        "initial_peak_pct": details.max_loading_pct.max(),
        "revised_upper_bound_pct": bound,
        "additional_to_shared_package": True,
    }
    return replay, summary


def main():
    replay, summary = assess()
    replay.to_csv(OUT / "rating_sensitivity.csv", index=False)
    (OUT / "rating_sensitivity.json").write_text(
        json.dumps(summary, indent=2, default=float)
    )
    print(summary, flush=True)


if __name__ == "__main__":
    main()
