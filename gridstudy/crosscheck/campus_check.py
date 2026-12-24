"""The revised campus (four trains per block) in PowerFactory, next to an exact radial solution of the same file.

    python -m gridstudy.crosscheck.campus_check [export|compare]

`export` writes the RAW file, the loads of each transfer state and the short-circuit data to results/pf/campus_revised.
powerfactory/run_campus.py runs them inside PowerFactory 15.1. `compare` puts both answers side by side. The RAW file
fixes the taps of the intact campus, so both programs keep those taps in every state.
"""
from __future__ import annotations

import json
import math
import sys

import numpy as np
import pandas as pd

from ..campus_design import campus, standby_options as so
from ..campus_design import campus_revised as cr
from ..core.grid import RESULTS

OUT = RESULTS / "pf" / "campus_revised"
RAW = "campus_revised_v30.raw"
TAN = math.tan(math.acos(cr.R["pf"]))
BOARD = cr.R["lv_max_load"] * cr.R["lv_mva"] * cr.R["pf"]  # MW of the one 480 V board in the file, on train 1 of block 1
S = 1 + 1j * TAN


def bus_numbers():
    """Bus names of the RAW file with their numbers."""
    rows = (cr.OUT / RAW).read_text().split("0 / END OF BUS DATA")[0].splitlines()[3:]
    return {r.split("'")[1].strip(): int(r.split(",")[0]) for r in rows}


def states():
    """The intact campus, every lost main and train, every pair of mains, and the ten highest loadings of the other pairs."""
    units = [("main", s) for s in cr.SECTIONS] + [("train", (b, t)) for b in range(so.BLOCKS) for t in cr.TRAINS]
    out = [((), ())] + [((u,), ()) if k == "main" else ((), (u,)) for k, u in units]
    out += [((a, b), ()) for i, a in enumerate(cr.SECTIONS) for b in cr.SECTIONS[i + 1:]]
    table = pd.read_csv(cr.OUT / "revised_outages.csv")
    worst = table[table.kind.str.contains(r"\+") & (table.kind != "main + main")].nlargest(10, "main_pct")
    for name in worst.out:
        parts = name.split(" + ")
        trains = tuple((int(x[3]) - 1, int(x[6]) - 1) for x in parts if x.startswith("BLK"))
        out.append((tuple(x for x in parts if not x.startswith("BLK")), trains))
    return out


def label(mains, trains):
    return " + ".join([*mains, *(f"BLK{b + 1}-T{t + 1}" for b, t in trains)]) or "none"


def solve(load, lost_mains=()):
    """Radial solution with constant power loads and the fixed taps of the file. load: (block, train) -> MW."""
    state = cr.outage_state()[0]
    z = campus.impedances(cr.SK_MIN, cr.XR, cr.R)
    down, volts, flow, total = cr.R["downstream_tap"], {"POI-500": state["poi_pu"]}, {}, 0j
    for s in cr.SECTIONS:
        if s in lost_mains:
            continue
        paths = [(b, t) for b in range(so.BLOCKS) for t in cr.TRAINS if cr.FEEDS[b][t] == s]
        e, v = state["taps"][s] * state["poi_pu"], 1.0 + 0j
        x = {p: [1.0 + 0j] * 4 for p in paths}  # 34.5 kV switchgear, 13.8 kV bus, board cable end, board
        for _ in range(500):
            i_sec = 0j
            for p in paths:
                mw = load.get(p, 0.0)
                board = BOARD if p == (0, 0) and mw > 0 else 0.0
                sw, mid, cab, sb = x[p]
                i_board = np.conj(board * S / 100 / sb)
                i_mid = np.conj((mw - board) * S / 100 / mid) + down * i_board
                i_sw = down * i_mid
                sw = v - z["feeder"] * i_sw
                mid = down * sw - z["mid"] * i_mid
                cab = mid - z["mv"] * down * i_board
                sb = down * cab - z["lv"] * i_board
                x[p] = [sw, mid, cab, sb]
                flow[p] = 100 * max(abs(sw * np.conj(i_sw)), abs(mid * np.conj(i_mid)))
                i_sec += i_sw
            new = e - z["main"] * i_sec
            done, v = abs(new - v) < 1e-13, new
            if done:
                break
        else:
            raise RuntimeError("Radial solution did not converge")
        volts[f"MV35-{s}"] = abs(v)
        high = state["poi_pu"] * state["taps"][s] * np.conj(i_sec)
        flow[s] = 100 * max(abs(high), abs(v * np.conj(i_sec)))
        total += high
        for (b, t), (sw, mid, cab, sb) in x.items():
            volts[f"BLK{b + 1}T{t + 1}-35"], volts[f"BLK{b + 1}T{t + 1}-13"] = abs(sw), abs(mid)
            if (b, t) == (0, 0):
                volts["BLK1T1-LV13"], volts["BLK1T1-480V"] = abs(cab), abs(sb)
    return volts, flow, 100 * total


