"""The severe fault and the severe campus fault on the final configuration, with current-limited converter models.

    python -m gridstudy.stability.integrated_fault

fault_study.py explains the failure of the original case and selects a control change on the original schedule. Here the
same disturbance (0.0001 pu at bus 3088, 1.000 to 1.083 s, then circuit L442 opens) acts on the reserve-constrained
schedule with the shared voltage support and the stabilizers. That schedule runs fewer machines and has no battery, and
both raise the voltage after clearing, so the setting is selected again here. The acceptance limits are those of
fault_study.py and did not change. The phasor solution cannot show a voltage oscillation faster than its control
models, so each candidate must also stay damped in the averaged circuit of both plants at the faulted bus, with the
network as it is and with a weaker one. That circuit needs a retuned current loop first (fault_emt.loops). Results go to results/integrated.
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
from . import dynamics as dy, fault_emt as fe, fault_study as fs, rms_solver as rs
from .stabilize import LIGHT, PEAK, pss_buses
from .reserve_check import support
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
    f = dict(load_poi=s["l"], re_poi=s["r"], gov=dy.governors(p.c))  # the same responsive plants as in the reserve rule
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
    "once": ("Single withdrawal, 2 ms filter", 1, dict(quick=2.0)),
    "once_1ms": ("Single withdrawal, 1 ms filter", 1, dict(quick=2.0, thv=0.001)),
    "quick_over": ("Fast withdrawal and overvoltage response", 2, dict(quick=1.0, volim=1.10, khv=5.0)),
    "once_over": ("Single withdrawal and overvoltage response", 2, dict(quick=2.0, volim=1.10, khv=5.0)),
    "quick_k1": ("Fast withdrawal and K = 1", 2, dict(quick=1.0, k=1.0)),
    "quick_k1_1ms": ("Fast withdrawal, 1 ms filter, and K = 1", 2, dict(quick=1.0, k=1.0, thv=0.001)),
    "once_k1": ("Single withdrawal and K = 1", 2, dict(quick=2.0, k=1.0)),
    "quick_k1_over": ("Fast withdrawal, K = 1 and overvoltage response", 3, dict(quick=1.0, k=1.0, volim=1.10, khv=5.0)),
}
FAULTS = {"original": {}, "bolted": dict(bolted=True), "160 ms": dict(clear=1.16)}


def converters(name, battery, devices=(), **more):
    """The current-limited model with one control at the project plant, the wind plant at bus 3092 and the new STATCOMs in `devices`.

    The STATCOMs belong to this study. With the generic model they would push the voltage for 20 ms after the fault like
    the existing plants, and nothing would limit their current at a short-circuited bus."""
    mode = "gfm" if battery else "none"
    if name == "original":
        return rs.original(mode)
    q = {**CANDIDATES[name][2], **more}
    return rs.improved(mode, re=q, near=(fs.NEAR, *devices), near_set=q)


def run(a):
    """One simulation. Every option except the converter settings keeps its original value unless named in `o`."""
    label, block, kind, name, battery, o = a
    gov, devices = None, ()
    if block == "original schedule":
        _, c2, r, project, campus, ev = fs.system()
        project, pss = dict(project), ()
        if not battery:
            project.pop("bess_rating"), project.pop("bess_mw_out")
    else:
        f, c, r, c2, mw, campus, pss = case(block)
        gov, devices = f["gov"], () if o.get("generic_support") else support()
        ev, project = disturbance(kind, f, c, r, o.get("clear"), o.get("bolted", False)), dict(re_bus=f["re_poi"], re_mw=mw)
        if battery:
            project.update(bess_rating=200.0, bess_mw_out=0.0)
    setting = converters(name, battery, devices, **o.get("set", {}))
    if o.get("all_new"):
        setting["existing"] = dict(rs.REGC)
    if o.get("alone"):                             # only the project plant gets the selected control
        setting["override"] = {fs.NEAR: dict(rs.REGC)}
    w = rs.simulate(c2, r, project, campus, ev, tend=o.get("tend", fs.END), h=o.get("h", fs.H), h_event=o.get("h_event", fs.H_EVENT), converters=setting, watch=(fs.NEAR,), pss=pss, gov=gov)
    row = dict(case=label, block=block, disturbance=kind, converters=name, battery=battery, project_mw=project["re_mw"], **fs.metrics(w, setting, ev[0][1]["tc"]))
    if row["status"] == "completed":
        row |= {f"own_rise_{u}": own_rise(w["t"], w[f"v_{u}"], ev[0][1]["tc"], setting["re"].get("thv", 0.002)) for u in ("re", "315")}
    if row["status"] == "completed" and o.get("save"):
        keep = {k: (v if k == "t" else v.astype(bool) if v.dtype == bool else v.astype(np.float32)) for k, v in w.items() if k != "meta"}
        (OUT / "waves").mkdir(parents=True, exist_ok=True)
        np.savez_compressed(OUT / "waves" / f"fault__{o['save']}.npz", **keep)
    return row


def own_rise(t, v, clear, thv):
    """Rise of the short voltage filter above its lowest value while the fault is still on: the plant's own current causes it."""
    s = np.arange(fs.START, clear, 1e-4)
    x, y = np.interp(s, t, v), np.empty(len(s))
    y[0] = v[0]
    for k in range(1, len(s)):
        y[k] = y[k - 1] + (x[k] - y[k - 1]) * -np.expm1(-1e-4 / thv)
    return float((y - np.minimum.accumulate(y)).max())


