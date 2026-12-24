"""PowerFactory cross-check: write PSS/E v33 RAW, import with ComPsse, compare the AC solution."""
from __future__ import annotations
import numpy as np
from collections import defaultdict
from ..core.grid import *
from ..core.grid import Case


def write_raw(c: Case, path, V=None, rev=32, as_line=()):
    """rev 32 for PowerFactory 15.1, which does not read version 33. `as_line`: branches written as lines across voltage levels."""
    name = lambda i: (c.bus_name[i][:12] if c.bus_name else f"B{int(c.ext[i])}").replace("'", "")
    L = [f"0, {c.baseMVA:.2f}, {rev}, 0, 1, 60.00     / {c.name}", c.name[:60], "written by gridstudy for PowerFactory comparison"]
    vm = c.bus[:, VM] if V is None else np.abs(V)
    va = c.bus[:, VA] if V is None else np.rad2deg(np.angle(V))
    for i, b in enumerate(c.bus):
        L.append(f"{int(c.ext[i])},'{name(i):<12}',{b[BKV]:.4f},{int(b[BTYPE])},{int(b[AREA])},{int(b[ZONE]) or 1},1,{vm[i]:.6f},{va[i]:.6f}" + (",1.1,0.9,1.1,0.9" if rev >= 33 else ""))
    L.append("0 / END OF BUS DATA, BEGIN LOAD DATA")
    for i, b in enumerate(c.bus):
        if b[PD] or b[QD]:
            L.append(f"{int(c.ext[i])},'1 ',1,{int(b[AREA])},{int(b[ZONE]) or 1},{b[PD]:.4f},{b[QD]:.4f},0,0,0,0,1,1" + (",0" if rev >= 33 else ""))
    L.append("0 / END OF LOAD DATA, BEGIN FIXED SHUNT DATA")
    for i, b in enumerate(c.bus):
        if b[GS] or b[BS]:
            L.append(f"{int(c.ext[i])},'1 ',1,{b[GS]:.4f},{b[BS]:.4f}")
    L.append("0 / END OF FIXED SHUNT DATA, BEGIN GENERATOR DATA")
    gid = defaultdict(int)
    for g in c.gen:
        b = int(g[GBUS]); gid[b] += 1
        L.append(f"{int(c.ext[b])},'{gid[b]}',{g[PG]:.4f},{g[QG]:.4f},{g[QMAX]:.4f},{g[QMIN]:.4f},{g[VG]:.5f},0,{g[MBASE]:.2f},0,1,0,0,1,{int(g[GSTAT] > 0)},100,{g[PMAX]:.4f},{g[PMIN]:.4f},1,1")
    L.append("0 / END OF GENERATOR DATA, BEGIN BRANCH DATA")
    ckt = defaultdict(int)
    trafos = []
    for k, br in enumerate(c.branch):
        f, t = int(br[F]), int(br[T])
        key = (min(f, t), max(f, t)); ckt[key] += 1
        if k not in as_line and (br[TAP] != 0 or br[SHIFT] != 0 or c.bus[f, BKV] != c.bus[t, BKV]):
            trafos.append((k, ckt[key])); continue
        L.append(f"{int(c.ext[f])},{int(c.ext[t])},'{ckt[key]}',{br[R]:.6f},{br[X]:.6f},{br[B]:.6f},{br[RATEA]:.1f},{br[RATEB]:.1f},{br[RATEC]:.1f},0,0,0,0,{int(br[BSTAT] > 0)},1,0,1,1")
    L.append("0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA")
    for k, ck in trafos:
        br = c.branch[k]; f, t = int(br[F]), int(br[T])
        L.append(f"{int(c.ext[f])},{int(c.ext[t])},0,'{ck}',1,1,1,0,{br[B]:.6f},2,'            ',{int(br[BSTAT] > 0)},1,1")
        L.append(f"{br[R]:.6f},{br[X]:.6f},{c.baseMVA:.2f}")
        L.append(f"{br[TAP] or 1.0:.6f},0,{br[SHIFT]:.4f},{br[RATEA]:.1f},{br[RATEB]:.1f},{br[RATEC]:.1f},0,0,1.1,0.9,1.1,0.9,33,0,0,0" + (",0" if rev >= 33 else ""))
        L.append("1.0,0")
    L.append("0 / END OF TRANSFORMER DATA, BEGIN AREA DATA")
    for a in sorted(set(c.bus[:, AREA].astype(int))):
        L.append(f"{a},0,0,10,'AREA{a}'")  # I, ISW, PDES, PTOL, NAME
    for sec in ("AREA", "TWO-TERMINAL DC", "VSC DC LINE", "IMPEDANCE CORRECTION", "MULTI-TERMINAL DC", "MULTI-SECTION LINE", "ZONE", "INTER-AREA TRANSFER", "OWNER", "FACTS DEVICE", "SWITCHED SHUNT", "GNE DEVICE"):
        pass
    tail = ["TWO-TERMINAL DC", "VSC DC LINE", "IMPEDANCE CORRECTION", "MULTI-TERMINAL DC", "MULTI-SECTION LINE", "ZONE", "INTER-AREA TRANSFER", "OWNER", "FACTS DEVICE", "SWITCHED SHUNT", "GNE DEVICE"] + (["INDUCTION MACHINE"] if rev >= 33 else [])
    prev = "AREA"
    for s in tail:
        L.append(f"0 / END OF {prev} DATA, BEGIN {s} DATA"); prev = s
    L.append(f"0 / END OF {prev} DATA")
    L.append("Q")
    open(path, "w", encoding="ascii", errors="replace", newline="\r\n").write("\n".join(L) + "\n")
    return path


def compare(pf_csv, ours_csv, ref_bus):
    """Bus-by-bus comparison; PowerFactory names terminals '<bus number> <name>'. Angles relative to the reference bus."""
    import json, pandas as pd
    pf, me = pd.read_csv(pf_csv), pd.read_csv(ours_csv)
    pf["bus"] = pf.name.str.split().str[0].astype(int)
    m = me.merge(pf, on="bus")
    out = dict(buses_matched=len(m), buses_ours=len(me))
    r = m[m.bus == ref_bus].iloc[0]
    for s in ("noqlim", "qlim"):
        dv = (m[f"vm_{s}"] - m.vm).abs()
        da = ((m[f"va_{s}"] - r[f"va_{s}"]) - (m.va_deg - r.va_deg) + 180) % 360 - 180
        out[s] = dict(max_dv_pu=float(dv.max()), mean_dv_pu=float(dv.mean()), buses_over_0p001=int((dv > 1e-3).sum()), max_dangle_deg=float(da.abs().max()))
    out["passed"] = out["qlim"]["max_dv_pu"] <= 1e-3
    return out


if __name__ == "__main__":
    import json
    from ..core.grid import RESULTS
    d = RESULTS / "pf"
    res = compare(d / "powerfactory_solution.csv", d / "gridstudy_solution.csv", 7098)
    res["note"] = ("PowerFactory 15.1 load flow (ComLdf) on the PSS/E v32 export. 'qlim' enforces reactive limits like gridstudy; "
                   "'noqlim' does not and is shown only to make clear that the limits drive the 0.035 pu spread.")
    (d / "comparison.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))
