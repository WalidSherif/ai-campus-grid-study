"""Steady-state check of the final configuration: secured dispatch, uprates, voltage support and campus demand together.

    python -m gridstudy.steady_state.integrated

Every branch outage is solved in AC for the four binding blocks, on the grid with and without the project. The limits
are absolute: 100 % of rating, 0.95 to 1.05 pu intact and 0.90 to 1.10 pu after an outage, on both grids.
"""
from __future__ import annotations

import os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core.grid import BKV, BSTAT, GBUS, PD, PMAX, QD, RATEA, RESULTS
from ..core.security import branch_label, slack_excess, violations
from ..planning.stage_optimize import planner
from ..stability import frequency as fq
from ..stability.reserve_check import PLAN, secured_case
from . import peak_support as peak
from . import voltage_support as light
from .validate import blocks

OUT = RESULTS / "integrated"


def selected():
    """The cheapest plan with free battery size under the reserve rule."""
    t = pd.read_csv(PLAN / "alternatives.csv")
    b = t[t.tag == "F"].sort_values("net_cost").iloc[0]
    return {"tag": "F", "l": int(b.load_poi), "r": int(b.re_poi), "bess_mw": float(b.bess_mw), "bess_mwh": float(b.bess_mwh), "uprates": sorted(map(int, json.loads(b.upgrades)))}


def devices(name):
    return light.DEVICES if name in light.STRESS else {**light.DEVICES, **peak.EXTRA}


def wires():
    """Shared rating increases, on both grids. A line that the plan already uprates is not uprated twice."""
    return sorted(set(light.REINFORCE) | set(peak.WIRES))


def case(p, name, plan, reference=None):
    s = selected()
    key = ("reference", None, None) if plan == "reference" else (s["tag"], s["l"], s["r"])
    c, f, caps = secured_case(p, *key, blocks()[name], statcom=devices(name), bess=None if plan == "reference" or s["bess_mw"] < 1 else s["bess_mw"], reference=reference)
    rating = p.c.branch[:, RATEA]
    k = [i for i in wires() if c.branch[i, RATEA] == rating[i]]
    c.branch[k, RATEA] *= 1 + A.ECON["uprate"]
    if not f.converged:
        raise RuntimeError(f"No AC solution for {plan} at {name}")
    return c, f, caps


def _batch(job):
    c, f, name, ks = job
    run = light.evaluate if name in light.STRESS else peak.evaluate
    return [run(c, f, int(k)) for k in ks]


COLS = ["outage", "status", "lost_gen_mw", "isolated_load_mw", "shunt_removed_mvar", "excess_mw", "excess_mvar", "min_voltage", "max_voltage", "max_loading_pct", "violations"]


def screen(pool, c, f, name):
    ks = np.flatnonzero(c.branch[:, BSTAT] > 0)
    jobs = [(c, f, name, ks[i : i + 16]) for i in range(0, len(ks), 16)]
    return pd.DataFrame([z for b in pool.map(_batch, jobs) for z in b], columns=COLS)


def summary(p, c, f, name, plan, event):
    n0, v = violations(c, f, A.VNORM), f.vm[c.bus[:, BKV] > 60]
    bad = event[(event.violations.map(len) > 0) | ~event.status.isin(["ok", "islanded"]) | (event[["excess_mw", "excess_mvar"]] > 1e-3).any(axis=1)]
    from ..stability import dynamics as dy

    fl = fq.fleet(c, f, dy.governors(p.c))
    return dict(block=name, case=plan, load_mw=c.bus[:, PD].sum(), losses_mw=f.losses, plants=len(fl.bus), governor_room_mw=fl.room.sum(), vmin=v.min(), vmax=v.max(), loading_pct=f.loading(c).max(),
                n0=len(n0), n1=int(event.violations.map(len).sum()), outages=len(event), unsolved=int(event.status.eq("diverged").sum()), slack_limit_cases=int((event[["excess_mw", "excess_mvar"]] > 1e-3).any(axis=1).sum()),
                islanded=int(event.status.eq("islanded").sum()), isolated_load_cases=int((event.isolated_load_mw > 1e-6).sum()), max_isolated_load_mw=event.isolated_load_mw.max(),
                n1_vmin=event.min_voltage.min(), n1_vmax=event.max_voltage.max(), n1_loading_pct=event.max_loading_pct.max(), above_95=int((event.max_loading_pct > 95).sum()),
                status="pass" if not len(bad) and not n0 and max(slack_excess(c, f)) <= 1e-3 else "FAIL")


def main(names=None):
    OUT.mkdir(parents=True, exist_ok=True)
    p, rows, events = planner(), [], []
    names = names or list(blocks())
    with ProcessPoolExecutor(int(os.environ.get("STUDY_WORKERS", 5))) as pool:
        for name in names:
            ref = None
            for plan in ("reference", "F"):
                c, f, _ = case(p, name, plan, ref)
                ref = c if ref is None else ref
                e = screen(pool, c, f, name)
                rows.append(summary(p, c, f, name, plan, e))
                print(rows[-1], flush=True)
                for x in violations(c, f, A.VNORM):
                    print("  intact", x[0], branch_label(c, x[1]) if x[0] == "thermal" else c.label(x[1]), round(x[2], 4), flush=True)
                for z in e[e.violations.map(len) > 0].itertuples():
                    print("  outage", z.outage, branch_label(c, z.outage), [(a, branch_label(c, b) if a == "thermal" else c.label(b), round(v, 3)) for a, b, v in z.violations[:4]], flush=True)
                events.append(e.assign(block=name, case=plan))
    return pd.DataFrame(rows), pd.concat(events, ignore_index=True)


if __name__ == "__main__":
    a, b = main()
    a.to_csv(OUT / "security.csv", index=False)
    b.to_csv(OUT / "outages.csv", index=False)