@lru_cache(1)
def network():
    """Both plants at the faulted bus and the Thevenin equivalent of the rest of the final configuration."""
    f, c, r, c2, mw, campus, _ = case(LIGHT)
    return fe.equivalent(c2, r, dict(re_bus=f["re_poi"], re_mw=mw), campus)


def circuit(a):
    """The averaged EMT circuit of the plant at the strength of the final configuration."""
    name, fault, loop = a
    eq = network()
    return dict(name=name, fault=fault, current_loop="retuned" if loop else "original", **fe.compare(eq, {**CANDIDATES[name][2], **loop}, fs.XF * eq["sn"] / 100, CANDIDATES[name][0], clear=FAULTS[fault].get("clear", fs.CLEAR))[0])


IMPEDANCE = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5)


def strength(a):
    """Damping and remaining oscillation of one control when the network impedance is z times the value of the study."""
    name, z, loop, plants = a
    eq, sets = network() if plants == 2 else fe.alone(network()), {**CANDIDATES[name][2], **loop}
    hz, damping = fe.worst_mode(eq, sets, z)
    eq = fe.weaker(eq, z)
    r = fe.emt(eq, sets, fs.XF * eq["sn"] / 100, tend=1.4)
    after, on = r["t"] > fs.CLEAR, [n for n in ("v", "v_near") if n in r]
    return dict(name=name, plants=plants, current_loop="retuned" if loop else "original", network_impedance=z, short_circuit_ratio=100 / abs(eq["after"][1]) / eq["sn"], short_circuit_ratio_both=100 / abs(eq["after"][1]) / (eq["sn"] + network()["near"]["sn"]),
                mode_hz=hz, mode_damping_pct=damping, ring_50ms_pu=max(fe.ringing(r["t"], r[n], fs.CLEAR)["emt_ring_50ms_pu"] for n in on), v_poi_peak=float(fe.smooth(r["t"], r["v_poi"])[after].max()), v_peak_instant=float(max(r[n][after].max() for n in on)))


LAGS = (0.001, 0.002, 0.003, 0.005, 0.010)
SHAPES = {"rise 0.1 pu": dict(vrise=0.1), "rise 0.2 pu": dict(vrise=0.2), "rise 0.4 pu": dict(vrise=0.4), "window 5 ms": dict(twin=0.005), "window 20 ms": dict(twin=0.020), "short filter 1 ms": dict(thv=0.001), "short filter 2 ms": dict(thv=0.002), "short filter 3 ms": dict(thv=0.003)}


