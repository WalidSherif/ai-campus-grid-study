"""Stage 5: rebuild each chosen plan as a full AC case, recheck N-0 and every N-1 outage, add fixes if needed."""
from __future__ import annotations
from copy import deepcopy
import json
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS, load_case
from ..core.acpf import solve
from ..planning.optimize import Planner, profiles, RESOURCE
from ..core.security import balanced, n1, incremental, violations, branch_label, redispatch
from ..planning.siting import add_load, add_plant
from ..planning.stage_baseline_plan import apply
from ..core import assumptions as A

OPT, OUT = RESULTS / "optimize", RESULTS / "validate"


def blocks():
    """Binding operating points: system peak, evening peak, high renewables at low load, lightest load."""
    p = profiles()
    hr = (p.pv * 500 + p.wind * 300) / 800 - p.load
    eve = p[p.hour.between(18, 21)].load.idxmax()
    return {"system peak": int(p.load.idxmax()), "evening peak": int(eve), "high renewables, low load": int(hr.idxmax()), "lightest load": int(p.load.idxmin())}


def costed_uprates(z, upgrades):
    """Use the dispatch's own network. AC remedies may add to it, never silently remove lines."""
    if "upgrades" not in z:
        raise ValueError("Dispatch lacks costed uprates. Rebuild it with gridstudy.planning.stage_optimize.")
    costed = set(map(int, z["upgrades"]))
    selected = costed if upgrades is None else set(map(int, upgrades))
    if not costed.issubset(selected):
        raise ValueError(f"Missing costed uprates: {sorted(costed - selected)}")
    return sorted(selected)


def plan_case(planner: Planner, tag, l, r, t, upgrades=None, statcom=None, bess=None, *, idle_off=False, dispatch_dir=None):
    """Rebuild a dispatch block. Optionally disconnect idle units before balancing losses."""
    c = planner.c.copy()
    P = planner.prof.iloc[t]
    source = OPT if dispatch_dir is None else dispatch_dir
    with np.load(source / f"plan_{tag}_{l}_{r}.npz") as saved:
        z = dict(saved)
    upgrades = costed_uprates(z, upgrades)
    fuel = np.array(c.fuel)
    area = c.bus[c.gen[:, GBUS].astype(int), AREA].astype(int)
    res = np.array([RESOURCE.get(a, (1, 1)) for a in area])
    on = c.gen[:, GSTAT] > 0
    pmax = c.gen[:, PMAX]
    new = c.gen[:, PG].copy()
    new[fuel == "hydro"] = (pmax * 0.45 * P.load)[fuel == "hydro"]
    new[fuel == "wind"] = (pmax * res[:, 0] * P.wind).clip(0)[fuel == "wind"]
    new[fuel == "solar"] = (pmax * res[:, 1] * P.pv).clip(0)[fuel == "solar"]
    new[z["gens"]] = z["dispatch"][:, t]
    c.gen[:, PG] = np.where(on, new, 0)
    c.gen[:, PMIN] = 0
    # Screening assumption: idle thermal units may regulate voltage at zero MW.
    # voltage_support.build instead turns them off and restores thermal minimums.
    idle = np.zeros(len(c.gen), bool)
    idle[z["gens"]] = z["dispatch"][:, t] < 0.02 * pmax[z["gens"]]
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    idle &= c.gen[:, GBUS] != ref
    if idle_off:
        c.gen[idle, GSTAT] = 0
        c.gen[idle, QG] = 0
        live = c.gen[c.gen[:, GSTAT] > 0, GBUS].astype(int)
        c.bus[(c.bus[:, BTYPE] == 2) & ~np.isin(np.arange(len(c.bus)), live), BTYPE] = 1
    new[idle] = 0.0
    c.gen[:, PG] = np.where(on, new, 0)
    c.bus[:, [PD, QD]] *= P.load
    for k in upgrades: c.branch[int(k), RATEA] *= 1 + A.ECON["uprate"]
    if l is not None: add_load(c, l, A.PROJECT["load_mw"])
    if r is not None:
        add_plant(c, r, float(z["re_mw"][t]), 800.0, "wind", vset=c.bus[r, VM])
        net = float(z["discharge"][t] - z["charge"][t])
        if bess: add_plant(c, r, net, float(bess), "bess")
    for b, q in (statcom or {}).items():
        if not np.isfinite(q) or q <= 0:
            raise ValueError("STATCOM rating must be finite and positive")
        add_plant(c, int(b), 0.0, float(q), "statcom")
        c.gen[-1, [QMAX, QMIN, PMAX]] = q, -q, 0.0
        c.gen[-1, VG] = max(1.0, min(1.03, c.bus[int(b), VM]))
    # losses in the LP are a flat 2.4 %; settle the remainder on the dispatched units before solving
    redispatch(c, float(c.bus[:, PD].sum()) * 1.024 - float(c.gen[c.gen[:, GSTAT] > 0, PG].sum()))
    return c


