"""Runs inside PSS/E 36.7 (plain Python 3.14, no numpy): solves the files gridstudy.crosscheck.psse_check wrote.

    py -3.14 gridstudy/crosscheck/psse/run_psse.py
"""
import csv, math, os, sys
from pathlib import Path

HOME = Path(r"C:\Program Files\PTI\PSSE36\36.7")
sys.path[:0] = [str(HOME / "PSSPY314"), str(HOME / "PSSBIN")]
os.environ["PATH"] = f"{HOME / 'PSSBIN'};{HOME / 'PSSPY314'};" + os.environ["PATH"]
for p in ("PSSBIN", "PSSPY314"): os.add_dll_directory(str(HOME / p))
import psspy

OUT = Path(__file__).resolve().parents[3] / "results" / "psse"
LOG = OUT / "psse_log.txt"


def ok(ierr, what):
    if ierr: raise RuntimeError(f"PSS/E {what}: error {ierr}")


def buses():
    e, (n,) = psspy.abusint(-1, 2, ["NUMBER"]); ok(e, "abusint")
    e, (v, a) = psspy.abusreal(-1, 2, ["PU", "ANGLED"]); ok(e, "abusreal")
    return n, v, a


def solve(flat=0):
    psspy.fnsl([0, 0, 0, 0, 0, flat, 0, 0])      # taps, shunts, area interchange locked; reactive limits applied at once
    return psspy.solved()


def write(name, head, rows):
    with open(OUT / name, "w", newline="") as f: w = csv.writer(f); w.writerow(head); w.writerows(rows)


def grid(s):
    ok(psspy.read(0, str(OUT / f"planF_{s}.raw")), "read")
    for b, _, a in zip(*buses()):         # start away from the answer: 1.0 pu, angles 10 % off
        e = psspy.bus_chng_4(b, 0, realar2=1.0, realar3=0.9 * a); assert e <= 0, e
    print(s, "mismatch at the start", round(psspy.sysmsm()), "MVA")
    st = solve(); assert st == 0, f"{s}: not solved ({st}), mismatch {psspy.sysmsm()}"
    n, v, a = buses(); write(f"planF_{s}_bus_psse.csv", ["bus", "vm", "va"], zip(n, v, a))
    ok(psspy.save(str(OUT / f"planF_{s}.sav")), "save")
    br = list(csv.DictReader(open(OUT / f"planF_{s}_branch_python.csv")))
    flow = []
    for b in br:
        x = [psspy.brnmsc(int(i), int(j), b["ckt"], "MVA") for i, j in ((b["f"], b["t"]), (b["t"], b["f"]))]
        flow.append((b["k"], max(z[1] or 0 for z in x)))
    write(f"planF_{s}_branch_psse.csv", ["k", "mva"], flow)
    rows = []
    for r in csv.DictReader(open(OUT / f"planF_{s}_n1_python.csv")):
        b = br[int(r["k"])]; ok(psspy.case(str(OUT / f"planF_{s}.sav")), "case")
        i, j, c = int(b["f"]), int(b["t"]), b["ckt"]
        e = psspy.branch_chng_3(i, j, c, intgar1=0)
        if e: e = psspy.two_winding_chng_6(i, j, c, intgar1=0)[0]
        assert psspy.brnint(i, j, c, "STATUS")[1] == 0, "outage not applied"
        st = solve()
        if st: solve(1); st = solve()                 # second try from a flat start, as gridstudy does
        n, v, _ = buses()
        rows.append([r["k"], int(st == 0)] + list(v))
    write(f"planF_{s}_n1_psse.csv", ["k", "converged"] + [f"v{x}" for x in n], rows)
    print(s, "buses", len(n), "outages", len(rows), "solved", sum(r[1] for r in rows), flush=True)


def campus():
    import arrbox.iecs
    rows = []
    for case in ("max", "min"):
        ok(psspy.read(0, str(OUT / f"campus_{case}.raw")), "read"); solve(1)
        ok(psspy.save(str(OUT / f"campus_{case}.sav")), "save")
        psspy.short_circuit_units(1); psspy.short_circuit_coordinates(1)
        r = arrbox.iecs.iecs_currents(0, 1, flt3ph=1, rptop=-1, rptlvl=0, cfactor=0 if case == "max" else 1, iecfile=str(OUT / "campus.iec"))
        for i, b in enumerate(r.fltbus): rows.append((case, b, abs(r.flt3ph[i]["ia1"]), abs(r.flt3ph[i]["ipc"])))
    write("campus_sc_psse.csv", ["case", "bus", "ik3_a", "ip_a"], rows)
    for r in rows: print(r)


