"""Fixed-dispatch RMS comparison. Run dispatch_check for the revised economic schedule."""
import json, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from ..core.grid import *
from types import SimpleNamespace
from ..core.grid import RESULTS, ROOT, load_case
from ..planning.optimize import profiles
from ..steady_state.validate import plan_case, vset_fix, blocks
from ..core import assumptions as A
from . import dynamics as dy

OUT = RESULTS / "dynamics"
MODES = ("grid alone", "no battery", "GFL battery", "GFM battery")


def prepare():
    """Controlled experiment with fixed inputs. See dispatch_check for the current schedule."""
    source = ROOT / "data/control_benchmark"
    network = json.loads((source / "network.json").read_text())
    f = network["project"]
    pl = SimpleNamespace(c=load_case(), prof=profiles())
    pl.c.branch[network["baseline_uprates"], RATEA] *= 1 + A.ECON["uprate"]
    out = {}
    for name in ("system peak", "high renewables, low load"):
        t = blocks()[name]
        for with_project in (False, True):
            plan = dict(tag="F", l=f["load_poi"], r=f["re_poi"], upgrades=f["final_uprates"], statcom=f["statcom"]) if with_project else dict(tag="reference", l=None, r=None)
            c = plan_case(pl, t=t, dispatch_dir=source, **plan)
            r, _ = vset_fix(c)
            out[(name, with_project)] = (c, r)
    return f, out


def split_project(c, r, f):
    """Take the project out of the aggregated case so it can be modelled explicitly behind its own transformer."""
    c = c.copy()
    k = [i for i, (b, fu) in enumerate(zip(c.gen[:, GBUS], c.fuel)) if b == f["re_poi"] and c.gen[i, PMAX] == 800.0]
    re_mw = float(c.gen[k, PG].sum())
    c.gen[k, GSTAT] = 0
    if not ((c.gen[:, GBUS] == f["re_poi"]) & (c.gen[:, GSTAT] > 0)).any(): c.bus[f["re_poi"], BTYPE] = 1
    mw = A.PROJECT["load_mw"]; mv = mw * np.tan(np.arccos(A.PROJECT["load_pf"]))
    c.bus[f["load_poi"], PD] -= mw; c.bus[f["load_poi"], QD] -= mv
    return c, re_mw, (f["load_poi"], mw, mv)


def events(kind, c, r, f, project):
    lp, rp = f["load_poi"], f["re_poi"]
    def line_at(b):
        on = c.branch[:, BSTAT] > 0
        ks = np.flatnonzero(on & ((c.branch[:, F] == b) | (c.branch[:, T] == b)) & (c.bus[c.branch[:, F].astype(int), BKV] == c.bus[c.branch[:, T].astype(int), BKV]))
        return int(ks[np.argmax(np.abs(r.Sf[ks]))])
    sync = [(c.gen[(c.gen[:, GBUS] == b) & (c.gen[:, GSTAT] > 0), PG].sum(), b) for b in np.unique(c.gen[(c.gen[:, GSTAT] > 0) & np.isin(np.array(c.fuel), list(dy.MACH)), GBUS]).astype(int)]
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    big = max((p, b) for p, b in sync if b != ref)
    ev = {"largest unit trip": ([("Toggle", dict(model="GENROU", dev=f"M{big[1]}", t=1.0))], f"{c.label(big[1])}, {big[0]:.0f} MW")}
    for nm, b in (("fault at campus POI", lp), ("fault at renewable POI", rp)):
        k = line_at(b)
        ev[nm] = ([("Fault", dict(bus=int(b), tf=1.0, tc=1.083, xf=1e-4, rf=0.0)), ("Toggle", dict(model="Line", dev=f"L{k}", t=1.083))], "5 cycles, then that circuit opens")
    if project:
        ev["campus load rejection"] = ([("Toggle", dict(model="PQ", dev="CAMPUS", t=1.0))], "300 MW lost")
        ev["renewable plant trip"] = ([("Toggle", dict(model="Line", dev="GSU_RE", t=1.0))], "all renewable output lost")
    return ev.get(kind)


