"""The severe fault and the severe campus fault on the final configuration, with current-limited converter models.

    python -m gridstudy.stability.integrated_fault

fault_study.py explains the failure of the original case and selects a control change on the original schedule. Here the
same disturbance (0.0001 pu at bus 3088, 1.000 to 1.083 s, then circuit L442 opens) acts on the reserve-constrained
schedule with the shared voltage support and the stabilizers. That schedule runs fewer machines and has no battery, and
both raise the voltage after clearing, so the setting is selected again here. The acceptance limits are those of
fault_study.py and did not change. The phasor solution cannot show a voltage oscillation faster than its control
models, so each candidate must also stay damped in the averaged circuit, with the network as it is and with a weaker one. Results go to results/integrated.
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
    "once": ("Single withdrawal when the voltage returns", 1, dict(quick=2.0)),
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
    if o.get("alone"):                             # only the project plant gets the selected control
        setting["override"] = {fs.NEAR: dict(rs.REGC)}
    w = rs.simulate(c2, r, project, campus, ev, tend=o.get("tend", fs.END), h=o.get("h", fs.H), h_event=o.get("h_event", fs.H_EVENT), converters=setting, watch=(fs.NEAR,), pss=pss)
    row = dict(case=label, block=block, disturbance=kind, converters=name, battery=battery, project_mw=project["re_mw"], **fs.metrics(w, setting, ev[0][1]["tc"]))
    if row["status"] == "completed" and o.get("save"):
        keep = {k: (v if k == "t" else v.astype(bool) if v.dtype == bool else v.astype(np.float32)) for k, v in w.items() if k != "meta"}
        (OUT / "waves").mkdir(parents=True, exist_ok=True)
        np.savez_compressed(OUT / "waves" / f"fault__{o['save']}.npz", **keep)
    return row


@lru_cache(1)
def network():
    """Plant and Thevenin equivalents of the final configuration."""
    f, c, r, c2, mw, campus, _ = case(LIGHT)
    return fe.equivalent(c2, r, dict(re_bus=f["re_poi"], re_mw=mw), campus)


def circuit(a):
    """The averaged EMT circuit of the plant at the strength of the final configuration."""
    name, fault = a
    eq = network()
    return dict(name=name, fault=fault, **fe.compare(eq, CANDIDATES[name][2], fs.XF * eq["sn"] / 100, CANDIDATES[name][0], clear=FAULTS[fault].get("clear", fs.CLEAR))[0])


IMPEDANCE = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5)


def strength(a):
    """Damping and remaining oscillation of one control when the network impedance is z times the value of the study."""
    name, z = a
    eq = fe.weaker(network(), z)
    hz, damping = min((fe.least_damped(network(), CANDIDATES[name][2], z, p) for p in (1.0, 0.05)), key=lambda m: m[1])
    r = fe.emt(eq, CANDIDATES[name][2], fs.XF * eq["sn"] / 100, tend=1.4)
    after = r["t"] > fs.CLEAR
    return dict(name=name, network_impedance=z, short_circuit_ratio=100 / abs(eq["after"][1]) / eq["sn"], mode_hz=hz, mode_damping_pct=damping, ring_50ms_pu=fe.ringing(r["t"], r["v"], fs.CLEAR)["emt_ring_50ms_pu"],
                v_poi_peak=float(fe.smooth(r["t"], r["v_poi"])[after].max()), v_peak_instant=float(r["v"][after].max()))


SHAPES = {"rise 0.1 pu": dict(vrise=0.1), "rise 0.3 pu": dict(vrise=0.3), "window 5 ms": dict(twin=0.005), "window 20 ms": dict(twin=0.020), "short filter 1 ms": dict(thv=0.001), "short filter 3 ms": dict(thv=0.003)}


def select(ex):
    """Same rule as fault_study.select, with the harsher faults as an added condition."""
    jobs = [(q[0], LIGHT, "severe fault", n, False, dict(o, save=f"{n}" if k == "original" and n in ("improved", "quick", "quick_1ms", "once") else None)) for n, q in CANDIDATES.items() for k, o in FAULTS.items()]
    rows = []
    for k, row in zip([(n, f) for n in CANDIDATES for f in FAULTS], ex.map(run, jobs)):
        rows.append(dict(name=k[0], fault=k[1], changes=CANDIDATES[k[0]][1], **row))
        say(rows[-1])
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "fault_candidates.csv", index=False)
    e = pd.DataFrame(list(ex.map(circuit, [(n, f) for n in CANDIDATES for f in ("original", "160 ms")])))
    e.to_csv(OUT / "fault_circuit.csv", index=False)
    print(e[["name", "fault", "circuit_ok", "emt_settled", "emt_ring_50ms_pu", "mode_hz", "mode_damping_pct", "mode_damping_weaker_pct", "v_peak_emt_one_cycle"]].round(3).to_string(), flush=True)
    return choose(d, e)


def choose(d, e):
    """Fewest changed functions among the settings that pass every criterion in both solutions."""
    steady = e.groupby("name").circuit_ok.all()
    ok = [n for n, g in d.groupby("name", sort=False) if g.accepted.all() and steady[n]]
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
        *[(k, LIGHT, sev, best, False, dict(set=v)) for k, v in SHAPES.items() if CANDIDATES[best][2].get("quick") == 2],
        ("current loop 2 ms", LIGHT, sev, best, False, dict(set=dict(te=0.002))),
        ("phase-locked loop 20 Hz", LIGHT, sev, best, False, dict(set=dict(kppll=2 * rs.REGC["kppll"], kipll=4 * rs.REGC["kipll"]))),
        ("fault at the campus", LIGHT, poi, best, False, dict(tend=40.0, save="campus")),
        ("fault at the campus, system peak", PEAK, poi, best, False, dict(tend=40.0)),
        ("selected control at the project only", LIGHT, sev, best, False, dict(alone=True)),
    ]


def say(row):
    print(row["case"], "|", row.get("fault", row["block"]), "|", row["status"], "|", {k: round(row[k], 4) for k in ("v_poi_fault", "v_poi_peak", "p_restore_s", "i_re_peak", "i_bess_peak", "f_nadir", "f_end") if k in row and row[k] == row[k]}, "PASS" if row["accepted"] else "fails: " + row["failed"], flush=True)


def main(workers=5):
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as ex:
        best, ok = select(ex)
        print("selected on the final configuration:", best, "| accepted:", ok, flush=True)
        d = pd.DataFrame(ex.map(strength, [(n, z) for n in ("improved", "quick_1ms", best) for z in IMPEDANCE]))
        d.to_csv(OUT / "fault_strength.csv", index=False)
        print(d.round(4).to_string(), flush=True)
        rows = []
        for row in ex.map(run, checks(best)):
            rows.append(row)
            say(row)
    pd.DataFrame(rows).to_csv(OUT / "severe_fault.csv", index=False)
    (OUT / "severe_fault.json").write_text(json.dumps(dict(selected=best, label=CANDIDATES[best][0], settings=CANDIDATES[best][2], accepted=ok, on_original_schedule=json.loads((fs.OUT / "selection.json").read_text())["selected"],
                                                           circuit_criteria=fe.STEADY, rule="passes every criterion for the original, the bolted and the 160 ms fault and stays damped in the averaged circuit, then fewest changed functions, then lowest POI peak",
                                                           failed_checks={r["case"]: r["failed"] for r in rows if r["failed"]}), indent=1) + "\n")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