def ninebus(tc, tf=0.0167, end=3.0, save=None):
    """Returns the largest rotor swing of G2, G3 against G1, degrees, from the initial position."""
    import dyntools
    ok(psspy.read(0, str(OUT / "ninebus.raw")), "read"); assert solve(1) == 0
    ok(psspy.save(str(OUT / "ninebus.sav")), "save")
    ok(psspy.cong(0), "cong")
    for op in (1, 2, 3): psspy.conl(0, 1, op, [0, 0], [0.0, 100.0, 0.0, 100.0])     # all load to constant admittance
    psspy.ordr(0); psspy.fact(); psspy.tysl(0)
    ok(psspy.dyre_new_2([1, 1, 1, 1], str(OUT / "ninebus.dyr")), "dyre")
    for b in (1, 2, 3):
        ok(psspy.machine_array_channel([-1, 1, b], "1", f"ANG{b}"), "channel"); ok(psspy.machine_array_channel([-1, 7, b], "1", f"SPD{b}"), "channel")
    for b in (5, 7, 8): psspy.voltage_channel([-1, -1, -1, b], f"V{b}")
    psspy.dynamics_solution_param_2(realar3=0.001)
    out = OUT / (save or "_tmp.outx")
    ok(psspy.strt_2([0, 0], str(out)), "strt"); 
    ok(psspy.run(0, tf, 0, 1, 0), "run"); ok(psspy.dist_3phase_bus_fault(10, 0, 1, 0.0, [0.0, -2e11]), "fault")
    psspy.run(0, tc, 0, 1, 0); ok(psspy.dist_clear_fault(1), "clear")
    ok(psspy.dist_branch_trip(7, 10, "1"), "trip"); ok(psspy.dist_branch_trip(10, 5, "1"), "trip")
    psspy.run(0, end, 0, 1, 0)
    _, names, d = dyntools.CHNF(str(out)).get_data()
    ch = {names[k].split()[0]: list(d[k]) for k in d if k != "time"}; t = list(d["time"])
    if save:
        write("ninebus_rms_psse.csv", ["t", "G2 angle", "G3 angle", "G1 speed", "G2 speed", "G3 speed", "Bus 5 u", "Bus 7 u", "Bus 8 u"],
              zip(t, [a - b for a, b in zip(ch["ANG2"], ch["ANG1"])], [a - b for a, b in zip(ch["ANG3"], ch["ANG1"])], *[[1 + x for x in ch[f"SPD{i}"]] for i in (1, 2, 3)], ch["V5"], ch["V7"], ch["V8"]))
    else: out.unlink(missing_ok=True)
    return max(max(abs((a - b) - (ch[g][0] - ch["ANG1"][0])) for a, b in zip(ch[g], ch["ANG1"])) for g in ("ANG2", "ANG3")), t[-1]


if __name__ == "__main__":
    ok(psspy.psseinit(50), "init")
    LOG.unlink(missing_ok=True)
    psspy.progress_output(2, str(LOG), [0, 0]); psspy.report_output(2, str(LOG), [0, 0]); psspy.alert_output(2, str(LOG), [0, 0]); psspy.prompt_output(6, "", [0, 0])
    todo = sys.argv[1:] or ["grid", "campus", "ninebus"]
    if "grid" in todo: grid("peak"); grid("highre")
    if "final" in todo: OUT = OUT / "final"; grid("peak"); grid("highre")      # the final configuration, results/psse/final
    if "campus" in todo: campus()
    if "ninebus" in todo:
        rows = [(0.05, *ninebus(0.05, 0.0, save="ninebus_3cycle.outx"))]
        rows += [(tc, *ninebus(tc)) for tc in (0.06, 0.07, 0.08, 0.09, 0.10, 0.11, 0.12, 0.14, 0.16)]
        write("ninebus_cct_psse.csv", ["t_clear", "max_swing_deg", "t_end"], rows)
        for r in rows: print(r)