def summary(volts, flow, total, load):
    used = [v for n, v in volts.items() if not n.startswith("BLK") or load.get((int(n[3]) - 1, int(n[5]) - 1), 0) > 0]
    return dict(poi_mw=total.real, poi_mvar=total.imag, main_pct=100 * max(f for k, f in flow.items() if isinstance(k, str)) / cr.R["main_mva"],
                mid_pct=100 * max(f for k, f in flow.items() if not isinstance(k, str)) / cr.R["mid_mva"], vmin=min(used), vmax=max(used))


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    cr.export_campus(OUT / RAW)
    num, loads, rows, buses = bus_numbers(), [], [], []
    for n, (mains, trains) in enumerate(states()):
        state, share = cr.outage_state(mains, trains)
        live = {b: sum(cr.FEEDS[b][t] not in mains and (b, t) not in trains for t in cr.TRAINS) for b in range(so.BLOCKS)}
        off = sorted(live, key=lambda b: (live[b], b))[: state["blocks_on_generators"]]  # the order used by outage_state
        served = [(b, t) for b in range(so.BLOCKS) if b not in off for t in cr.TRAINS]
        if [cr.FEEDS[b][t] for b, t in served] != [s for s, _ in share]:
            raise ValueError("The paths of outage_state are not in the expected order")
        load = dict.fromkeys(((b, t) for b in range(so.BLOCKS) for t in cr.TRAINS), 0.0) | dict(zip(served, (mw for _, mw in share)))
        volts, flow, total = solve(load, mains)
        name = label(mains, trains)
        rows.append(dict(state=n, out=name, lost_mains=" ".join(mains), transfer=state["transfer"], blocks_on_generators=state["blocks_on_generators"], **summary(volts, flow, total, load)))
        loads += [dict(state=n, bus=num[f"BLK{b + 1}T{t + 1}-13"], mw=p - (BOARD if (b, t) == (0, 0) and p > 0 else 0.0)) for (b, t), p in load.items()]
        loads.append(dict(state=n, bus=num["BLK1T1-480V"], mw=BOARD if load[0, 0] > 0 else 0.0))
        if n == 0:
            buses = [dict(bus=num[k], name=k, vm=v) for k, v in volts.items()]
    pd.DataFrame(buses).to_csv(OUT / "bus_python.csv", index=False)
    pd.DataFrame(loads).assign(mvar=lambda d: d.mw * TAN).to_csv(OUT / "loads.csv", index=False)
    pd.DataFrame(rows).to_csv(OUT / "states_python.csv", index=False)
    r = cr.R
    data = dict(sk_max=cr.SK_MAX, sk_min=cr.SK_MIN, xr=cr.XR, motor_mva=1.1 * r["motor_mw"] / r["motor_pf"] / r["motor_xd2"],
                sets_mva=1.1 * cr.OPT.sets * cr.OPT.set_mw / 0.8 / r["gen_xd2"], sections={s: num[f"MV35-{s}"] for s in cr.SECTIONS},
                buses={"34.5 kV campus bus": num["MV35-A1"], "34.5 kV block switchgear": num["BLK1T1-35"], "13.8 kV block bus": num["BLK1T1-13"], "480 V switchboard": num["BLK1T1-480V"]})
    (OUT / "faults_input.json").write_text(json.dumps(data, indent=1))
    print(len(rows), "states,", len(buses), "buses")


def compare():
    p, q = pd.read_csv(OUT / "states_python.csv"), pd.read_csv(OUT / "states_pf.csv")
    t = p.merge(q, on="state", suffixes=("_python", "_pf"))
    for k in ("poi_mw", "poi_mvar", "main_pct", "mid_pct", "vmin", "vmax"):
        t[f"{k}_diff"] = t[f"{k}_pf"] - t[f"{k}_python"]
    t.to_csv(OUT / "comparison_states.csv", index=False)
    b = pd.read_csv(OUT / "bus_python.csv").merge(pd.read_csv(OUT / "bus_pf.csv"), on="bus", suffixes=("_python", "_pf"))
    b["diff"] = b.vm_pf - b.vm_python
    b.to_csv(OUT / "comparison_buses.csv", index=False)
    f = pd.read_csv(OUT / "faults_pf.csv").merge(pd.read_csv(cr.OUT / "check_faults.csv"), on=["case", "bus"])
    f["difference_pct"] = 100 * (f.pf_ka / f.python_ka - 1)
    f.to_csv(OUT / "comparison_faults.csv", index=False)
    s = dict(states=len(t), converged=int(t.converged.sum()), buses=len(b), max_bus_voltage_difference_pu=float(b["diff"].abs().max()),
             max_main_loading_difference_pp=float(t.main_pct_diff.abs().max()), max_mid_loading_difference_pp=float(t.mid_pct_diff.abs().max()),
             max_voltage_difference_pu=float(t[["vmin_diff", "vmax_diff"]].abs().max().max()), max_poi_difference_mva=float(t[["poi_mw_diff", "poi_mvar_diff"]].abs().max().max()),
             highest_main_loading_pct=float(t.main_pct_pf.max()), highest_mid_loading_pct=float(t.mid_pct_pf.max()),
             fault_difference_pct=[float(f.difference_pct.min()), float(f.difference_pct.max())])
    (OUT / "summary.json").write_text(json.dumps(s, indent=1))
    print(json.dumps(s, indent=1))
    print(f.round(3).to_string())


if __name__ == "__main__":
    compare() if "compare" in sys.argv else export()
