"""Independent check of the recommended plan in PowerFactory 15.1 (proposal 12.3).

`export` writes one PSS/E v32 RAW file per operating hour, already settled by the Python solver, together with the
Python answers PowerFactory must reproduce: bus voltages, branch loadings, a set of N-1 outages and bolted
three-phase fault levels. PowerFactory's own answers land in the same folder; `compare_all` joins them.
"""
from __future__ import annotations
import json, sys
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS, load_case
from ..planning.optimize import Planner
from .pf_check import write_raw
from ..core.security import outage_flow, branch_label
from ..planning.stage_baseline_plan import apply
from ..steady_state.validate import blocks, solved_pair
from ..core.acpf import components, admittance
from ..core import assumptions as A

OUT = RESULTS / "pf" / "plan_F"
SLUG = {"system peak": "peak", "evening peak": "evening", "high renewables, low load": "highre", "lightest load": "light"}
N_OUTAGES = 60
# Zero-sequence data are not in the case file. ASSUMED, identically in both tools: lines Z0 = 3 Z1 and B0 = 0.6 B1;
# transformers x0 = x1, solidly grounded wye on both sides, except units feeding a generator bus below 60 kV, which
# are delta on that side; machines ungrounded below 60 kV; a machine modelled directly on a transmission bus stands
# for machine plus step-up unit, grounded through 0.10 pu.
Z0_LINE, B0_LINE, X0_GSU, KV_GEN = 3.0, 0.6, 0.10, 60.0


def pick_outages(c, r, pois, n=N_OUTAGES):
    """Outages next to the project first, then the most heavily loaded branches. Islanding outages are skipped."""
    f, t = c.branch[:, F].astype(int), c.branch[:, T].astype(int)
    near = np.zeros(len(c.bus), bool); near[list(pois)] = True
    for _ in range(2):
        hit = near[f] | near[t]
        near[f[hit]] = True; near[t[hit]] = True
    on = c.branch[:, BSTAT] > 0
    ld = r.loading(c)
    order = sorted(np.flatnonzero(on), key=lambda k: (not (near[f[k]] or near[t[k]]), -ld[k]))
    base = components(c)
    out = []
    for k in order:
        d = c.copy(); d.branch[k, BSTAT] = 0
        if components(d).max() == base.max(): out.append(int(k))
        if len(out) == n: break
    return out


def machines(c):
    """One row per unit with the machine id used in the RAW file and its subtransient reactance on its own base."""
    m = pd.DataFrame(dict(bus=c.ext[c.gen[:, GBUS].astype(int)], kv=c.bus[c.gen[:, GBUS].astype(int), BKV], mbase=c.gen[:, MBASE], on=(c.gen[:, GSTAT] > 0).astype(int), fuel=c.fuel))
    m["id"] = m.groupby("bus").cumcount() + 1
    m["ibr"] = m.fuel.isin(A.IBR_FUELS + ("bess", "statcom")).astype(int)
    m["xdss"] = np.where(m.ibr == 1, 1 / A.IBR_ISC, A.XD2_SYNC)   # a converter as a 1.2 pu source: a screening equivalent
    m["grounded"] = (m.kv >= KV_GEN).astype(int)
    return m


def delta_side(c):
    """Per branch: 0 no delta, 1 delta at the from end, 2 delta at the to end (generator step-up units)."""
    f, t = c.branch[:, F].astype(int), c.branch[:, T].astype(int)
    has = np.zeros(len(c.bus), bool); has[c.gen[:, GBUS].astype(int)] = True
    low = has & (c.bus[:, BKV] < KV_GEN)
    return np.where(low[f] & (c.bus[t, BKV] >= KV_GEN), 1, np.where(low[t] & (c.bus[f, BKV] >= KV_GEN), 2, 0))


