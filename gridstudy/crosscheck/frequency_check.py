"""Frequency after the largest losses on the secured schedules, solved a second time in MATLAB.

    python -m gridstudy.crosscheck.frequency_check [export|compare]

`export` writes the plants in service, their governor data and the losses to results/reserve_check/matlab. The script
matlab/run_frequency.m integrates the same swing and governor equations with ode15s. `compare` adds the Python and the
full-network answers. The two programs share the data, so this tests the solution and not the data.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from ..planning.stage_optimize import planner
from ..stability import dynamics as dy
from ..stability import frequency as fq
from ..stability.reserve_check import OUT, losses, pair
from ..steady_state.validate import blocks

DIR = OUT / "matlab"
TEND = 60.0


def export():
    DIR.mkdir(parents=True, exist_ok=True)
    p = planner()
    gov = dy.governors(p.c)
    plants, events, waves = [], [], {}
    for name, t in blocks().items():
        for grid, (c, r) in pair(p, t)[0].items():
            f = fq.fleet(c, r, gov)
            for bus, mw in losses(c, r, gov, 2):
                n = len(events) + 1
                x = pd.DataFrame(dict(event=n, bus=f.bus, p=f.p, pmax=f.pmax, sn=f.sn, governor=f.gov.astype(int), inertia=[dy.MACH[k]["M"] for k in f.fuel],
                                      droop=[dy.MACH[k]["R"] or 0 for k in f.fuel], t3=[dy.MACH[k]["T3"] or 0 for k in f.fuel]))
                plants.append(x)
                time, hz, *_ = fq.trip(f, mw, bus, tend=TEND)
                waves[f"e{n}"] = hz[::10]
                waves["t"] = time[::10]
                events.append(dict(event=n, block=name, case=grid, lost=c.label(bus), lost_bus=bus, lost_mw=mw, python_nadir_hz=hz.min(), python_end_hz=hz[-1]))
    pd.concat(plants).to_csv(DIR / "plants.csv", index=False)
    pd.DataFrame(events).to_csv(DIR / "events.csv", index=False)
    np.savez_compressed(DIR / "python_waves.npz", **waves)
    print(len(events), "events")


def compare():
    e, m = pd.read_csv(DIR / "events.csv"), pd.read_csv(DIR / "matlab.csv")
    t = e.merge(m, on="event")
    w, z = pd.read_csv(DIR / "matlab_waves.csv"), np.load(DIR / "python_waves.npz")
    t["max_difference_hz"] = [float(np.abs(np.interp(z["t"], w.t, w[f"e{n}"]) - z[f"e{n}"]).max()) for n in t.event]
    full = pd.read_csv(OUT / "trips.csv").rename(columns={"nadir_hz": "network_nadir_hz"})
    t = t.merge(full[["case", "block", "lost", "network_nadir_hz"]], on=["case", "block", "lost"], how="left")
    t.to_csv(DIR / "comparison.csv", index=False)
    s = dict(events=len(t), max_nadir_difference_hz=float((t.matlab_nadir_hz - t.python_nadir_hz).abs().max()), max_wave_difference_hz=float(t.max_difference_hz.max()),
             lowest_matlab_hz=float(t.matlab_nadir_hz.min()))
    (DIR / "summary.json").write_text(json.dumps(s, indent=1))
    print(t.round(4).to_string())
    print(s)


if __name__ == "__main__":
    compare() if "compare" in sys.argv else export()
