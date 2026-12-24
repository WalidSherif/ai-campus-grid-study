"""Dynamic checks of the final configuration: secured dispatch, voltage support and stabilizers in one model.

    python -m gridstudy.stability.integrated_dynamics

The earlier studies tested each measure on its own dispatch. Here every run uses the reserve-constrained dispatch, the
shared STATCOMs and stabilizers on all units of 200 MVA and above. Results go to results/integrated.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from ..core.grid import RESULTS
from ..planning.stage_optimize import planner
from ..steady_state.validate import blocks
from . import ai_load, dynamics as dy, stabilize
from .stabilize import LIGHT, PEAK, pss_buses

OUT = RESULTS / "integrated"
FULL = "200 MVA and above"
KINDS = {"fault at campus POI": 20.0, "fault at renewable POI": 20.0, "campus load rejection": 20.0, "renewable plant trip": 180.0}     # run time in s; the frequency after a plant trip falls slowly


def run_job(j):
    """Run a job of the earlier stages, but keep its waveforms with the integrated results."""
    fn, args = j
    ai_load.OUT = stabilize.OUT = OUT
    return getattr(ai_load if hasattr(ai_load, fn) else stabilize, fn)(args)


def cases():
    """The final grid with and without the project in the two blocks of the dynamic studies."""
    from .reserve_check import pair

    p, out = planner(), {}
    for b in (PEAK, LIGHT):
        both, s = pair(p, blocks()[b])
        out[(b, False)], out[(b, True)] = both["no project"], both["Plan F"]
    return dict(load_poi=s["l"], re_poi=s["r"], gov=dy.governors(p.c)), out


def main(workers=5):
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    f, base = cases()
    D, T, H, R = [], [], [], []
    for (b, project), (c, r) in base.items():
        full = pss_buses(c)
        D += [("damping_job", (b, project, n, s, f, c, r)) for n, s in (("none", set()), (FULL, full))]
        T += [("trip_job", (b, project, "final", k, full, tend, f, c, r)) for k, tend in KINDS.items() if project or "fault" in k]
        if not project:
            continue
        H += [("freq_job", (b, n, s, f, c, r)) for n, s in (("none", set()), (FULL, full))]
        g = dict(f, pss=full)
        R += [("ride_job", (b, k, 0.0, 20.0, g, c, r)) for k in ("stays connected", "returns", "leaves")]
        R += [("ride_job", (b, "leaves", ai_load.AREA_LOSS - 300, 20.0, g, c, r)), ("ride_job", (b, "counts dips", 0.0, 25.0, g, c, r))]
    with ProcessPoolExecutor(workers, max_tasks_per_child=1) as ex:
        d, h, t, w = ([ex.submit(run_job, j) for j in x] for x in (D, H, T, R))
        table = pd.DataFrame([x.result() for x in d])
        table.to_csv(OUT / "damping.csv", index=False)
        print(table.round(2).to_string(), flush=True)
        q = pd.concat([x.result() for x in h], ignore_index=True)
        q.to_csv(OUT / "swing_response.csv", index=False)
        top = q.loc[q.groupby(["block", "stabilizers"]).mhz_per_mw.idxmax()]
        print(top.round(4).to_string(), flush=True)
        S = [("time_job", (b, FULL, pss_buses(base[(b, True)][0]), float(top[(top.block == b) & (top.stabilizers == FULL)].hz.iloc[0]), "square", 40.0, f, *base[(b, True)])) for b in (PEAK, LIGHT)]
        s = [ex.submit(run_job, j) for j in S]
        for name, jobs in (("events", t), ("ride_through", w), ("swing_time", s)):
            table = pd.DataFrame([x.result() for x in jobs])
            table.to_csv(OUT / f"{name}.csv", index=False)
            print(table.round(4).to_string(), flush=True)


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
