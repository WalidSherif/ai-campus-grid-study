"""The severe fault and the severe campus fault on the final configuration, with current-limited converter models.

    python -m gridstudy.stability.integrated_fault

fault_study.py explains the failure of the original case and selects a control change on the original schedule. Here the
same disturbance (0.0001 pu at bus 3088, 1.000 to 1.083 s, then circuit L442 opens) acts on the reserve-constrained
schedule with the shared voltage support and the stabilizers. That schedule runs fewer machines and has no battery, and
both raise the voltage after clearing, so the setting is selected again here. The acceptance limits are those of
fault_study.py and did not change. Results go to results/integrated.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "2")
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import numpy as np
import pandas as pd

from ..core.grid import BSTAT, RESULTS
from . import fault_emt as fe, fault_study as fs, rms_solver as rs
from .stabilize import LIGHT, PEAK, pss_buses
from .stage_dynamics import events, split_project

OUT = RESULTS / "integrated"
LINE = 442  # the circuit that clears the archived fault


@lru_cache(2)
def case(block):
    from ..planning.stage_optimize import planner
    from ..steady_state.validate import blocks
    from .reserve_check import pair

    p = planner()
    both, s = pair(p, blocks()[block])
    c, r = both["Plan F"]
    if c.ext[s["r"]] != 3088 or c.idx[3092] != fs.NEAR or c.branch[LINE, BSTAT] <= 0:
        raise ValueError("The benchmark disturbance does not fit this case")
    f = dict(load_poi=s["l"], re_poi=s["r"])
    c2, mw, campus = split_project(c, r, f)
    return f, c, r, c2, mw, campus, pss_buses(c)


def disturbance(kind, f, c, r, clear=None, bolted=False):
    if kind != "severe fault":
        return events(kind, c, r, f, True)[0]
    tc = clear or fs.CLEAR
    return [("Fault", dict(bus=f["re_poi"], tf=fs.START, tc=tc, xf=1e-7 if bolted else fs.XF, rf=0.0)), ("Toggle", dict(model="Line", dev=f"L{LINE}", t=tc))]


# name: (label, changed functions relative to the original settings, settings of the project plant and of bus 3092)
CANDIDATES = {
    "improved": ("Original settings", 0, {}),
    "quick": ("Fast withdrawal, 2 ms filter", 1, dict(quick=1.0)),
    "quick_1ms": ("Fast withdrawal, 1 ms filter", 1, dict(quick=1.0, thv=0.001)),
    "quick_over": ("Fast withdrawal and overvoltage response", 2, dict(quick=1.0, volim=1.10, khv=5.0)),
    "quick_k1": ("Fast withdrawal and K = 1", 2, dict(quick=1.0, k=1.0)),
    "quick_k1_1ms": ("Fast withdrawal, 1 ms filter, and K = 1", 2, dict(quick=1.0, k=1.0, thv=0.001)),
    "quick_k1_over": ("Fast withdrawal, K = 1 and overvoltage response", 3, dict(quick=1.0, k=1.0, volim=1.10, khv=5.0)),
}
FAULTS = {"original": {}, "bolted": dict(bolted=True), "160 ms": dict(clear=1.16)}


def converters(name, battery, **more):
    mode = "gfm" if battery else "none"
    if name == "original":
        return rs.original(mode)
    q = {**CANDIDATES[name][2], **more}
    return rs.improved(mode, re=q, near=(fs.NEAR,), near_set=q)


def run(a):
    """One simulation. Every option except the converter settings keeps its original value unless named in `o`."""
    label, block, kind, name, battery, o = a
    if block == "original schedule":
        _, c2, r, project, campus, ev = fs.system()
        project, pss = dict(project), ()
        if not battery:
            project.pop("bess_rating"), project.pop("bess_mw_out")
    else:
        f, c, r, c2, mw, campus, pss = case(block)
        ev, project = disturbance(kind, f, c, r, o.get("clear"), o.get("bolted", False)), dict(re_bus=f["re_poi"], re_mw=mw)
        if battery:
            project.update(bess_rating=200.0, bess_mw_out=0.0)
    setting = converters(name, battery, **o.get("set", {}))
    if o.get("all_new"):
        setting["existing"] = dict(rs.REGC)
    w = rs.simulate(c2, r, project, campus, ev, tend=o.get("tend", fs.END), h=o.get("h", fs.H), h_event=o.get("h_event", fs.H_EVENT), converters=setting, watch=(fs.NEAR,), pss=pss)
    row = dict(case=label, block=block, disturbance=kind, converters=name, battery=battery, project_mw=project["re_mw"], **fs.metrics(w, setting, ev[0][1]["tc"]))
    if row["status"] == "completed" and o.get("save"):
        keep = {k: (v if k == "t" else v.astype(bool) if v.dtype == bool else v.astype(np.float32)) for k, v in w.items() if k != "meta"}
        (OUT / "waves").mkdir(parents=True, exist_ok=True)
        np.savez_compressed(OUT / "waves" / f"fault__{o['save']}.npz", **keep)
    return row


def circuit(name):
    """The averaged EMT circuit of the plant at the strength of the final configuration."""
    f, c, r, c2, mw, campus, _ = case(LIGHT)
    eq = fe.equivalent(c2, r, dict(re_bus=f["re_poi"], re_mw=mw), campus)
    return dict(name=name, **fe.compare(eq, CANDIDATES[name][2], fs.XF * eq["sn"] / 100, CANDIDATES[name][0])[0])


def select(ex):
    """Same rule as fault_study.select, with the harsher faults as an added condition."""
    jobs = [(q[0], LIGHT, "severe fault", n, False, dict(o, save=f"{n}" if k == "original" and n in ("improved", "quick", "quick_1ms") else None)) for n, q in CANDIDATES.items() for k, o in FAULTS.items()]
    rows = []
    for k, row in zip([(n, f) for n in CANDIDATES for f in FAULTS], ex.map(run, jobs)):
        rows.append(dict(name=k[0], fault=k[1], changes=CANDIDATES[k[0]][1], **row))
        say(rows[-1])
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "fault_candidates.csv", index=False)
    e = pd.DataFrame(list(ex.map(circuit, CANDIDATES)))
    e.to_csv(OUT / "fault_circuit.csv", index=False)
    e = e.set_index("name").emt_settled
    ok = [n for n, g in d.groupby("name", sort=False) if g.accepted.all() and e[n]]
    if not ok:
        raise RuntimeError("no candidate passes on the final configuration")
    peak = d[d.fault == "original"].set_index("name").v_poi_peak
    return min(ok, key=lambda n: (CANDIDATES[n][1], peak[n])), ok


def checks(best):
    """Label, block, disturbance, converters, battery, options."""
    sev, poi = "severe fault", "fault at campus POI"
    return [
        ("original converter model", LIGHT, sev, "original", False, dict(save="original")),
        ("system peak", PEAK, sev, best, False, {}),
        ("with the optional battery", LIGHT, sev, best, True, dict(save="battery")),
        ("original schedule with battery", "original schedule", sev, best, True, {}),
        ("original schedule without battery", "original schedule", sev, best, False, {}),
        ("every plant on the new model", LIGHT, sev, best, False, dict(all_new=True)),
        ("half the time step", LIGHT, sev, best, False, dict(h=fs.H / 2, h_event=fs.H_EVENT / 2)),
        ("voltage filter 1.5 ms", LIGHT, sev, best, False, dict(set=dict(thv=0.0015))),
        ("current loop 2 ms", LIGHT, sev, best, False, dict(set=dict(te=0.002))),
        ("phase-locked loop 20 Hz", LIGHT, sev, best, False, dict(set=dict(kppll=2 * rs.REGC["kppll"], kipll=4 * rs.REGC["kipll"]))),
        ("fault at the campus", LIGHT, poi, best, False, dict(tend=40.0, save="campus")),
        ("fault at the campus, system peak", PEAK, poi, best, False, dict(tend=40.0)),
    ]


def say(row):
    print(row["case"], "|", row.get("fault", row["block"]), "|", row["status"], "|", {k: round(row[k], 4) for k in ("v_poi_fault", "v_poi_peak", "p_restore_s", "i_re_peak", "i_bess_peak", "f_nadir", "f_end") if k in row and row[k] == row[k]}, "PASS" if row["accepted"] else "fails: " + row["failed"], flush=True)


def main(workers=5):
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as ex:
        best, ok = select(ex)
        print("selected on the final configuration:", best, "| accepted:", ok, flush=True)
        rows = []
        for row in ex.map(run, checks(best)):
            rows.append(row)
            say(row)
    pd.DataFrame(rows).to_csv(OUT / "severe_fault.csv", index=False)
    (OUT / "severe_fault.json").write_text(json.dumps(dict(selected=best, label=CANDIDATES[best][0], settings=CANDIDATES[best][2], accepted=ok, on_original_schedule=json.loads((fs.OUT / "selection.json").read_text())["selected"],
                                                           rule="passes every criterion for the original, the bolted and the 160 ms fault and settles in the averaged circuit, then fewest changed functions, then lowest POI peak",
                                                           failed_checks={r["case"]: r["failed"] for r in rows if r["failed"]}), indent=1) + "\n")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