def vset_fix(c, V0=None):
    """Solve; if light load pushes voltages above 1.05 pu, switch capacitors off there, as an operator would."""
    n = 0
    r = balanced(c, V0)
    if not r.converged:
        # light load: line charging and capacitors left in service push voltages far above 1.2 pu and the units
        # hit their absorbing limits. Switch capacitors off from a solve without reactive limits first.
        for _ in range(15):
            rq = solve(c, V0, qlim=False)
            if not rq.converged: break
            caps = np.flatnonzero((rq.vm > 1.05) & (c.bus[:, BS] > 0))
            if len(caps) == 0: break
            c.bus[caps, BS] = 0; n += len(caps)
        r = balanced(c, rq.V if rq.converged else V0)
    for _ in range(15):
        if not r.converged: break
        hi = np.flatnonzero((r.vm > 1.05) & (c.bus[:, BKV] > 60))
        if len(hi) == 0: break
        Yb = (c.branch[:, BSTAT] > 0)
        near = set(hi.tolist())
        for a, b in c.branch[Yb][:, [F, T]].astype(int):
            if a in near or b in near: near |= {a, b} if (a in hi or b in hi) else set()
        caps = [i for i in near if c.bus[i, BS] > 0]
        if not caps: break
        c.bus[caps, BS] = 0; n += len(caps)
        r = balanced(c, r.V)
    return r, n


def solved_pair(planner, t, plan, ref_tag="reference", *, idle_off=False):
    """Solved AC cases for one block: the no-project reference and the plan, on the same capacitor settings."""
    c0 = plan_case(planner, ref_tag, None, None, t, idle_off=idle_off)
    r0, s0 = vset_fix(c0)
    c1 = plan_case(planner, **plan, t=t, idle_off=idle_off)
    # start from the reference's capacitor settings: otherwise a capacitor the operator switched off in the
    # reference but not in the project case shows up as a project violation after an outage
    n = len(c0.bus)
    off = (c0.bus[:, BS] == 0) & (c1.bus[:n, BS] > 0)
    c1.bus[:n, BS] = np.where(off, 0.0, c1.bus[:n, BS])
    r1, s1 = vset_fix(c1); s1 += int(off.sum())
    return c0, r0, s0, c1, r1, s1


def check(planner, name, t, plan, ref_tag="reference", full=True, *, marginal=None, idle_off=False, diagnostics=None):
    """Compare a plan with the no-project reference at the same block."""
    c0, r0, s0, c1, r1, s1 = solved_pair(planner, t, plan, ref_tag, idle_off=idle_off)
    row = dict(block=name, converged_ref=r0.converged, converged=r1.converged, caps_off_ref=s0, caps_off=s1)
    if not (r0.converged and r1.converged):
        return {**row, "status": "unresolved"}, None, c1, r1
    ld = r1.loading(c1)
    previous = {(ty, e) for ty, e, _ in violations(c0, r0, A.VNORM)}
    intact = [(ty, e, val) for ty, e, val in violations(c1, r1, A.VNORM) if (ty, e) not in previous]
    vi, st = n1(c1, r1)
    inc = incremental(vi, c0, r0, 1000.0, parallel=True)
    bad = inc[inc.origin.isin(["new", "worsened"])].copy()
    # Keep the counts disjoint even though the corrective step needs a combined list.
    n1_project = len(bad)
    if marginal is not None:
        m = inc[inc.origin == "marginal"]
        if len(m):
            marginal.append(m.assign(
                label=[branch_label(c1, int(e)) if ty == "thermal" else c1.label(int(e)) for ty, e in zip(m.type, m.element)],
                outage_label=[branch_label(c1, int(k)) for k in m.outage],
                tag=plan["tag"], block=name,
            ))
    if intact:
        loading0, vm0 = r0.loading(c0), r0.vm
        n0 = pd.DataFrame(
            [(-1, ty, e, val, loading0[e] if ty == "thermal" else vm0[e], "new N-0") for ty, e, val in intact],
            columns=["outage", "type", "element", "value", "value_before", "origin"],
        )
        bad = pd.concat([bad, n0], ignore_index=True) if len(bad) else n0
    if len(bad): bad["label"] = [branch_label(c1, int(e)) if ty == "thermal" else c1.label(int(e)) for ty, e in zip(bad.type, bad.element)]
    row.update(load_mw=c1.bus[:, PD].sum(), losses_mw=r1.losses, vmin=float(np.nanmin(r1.vm)), vmax=float(np.nanmax(r1.vm)), max_loading=float(ld.max()), n0_new=len(intact),
               n1_violations=len(inc), n1_project=n1_project, n1_preexisting=int((inc.origin == "pre-existing").sum()), n1_marginal=int((inc.origin == "marginal").sum()),
               n1_unresolved=int((st.status == "diverged").sum()), n1_islanding=int((st.status == "islanded").sum()))
    # an outage that does not solve counts against the project only if it solves without the project
    div = st.outage[st.status == "diverged"].to_numpy()
    div = div[div < len(c0.branch)]            # project-added branches have no reference counterpart
    if len(div):
        _, st0 = n1(c0, r0, outages=div, workers=1)
        row["n1_unresolved_preexisting"] = int((st0.status == "diverged").sum())
    else:
        row["n1_unresolved_preexisting"] = 0
    row["n1_unresolved_project"] = row["n1_unresolved"] - row["n1_unresolved_preexisting"]
    if diagnostics is not None:
        diagnostics.update(outage_status=st, attributed=inc,
                           reference_diverged=st0.outage[st0.status == "diverged"].tolist() if len(div) else [])
    row["status"] = "pass" if row["n0_new"] + row["n1_project"] + row["n1_unresolved_project"] == 0 else "FAIL"
    return row, bad.assign(block=name), c1, r1


