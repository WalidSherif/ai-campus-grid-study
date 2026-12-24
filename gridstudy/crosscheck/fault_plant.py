"""Severe fault on the renewable plant in PSCAD's EMTDC solver and in MATLAB, compared with the Python circuit.

    python -m gridstudy.crosscheck.fault_plant prepare            network equivalent of the final configuration -> results/emt/fault_plant
    python -m gridstudy.crosscheck.fault_plant pscad <folder>     write, build and run the EMTDC cases (needs PSCAD 4.5 with GFortran)
    matlab -batch "run('gridstudy/crosscheck/matlab/run_fault_plant.m')"
    python -m gridstudy.crosscheck.fault_plant compare

The circuit is the one of stability/fault_emt.py: the plant with its LC filter behind the transformer, the Thevenin
equivalent of the 2,000-bus network and a three-phase fault that each phase interrupts at its own current zero. The
network files that the PSCAD canvas normally generates are written here, so the case builds without opening PSCAD. The
circuit solution is EMTDC's own. The faulted line is a separate branch that opens after the fault.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.grid import RESULTS

HERE = Path(__file__).parent / "pscad" / "fault_plant"
OUT = RESULTS / "emt" / "fault_plant"
EMTDC = Path(r"C:\Program Files (x86)\PSCAD45\emtdc\gf42")
GFORTRAN = Path(r"C:\Program Files (x86)\GFortran\4.2.1")
BASE_KV, BASE_MVA = 34.5, 880.0
SHIFT = 1.0                                                # the EMTDC and MATLAB runs apply the fault 1 s later to settle first
CASES = {"improved": ("improved", 1.083, 1.0), "quick_1ms": ("quick_1ms", 1.083, 1.0), "once": ("once", 1.083, 1.0), "once_160": ("once", 1.160, 1.0), "once_weaker": ("once", 1.083, 1.5)}   # setting, clearing time, network impedance
ORDER = ["r_tr", "x_tr", "r_grid", "x_grid", "r_line", "x_line", "r_fault", "x_fault", "e_grid_re", "e_grid_im", "e_line_re", "e_line_im", "p0", "q0", "vref", "t_on", "t_off",
         "rf", "xf", "cf", "vcmax", "imax", "k", "db", "iqmax", "vdip", "vup", "trv", "tiq", "te", "kppll", "kipll", "wmax", "vfrz", "brkpt", "ramp", "volim", "khv", "thv", "quick", "vrise", "twin"]


def prepare():
    """Equivalent circuit and control settings of every case, per unit on the plant rating."""
    from ..stability import fault_emt as fe, fault_study as fs, integrated_fault as fi, rms_solver as rs

    OUT.mkdir(parents=True, exist_ok=True)
    f, c, r, c2, mw, campus, _ = fi.case(fi.LIGHT)
    eq = fe.equivalent(c2, r, dict(re_bus=f["re_poi"], re_mw=mw), campus)
    rows = {}
    for name, (setting, clear, z) in CASES.items():
        net = fe.weaker(eq, z)
        s = fe.scale(net)
        (eb, zb), (ea, za) = s["before"], s["after"]
        yd = 1 / zb - 1 / za                               # the branch that opens: difference of the two equivalents
        zd, ed = 1 / yd, (eb / zb - ea / za) / yd
        q = {**rs.REGC, **fi.CANDIDATES[setting][2]}
        v = dict(q, r_tr=s["zg"].real, x_tr=s["zg"].imag, r_grid=za.real, x_grid=za.imag, r_line=zd.real, x_line=zd.imag, r_fault=0.0, x_fault=fs.XF * eq["sn"] / 100, e_grid_re=ea.real, e_grid_im=ea.imag,
                 e_line_re=ed.real, e_line_im=ed.imag, p0=s["s0"].real, q0=s["s0"].imag, vref=s["vref"], t_on=1.0 + SHIFT, t_off=clear + SHIFT, cf=fe.CF, rf=fe.RF, vcmax=fe.VCMAX)
        rows[name] = {k: float(v[k]) for k in ORDER}
        b = fe.emt(net, fi.CANDIDATES[setting][2], fs.XF * eq["sn"] / 100, clear=clear, every=20)
        np.savez_compressed(OUT / f"python_{name}.npz", **{k: np.asarray(b[k], np.float32) for k in ("t", "v", "i", "p", "q", "v_poi")}, i_spike=b["i_spike"], t_open=b["t_open"])
    t = pd.DataFrame(rows)
    t.index.name = "parameter"
    t.to_csv(OUT / "case.csv")
    (OUT / "base.json").write_text(json.dumps(dict(base_mva=eq["sn"], base_kv=BASE_KV, rd=fe.RD, block=fi.LIGHT, note="per unit on the plant rating; angles from the terminal voltage before the fault"), indent=1))
    assert abs(eq["sn"] - BASE_MVA) < 1e-6
    print(t.round(5).to_string())


# ---- EMTDC case ------------------------------------------------------------------------------------------------------
PER = ["U", "T", "P", "F", "X", "G", "D"]                  # nodes of one phase: converter, terminal, grid connection, fault, line, two sources
NODE = {f"{n}{p}": 7 * k + i + 1 for k, p in enumerate("ABC") for i, n in enumerate(PER)}
NODE["N"] = 22                                            # common point of the fault, not grounded
RS_ON, RS_OFF = 1e-4, 1e6


def branches():
    """(name, from, to, type, values). Order gives the branch number."""
    zb = BASE_KV ** 2 / BASE_MVA
    c = "{:.8g}".format(0.05 / zb / (120 * np.pi) * 1e6)
    b = []
    for p in "ABC":
        n = lambda k: NODE[k + p]
        b += [("conv" + p, 0, n("U"), "RE", "0.0"), ("filter" + p, n("U"), n("T"), "RL", "{:.8g} {:.8g}".format(0.005 * zb, 0.15 * zb / (120 * np.pi))), ("cap" + p, n("T"), 0, "RC", "{:.8g} {}".format(0.15 * zb, c)),
              ("trafo" + p, n("T"), n("P"), "RL", "1.0 0.01"), ("fault" + p, n("P"), n("F"), "RL", "1.0 0.01"), ("fbrk" + p, n("F"), NODE["N"], "RS", f"{RS_OFF:g}"),
              ("grid" + p, n("P"), n("G"), "RL", "1.0 0.01"), ("esrc" + p, 0, n("G"), "RE", "0.0"), ("line" + p, n("P"), n("X"), "RL", "1.0 0.01"), ("lbrk" + p, n("X"), n("D"), "RS", f"{RS_OFF:g}"), ("dsrc" + p, 0, n("D"), "RE", "0.0")]
    return b + [("float", NODE["N"], 0, "R", "1.0E7")]


def fortran():
    """Page source in the form that the PSCAD canvas generates."""
    b = branches()
    nb = {x[0]: k + 1 for k, x in enumerate(b)}
    n = len(NODE)
    inc = lambda *f: "".join(f"      INCLUDE '{x}.h'\n" for x in f)
    all_ = ("nd", "emtconst", "emtstor", "s0", "s1", "s2", "s4", "branches", "pscadv3", "fnames", "radiolinks", "matlab", "rtconfig")
    few = ("nd", "emtconst", "s0", "s1", "s4", "branches", "pscadv3", "rtconfig")
    var = "      INTEGER ICALL_NO,ISTOF,SS,INODE,IBRCH,K\n"
    idx = ("      SS = NODE(NNODE+1)\n      ICALL_NO = NCALL_NO\n      NCALL_NO = NCALL_NO + 1\n" f"      INODE = NNODE + 2\n      NNODE = NNODE + {n + 2}\n      IBRCH = NBRCH(SS)\n      NBRCH(SS) = NBRCH(SS) + {len(b)}\n")
    files = lambda sec: f"      IF ( TIMEZERO ) THEN\n         FILENAME = 'Main.dta'\n         CALL EMTDC_OPENFILE\n         SECTION = '{sec}:'\n         CALL EMTDC_GOTOSECTION\n      ENDIF\n"
    close = "      IF ( TIMEZERO ) CALL EMTDC_CLOSEFILE\n      RETURN\n      END\n"
    src = "! Page source of the severe-fault case, written by gridstudy/crosscheck/fault_plant.py in the form the PSCAD canvas generates.\n"
    src += "      SUBROUTINE MainDyn()\n" + inc(*all_) + var + "      REAL V(3),A(3),VP(3),B(3),U(3),E(3),D(3),RA,RB\n      INTEGER IFLT,ILIN\n"
    src += "      NTXFR = NTXFR + 1\n      TXFR(NTXFR,1) = NSTOL\n      TXFR(NTXFR,2) = NSTOI\n      TXFR(NTXFR,3) = NSTOF\n      TXFR(NTXFR,4) = NSTOC\n" + "      ISTOF = NSTOF\n      NSTOF = NSTOF + 12\n" + idx
    src += "      DO K = 1,3\n        V(K) = STOF(ISTOF+K)\n        A(K) = STOF(ISTOF+3+K)\n        VP(K) = STOF(ISTOF+6+K)\n        B(K) = STOF(ISTOF+9+K)\n      ENDDO\n" + files("DATADSD")
    src += "      CALL PLANT_CTRL(TIME,DELT,V,A,VP,B,U,E,D,IFLT,ILIN)\n"
    for k, p in enumerate("ABC", 1):
        for s, a in (("conv", "U"), ("esrc", "E"), ("dsrc", "D")):
            src += f"      RA = RTCF(NRTCF)\n      RB = RTCF(NRTCF+1)\n      NRTCF = NRTCF + 2\n      CALL EMTDC_1PVSRC(SS,(IBRCH+{nb[s + p]}),RB,0,{a}({k}),0.0,RA)\n"
        src += f"      CALL E1PBRKR1_EXE(SS,(IBRCH+{nb['fbrk' + p]}),{RS_ON:.1E},{RS_OFF:.1E},0.0,IFLT)\n      CALL E1PBRKR1_EXE(SS,(IBRCH+{nb['lbrk' + p]}),{RS_ON:.1E},{RS_OFF:.1E},0.0,ILIN)\n"
    src += close + "      SUBROUTINE MainOut()\n" + inc(*all_) + var + "      REAL EMTDC_VVDC\n      INTEGER ISTOL,ISTOI,ISTOC\n"
    src += "      NTXFR = NTXFR + 1\n      ISTOL = TXFR(NTXFR,1)\n      ISTOI = TXFR(NTXFR,2)\n      ISTOF = TXFR(NTXFR,3)\n      ISTOC = TXFR(NTXFR,4)\n" + idx + files("DATADSO")
    for k, p in enumerate("ABC", 1):
        src += f"      STOF(ISTOF+{k}) = EMTDC_VVDC(SS,NODE(INODE+{NODE['T' + p]}),0)\n      STOF(ISTOF+{k + 3}) = CBR((IBRCH+{nb['filter' + p]}),SS)\n      STOF(ISTOF+{k + 6}) = EMTDC_VVDC(SS,NODE(INODE+{NODE['P' + p]}),0)\n      STOF(ISTOF+{k + 9}) = CBR((IBRCH+{nb['trafo' + p]}),SS)\n"
    src += close + "      SUBROUTINE MainDyn_Begin()\n" + inc(*few) + var + "      REAL R,L\n" + idx
    for p in "ABC":
        src += "".join("      RTCF(NRTCF) = 0.0\n      RTCF(NRTCF+1) = 0.0\n      NRTCF = NRTCF + 2\n" for _ in range(3)) + 2 * f"      CALL E1PBRKR1_CFG({RS_ON:.1E},{RS_OFF:.1E},0.0)\n"
    for p in "ABC":
        for kind, s in ((1, "trafo"), (2, "grid"), (3, "line"), (4, "fault")):
            src += f"      CALL PLANT_SET({kind},R,L)\n      CALL E_BRANCH_CFG((IBRCH+{nb[s + p]}),SS,1,1,0,R,L,0.0)\n"
    src += "      RETURN\n      END\n      SUBROUTINE MainOut_Begin()\n" + inc(*few) + var + idx + "      RETURN\n      END\n"
    st = "! Top page, written by gridstudy/crosscheck/fault_plant.py in the form the PSCAD canvas generates.\n"
    for name, call, h, sec in (("DSDyn", "MainDyn", all_, "DATADSD"), ("DSOut", "MainOut", all_, "DATADSO"), ("DSDyn_Begin", "MainDyn_Begin", few, ""), ("DSOut_Begin", "MainOut_Begin", few, "")):
        st += f"      SUBROUTINE {name}()\n" + inc(*h) + "      INTEGER ICALL_NO,SS\n"
        if name == "DSDyn":
            st += "      NTXFR = NTXFR + 1\n      TXFR(NTXFR,1) = NSTOL\n      TXFR(NTXFR,2) = NSTOI\n      TXFR(NTXFR,3) = NSTOF\n      TXFR(NTXFR,4) = NSTOC\n"
        if name == "DSOut":
            st += "      NTXFR = NTXFR + 1\n"
        st += "      SS = NODE(NNODE+1)\n      ICALL_NO = NCALL_NO\n      NCALL_NO = NCALL_NO + 1\n      NNODE = NNODE + 2\n"
        if sec:
            st += files(sec).replace("Main.dta", "Station.dta")
        st += f"      CALL {call}()\n" + (close if sec else "      RETURN\n      END\n")
    return src, st


def data(stop, step):
    """Circuit data and the map file with the run settings."""
    b, n = branches(), len(NODE)
    head = "! Written by gridstudy/crosscheck/fault_plant.py in the form the PSCAD canvas generates.\n"
    main = head + "VOLTAGES:\n" + "".join(f"  {v:3d}             0.0  // {k}\n" for k, v in NODE.items()) + "\nBRANCHES:\n" + "".join(f" {i:3d}  {j:3d}     {t}   {v}   // {k}\n" for k, i, j, t, v in b)
    main += "\nTRANSFORMERS:\n\nDATADSD:\n\nDATADSO:\n\nENDPAGE\n"
    dims = dict(NPAGES=2, SUBSYS=1, NNODES=n + 4, NODES=n, BRANCHES=len(b), TRAFOS=0, WINDINGS=0, HARM_N=0, VARS=0, PGBS=0, STOR=0, STORL=30, STORI=120, STORF=120, STORC=0, STOL=0, STOI=0, STOF=12, STOC=0, CX=0, CXMAP=0, TX=0, TXRX=0, RTCL=0, RTCI=0, RTCF=24, RTCC=0,
                STXFRL=0, STXFRI=0, STXFRF=0, STXFRC=0)
    par = dict(TITLE="'Severe fault on the renewable plant'", VERSION="3.100", START_TIME="0.0", FINISH_TIME=stop, TIME_STEP=f"{step:.3e}", PRINT_STEP="0.001", CHATTER_LEVEL="0.001", SHORT_CIRCUIT="1.0e-007", DETECT_CHATTER="'YES'", REMOVE_CHATTER="'YES'", INTERPOLATE="'YES'",
               EXTRAPOLATE="'YES'", ECHO_DATA="'NO'", PRINT_DIMENSIONS="'NO'", USE_SUBSYSDIM="'NO'")
    nodes = "".join("  %d" % k + ("\n     " if k % 10 == 0 else "") for k in range(1, n + 1))
    m = head + "\nDIMENSIONS:\n" + "".join(f"   {k:10s} = {v:4d}   / Total\n" for k, v in dims.items()) + "\n\nPARAMETERS:\n" + "".join(f"   {k:14s} = {v}\n" for k, v in par.items())
    m += f"\n\nSUBSYSDIM:\n  1  {n}\n\nSUBS:\n  1   1\n\nMAP: \"Station.dta\" ! \n  0   0    /\nMAP: \"Main.dta\" ! Main Page\n  1   {n}   {nodes}  /\n\nPGBList:\n\n\nENDCASE:\n"
    return main, head + "VOLTAGES:\n\nDATADSD:\n\nDATADSO:\n\nENDPAGE\n", m


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    main, station = fortran()
    (folder / "Main.f").write_text(main)
    (folder / "Station.f").write_text(station)
    shutil.copy(HERE / "fault_ctrl.f", folder)
    env = dict(os.environ, PATH=f"{GFORTRAN / 'bin'};{os.environ['PATH']}", LIBRARY_PATH=rf"{GFORTRAN}\lib;{GFORTRAN}\lib\gcc\mingw32\4.2.1-sjlj;", GCC_EXEC_PREFIX="")
    env.pop("GCC_EXEC_PREFIX")
    lib = EMTDC / "windows"
    go = lambda *a: subprocess.run([str(x) for x in a], cwd=folder, env=env, check=True)
    for f in ("Main", "Station", "fault_ctrl"):
        go(GFORTRAN / "bin" / "gfortran.exe", "-c", "-ffree-form", "-fdefault-real-8", f"-I{EMTDC / 'inc'}", f"-I{lib}", f + ".f")
    go(GFORTRAN / "bin" / "gcc.exe", "-o", "fault_plant.exe", lib / "main.obj", "Station.o", "Main.o", "fault_ctrl.o", lib / "emtdc.lib", "-lgfortran", "-lstdc++", "-lwsock32")


def run(folder, name, step=5e-6, stop=3.5):
    d = folder / f"{name}_{step * 1e6:g}us"
    d.mkdir(exist_ok=True)
    main, station, m = data(stop, step)
    (d / "Main.dta").write_text(main)
    (d / "Station.dta").write_text(station)
    (d / "fault_plant.map").write_text(m)
    (d / "run_control.txt").write_text("0\n0\nfault_plant.map\n1\n1\nplant.out\n0\n")
    t = pd.read_csv(OUT / "case.csv", index_col=0)[name]
    (d / "plant.in").write_text("\n".join(f"{t[k]:.12g}" for k in ORDER) + "\n")
    (d / "plant.csv").unlink(missing_ok=True)
    shutil.copy(folder / "fault_plant.exe", d)
    p = subprocess.run([str(d / "fault_plant.exe"), "-startup:alone"], cwd=d, input=(d / "run_control.txt").read_text(), capture_output=True, text=True, encoding="latin-1", timeout=600)     # the solver asks for these settings
    (d / "log.txt").write_text(p.stdout + p.stderr)
    if not (d / "plant.csv").exists():
        raise RuntimeError(f"{d.name}: EMTDC gave no result\n{(p.stdout + p.stderr)[-1500:]}")
    q = pd.read_csv(d / "plant.csv", header=None, names=["t", "v", "i", "p", "q", "v_poi", "i_phase_peak"])
    if q.t.iloc[-1] < stop - 0.001:
        raise RuntimeError(f"{d.name}: stopped at {q.t.iloc[-1]} s")
    q.to_csv(OUT / f"pscad_{name}{'' if step == 5e-6 else '_half_step'}.csv", index=False)
    return d.name, len(q)


def pscad(folder):
    build(folder)
    jobs = [(n, 5e-6) for n in CASES] + [("once", 2.5e-6)]
    with ThreadPoolExecutor(3) as ex:
        for x in ex.map(lambda j: run(folder, *j), jobs):
            print(*x)


def load(program, name):
    """Waveforms of one run on the Python time axis, 0.2 s before the fault to the end."""
    if program == "python":
        z = np.load(OUT / f"python_{name}.npz")
        w = {k: z[k].astype(float) for k in z.files if z[k].ndim}
    else:
        q = pd.read_csv(OUT / f"{program}_{name}.csv")
        w = {k: q[k].to_numpy(float) for k in q}
        w["t"] = w["t"] - SHIFT
    t = np.arange(0.8, 2.4, 1e-4)
    return dict({k: np.interp(t, w["t"], x) for k, x in w.items() if k != "t"}, t=t)


def compare():
    """Error table, compact waveforms and summary. Slow quantities are compared as one-cycle means."""
    from ..stability.fault_emt import ringing, smooth

    rows, waves = [], {}
    for name, (_, clear, _) in CASES.items():
        ref = load("python", name)
        for program, file in (("python", name), ("matlab", name), ("pscad", name), ("pscad", name + "_half_step")):
            if program == "pscad" and not (OUT / f"pscad_{file}.csv").exists():
                continue
            w = load(program, file)
            t = w["t"]
            s = {k: smooth(t, w[k]) for k in ("v", "i", "p", "q", "v_poi")}
            r = {k: smooth(t, ref[k]) for k in s}
            fault, after, late, end = (t > 1.04) & (t < clear - 0.003), t > clear, t > clear + 0.05, t > t[-1] - 0.2
            p0 = s["p"][(t > 0.85) & (t < 0.99)].mean()
            low = np.flatnonzero(after & (s["p"] < 0.95 * p0))
            row = dict(case=file, program=program, v_fault=s["v"][fault].mean(), i_fault=s["i"][fault].mean(), v_peak=s["v"][after].max(), v_poi_peak=s["v_poi"][after].max(), v_peak_instant=w["v"][after].max(), i_peak=w["i"][t > 0.9].max(),
                       p95_s=t[low[-1]] - clear if len(low) else 0.0, v_end=s["v"][end].mean(), p_end=s["p"][end].mean(), q_end=s["q"][end].mean(), settled=bool(np.ptp(s["p"][end]) < 0.01 * p0 and abs(s["p"][end].mean() / p0 - 1) < 0.01))
            row |= {f"d{k}_after_50ms": np.abs(s[k] - r[k])[late].max() for k in s}
            k = np.abs(t - clear) < 0.2                    # the oscillation measure uses an even time grid
            row |= {n.replace("emt_", ""): x for n, x in ringing(t[k], w["v"][k], clear).items()}
            rows.append(row)
            waves |= {f"{program}__{file}__{k}": w[k].astype(np.float32) for k in ("v", "i", "p", "q", "v_poi")} | {"t": t.astype(np.float32)}
    d = pd.DataFrame(rows)
    d.to_csv(OUT / "comparison.csv", index=False)
    np.savez_compressed(OUT / "waves.npz", **waves)
    ref = d[d.program == "python"].set_index("case")
    other = d[d.program != "python"]
    key = other.case.str.replace("_half_step", "")
    big = {k: float((other[k].to_numpy() - ref.loc[key, k].to_numpy()).__abs__().max()) for k in ("v_fault", "i_fault", "v_peak", "v_poi_peak", "v_peak_instant", "i_peak", "p95_s", "v_end", "p_end", "q_end", "ring_50ms_pu")}
    out = dict(runs=len(d), settled=int(d.settled.sum()), largest_difference=big, largest_after_50ms={k: float(other[f"d{k}_after_50ms"].max()) for k in ("v", "i", "p", "q", "v_poi")})
    (OUT / "summary.json").write_text(json.dumps(out, indent=1))
    print(d.round(4).to_string())
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "prepare":
        prepare()
    elif a[0] == "pscad":
        pscad(Path(a[1]))
    else:
        compare()
