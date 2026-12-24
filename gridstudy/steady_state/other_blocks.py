"""Outage screen of the final configuration in the 20 blocks that are not one of the four main operating points.

    python -m gridstudy.steady_state.other_blocks

`integrated` designs the uprates and the voltage support at the four binding points. This stage uses the finished design and
changes nothing in it, so the 20 other blocks are a test of a design that never saw them. Each connected branch opens once
on each grid. The actions that the design prescribes for the peak hours are used only where the outage breaks a limit
without them.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core.grid import BS, BSTAT
from ..core.security import branch_label
from ..planning.stage_optimize import planner
from . import integrated as final
from . import peak_support as peak
from . import voltage_support as light
from .validate import blocks

OUT = final.OUT


def evaluate(c, f, k):
    """The low-load evaluation, or the one with the actions for the peak hours if only that one meets the limits."""
    e = light.evaluate(c, f, k, final.SWITCH)
    bank = k not in peak.SWITCH or c.bus[peak.SWITCH[k][0], BS] > 0
    if (e[1] == "diverged" or e[-1]) and bank and (k in peak.SETPOINT or k in peak.SWITCH):
        return (*peak.evaluate(c, f, k, final.SWITCH), True)
    return (*e, False)


def _batch(job):
    c, f, ks = job
    return [evaluate(c, f, int(k)) for k in ks]


def screen(pool, c, f):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0)
    jobs = [(c, f, ks[i : i + 40]) for i in range(0, len(ks), 40)]
    return pd.DataFrame([z for b in pool.map(_batch, jobs) for z in b], columns=[*final.COLS, "peak_action"])


def main(ts=None):
    p, rows, kept = planner(), [], []
    ts = [t for t in range(len(p.prof)) if t not in blocks().values()] if ts is None else ts
    with ProcessPoolExecutor(int(os.environ.get("STUDY_WORKERS", 5))) as pool:
        for t in ts:
            ref = None
            for plan in ("reference", "F"):
                c, f, _ = final.case(p, int(t), plan, ref)
                ref = c if ref is None else ref
                e = screen(pool, c, f)
                rows.append(final.summary(p, c, f, int(t), plan, e))
                print(rows[-1], flush=True)
                near = e[(e.violations.map(len) > 0) | ~e.status.isin(["ok", "islanded"]) | (e.max_loading_pct > final.MARGIN)]
                kept.append(near.assign(block=int(t), case=plan, label=[branch_label(c, int(k)) for k in near.outage]))
                for z in near[near.violations.map(len) > 0].itertuples():
                    print("  outage", z.outage, z.label, [(a, branch_label(c, b) if a == "thermal" else c.label(b), round(v, 3)) for a, b, v in z.violations[:4]], flush=True)
    return pd.DataFrame(rows), pd.concat(kept, ignore_index=True)


if __name__ == "__main__":
    a, b = main([int(x) for x in sys.argv[1:]] or None)
    a.to_csv(OUT / "other_blocks.csv", index=False)
    b.to_csv(OUT / "other_blocks_near_limit.csv", index=False)
