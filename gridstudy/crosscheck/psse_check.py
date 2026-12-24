"""PSS/E 36.7 cross-check. The installed edition is Xplore, which stops at 50 buses, so the 2,000-bus grid cannot be
loaded. It is used where it fits: (1) plan F on a reduced grid that keeps both project sites and their surroundings,
(2) the campus IEC 60909 faults, (3) the nine-bus transient where PowerFactory and ANDES disagree.

`export` writes inputs and the Python answers, gridstudy/crosscheck/psse/run_psse.py solves them in PSS/E, `compare` joins them.
"""
from __future__ import annotations
import json, sys
import numpy as np, pandas as pd
from scipy.sparse.linalg import splu
from ..core.grid import *
from ..core.grid import RESULTS, load_case, Case, from_arrays
from ..core.acpf import solve, admittance, components
from ..planning.optimize import Planner
from .pf_check import write_raw
from .rms_crosscheck import LINES, TRAFOS, GENS, SALIENT, LOADS, KV, Z as ZB9
from ..core.security import branch_label
from ..planning.stage_baseline_plan import apply
from ..steady_state.validate import blocks, solved_pair

OUT = RESULTS / "psse"
KEEP = 40
MAX_PLANTS = 14          # Xplore refuses more generating plants than about 15
MAX_TRAFOS = 17          # and drops the transformers of a case with 25 of them, while one with 17 is read completely
SLUG = {"system peak": "peak", "high renewables, low load": "highre"}


def small_enough(c, pois):
    g = c.gen[c.gen[:, GSTAT] > 0, GBUS].astype(int)
    for n in range(KEEP, 10, -1):
        keep = neighbourhood(c, pois, n)
        b = c.branch[(c.branch[:, BSTAT] > 0) & np.isin(c.branch[:, F], keep) & np.isin(c.branch[:, T], keep)]
        if len(np.intersect1d(keep, g)) <= MAX_PLANTS and (b[:, TAP] != 0).sum() <= MAX_TRAFOS: return keep


def neighbourhood(c, pois, n=KEEP):
    """Buses nearest to the sites, half around each; the reference bus is always kept."""
    f, t = c.branch[:, F].astype(int), c.branch[:, T].astype(int)
    on = c.branch[:, BSTAT] > 0
    adj = [[] for _ in c.bus]
    for a, b in zip(f[on], t[on]): adj[a].append(b); adj[b].append(a)
    keep = [int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])]
    for k, p in enumerate(pois):
        q, seen = [p], {p}
        while q and len(keep) < 1 + (n - 1) * (k + 1) // len(pois):
            i = q.pop(0)
            if i not in keep: keep.append(i)
            for j in adj[i]:
                if j not in seen: seen.add(j); q.append(j)
    return np.array(sorted(keep))


def ward(c: Case, r, keep) -> Case:
    """Ward equivalent: the rest of the grid becomes branches between boundary buses, shunts and fixed injections."""
    n = len(c.bus); ext = np.setdiff1d(np.arange(n), keep)
    Y = admittance(c)[0].tocsc(); V = r.V
    lu = splu(Y[ext][:, ext].tocsc())
    fill = -(Y[keep][:, ext] @ lu.solve(Y[ext][:, keep].toarray()))
    pos = -np.ones(n, int); pos[keep] = np.arange(len(keep))
    fb, tb = c.branch[:, F].astype(int), c.branch[:, T].astype(int)
    inside = (pos[fb] >= 0) & (pos[tb] >= 0) & (c.branch[:, BSTAT] > 0)
    br = c.branch[inside].copy()
    offdiag = fill - np.diag(np.diag(fill))
    rows = []
    for i in range(len(keep)):
        for j in range(i + 1, len(keep)):
            y = -(offdiag[i, j] + offdiag[j, i]) / 2
            if abs(y) > 1e-2:
                z = 1 / y; row = np.zeros(c.branch.shape[1]); row[[F, T, R, X, BSTAT]] = [keep[i], keep[j], round(z.real, 6), round(z.imag, 6), 1]
                rows.append(row)
    br = np.vstack([br] + rows) if rows else br
    bus = c.bus[keep].copy(); ext_no = c.ext[keep]
    bus[:, VM], bus[:, VA] = np.abs(V[keep]), np.rad2deg(np.angle(V[keep]))
    g = np.isin(c.gen[:, GBUS].astype(int), keep) & (c.gen[:, GSTAT] > 0)
    gen = c.gen[g].copy()
    bus[:, BUS_I] = ext_no; br[:, F] = c.ext[br[:, F].astype(int)]; br[:, T] = c.ext[br[:, T].astype(int)]
    gen[:, GBUS] = c.ext[gen[:, GBUS].astype(int)]
    e = from_arrays("plan F reduced", c.baseMVA, bus, gen, br, fuel=[x for x, k in zip(c.fuel, g) if k], bus_name=[c.bus_name[i] for i in keep] if c.bus_name else ())
    # whatever the kept elements do not explain at this operating point is a fixed injection at the bus
    Vk = V[keep]; S = Vk * (admittance(e)[0] @ Vk).conj() * c.baseMVA
    Pg = np.bincount(e.gen[:, GBUS].astype(int), e.gen[:, PG], len(keep)); Qg = r.Qg[keep] if len(r.Qg) == n else np.zeros(len(keep))
    has = np.zeros(len(keep), bool); has[e.gen[:, GBUS].astype(int)] = True
    e.bus[:, PD] = Pg - S.real; e.bus[:, QD] = np.where(has, Qg, 0) - S.imag
    return e