def fault_currents(c, with_ibr, magnetizing=None):
    """Bolted 3ph, LL, SLG and LLG currents (kA) at every bus for 1.0 pu before the fault, and |Z1| in ohms.

    Loads (constant impedance), line charging and shunts are in the positive and negative sequence, as in
    PowerFactory's complete method; in the zero sequence only line charging is. `magnetizing` adds a zero-sequence
    magnetizing branch to every transformer grounded on both sides, as a multiple of its leakage impedance.
    PowerFactory assumes 100 unless the type says otherwise."""
    n, base = len(c.bus), c.baseMVA
    m = machines(c); use = (m.on == 1) & ((m.ibr == 0) | with_ibr)
    b = c.gen[:, GBUS].astype(int)
    y = np.where(use, m.mbase / base / m.xdss, 0) / 1j
    Y1 = admittance(c)[0].toarray() + np.diag(np.bincount(b, y.imag, n) * 1j + (c.bus[:, PD] - 1j * c.bus[:, QD]) / base)
    z = c.copy(); z.bus[:, [GS, BS]] = 0; z.branch[:, B] *= B0_LINE
    tr = is_trafo(c); z.branch[~tr, R] *= Z0_LINE; z.branch[~tr, X] *= Z0_LINE
    ds = delta_side(c); on = c.branch[:, BSTAT] > 0
    z.branch[ds > 0, BSTAT] = 0
    y0 = np.where(use & (m.grounded == 1), m.mbase / base / X0_GSU, 0) / 1j
    Y0 = admittance(z)[0].toarray() + np.diag(np.bincount(b, y0.imag, n) * 1j)
    for k in np.flatnonzero((ds > 0) & on):
        i = int(c.branch[k, T if ds[k] == 1 else F])
        tap = c.branch[k, TAP] or 1.0
        Y0[i, i] += 1 / (c.branch[k, R] + 1j * c.branch[k, X]) / (tap ** 2 if ds[k] == 2 else 1)
    for k in np.flatnonzero(tr & (ds == 0) & on) if magnetizing else ():
        i, j = int(c.branch[k, F]), int(c.branch[k, T])
        y = 1 / (1j * magnetizing * abs(c.branch[k, R] + 1j * c.branch[k, X])) / 2
        Y0[i, i] += y / (c.branch[k, TAP] or 1.0) ** 2; Y0[j, j] += y
    tiny = np.eye(n) * 1e-9j
    z1 = np.diag(np.linalg.inv(Y1 - tiny)); z0 = np.diag(np.linalg.inv(Y0 - tiny))
    ib = base / np.sqrt(3) / c.bus[:, BKV]
    zp = z1 * z0 / (z1 + z0)
    i1 = 1 / (z1 + zp); i2, i0 = -i1 * z0 / (z1 + z0), -i1 * z1 / (z1 + z0)
    a = np.exp(2j * np.pi / 3)
    llg = np.maximum(np.abs(i0 + a * a * i1 + a * i2), np.abs(i0 + a * i1 + a * a * i2))
    return dict(k3=ib / np.abs(z1), k2=ib * np.sqrt(3) / np.abs(2 * z1), k1=ib * 3 / np.abs(2 * z1 + z0), k2e=ib * llg, z1=np.abs(z1) * c.bus[:, BKV] ** 2 / base)


def is_trafo(c):
    f, t = c.branch[:, F].astype(int), c.branch[:, T].astype(int)
    return (c.branch[:, TAP] != 0) | (c.branch[:, SHIFT] != 0) | (c.bus[f, BKV] != c.bus[t, BKV])