def select(ex, loop):
    """Same rule as fault_study.select, with the harsher faults as an added condition. K = 0 is no candidate, as there."""
    jobs = [(q[0], LIGHT, "severe fault", n, False, dict(o, save=f"{n}" if k == "original" and n in ("improved", "quick", "quick_1ms", "once", "once_1ms") else None)) for n, q in CANDIDATES.items() for k, o in FAULTS.items()]
    rows = []
    for k, row in zip([(n, f) for n in CANDIDATES for f in FAULTS], ex.map(run, jobs)):
        rows.append(dict(name=k[0], fault=k[1], changes=CANDIDATES[k[0]][1], **row))
        say(rows[-1])
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "fault_candidates.csv", index=False)
    e = pd.DataFrame(list(ex.map(circuit, [(n, f, loop) for n in CANDIDATES for f in ("original", "160 ms")] + [(n, "original", {}) for n in CANDIDATES])))
    e.to_csv(OUT / "fault_circuit.csv", index=False)
    print(e[["name", "fault", "current_loop", "circuit_ok", "emt_settled", "emt_ring_50ms_pu", "mode_hz", "mode_damping_pct", "mode_damping_weaker_pct", "v_peak_emt_one_cycle"]].round(3).to_string(), flush=True)
    return choose(d, e[e.current_loop == "retuned"])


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
        *[(k, LIGHT, sev, best, False, dict(set=v)) for k, v in SHAPES.items() if CANDIDATES[best][2].get("quick") == 2 and {**rs.REGC, **CANDIDATES[best][2], **v} != {**rs.REGC, **CANDIDATES[best][2]}],
        ("new STATCOMs on the generic model", LIGHT, sev, best, False, dict(generic_support=True)),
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
        loop = fe.loops(ex, network(), fs.XF, OUT / "fault_current_loop.csv")
        best, ok = select(ex, loop)
        print("selected on the final configuration:", best, "| accepted:", ok, flush=True)
        d = pd.DataFrame(ex.map(strength, [(best, z, q, k) for q, k in ((loop, 2), ({}, 2), ({}, 1)) for z in IMPEDANCE] + [("quick_1ms", z, loop, 2) for z in IMPEDANCE]))
        d.to_csv(OUT / "fault_strength.csv", index=False)
        print(d.round(4).to_string(), flush=True)
        rows = []
        for row in ex.map(run, checks(best)):
            rows.append(row)
            say(row)
        jobs = [(n, LIGHT, "severe fault", n, False, dict(set=dict(te=te))) for n in ("improved", best) for te in LAGS]
        lags = pd.DataFrame([dict(name=j[0], current_lag_ms=1e3 * j[5]["set"]["te"], **row) for j, row in zip(jobs, ex.map(run, jobs))])
        lags.to_csv(OUT / "fault_current_lag.csv", index=False)
        print(lags[["name", "current_lag_ms", "accepted", "failed", "v_poi_peak", "v_re_peak", "v_315_peak"]].round(4).to_string(), flush=True)
    pd.DataFrame(rows).to_csv(OUT / "severe_fault.csv", index=False)
    (OUT / "severe_fault.json").write_text(json.dumps(dict(selected=best, label=CANDIDATES[best][0], settings=CANDIDATES[best][2], current_loop=loop, accepted=ok, on_original_schedule=json.loads((fs.OUT / "selection.json").read_text())["selected"],
                                                           circuit_criteria=fe.STEADY, rule="passes every criterion for the original, the bolted and the 160 ms fault and stays damped in the averaged circuit of both plants with the retuned current loop, then fewest changed functions, then lowest POI peak",
                                                           failed_checks={r["case"]: r["failed"] for r in rows if r["failed"]}), indent=1) + "\n")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