def main(tags=("F", "C", "A")):
    OUT.mkdir(parents=True, exist_ok=True)
    pl = Planner(apply(load_case()))
    alt = pd.read_csv(OPT / "alternatives.csv")
    rows, bads, chosen_marginal, outage_records = [], [], [], []
    todo = []
    for tag in tags:
        w = alt[alt.tag == tag].sort_values("net_cost").iloc[0]
        todo.append(w)
    for w in todo:
        ups = [int(k) for k in json.loads(w.upgrades)]
        plan = dict(tag=w.tag, l=int(w.load_poi), r=None if pd.isna(w.re_poi) else int(w.re_poi), upgrades=ups, bess=float(w.bess_mw) if w.bess_mw > 0 else None, statcom={})
        best = None  # Retain the rows and marginal evidence for the same iteration.
        for it in range(3):
            fails, marginal = [], []
            res = []
            for name, t in blocks().items():
                details = {}
                row, bad, c1, r1 = check(pl, name, t, plan, marginal=marginal, diagnostics=details)
                if "outage_status" in details:
                    status = details["outage_status"]
                    outage_records.append(status.assign(
                        tag=w.tag, block=name, iteration=it,
                        also_diverged_in_reference=status.outage.isin(details["reference_diverged"]),
                    ))
                row.update(tag=w.tag, iteration=it, extra_uprates=len(plan["upgrades"]) - len(ups), statcom_mvar=sum(plan["statcom"].values()))
                print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()}, flush=True)
                res.append(row)
                if bad is not None and len(bad): fails.append(bad.assign(tag=w.tag, iteration=it))
            rows += res
            score = sum(x.get("n0_new", 0) + x.get("n1_project", 0) + x.get("n1_unresolved_project", 0) + (1000 if x["status"] == "unresolved" else 0) for x in res)
            if best is None or score < best[0]:
                best = (score, it, deepcopy(plan), res, marginal)
            if not fails or all(x["status"] == "pass" for x in res): break
            f = pd.concat(fails); bads.append(f)
            # Keep an isolated intact crossing visible. The evening-only stage
            # sizes support locally instead of adding 100 Mvar in all snapshots.
            if "outage" in f and f.outage.eq(-1).all() and f.type.eq("low V").all():
                break
            # Correct persistent network problems in the follow-up iterations.
            old = (set(plan["upgrades"]), plan["statcom"].copy())
            th = f[f.type == "thermal"].groupby("element").value.max()
            plan["upgrades"] = sorted(set(plan["upgrades"]) | {int(k) for k in th.index})
            lv = f[f.type == "low V"].groupby("element").value.agg(["count", "min"]).sort_values("count", ascending=False)
            if len(lv): b = int(lv.index[0]); plan["statcom"][b] = plan["statcom"].get(b, 0) + 100.0
            if old == (set(plan["upgrades"]), plan["statcom"]):
                break
        score, it_best, plan, res, selected = best
        chosen_marginal.extend(selected)
        for x in rows:
            if x["tag"] == w.tag: x["chosen"] = x["iteration"] == it_best
        (OUT / f"plan_{w.tag}.json").write_text(json.dumps(dict(tag=w.tag, load_poi=plan["l"], re_poi=plan["r"], bess_mw=w.bess_mw, optimizer_uprates=ups, final_uprates=plan["upgrades"], statcom=plan["statcom"],
                                                                chosen_iteration=it_best, project_issues=score,
                                                                labels={str(k): branch_label(pl.c, k) for k in plan["upgrades"]}, passed=all(x["status"] == "pass" for x in res)), indent=1, default=float))
        pd.DataFrame(rows).to_csv(OUT / "summary.csv", index=False)
        if outage_records:
            pd.concat(outage_records, ignore_index=True).to_csv(OUT / "outages.csv", index=False)
        (pd.concat(bads) if bads else pd.DataFrame(columns=["outage", "type", "element", "value", "origin", "label", "block", "tag", "iteration"])).to_csv(OUT / "violations.csv", index=False)
        columns = ["outage", "type", "element", "value", "value_before", "origin", "label", "outage_label", "tag", "block"]
        detail = pd.concat(chosen_marginal) if chosen_marginal else pd.DataFrame(columns=columns)
        detail.to_csv(OUT / "marginal.csv", index=False)


if __name__ == "__main__":
    main()