def export_case(c, r, s, pois, out, n=N_OUTAGES, more=()):
    """One operating point: RAW file, machine table, and the Python answers for load flow, outages and faults.

    more: outages to add to those that `pick_outages` finds."""
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    at = np.flatnonzero((c.gen[:, GBUS] == ref) & (c.gen[:, GSTAT] > 0))
    c.gen[at[0], PG] += r.Pg_slack - c.gen[at, PG].sum()
    write_raw(c, out / f"{s}.raw", r.V)
    pd.DataFrame(dict(bus=c.ext.astype(int), kv=c.bus[:, BKV], vm=r.vm, va=np.rad2deg(np.angle(r.V)))).to_csv(out / f"{s}_bus_python.csv", index=False)
    b = pd.DataFrame(dict(k=np.arange(len(c.branch)), f=c.ext[c.branch[:, F].astype(int)], t=c.ext[c.branch[:, T].astype(int)]))
    lo, hi = b[["f", "t"]].min(axis=1), b[["f", "t"]].max(axis=1)
    b["ckt"] = b.groupby([lo, hi]).cumcount() + 1       # same circuit numbers as write_raw
    b["is_trafo"] = is_trafo(c)
    b["rate"] = c.branch[:, RATEA]; b["mva_f"], b["mva_t"] = np.abs(r.Sf), np.abs(r.St)
    b["delta"] = delta_side(c)
    b.to_csv(out / f"{s}_branch_python.csv", index=False)
    machines(c).to_csv(out / f"{s}_machines.csv", index=False)
    fc = {f"{q}_{tag}": v for tag, w in (("sync", False), ("ibr", True)) for q, v in fault_currents(c, w).items()}
    pd.DataFrame(dict(bus=c.ext.astype(int), kv=c.bus[:, BKV], **fc)).to_csv(out / f"{s}_sc_python.csv", index=False)
    rows = []
    ks = pick_outages(c, r, pois, n)
    for k in ks + [k for k in map(int, more) if k not in ks]:
        d, q, _ = outage_flow(c, r.V, k, r.limits)
        tr = c.bus[:, BKV] > 60
        ld = q.loading(d) if q.converged else np.full(len(c.branch), np.nan)
        vm = np.where(tr, q.vm, np.nan)
        rows.append(dict(k=k, label=branch_label(c, k), converged=q.converged, max_loading=np.nanmax(ld) if q.converged else np.nan,
                         vmin=np.nanmin(vm) if q.converged else np.nan, vmin_bus=int(c.ext[np.nanargmin(vm)]) if q.converged else 0,
                         v_load_poi=vm[pois[0]], v_re_poi=vm[pois[1]]))
    pd.DataFrame(rows).to_csv(out / f"{s}_n1_python.csv", index=False)
    print(s, "load", round(c.bus[:, PD].sum()), "losses", round(r.losses, 1), "outages", len(rows), flush=True)


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    plan = json.loads((RESULTS / "validate" / "plan_F.json").read_text())
    kw = dict(tag="F", l=plan["load_poi"], r=plan["re_poi"], upgrades=plan["final_uprates"], bess=None, statcom={})
    pl = Planner(apply(load_case()))
    for name, t in blocks().items():
        _, _, _, c, r, _ = solved_pair(pl, t, kw)
        assert r.converged, name
        export_case(c, r, SLUG[name], [plan["load_poi"], plan["re_poi"]], OUT)