def round_trip(e, path):
    """The RAW file carries rounded numbers; Python must solve exactly what PSS/E reads."""
    for col, k in ((PD, 4), (QD, 4), (GS, 4), (BS, 4)): e.bus[:, col] = e.bus[:, col].round(k)
    for col in (R, X, B, TAP): e.branch[:, col] = e.branch[:, col].round(6)
    e.gen[:, [PG, QG, QMAX, QMIN]] = e.gen[:, [PG, QG, QMAX, QMIN]].round(4); e.gen[:, VG] = e.gen[:, VG].round(5)
    eq = set(np.flatnonzero((e.branch[:, RATEA] == 0) & (e.branch[:, TAP] == 0)).tolist())   # Xplore's transformer table is small
    write_raw(e, path, None, as_line=eq)


def export_reduced(c, r, s, pois, out):
    """Reduced grid around the connection points, solved in Python, for one operating point."""
    keep = small_enough(c, pois)
    e = ward(c, r, keep); round_trip(e, out / f"planF_{s}.raw")
    q = solve(e); assert q.converged
    full = np.abs(r.V[keep])
    print(s, "kept", len(e.bus), "branches", len(e.branch), "machines", len(e.gen), "reduced vs full max dV %.2e" % np.abs(q.vm - full).max(), flush=True)
    pd.DataFrame(dict(bus=e.ext, kv=e.bus[:, BKV], vm_full=full, vm=q.vm, va=np.rad2deg(np.angle(q.V)))).to_csv(out / f"planF_{s}_bus_python.csv", index=False)
    lo, hi = np.minimum(e.ext[e.branch[:, F].astype(int)], e.ext[e.branch[:, T].astype(int)]), np.maximum(e.ext[e.branch[:, F].astype(int)], e.ext[e.branch[:, T].astype(int)])
    b = pd.DataFrame(dict(k=np.arange(len(e.branch)), f=e.ext[e.branch[:, F].astype(int)], t=e.ext[e.branch[:, T].astype(int)], lo=lo, hi=hi, rate=e.branch[:, RATEA]))
    b["ckt"] = b.groupby(["lo", "hi"]).cumcount() + 1
    b["mva"] = np.maximum(np.abs(q.Sf), np.abs(q.St))
    b.to_csv(out / f"planF_{s}_branch_python.csv", index=False)
    rows = []
    for k in np.flatnonzero(e.branch[:, RATEA] > 0):          # real branches only; equivalents carry no rating
        d = e.copy(); d.branch[k, BSTAT] = 0
        if components(d).max() > 0: continue
        w = solve(d, q.V)
        if not w.converged: w = solve(d)
        rows.append(dict(k=int(k), label=branch_label(e, int(k)), converged=w.converged, **({f"v{int(x)}": w.vm[i] for i, x in enumerate(e.ext)} if w.converged else {})))
    pd.DataFrame(rows).to_csv(out / f"planF_{s}_n1_python.csv", index=False)


def export_grid():
    plan = json.loads((RESULTS / "validate" / "plan_F.json").read_text())
    pl = Planner(apply(load_case()))
    kw = dict(tag="F", l=plan["load_poi"], r=plan["re_poi"], upgrades=plan["final_uprates"], bess=None, statcom={})
    for name, t in blocks().items():
        if name in SLUG:
            _, _, _, c, r, _ = solved_pair(pl, t, kw)
            export_reduced(c, r, SLUG[name], [plan["load_poi"], plan["re_poi"]], OUT)


