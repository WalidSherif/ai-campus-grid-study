"""Input sheets and comparison targets for the PSCAD and ETAP cross-checks.

Both tools run their studies from the GUI, so the hand-off is a parameter sheet built from the same
values the Python studies used, plus the Python results each tool should reproduce.
"""
from __future__ import annotations
import json
import numpy as np, pandas as pd
from ..core.grid import ROOT, RESULTS
from ..converter import emt
from ..campus_design import campus
import gridstudy.core.assumptions as A

OUT = ROOT / "docs" / "crosscheck"


def pscad_sheet(mva=200.0, kv=34.5):
    """Converter, filter and source data in per unit and in SI on the battery plant rating."""
    zb, wb = kv ** 2 / mva, emt.WB
    lb = zb / wb
    rows = [
        ("rating", "plant rating", mva, "MVA", "", "one aggregated converter, as proposal 6.2"),
        ("rating", "PCC voltage", kv, "kV ll rms", "", "collector bus"),
        ("filter", "converter-side inductance", emt.LF, "pu", emt.LF * lb * 1e3, "mH"),
        ("filter", "converter-side resistance", emt.RF, "pu", emt.RF * zb, "ohm"),
        ("filter", "filter capacitance", emt.CF, "pu", emt.CF / (wb * zb) * 1e6, "uF per phase, star"),
        ("filter", "damping resistor in series with C", emt.RD, "pu", emt.RD * zb, "ohm"),
        ("control", "modulation and sampling delay", emt.TD * 1e6, "us", "", "first-order lag"),
        ("control", "current limit", emt.IMAX, "pu", "", "Q priority for GFL; vector scaling for GFM"),
        ("control", "converter voltage limit", emt.VCMAX, "pu", "", ""),
        ("control", "inner current loop bandwidth", 300, "Hz", "", "PI on dq, decoupling, 400 Hz voltage feed-forward filter"),
        ("GFL", "PLL natural frequency", "5 / 10 / 20", "Hz", "", "damping 0.7"),
        ("GFL", "active power PI", "kp 0.3, ki 15", "pu", "", "frozen below 0.85 pu or in current limit"),
        ("GFL", "voltage PI to reactive current", "kp 2.0, ki 15", "pu", "", "same freeze"),
        ("GFL", "P and |V| measurement filter", emt.FPQ_GFL, "Hz", "", "first order"),
        ("GFM", "P-f droop", 0.01, "pu", "", "1 % droop"),
        ("GFM", "Q-V droop", 0.05, "pu", "", "plus integral 2.0 on |V|"),
        ("GFM", "virtual impedance R + jX", f"{emt.RV} + j{emt.LV}", "pu", "", "dynamic (inductive) virtual admittance"),
        ("GFM", "P and Q measurement filter", emt.FPQ_GFM, "Hz", "", "first order"),
        ("grid", "short-circuit ratio", "2, 3, 5, 10", "", "", "Thevenin source: Z = 1/SCR pu on plant rating"),
        ("grid", "X/R", "5, 10, 20", "", "", ""),
        ("event", "balanced dip", "0.3 pu residual for 150 ms", "", "", "applied at the source"),
        ("event", "AI load pulse", "20 ms ramp", "", "", "see results/emt/pulses.csv for sizes"),
    ]
    return pd.DataFrame(rows, columns=["group", "parameter", "value", "unit", "SI value", "SI unit / note"])


def pscad_source_table(mva=200.0, kv=34.5):
    zb, wb = kv ** 2 / mva, emt.WB
    rows = []
    for scr in (2, 3, 5, 10):
        for xr in (5, 10, 20):
            z = zb / scr
            r = z / np.sqrt(1 + xr ** 2)
            rows.append(dict(scr=scr, xr=xr, R_ohm=r, L_mH=r * xr / wb * 1e3, fault_mva=mva * scr))
    return pd.DataFrame(rows)


def etap_sheet():
    d = campus.D
    rows = [(k, v) for k, v in d.items()]
    s = json.loads((RESULTS / "campus" / "summary.json").read_text())
    rows += [("utility short circuit, max (MVA)", s["sk_max"]), ("utility short circuit, min (MVA)", s["sk_min"]),
             ("utility X/R", s["xr"]), ("POI voltage (kV)", s["poi_kv"])]
    return pd.DataFrame(rows, columns=["item", "value"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    pscad_sheet().to_csv(OUT / "pscad_inputs.csv", index=False)
    pscad_source_table().to_csv(OUT / "pscad_sources.csv", index=False)
    etap_sheet().to_csv(OUT / "etap_inputs.csv", index=False)
    # what each tool should reproduce
    pd.read_csv(RESULTS / "emt" / "min_scr.csv").to_csv(OUT / "pscad_targets_min_scr.csv", index=False)
    t = [pd.read_csv(RESULTS / "campus" / f).assign(study=f[:-4]) for f in ("faults.csv", "loadflow.csv", "arc_flash.csv", "harmonics.csv")]
    for x in t:
        x.to_csv(OUT / f"etap_targets_{x.study.iloc[0]}.csv", index=False)
    print("written to", OUT)


if __name__ == "__main__":
    main()
