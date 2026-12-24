"""Whole campus as a PSS/E version 30 RAW file, the form ETAP 19 imports with a one-line diagram.

500 kV connection, four 120 MVA mains each on its own 34.5 kV section (ties open), six 50 MW blocks fed twice (2N) from
an A and a B section, and one 480 V board of block 1. The revised RAW uses the new B feeds at blocks 5 and 6.
It represents the nominal-tap, intact network. The archived ETAP case retains its original feeds and impedances.
"""
from __future__ import annotations
import json
import numpy as np, pandas as pd
from ..core.grid import RESULTS
from ..campus_design.campus import D, impedances
from ..campus_design.campus_routes import CROSSFED, SECTIONS

OUT = RESULTS / "etap" / "campus_crossfed_v30.raw"
SEC = tuple(f"MV35-{s}" for s in SECTIONS)


def network():
    s = json.loads((RESULTS / "campus" / "summary.json").read_text())
    z = impedances(s["sk_max"], s["xr"])
    bus, load, line, tr = [], [], [], []
    num = {}
    def b(name, kv, kind=1): num[name] = len(num) + 1; bus.append((num[name], name, kv, kind))
    b("POI-500", s["poi_kv"], 3)
    for n in SEC: b(n, 34.5); tr.append(("POI-500", n, z["main"], D["main_mva"]))
    p, q = D["block_mw"] / 2, D["block_mw"] / 2 * np.tan(np.arccos(D["pf"]))
    lv = D["lv_max_load"] * D["lv_mva"] * D["pf"], D["lv_max_load"] * D["lv_mva"] * np.sin(np.arccos(D["pf"]))
    for i, feeds in enumerate(CROSSFED, 1):
        for side, section in zip("AB", feeds, strict=True):
            sw, mv = f"BLK{i}{side}-35", f"BLK{i}{side}-13"
            b(sw, 34.5); b(mv, 13.8)
            line.append((f"MV35-{section}", sw, z["feeder"], D["feeder_runs"] * D["feeder_amp"] * D["feeder_derate"] * np.sqrt(3) * 34.5e-3))
            tr.append((sw, mv, z["mid"], D["mid_mva"]))
            detail = (i, side) == (1, "A")
            load.append((mv, p - (lv[0] if detail else 0), q - (lv[1] if detail else 0)))
    b("BLK1A-MV", 13.8); b("BLK1A-480V", 0.48)
    line.append(("BLK1A-13", "BLK1A-MV", z["mv"], D["mv_amp"] * D["mv_derate"] * np.sqrt(3) * 13.8e-3)); tr.append(("BLK1A-MV", "BLK1A-480V", z["lv"], D["lv_mva"]))
    load.append(("BLK1A-480V", *lv))
    return s, num, bus, load, line, tr


def main_tail():
    """The closing sections every version 30 file needs, all empty but area, zone and owner names."""
    L = ["0 / END OF TRANSFORMER DATA, BEGIN AREA DATA", f"   1,     1,     0.000,    10.000,'CAMPUS      '"]
    names = ["AREA", "TWO-TERMINAL DC", "VSC DC LINE", "SWITCHED SHUNT", "IMPEDANCE CORRECTION", "MULTI-TERMINAL DC", "MULTI-SECTION LINE", "ZONE", "INTER-AREA TRANSFER", "OWNER", "FACTS DEVICE"]
    for a, b in zip(names, names[1:] + [None]):
        L.append(f"0 / END OF {a} DATA" + (f", BEGIN {b} DATA" if b else ""))
        if b == "ZONE": L.append("   1,'CAMPUS      '")
        if b == "OWNER": L.append("   1,'CAMPUS      '")
    return L


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    s, num, bus, load, line, tr = network()
    total = sum(x[1] for x in load); assert abs(total - D["campus_mw"]) < 1e-6
    L = ["0,   100.00          / PSS/E-30.1", "AI CAMPUS 300 MW - CROSS-FED BLOCKS 5 AND 6", "WADSWORTH 500 KV - NORMAL LOAD, NOMINAL TAPS"]
    L += [f"{i:6d},'{n:<12}',{kv:9.4f},{k},     0.000,     0.000,   1,   1,{1.02 if k == 3 else 1.0:.5f},   0.0000,   1" for i, n, kv, k in bus]
    L.append("0 / END OF BUS DATA, BEGIN LOAD DATA")
    L += [f"{num[n]:6d},'1 ',1,   1,   1,{p:10.4f},{q:10.4f},     0.000,     0.000,     0.000,     0.000,   1" for n, p, q in load]
    L.append("0 / END OF LOAD DATA, BEGIN GENERATOR DATA")
    x = 1 / np.sqrt(1 + 1 / s["xr"] ** 2)
    L.append(f"     1,'1 ',   {total:.3f},    50.000,  9999.000, -9999.000,1.02000,     0,{s['sk_max']:10.3f},   {x / s['xr']:.5f},   {x:.5f},   0.00000,   0.00000,1.00000,1,  100.0,  9999.000, -9999.000,   1,1.0000")
    L.append("0 / END OF GENERATOR DATA, BEGIN BRANCH DATA")
    L += [f"{num[a]:6d},{num[b]:7d},'1 ',{z.real:10.6f},{z.imag:10.6f},   0.00000,{m:8.2f},{m:8.2f},{m:8.2f},  0.00000,  0.00000,  0.00000,  0.00000,1,   0.00,   1,1.0000" for a, b, z, m in line]
    L.append("0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA")
    for a, b, z, m in tr:
        L += [f"{num[a]:6d},{num[b]:6d},     0,'1 ',1,1,1,   0.00000,   0.00000,2,'            ',1,   1,1.0000", f"   {z.real:.6f},   {z.imag:.6f},   100.00",
              f"1.00000,   0.000,   0.000,{m:9.2f},{m:9.2f},{m:9.2f}, 0,      0, 1.10000, 0.90000, 1.10000, 0.90000,  33, 0, 0.00000, 0.00000", "1.00000,   0.000"]
    L += main_tail()
    OUT.write_text("\r\n".join(L) + "\r\n", newline="")
    print(len(bus), "buses", len(line), "lines", len(tr), "transformers", len(load), "loads", total, "MW")