def export_ninebus():
    """RAW and DYR of the PowerFactory nine-bus example, with the salient-pole unit as GENSAL (ANDES has no such model)."""
    L = ["0, 100.00, 33, 0, 1, 60.00", "nine-bus transient check", "PowerFactory example data"]
    V9 = {b: GENS[g][-1] for g in GENS for b in [GENS[g][0]]}
    for b in range(1, 11): L.append(f"{b},'BUS{b:<9}',{KV.get(b, 230.0)},{3 if b == 1 else 2 if b < 4 else 1},1,1,1,{V9.get(b, 1.0)},0,1.1,0.9,1.1,0.9")
    L.append("0 /"); L += [f"{b},'1',1,1,1,{p},{q},0,0,0,0,1,1,0" for b, (p, q) in LOADS.items()]; L += ["0 /", "0 /"]
    for g, v in GENS.items():
        L.append(f"{v[0]},'1',{v[-2] or 71.6},0,999,-999,{v[-1]},0,{v[1]},{v[15]},{v[8]},0,0,1,1,100,999,-999,1,1")
    L.append("0 /")
    for a, b, r, x, bs, l in LINES.values():
        L.append(f"{a},{b},'1',{r * l / ZB9:.8f},{x * l / ZB9:.8f},{bs * 1e-6 * l * ZB9:.8f},0,0,0,0,0,0,0,1,1,0,1,1")
    L.append("0 /")
    for a, b, s, uk in TRAFOS.values():
        L += [f"{a},{b},0,'1',1,1,1,0,0,2,'            ',1,1,1", f"0.00000,{uk / s:.8f},100.0", "1.0,0.0,0.0,0,0,0,0,0,1.1,0.9,1.1,0.9,33,0,0,0,0", "1.0,0.0"]
    L += ["0 /"] * 14 + ["Q"]
    (OUT / "ninebus.raw").write_text("\n".join(L) + "\n")
    D = []
    for g, (bus, sn, cs, tag, xd, xq, xd1, xq1, xd2, xq2, xl, td10, tq10, td20, tq20, ra, p, v) in GENS.items():
        H = tag * cs / 2                                      # tag = 2H on Pgn, see rms_crosscheck
        D.append(f"{bus} 'GENSAL' 1 {td10} {td20} {tq20} {H} 0 {xd} {xq} {xd1} {xd2} {xl} 0 0 /" if g in SALIENT else
                 f"{bus} 'GENROU' 1 {td10} {td20} {tq10} {tq20} {H} 0 {xd} {xq} {xd1} {xq1} {xd2} {xl} 0 0 /")
    (OUT / "ninebus.dyr").write_text("\n".join(D) + "\n")


def export_campus():
    """Campus RAW with the utility and motor equivalents as machines whose impedance is Un^2 / Sk: PSS/E applies the
    voltage factor c itself. Motors are left out of the minimum case, as IEC 60909 asks."""
    s = json.loads((RESULTS / "campus" / "summary.json").read_text())
    motor = 57.30166
    raw = (RESULTS / "pf" / "campus_v32.raw").read_text().splitlines()
    out = []
    for i, l in enumerate(raw):
        if l.startswith("1,'1',1.0"):
            for bus, sk, xr in ((1, None, s["xr"]), (4, motor, 10.0)):
                S = "SKQ" if bus == 1 else f"{sk}"
                out.append(f"{bus},'1',0,0,999,-999,1.0,0,{S},{{R{bus}}},{{X{bus}}},0,0,1,1,100,999,-999,1,1")
        else: out.append(l.replace("4,'BLK13       ',13.8000,1,", "4,'BLK13       ',13.8000,2,"))
    for case, sk in (("max", s["sk_max"]), ("min", s["sk_min"])):
        t = "\n".join(out)
        for bus, xr in ((1, s["xr"]), (4, 10.0)):
            x = 1 / np.sqrt(1 + 1 / xr ** 2)
            t = t.replace(f"{{R{bus}}}", f"{x / xr:.7f}").replace(f"{{X{bus}}}", f"{x:.7f}")
        if case == "min": t = "\n".join(l.replace(",0,0,1,1,100,", ",0,0,1,0,100,") if l.startswith("4,'1',") else l.replace("4,'BLK13       ',13.8000,2,", "4,'BLK13       ',13.8000,1,") for l in t.splitlines())
        (OUT / f"campus_{case}.raw").write_text(t.replace("SKQ", f"{sk:.4f}") + "\n")
    (OUT / "campus.iec").write_text("1 '1' 2\n4 '1' 2\n0 /\n0 /\n0 /\n")


