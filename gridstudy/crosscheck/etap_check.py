"""ETAP campus studies against the same network solved here: load flow and faults at all 31 buses, arc flash at two.

ETAP results are read with gridstudy/crosscheck/etap_read.ps1 into results/etap/<study>/. Run: python -m gridstudy.crosscheck.etap_check
The revised campus (four trains per block, 55 buses) is in results/etap/revised/.
"""
from __future__ import annotations
import json
import numpy as np, pandas as pd
from ..core.grid import RESULTS
from ..campus_design.campus import zt

E = RESULTS / "etap"


def name(s): return str(s)[:12].strip()


def ybus(iec=False, seq=1, study="LF_Normal"):
    """Rebuild the *archived* network from ETAP inputs, independent of later feeder revisions.

    The archive holds rounded transformer X/R and percent Z values. The current
    cross-fed RAW has different impedances and different block 5/6 connections.
    """
    folder = E / study
    bus = pd.read_csv(folder / "IBus.csv").sort_values("Type", ascending=False)
    names = bus.IDBus.map(name)
    if not names.is_unique or names.iloc[0] != "POI-500" or (bus.Type == "SWNG").sum() != 1:
        raise ValueError("Expected one swing at the POI and unique campus buses")
    num = {b: i for i, b in enumerate(names, 1)}
    n = len(num)
    Y = np.zeros((n, n), complex)
    def add(a, b, y, tap=1.0):                                            # tap on the side of bus a
        i, j = num[a] - 1, num[b] - 1
        Y[i, i] += y / tap**2; Y[j, j] += y; Y[i, j] -= y / tap; Y[j, i] -= y / tap
    prefix = "Pos" if seq else "Zero"
    for r in pd.read_csv(folder / "IImp.csv").to_dict("records"):
        z = complex(r["R" + prefix], r["X" + prefix]) / r["MVAbase"]
        add(name(r["FromBus"]), name(r["ToBus"]), 1 / z)
    for r in pd.read_csv(folder / "IXFMR2.csv").to_dict("records"):
        a, b, mva = name(r["FromBus"]), name(r["ToBus"]), r["MVA"]
        z = zt(r[prefix + "Z"] / 100, mva, r[prefix + "X/R"])
        if iec: z = z * 0.95 * (1.05 if r["SeckV"] < 1 else 1.10) / (1 + 0.6 * z.imag * mva / 100)
        if seq: add(a, b, 1 / z, (1 + r["Prim%Tap"] / 100) / (1 + r["Sec%Tap"] / 100))
        else: Y[num[b] - 1, num[b] - 1] += 1 / z                          # delta primary, grounded secondary
    return num, bus, Y


def loadflow():
    num, bus, Y = ybus()
    S = -(bus.MtrMW + bus.StatMW + 1j * (bus.MtrMvar + bus.StatMvar)).to_numpy() / 100
    V = np.full(len(bus), bus.SourceIniVMag.iloc[0] / 100 + 0j)
    A = Y[1:, 1:]; b0 = Y[1:, 0] * V[0]
    for _ in range(200): V[1:] = np.linalg.solve(A, np.conj(S[1:] / V[1:]) - b0)
    slack = V[0] * np.conj(Y[0] @ V) * 100
    r = pd.read_csv(E / "LF_Normal" / "LFR.csv"); r = r[r.VoltMag > 0]
    out = pd.DataFrame([dict(bus=name(x.IDFrom), kv=x.kV, etap_pct=x.VoltMag, etap_deg=x.VoltAng) for x in r.itertuples()]).drop_duplicates("bus")
    out["python_pct"] = [100 * abs(V[num[b] - 1]) for b in out.bus]; out["python_deg"] = [np.degrees(np.angle(V[num[b] - 1])) for b in out.bus]
    t = pd.read_csv(E / "LF_Normal" / "LFSumTotal.csv").iloc[0]
    print(f"load flow: {len(out)} buses, largest difference {(out.etap_pct - out.python_pct).abs().max():.5f} % voltage, {(out.etap_deg - out.python_deg).abs().max():.5f} deg")
    print(f"supply: ETAP {t.SwingMW:.3f} MW {t.SwingMvar:.3f} Mvar, Python {slack.real:.3f} MW {slack.imag:.3f} Mvar")
    return out


def faults(study="SC_IEC_Max", iec=True):
    num, bus, Y1 = ybus(iec, 1, study); Y0 = ybus(iec, 0, study)[-1]
    u = pd.read_csv(E / study / "IUtility.csv").iloc[0]
    # the grid code level is c*Un^2/Z in IEC 60909, so its impedance carries the voltage factor
    k = 1.10 if iec else 1.0
    Y1[0, 0] += 100 / complex(u["RPos100MVA"], u["XPos100MVA"]) / k; Y0[0, 0] += 100 / complex(u["RZero100MVA"], u["XZero100MVA"]) / k
    for motor in pd.read_csv(E / study / "ILump.csv").itertuples():
        b = name(motor.ConnectedBus)                                      # a static board has a very high reactance in the export
        z = complex(motor.R, motor.Xpp) / 100
        Y1[num[b] - 1, num[b] - 1] += motor.kVA / 100e3 / z
    Z1, Z0 = np.linalg.inv(Y1), np.linalg.inv(Y0)
    pre = "SCIEC" if iec else "SC"
    r = pd.read_csv(E / study / f"{pre}LGSum1.csv").rename(columns=dict(IPPk3ph="Mag3ph", IPPkLG="MagLG", IPPkLL="MagLL")); rows = []
    for x in r.itertuples():
        b = name(x.FaultedBus); i = num[b] - 1; z1, z0 = Z1[i, i], Z0[i, i]
        base = (1.05 if x.kVnom < 1 else 1.10) if iec else 1.0
        base *= 100 / np.sqrt(3) / x.kVnom
        rows.append(dict(bus=b, kv=x.kVnom, etap_3ph_ka=x.Mag3ph, python_3ph_ka=base / abs(z1), etap_slg_ka=x.MagLG, python_slg_ka=3 * base / abs(2 * z1 + z0),
                         etap_ll_ka=x.MagLL, python_ll_ka=np.sqrt(3) * base / abs(2 * z1)))
    d = pd.DataFrame(rows)
    for f in ("3ph", "slg", "ll"): d[f"diff_{f}_pct"] = (d[f"etap_{f}_ka"] / d[f"python_{f}_ka"] - 1) * 100
    print(f"{study}: {len(d)} buses, largest difference 3ph {d.diff_3ph_pct.abs().max():.3f} %, SLG {d.diff_slg_pct.abs().max():.3f} %, LL {d.diff_ll_pct.abs().max():.3f} %")
    return d


