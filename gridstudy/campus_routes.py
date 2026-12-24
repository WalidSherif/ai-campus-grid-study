"""Feasible transfers on four isolated 34.5 kV sections feeding six dual-input blocks.

Each block can carry its 50 MW on A, on B or half on each. A transfer moves
downstream load, never parallels sections, and assumes the controls and loads
support the resulting allocation. All section names also appear in the RAW.
"""
from __future__ import annotations

from collections import Counter
from itertools import product

import numpy as np
import pandas as pd

SECTIONS = ("A1", "A2", "B1", "B2")
PAIRED = (("A1", "B1"), ("A2", "B2")) * 3
CROSSFED = PAIRED[:4] + (("A1", "B2"), ("A2", "B1"))


def dispatch(routes, outage="", *, rebalance=True):
    """Minimize peak section demand, then minimize changes on healthy blocks.

    Return the number of half-blocks on path A for each block and the
    corresponding counts by section. Path B receives the remaining halves.
    """
    if outage and outage not in SECTIONS:
        raise ValueError(f"Unknown section {outage}")
    paths = []
    for a, b in routes:
        if a == outage:
            paths.append((0,))
        elif b == outage:
            paths.append((2,))
        else:
            paths.append((1, 0, 2) if outage and rebalance else (1,))
    best = None
    for shares_a in product(*paths):
        loads = Counter()
        for (a, b), n in zip(routes, shares_a, strict=True):
            loads[a] += n
            loads[b] += 2 - n
        score = max(loads.values()), sum(n != 1 for n in shares_a)
        if best is None or score < best:
            best, allocation = score, (shares_a, loads)
    return allocation


def main_pct(d, routes=CROSSFED):
    """Worst N-1 loading by assigned demand before losses."""
    peak = max(max(dispatch(routes, lost)[1].values()) for lost in SECTIONS)
    return 100 * peak * d["block_mw"] / 2 / d["pf"] / d["main_mva"]


def _path(d, z, halves):
    """Radial branch on a 100 MVA base, with one representative 480 V board.

    Account for both tap ratios inside the voltage and current iterations.
    Deduct the LV board's load from the 13.8 kV aggregate so each path draws
    exactly its demand plus the modeled losses. Unmodeled boards remain lumped.
    """
    target = d["section_v_pu"]
    tap = d["downstream_tap"]
    angle = np.exp(1j * np.arccos(d["pf"]))
    demand = d["block_mw"] * halves / 2 / d["pf"] * angle / 100
    lv = d["lv_max_load"] * d["lv_mva"] * angle / 100
    v13 = v48 = complex(target)
    for _ in range(100):
        i48 = np.conj(lv / v48)
        i13 = np.conj((demand - lv) / v13) + tap * i48
        i35 = tap * i13
        v35 = target - z["feeder"] * i35
        new13 = tap * v35 - z["mid"] * i13
        vmv = new13 - z["mv"] * tap * i48
        new48 = tap * vmv - z["lv"] * i48
        if max(abs(new13 - v13), abs(new48 - v48)) < 1e-11:
            break
        v13, v48 = new13, new48
    else:
        raise RuntimeError("Block load flow did not converge")
    return {
        "section_pu": target * np.conj(i35),
        "mid_pct": 100 * abs(v35 * i35) * 100 / d["mid_mva"],
        "feeder_pct": 100 * abs(i35) * 100e3 / (np.sqrt(3) * 34.5 * d["feeder_amp"]
                                                * d["feeder_derate"] * d["feeder_runs"]),
        "volts": {"34.5 kV section": target, "34.5 kV switchgear": abs(v35),
                  "13.8 kV": abs(v13), "13.8 kV LV feeder": abs(vmv), "480 V": abs(v48)},
    }