KINDS = ("largest unit trip", "fault at campus POI", "fault at renewable POI", "campus load rejection", "renewable plant trip")


def false_root(t, v, clear):
    """True if a bus that is still connected sits at zero voltage after the fault has been cleared. The converter
    equations have such a solution, but it has no physical meaning."""
    late = t > clear + 0.02
    return bool(late.any() and v[late].min() < 0.01)


def one(job):
    block, mode, kind, f, c, r, *rest = job
    tend = rest[0] if rest else 15.0
    project = mode != "grid alone"
    camp = pr = None
    if project:
        c2, re_mw, camp = split_project(c, r, f)
        pr = dict(re_bus=f["re_poi"], re_mw=re_mw)
        if "battery" in mode and mode != "no battery": pr.update(bess_rating=200.0, bess_mw_out=0.0)
    else:
        c2 = c
    ev = events(kind, c2 if not project else c, r, f, project)
    if ev is None: return None
    md = {"GFL battery": "gfl", "GFM battery": "gfm"}.get(mode, "none")
    ss, info = dy.build(c2, r, mode=md, project=pr, campus=camp, events=ev[0])
    ok = dy.run(ss, tend)
    note = ""
    if ss.dae.ts.t[-1] <= 1.0 + 1e-6 and "fault" in kind:
        # a bolted fault at a converter bus drives its voltage to ~0 and the DAE solver stalls (numerical, not physical:
        # halving the step does not help). Retry with 0.005 pu fault reactance, which still leaves only ~0.2 pu.
        evs = [(e[0], dict(e[1], xf=5e-3)) if e[0] == "Fault" else e for e in ev[0]]
        ss, info = dy.build(c2, r, mode=md, project=pr, campus=camp, events=evs)
        ok = dy.run(ss, tend)
        note = "bolted fault did not solve numerically; rerun with 0.005 pu fault reactance"
    if md == "gfm" and "fault" in kind and false_root(ss.dae.ts.t, ss.dae.ts.y[:, [ss.Bus.v.a[list(ss.Bus.idx.v).index(90001)]]], 1.083):
        # at the usual step the solver can jump to the zero-voltage root of the battery during the fault; half the step avoids it
        ss, info = dy.build(c2, r, mode=md, project=pr, campus=camp, events=ev[0] if not note else evs)
        ok = dy.run(ss, tend, h=1 / 240)
        note += ("; " if note else "") + "repeated with half the time step because the battery voltage had jumped to a false solution at zero"
        if false_root(ss.dae.ts.t, ss.dae.ts.y[:, [ss.Bus.v.a[list(ss.Bus.idx.v).index(90001)]]], 1.083):
            raise RuntimeError("The battery is at the zero-voltage root at half the time step as well")
    ts = ss.dae.ts
    t = ts.t
    w = 60 * ts.x[:, ss.GENROU.omega.a]
    M = np.array([m * s for _, s, m in info["sync"]])
    alive = np.ones(len(M), bool)
    if kind == "largest unit trip":
        alive = np.array([f"M{b}" not in [e[1].get("dev") for e in ev[0]] for b, _, _ in info["sync"]])
    coi = w[:, alive] @ M[alive] / M[alive].sum()
    de = ts.x[:, ss.GENROU.delta.a][:, alive]
    dc = de @ M[alive] / M[alive].sum()
    spread = np.rad2deg(np.abs(de - dc[:, None]))
    idx = list(ss.Bus.idx.v)
    v = ts.y[:, ss.Bus.v.a]
    vl, vr = v[:, idx.index(f["load_poi"])], v[:, idx.index(f["re_poi"])]
    ehv = [i for i, b in enumerate(idx) if b < 90000 and c.bus[int(b), BKV] > 60]
    clear = 1.083 if "fault" in kind else 1.0
    post = t > clear
    if post.sum() < 2:
        # the solver gave up at the event: report it, never silently drop the case
        return dict(block=block, mode=mode, event=kind, detail=ev[1], finished=False, t_end=float(t[-1]), stable=False,
                    note="integration stopped at the event (time step reduced to zero)")
    slow = np.flatnonzero(v[:, ehv][post].min(1) < 0.80)
    i1, i2 = np.searchsorted(t, [1.0, 1.5])
    reach = t[-1] >= tend - 0.1
    row = dict(block=block, mode=mode, event=kind, detail=ev[1], finished=bool(reach), t_end=float(t[-1]), f_nadir=float(coi.min()), f_peak=float(coi.max()), f_final=float(coi[-1]), t_nadir=float(t[coi.argmin()]), rocof_hz_s=float((coi[min(i2, len(t) - 1)] - coi[i1]) / 0.5),
               max_angle_deg=float(spread.max()), v_campus_min=float(vl[post].min()), v_campus_end=float(vl[-1]), v_re_min=float(vr[post].min()), v_re_end=float(vr[-1]),
               v_system_min_end=float(v[-1, ehv].min()), t_all_above_0p8=float(t[post][slow[-1]] - clear) if len(slow) else 0.0)
    tail = t > t[-1] - 1
    mid, late = (t > 5) & (t <= 10), t > 10
    row["first_swing_ok"] = bool(spread.max() < 180)
    row["settled"] = bool(reach and np.ptp(coi[tail]) < 0.1 and np.ptp(vl[tail]) < 0.02)
    # a slow swing still under way at 15 s counts as stable when it is shrinking; growing or flat counts as not
    swing = lambda m: float(np.ptp(vl[m])) if m.sum() > 1 else float("nan")
    row["v_swing_5_10"], row["v_swing_10_15"] = swing(mid), swing(late)
    row["decaying"] = bool(row["v_swing_10_15"] < 0.02 or row["v_swing_10_15"] < 0.9 * row["v_swing_5_10"])
    row["stable"] = bool(reach and row["first_swing_ok"] and (row["settled"] or row["decaying"]))
    row["note"] = note if reach else (note + "; " if note else "") + f"integration stopped at t = {t[-1]:.2f} s"
    step = max(1, len(t) // 900)
    key = f"{block}|{mode}|{kind}".replace(" ", "_").replace(",", "") + (f"|{tend:.0f}s" if rest else "")
    np.savez_compressed(OUT / "waves" / (key.replace("|", "__") + ".npz"), t=t[::step], f=coi[::step], vl=vl[::step], vr=vr[::step])
    return row


def long_runs(tend=60.0):
    """Frequency is still falling 15 s after a trip at system peak: run those cases until it turns. Writes events_long.csv."""
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    f, cases = prepare()
    jobs = [("system peak", m, k, f, *cases[("system peak", m != "grid alone")], tend) for m, k in
            (("grid alone", KINDS[0]), ("no battery", KINDS[0]), ("GFL battery", KINDS[0]), ("GFM battery", KINDS[0]), ("no battery", KINDS[4]), ("GFM battery", KINDS[4]))]
    rows = []
    with ProcessPoolExecutor(6) as ex:
        for r in ex.map(one, jobs):
            rows.append(r); print(r["mode"], "|", r["event"], {k: round(r[k], 3) for k in ("t_end", "f_nadir", "t_nadir", "f_final")}, flush=True)
            pd.DataFrame(rows).to_csv(OUT / "events_long.csv", index=False)


def main():
    if "--long" in sys.argv: return long_runs()
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    f, cases = prepare()
    jobs = [(b, m, k, f, *cases[(b, m != "grid alone")]) for b in ("system peak", "high renewables, low load") for m in MODES for k in KINDS if not (m == "grid alone" and k in KINDS[3:])]
    rows = []
    with ProcessPoolExecutor(6) as ex:
        for r in ex.map(one, jobs):
            if r: rows.append(r); print(r["block"], "|", r["mode"], "|", r["event"], "stable" if r["stable"] else "NOT stable", {k: round(r[k], 3) for k in ("f_nadir", "v_campus_min", "v_swing_5_10", "v_swing_10_15") if k in r}, r.get("note", ""), flush=True)
    d = pd.DataFrame(rows); d.to_csv(OUT / "events.csv", index=False)
    print(d.drop(columns=["detail"]).round(3).to_string())


if __name__ == "__main__":
    main()