def compare_all(OUT=OUT):
    """Join PowerFactory's answers to ours; one row per operating hour, plus the fault study at the peak."""
    rows = []
    for name, s in SLUG.items():
        rd = lambda x: pd.read_csv(OUT / f"{s}_{x}.csv")
        m = rd("bus_python").merge(rd("bus_pf"), on="bus", suffixes=("", "_pf"))
        assert len(m) == len(rd("bus_python")) and m.vm_pf.notna().all()
        r = m[m.bus == 7098].iloc[0]
        da = ((m.va - r.va) - (m.va_pf - r.va_pf) + 180) % 360 - 180
        b = rd("branch_python").merge(rd("branch_pf"), on="k")
        n = rd("n1_python").merge(rd("n1_pf"), on="k", suffixes=("", "_pf"))
        rows.append(dict(hour=name, buses=len(m), max_dv_pu=(m.vm - m.vm_pf).abs().max(), max_dangle_deg=da.abs().max(),
                         max_dflow_mva=(b[["mva_f", "mva_t"]].max(axis=1) - b[["s1", "s2"]].max(axis=1)).abs().max(),
                         outages=len(n), outages_solved_pf=int(n.converged_pf.sum()), outages_solved_python=int(n.converged.sum()),
                         n1_max_dloading_pct=(n.max_loading - n.max_loading_pf).abs().max(), n1_max_dvmin_pu=(n.vmin - n.vmin_pf).abs().max(),
                         n1_worst_loading_pct=n.max_loading_pf.max(), n1_lowest_v_pu=n.vmin_pf.min()))
    lf = pd.DataFrame(rows); lf.to_csv(OUT / "comparison_loadflow_n1.csv", index=False)
    p = pd.read_csv(OUT / "peak_sc_python.csv").set_index("bus"); hv = p.kv >= KV_GEN
    fr, poi = [], []
    for tag in ("sync", "ibr"):
        k3 = pd.read_csv(OUT / f"peak_sc_pf_k3_{tag}.csv").set_index("bus")
        zpf = np.hypot(k3.r, k3.x); v0 = k3.ka * zpf * np.sqrt(3) / p.kv     # PowerFactory's own pre-fault voltage
        e = (zpf / p[f"z1_{tag}"] - 1).abs() * 100
        fr.append(dict(converters=tag == "ibr", quantity="fault impedance Z1", buses=len(e), median_pct=e.median(), p99_pct=e.quantile(.99), max_pct=e.max()))
        for k in ("k1", "k2e"):
            q = pd.read_csv(OUT / f"peak_sc_pf_{k}_{tag}.csv").set_index("bus").ka / v0
            e = (q / p[f"{k}_{tag}"] - 1).abs()[hv] * 100
            fr.append(dict(converters=tag == "ibr", quantity={"k1": "line-to-ground current", "k2e": "double line-to-ground current"}[k], buses=len(e), median_pct=e.median(), p99_pct=e.quantile(.99), max_pct=e.max()))
        for bus in (7095, 3088):
            row = dict(bus=bus, converters=tag == "ibr")
            for k in ("k3", "k2", "k1", "k2e"): row[f"{k}_python_ka"] = p.loc[bus, f"{k}_{tag}"]
            for k in ("k3", "k1", "k2e"): row[f"{k}_pf_ka"] = pd.read_csv(OUT / f"peak_sc_pf_{k}_{tag}.csv").set_index("bus").ka[bus] / v0[bus]
            poi.append(row)
    pd.DataFrame(fr).to_csv(OUT / "comparison_faults.csv", index=False); pd.DataFrame(poi).to_csv(OUT / "poi_faults.csv", index=False)
    print(lf.T.to_string()); print(pd.DataFrame(fr).to_string()); print(pd.DataFrame(poi).T.to_string())


def converter_cases(reference, project):
    """Isolate converter fault contributions with the Plan F campus, lines and shunts fixed."""
    start = len(reference.gen)
    if len(project.gen) <= start or not machines(project).ibr.iloc[start:].eq(1).all():
        raise ValueError("Expected additional converter rows after the original machines")
    existing = project.copy()
    existing.gen[start:, GSTAT] = 0
    return (("no converters", project, False),
            ("converters already in the grid", existing, True),
            ("with the project's converters", project, True))


def project_share():
    """Fault current at the two connection points, building up: synchronous machines, the grid's own converters, the project's."""
    f = json.loads((RESULTS / "validate" / "plan_F.json").read_text())
    kw = dict(tag="F", l=f["load_poi"], r=f["re_poi"], upgrades=f["final_uprates"], bess=None, statcom={})
    c0, _, _, c1, _, _ = solved_pair(Planner(apply(load_case())), blocks()["system peak"], kw)
    rows = []
    for name, c, w in converter_cases(c0, c1):
        q = fault_currents(c, w)
        rows += [dict(bus=int(c.ext[b]), sources=name, **{f"{k}_ka": q[k][b] for k in ("k3", "k2", "k1", "k2e")}) for b in (f["load_poi"], f["re_poi"])]
    d = pd.DataFrame(rows).sort_values("bus", ascending=False, kind="stable"); d.to_csv(OUT / "poi_project_share.csv", index=False)
    print(d.round(2).to_string(index=False))


if __name__ == "__main__":
    compare_all() if "compare" in sys.argv else project_share() if "share" in sys.argv else export()