def check_routes(d, z, *, path_events=False):
    """Test every main loss with and without the proposed transfer arrangement.

    A continuous main tap holds the 34.5 kV section target. The common weak
    source supplies all surviving sections. Check each required tap against its
    assumed range and charge each main with its own high-side complex power.
    """
    if d["main_n"] != len(SECTIONS) or d["blocks"] != len(CROSSFED):
        raise ValueError("The connection schedule requires four mains and six blocks")
    if not np.isclose(d["blocks"] * d["block_mw"], d["campus_mw"]):
        raise ValueError("Block demand does not sum to the campus demand")
    paths = {h: _path(d, z, h) for h in (1, 2)}
    rows, transfers, volts = [], [], []
    layouts = (("paired", PAIRED, True), ("cross-fed, local transfer only", CROSSFED, False),
               ("cross-fed, coordinated", CROSSFED, True))
    if path_events:
        layouts = layouts[-1:]
    for layout, routes, rebalance in layouts:
        events = (product(("",), range(len(routes)), "AB") if path_events
                  else ((lost, None, "") for lost in ("", *SECTIONS)))
        for lost, block, side in events:
            if block is None:
                shares, counts = dispatch(routes, lost, rebalance=rebalance)
                event = dict(layout=layout, main_out=lost or "none")
            else:
                # Only the affected block moves to its surviving path.
                shares = [1] * len(routes)
                shares[block] = 0 if side == "A" else 2
                counts = Counter(section for pair in routes for section in pair)
                a, b = routes[block]
                counts[a] += shares[block] - 1
                counts[b] += 1 - shares[block]
                event = dict(layout=layout, path_out=f"BLK{block + 1}{side}")
            by_section = {sec: 0j for sec in SECTIONS}
            active = set()
            for i, ((a, b), h) in enumerate(zip(routes, shares, strict=True), 1):
                transfers.append(dict(**event, block=i, path_A=a, path_B=b,
                                      A_MW=h * d["block_mw"] / 2, B_MW=(2-h) * d["block_mw"] / 2,
                                      extra_transfer=bool(lost) and h != 1 and lost not in (a, b)))
                for sec, n in ((a, h), (b, 2-h)):
                    if n:
                        active.add(n)
                        by_section[sec] += paths[n]["section_pu"]
            high_side, tap_volts = {}, {}
            for sec, power in by_section.items():
                current = np.conj(power / d["section_v_pu"])
                tap_volts[sec] = abs(d["section_v_pu"] + z["main"] * current)
                high_side[sec] = power + z["main"] * abs(current)**2
            total = sum(high_side.values())
            poi = 1.02 + 0j
            for _ in range(100):
                updated = 1.02 - z["source"] * np.conj(total / poi)
                if abs(updated - poi) < 1e-11:
                    break
                poi = updated
            else:
                raise RuntimeError("Campus source load flow did not converge")
            taps = [v / abs(poi) for sec, v in tap_volts.items() if counts[sec]]
            for n in sorted(active):
                for bus, v in paths[n]["volts"].items():
                    volts.append(dict(**event, path_mw=n * d["block_mw"] / 2, bus=bus, v_pu=v,
                                      status="pass" if 0.95 <= v <= 1.05 else "FAIL"))
            voltages = [v for n in active for v in paths[n]["volts"].values()] + [abs(poi)]
            mw = {sec: counts[sec] * d["block_mw"] / 2 for sec in SECTIONS}
            mva = {sec: abs(power) * 100 for sec, power in high_side.items()}
            main = 100 * max(mva.values()) / d["main_mva"]
            mid = max(paths[n]["mid_pct"] for n in active)
            feeder = max(paths[n]["feeder_pct"] for n in active)
            ok = (max(main, mid, feeder) <= 100 and min(voltages) >= 0.95 and max(voltages) <= 1.05
                  and max(abs(t - 1) for t in taps) <= d["main_tap_range"])
            rows.append(dict(**event, **{s + "_mw": p for s, p in mw.items()},
                             **{s + "_mva": p for s, p in mva.items()}, poi_mw=100 * total.real,
                             demand_pct=100 * max(mw.values()) / d["pf"] / d["main_mva"],
                             main_pct=main, mid_pct=mid, feeder_pct=feeder, poi_pu=abs(poi),
                             min_pu=min(voltages), max_pu=max(voltages), min_tap=min(taps),
                             max_tap=max(taps), status="pass" if ok else "FAIL"))
    return pd.DataFrame(rows), pd.DataFrame(transfers), pd.DataFrame(volts)
