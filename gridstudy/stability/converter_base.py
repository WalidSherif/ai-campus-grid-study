"""Dynamic runs of the final configuration with every converter setting on the rating of its own plant.

    python -m gridstudy.stability.converter_base

ANDES 2.0.0 leaves five settings of its generic converter models on a base of 100 MVA (results/fault_study/base_audit.csv).
A plant of 880 MVA then supports the voltage with a gain of 0.23 instead of 2.0. The dynamic studies used the models in this
form. Here the runs in which the converters matter most are repeated with all five settings converted: faults, the loss of the
campus, the ride-through cases and two plant losses, the one with the lowest frequency and the one with the lowest voltage.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from . import ai_load, dynamics as dy, reserve_check, stabilize
from .integrated_dynamics import FULL, KINDS, OUT, cases, pss_buses

WAVES = OUT / "machine_base"


def run_job(j):
    fn, args = j
    dy.MACHINE_BASE = True
    ai_load.OUT = stabilize.OUT = reserve_check.OUT = WAVES
    (WAVES / "waves").mkdir(parents=True, exist_ok=True)
    return getattr(next(m for m in (ai_load, stabilize, reserve_check) if m.__name__.endswith(fn[0])), fn[1])(args)


def plant_losses():
    """Plan F: block and rank of the loss with the lowest frequency and of the one with the lowest voltage in the 96 runs.

    `losses` ranks the plants by output and reserve together, so the rank has to come from there and not from the output."""
    t = pd.read_csv(reserve_check.OUT / "trips.csv")
    f = t[t.case == "Plan F"]
    p, gov, out = reserve_check.planner(), None, []
    for x in (f.loc[f.nadir_hz.idxmin()], f.loc[f.vmin.idxmin()]):
        gov = gov or dy.governors(p.c)
        c, r = reserve_check.pair(p, int(x.t))[0]["Plan F"]
        out.append((int(x.t), next(k for k, (b, _) in enumerate(reserve_check.losses(c, r, gov)) if c.label(b) == x.lost)))
    return out


def main(workers=4):
    f, base = cases()
    T, R = [], []
    for (b, project), (c, r) in base.items():
        if not project:
            continue
        full = pss_buses(c)
        g = dict(f, pss=full)
        T += [(("stabilize", "trip_job"), (b, True, "final", k, full, KINDS[k], f, c, r)) for k in KINDS if k != "renewable plant trip"]
        R += [(("ai_load", "ride_job"), (b, k, 0.0, 20.0, g, c, r)) for k in ("stays connected", "returns", "leaves")]
        R += [(("ai_load", "ride_job"), (b, "leaves", ai_load.AREA_LOSS - 300, 20.0, g, c, r)), (("ai_load", "ride_job"), (b, "counts dips", 0.0, 25.0, g, c, r))]
    P = [(("reserve_check", "loss_job"), (t, "Plan F", rank, 30.0)) for t, rank in plant_losses()]
    with ProcessPoolExecutor(workers, max_tasks_per_child=1) as ex:
        sets = {n: [ex.submit(run_job, j) for j in jobs] for n, jobs in (("plant_losses", P), ("events", T), ("ride_through", R))}
        for name, jobs in sets.items():
            rows = []
            for job in jobs:
                rows.append(job.result())
                print(name, {k: round(v, 4) if isinstance(v, float) else v for k, v in rows[-1].items()}, flush=True)
            pd.DataFrame(rows).to_csv(WAVES / f"{name}.csv", index=False)
    print(compare().to_string())


def compare():
    """Both sets of runs side by side."""
    out = []
    for name, keys, values in (("plant_losses", ["t", "lost"], ["nadir_hz", "end_hz", "vmin"]), ("events", ["block", "event"], ["f_nadir", "f_end", "v_swing_last_5s"]),
                               ("ride_through", ["block", "behaviour", "load_lost_mw"], ["f_peak", "f_min", "f_end", "v_grid_peak", "v_campus_end", "v_swing_last_5s"])):
        new = pd.read_csv(WAVES / f"{name}.csv")
        old = pd.read_csv(reserve_check.OUT / "trips.csv").query("case == 'Plan F'") if name == "plant_losses" else pd.read_csv(OUT / f"{name}.csv")
        if "project" in old:
            old = old[old.project]
        for r in new.to_dict("records"):
            same = old
            for k in keys:
                same = same[(same[k] - r[k]).abs() < 0.1] if isinstance(r[k], float) else same[same[k] == r[k]]
            s = same.iloc[0]
            for v in values:
                out.append(dict(run=name, case=", ".join(str(round(r[k], 1) if isinstance(r[k], float) else r[k]) for k in keys), quantity=v, as_run=s[v], converted=r[v], difference=r[v] - s[v], finished=r["finished"]))
    t = pd.DataFrame(out)
    t.to_csv(OUT / "converter_base.csv", index=False)
    return t


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