def revised():
    """The revised campus: ETAP against the project's own load flow, and faults against the network rebuilt from ETAP's inputs.

    The import turns the whole load into motors with a reactance of about 15 %. Its fault currents therefore test the
    network and the IEC method, not the design values, which assume chiller motors only.
    """
    folder = E / "revised"
    r = pd.read_csv(folder / "LF_Revised" / "LFR.csv"); r = r[r.VoltMag > 0]
    b = r.assign(name=r.IDFrom.map(name), etap_pu=r.VoltMag / 100).drop_duplicates("name")[["name", "kV", "etap_pu"]]
    b = b.merge(pd.read_csv(RESULTS / "pf" / "campus_revised" / "bus_python.csv").rename(columns={"vm": "python_pu"}), on="name", validate="1:1")
    b["difference_pu"] = b.etap_pu - b.python_pu
    b.to_csv(folder / "comparison_loadflow.csv", index=False)
    e = pd.read_csv(folder / "LF_Revised" / "LFSumTotal.csv").iloc[0]
    p = pd.read_csv(RESULTS / "pf" / "campus_revised" / "states_python.csv").query("state == 0").iloc[0]
    d = faults("revised/SC_IEC_Revised"); d.to_csv(folder / "comparison_faults.csv", index=False)
    s = dict(buses=len(b), max_voltage_difference_pu=float(b.difference_pu.abs().max()), etap_mw=float(e.SwingMW), python_mw=float(p.poi_mw), etap_mvar=float(e.SwingMvar), python_mvar=float(p.poi_mvar),
             fault_buses=len(d), max_fault_difference_pct={f: float(d[f"diff_{f}_pct"].abs().max()) for f in ("3ph", "slg", "ll")})
    (folder / "summary.json").write_text(json.dumps(s, indent=1))
    print(json.dumps(s, indent=1))
    return b, d


def arc_flash():
    """IEEE 1584-2002 recomputed at ETAP's own fault current and clearing time; the 2018 edition is ETAP only."""
    from ..campus_design.campus import arc_flash as af
    old, new = (pd.read_csv(E / f"AF_{y}" / "BusArcFlash.csv") for y in (2002, 2018))
    rows = []
    for table in (old, new):
        table.index = table.IDBus.map(name)
        if table.empty or table.IDBus.isna().any() or not table.index.is_unique:
            raise ValueError("Arc-flash export needs a unique identifier for every bus")
    if not old.index.symmetric_difference(new.index).empty:
        raise ValueError("Arc-flash exports cover different buses")
    new = new.loc[old.index]
    inputs = ["NomlkV", "FaultI", "FCT", "CGap", "WDistance"]
    if not np.allclose(old[inputs], new[inputs]):
        raise ValueError("Arc-flash exports have different fault or equipment inputs")
    for a, b in zip(old.itertuples(), new.itertuples(), strict=True):
        kv = float(a.NomlkV); t = a.FCT / 60                              # clearing time is stored in cycles
        p = af(a.FaultI, kv, t, a.CGap, a.WDistance * 25.4, 1.473 if kv < 1 else 0.973)
        rows.append(dict(bus=name(a.IDBus), kv=kv, fault_ka=a.FaultI, clearing_s=t, etap_2002_cal=a.IEnergy, python_2002_cal=p["e_cal"], etap_2002_arc_ka=a.ArcI, python_2002_arc_ka=p["iarc_ka"],
                         etap_2018_cal=b.IEnergy, etap_2018_arc_ka=b.ArcI, etap_2018_boundary_ft=b.PBoundary, etap_2002_boundary_ft=a.PBoundary, diff_2002_pct=(a.IEnergy / p["e_cal"] - 1) * 100))
    d = pd.DataFrame(rows)
    print(f"arc flash 2002: {len(d)} buses, largest difference {d.diff_2002_pct.abs().max():.3f} %")
    return d


if __name__ == "__main__":
    pd.options.display.width = 200
    loadflow().to_csv(E / "comparison_loadflow.csv", index=False)
    for st, iec in (("SC_IEC_Max", True), ("SC_ANSI", False)):
        if (E / st).exists():
            d = faults(st, iec); d.to_csv(E / f"comparison_{st}.csv", index=False)
            print(d[d.bus.isin(["POI-500", "MV35-A1", "BLK1A-35", "BLK1A-13", "BLK1B-13", "BLK1A-MV", "BLK1A-480V"])].round(3).to_string())
    if (E / "revised" / "SC_IEC_Revised").exists():
        revised()
    if (E / "AF_2018").exists():
        d = arc_flash(); d.to_csv(E / "comparison_arc_flash.csv", index=False); print(d.round(3).T.to_string())