def compare_grid(out=OUT):
    rows = []
    for name, s in SLUG.items():
        rd = lambda x: pd.read_csv(out / f"planF_{s}_{x}.csv")
        b = rd("bus_python").merge(rd("bus_psse"), on="bus", suffixes=("", "_psse")); r = b[b.bus == 7098].iloc[0]
        da = ((b.va - r.va) - (b.va_psse - r.va_psse) + 180) % 360 - 180
        f = rd("branch_python").merge(rd("branch_psse"), on="k", suffixes=("", "_psse")); f = f[f.rate > 0]
        p, q = rd("n1_python"), rd("n1_psse"); m = p.merge(q, on="k", suffixes=("", "_psse"))
        cols = [c for c in p if c[0] == "v" and c[1:].isdigit()]
        dv = np.abs(m[cols].to_numpy() - m[[c + "_psse" for c in cols]].to_numpy())
        rows.append(dict(hour=name, buses=len(b), max_dv_pu=(b.vm - b.vm_psse).abs().max(), max_dangle_deg=da.abs().max(), max_dflow_mva=(f.mva - f.mva_psse).abs().max(),
                         outages=len(m), solved_psse=int(m.converged_psse.sum()), n1_max_dv_pu=np.nanmax(dv)))
    d = pd.DataFrame(rows); d.to_csv(out / "comparison_grid.csv", index=False); print(d.T.to_string())


def compare():
    compare_grid()
    compare_ninebus()
    s = pd.read_csv(OUT / "campus_sc_psse.csv")
    names = {2: "34.5 kV campus bus", 3: "34.5 kV block switchgear", 4: "13.8 kV block bus", 6: "480 V switchboard"}
    py = pd.read_csv(RESULTS / "campus" / "faults.csv"); py = py[py.case.isin(["maximum", "minimum"])]
    s = s[s.bus.isin(names)].assign(bus_name=lambda x: x.bus.map(names), case=lambda x: x.case.map({"max": "maximum", "min": "minimum"}), psse_ka=lambda x: x.ik3_a / 1e3)
    m = s.merge(py[["case", "bus", "ik3_ka"]].rename(columns=dict(bus="bus_name", ik3_ka="python_ka")), on=["case", "bus_name"])
    pf = pd.read_csv(RESULTS / "pf" / "campus_sc_comparison.csv").rename(columns=dict(bus="bus_name", pf_ik3_ka="powerfactory_ka"))
    m = m.merge(pf[["case", "bus_name", "powerfactory_ka"]], on=["case", "bus_name"])[["case", "bus_name", "python_ka", "powerfactory_ka", "psse_ka"]]
    m["psse_vs_pf_pct"] = (m.psse_ka / m.powerfactory_ka - 1) * 100
    m.to_csv(OUT / "comparison_campus.csv", index=False); print(m.to_string())


def compare_ninebus():
    """Rotor swing and critical clearing time of the nine-bus case in three programs."""
    from .rms_crosscheck import read_pf, cct
    pf = read_pf(RESULTS / "pf" / "ninebus_rms_powerfactory_3cycle.csv"); an = pd.read_csv(RESULTS / "pf" / "ninebus_rms_andes_3cycle.csv")
    ps = pd.read_csv(OUT / "ninebus_rms_psse.csv"); an = an[an.t.diff().fillna(1) >= 0]
    out = pd.DataFrame(dict(t=np.arange(0.002, 2.9, 0.002)))
    rows = []
    for g in ("G2", "G3"):
        col = [x for x in pf.columns if x.split("|")[0] == g and "otor angle" in x][0]
        for tool, t, a in (("powerfactory", pf.iloc[:, 0], pf[col]), ("psse", ps.t, ps[f"{g} angle"]), ("andes", an.t, an[f"{g} angle"])):
            out[f"{g} {tool}"] = np.interp(out.t, t, a - a.iloc[0])
        rows.append(dict(machine=g, **{f"peak_{x}_deg": out[f"{g} {x}"].abs().max() for x in ("powerfactory", "psse", "andes")},
                         **{f"diff_0p2s_{x}_deg": (out[f"{g} {x}"] - out[f"{g} powerfactory"])[out.t <= 0.2].abs().max() for x in ("psse", "andes")}))
    out.to_csv(OUT / "ninebus_three_tools.csv", index=False)
    d = pd.DataFrame(rows); d.to_csv(OUT / "comparison_ninebus.csv", index=False); print(d.T.to_string())
    k = json.loads((RESULTS / "pf" / "rms_summary.json").read_text())
    k = dict(powerfactory=k["cct_powerfactory"], psse=cct([tuple(x) for x in pd.read_csv(OUT / "ninebus_cct_psse.csv")[["t_clear", "max_swing_deg"]].to_numpy().tolist()]), andes=k["cct_andes"])
    (OUT / "ninebus_cct.json").write_text(json.dumps(k, indent=1)); print("Clearing timestamps in s (fault starts at 0.0167 s):", k)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    if "compare" in sys.argv: compare()
    else: export_ninebus(); export_campus(); export_grid()