def harmonic_section():
    """One of the four identical 34.5 kV sections for the harmonic study: a quarter of the grid strength, one main transformer.

    Loads are constant admittance so ETAP makes static loads, which can carry a harmonic spectrum: the converter load
    and a 15 % resistive share for damping. The bus shunt is the cable charging. Same circuit as gridstudy.campus_design.campus.harmonics.
    """
    s = json.loads((RESULTS / "campus" / "summary.json").read_text()); z = impedances(s["sk_min"], s["xr"])["main"]
    mw = D["campus_mw"] / D["main_n"]; mva = mw / D["pf"]; q = np.sqrt(mva ** 2 - mw ** 2)
    charging = 2 * np.pi * 60 * D["feeder_c_uf"] * 1e-6 * 14.4 * D["feeder_runs"] / D["main_n"] * 34.5 ** 2
    x = 1 / np.sqrt(1 + 1 / s["xr"] ** 2)
    L = ["0,   100.00          / PSS/E-30.1", "HARMONIC STUDY ONE SECTION - MINIMUM GRID STRENGTH", "",
         "     1,'POI-500     ', 500.0000,3,     0.000,     0.000,   1,   1,1.02000,   0.0000,   1",
         f"     2,'MV35-H      ',  34.5000,1,     0.000,{charging:10.3f},   1,   1,1.00000,   0.0000,   1", "0 / END OF BUS DATA, BEGIN LOAD DATA",
         f"     2,'1 ',1,   1,   1,     0.000,     0.000,     0.000,     0.000,{mw:10.3f},{-q:10.3f},   1",
         f"     2,'2 ',1,   1,   1,     0.000,     0.000,     0.000,     0.000,{0.15 * mva:10.3f},     0.000,   1", "0 / END OF LOAD DATA, BEGIN GENERATOR DATA",
         f"     1,'1 ',   {mw:.3f},    20.000,  9999.000, -9999.000,1.02000,     0,{s['sk_min'] / D['main_n']:10.3f},   {x / s['xr']:.5f},   {x:.5f},   0.00000,   0.00000,1.00000,1,  100.0,  9999.000, -9999.000,   1,1.0000",
         "0 / END OF GENERATOR DATA, BEGIN BRANCH DATA", "0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA",
         "     1,     2,     0,'1 ',1,1,1,   0.00000,   0.00000,2,'            ',1,   1,1.0000", f"   {z.real:.6f},   {z.imag:.6f},   100.00",
         "1.00000,   0.000,   0.000,   120.00,   120.00,   120.00, 0,      0, 1.10000, 0.90000, 1.10000, 0.90000,  33, 0, 0.00000, 0.00000", "1.00000,   0.000"]
    L += main_tail()
    (RESULTS / "etap" / "campus_harmonic_v30.raw").write_text("\r\n".join(L) + "\r\n", newline="")
    print("harmonic section:", round(mw, 2), "MW", round(charging, 3), "Mvar charging, grid", round(s["sk_min"] / D["main_n"], 1), "MVA")


if __name__ == "__main__":
    main(); harmonic_section()
