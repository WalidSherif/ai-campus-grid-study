"""Reserve-constrained planning: repeat the site, uprate and battery selection with frequency security as a constraint.

    python -m gridstudy.planning.stage_reserve [calibrate|calibrate_station|alternatives|sensitivity|weather]

Every alternative, including the grid without the project, meets the same rule (see reserve.py). The margin per block
comes from the frequency model, because the governors act too slowly for a settled-frequency rule to hold the dip.
Results go to results/reserve. The original selection in results/optimize is not touched.
"""
from __future__ import annotations

import copy
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core.grid import MBASE, PMAX, RATEA, RESULTS
from ..core import assumptions as A
from ..core.security import branch_label
from ..stability import dynamics as dy
from ..stability import frequency as fq
from . import reserve as rs
from .selection import chosen
from .stage_optimize import PLAN_GAP, planner

OUT = RESULTS / "reserve"
TARGET = 59.35  # Hz, planned minimum: 0.05 Hz above the 59.3 Hz limit
COLS = ("grid", "bess", "fuel", "no_load", "reserve", "wear", "curtail", "overload")
WORKERS = 5
GAP = 1e-5  # relative optimality gap of the integer solve
ROUNDS = 12  # most repeats while the flow limits after a plant loss are added


def margins():
    return np.array(json.loads((OUT / "margin.json").read_text())["margin"])


def make_rule(p, spec):
    """spec: margin (array or number), secured (False prices commitment only), and any keyword of `reserve.rule`."""
    spec = dict(spec or {})
    secured, share = spec.pop("secured", True), spec.pop("gov_share", None)
    more, burn = spec.pop("margin_scale", 1.0), spec.pop("no_load_scale", 1.0)
    if share is not None:
        spec["gov"] = dy.governors(p.c, share=share)
    rv = rs.rule(p, **{"margin": margins() * more if secured else 1.0, **spec})
    rv.no_load *= burn
    rv.full_load *= burn
    if not secured:
        rv.floor[:], rv.fixed[:], rv.plants, rv.bess_share = 0, 0, (), 0.0
    return rv


def solve(p, load, re, bess, rv, delivery="unit", droop=rs.BESS_DROOP, **kw):
    """Relax the commitment, keep what is already 0 or 1, and solve the rest as on/off decisions with the uprates.

    delivery: the lines must also carry the replacement power after the loss of any one unit ("unit") or, for a
    sensitivity, of a whole large plant ("plant"). These limits depend on which governors respond, so they are added and
    the case is solved again until the resulting schedule meets them. None skips this check.
    Returns the plan and the relaxed cost, a lower bound for any commitment."""
    sites = ([] if load is None else [load], [] if re is None else [re])
    settings = dict(bess=bess, reserve=rv, **kw)

    def undeliverable(s, commit):
        s.load_mw = kw.get("load_mw") or A.PROJECT["load_mw"]
        return delivery and after_loss(p, s, rv, commit, droop, delivery)

    for _ in range(ROUNDS if delivery == "plant" else 1):
        free = p.solve(*sites, gap=PLAN_GAP, relax=True, **settings)
        if free.dispatch is None:
            return free, np.nan
        u = free.reserve["commit"]
        if delivery != "plant" or not undeliverable(free, (u > 1e-3).astype(float)):
            break
        settings["warm"] = free.cuts
    for _ in range(ROUNDS):
        rv.commit = np.where(u < 1e-3, 0.0, np.where(u > 1 - 1e-3, 1.0, np.nan))
        s = p.solve(*sites, gap=GAP, **settings)
        if s.dispatch is None and np.isfinite(rv.commit).any():  # the kept commitment can be too tight: decide every unit
            u = np.full_like(u, 0.5)
            rv.commit = np.full_like(u, np.nan)
            s = p.solve(*sites, gap=GAP, **settings)
        if s.dispatch is None:
            return s, np.nan
        rv.commit = np.round(s.reserve["commit"])
        if not undeliverable(s, rv.commit):
            return s, free.log[-1]["objective"]
        settings["warm"] = s.cuts
    raise RuntimeError("The reserve still overloads a line after a loss")


def after_loss(p, s, rv, commit, droop, size):
    """Add a flow limit for each line that a loss overloads in this schedule. Returns how many limits are new or changed.

    A limit that is already there and still exceeded is one whose excess the plan pays for, as for any line outage."""
    found = {}
    for t in range(len(p.prof)):
        deliver(p, s, rv, t, commit, droop, found, size)
    new = sum(k not in rv.after_loss or abs(v[0] - rv.after_loss[k][0]) > 0.02 for k, v in found.items())
    rv.after_loss.update(found)
    return new


def battery(p, s, t, droop=rs.BESS_DROOP):
    """Battery input for the frequency model in one block, or None."""
    if s.bess_mw < 1:
        return None
    return dict(mw=s.bess_mw, droop=droop, p0=float(s.plant.discharge.iloc[t] - s.plant.charge.iloc[t]))


def calibrate_job(j):
    """Lowest frequency per block for one grid when every block holds the given margin."""
    name, load, re, k, whole, station = j
    p = planner()
    rv = rs.rule(p, margin=k, station=station)
    if whole:
        s, _ = solve(p, load, re, "none", rv)
    else:
        s = p.solve([] if load is None else [load], [] if re is None else [re], reserve=rv, gap=PLAN_GAP, relax=True)
    if s.dispatch is None:
        raise RuntimeError(f"{name}: {s.status}")
    u = rv.commit if whole else (s.reserve["commit"] > 1e-3).astype(float)
    f = np.array([rs.worst_nadir(p, t, s.dispatch, u, rv, tend=40)[0] for t in range(len(k))])
    return name, f, s.log[-1]["objective"]


def calibrate():
    """Raise the margin block by block until all four grids stay above the target after every loss.

    The first rounds use the fast relaxed commitment. The last rounds use on/off commitment, which decides the result."""
    OUT.mkdir(parents=True, exist_ok=True)
    short = json.loads((RESULTS / "siting" / "shortlist.json").read_text())
    p = planner()
    grids = [("no project", None, None), ("campus only", short["load"][0], None)]
    grids += [(f"campus and plants at {p.c.label(r)}", short["load"][0], r) for r in (short["re"][0], short["re"][-1])]
    k, log, whole = np.full(len(p.prof), 1.5), [], False
    with ProcessPoolExecutor(4) as ex:
        for i in range(30):
            got = list(ex.map(calibrate_job, [(*g, k, whole, False) for g in grids]))
            f = np.min([g[1] for g in got], axis=0)
            log += [dict(round=i, commitment="on/off" if whole else "relaxed", grid=n, lowest_hz=x.min(), blocks_below_target=int((x < TARGET).sum()), margin_min=k.min(), margin_max=k.max(), objective_usd=o) for n, x, o in got]
            print(i, "on/off" if whole else "relaxed", "lowest", f.min().round(4), "blocks below", int((f < TARGET).sum()), "margin", k.min().round(3), k.max().round(3), flush=True)
            if (f >= TARGET).all():
                if whole:
                    break
                whole = True
                continue
            # The dip follows the unmet share of the loss. Aim 0.005 Hz above the target so that small schedule changes do not undo a step.
            k = np.where(f < TARGET, k * np.clip(((60 - f) / (60 - TARGET - 0.005)) ** 1.15, 1.005, 1.6), k)
        else:
            raise RuntimeError("The margin did not settle")
    table = p.prof[["day", "hour", "load"]].copy()
    table["margin"] = k
    for n, x, _ in got:
        table[f"lowest Hz, {n}"] = x
    table.to_csv(OUT / "margin.csv", index=False)
    pd.DataFrame(log).to_csv(OUT / "margin_rounds.csv", index=False)
    (OUT / "margin.json").write_text(json.dumps(dict(target_hz=TARGET, limit_hz=rs.F_LIMIT, margin=k.tolist()), indent=1))
    print(table.round(3).to_string())


def deliver(p, s, rv, t, commit=None, droop=rs.BESS_DROOP, limits=None, size="plant"):
    """Branch loading after each large loss, once the governors have replaced it at a common frequency (DC flows).

    size: "plant" takes each plant that can set the reserve, "unit" takes every unit in service.
    limits: a dictionary that receives a flow limit for every line close to its rating after a loss that overloads one."""
    c, f = p.c, rs.schedule_fleet(p, t, s.dispatch, rv.commit if commit is None else commit, rv)
    lim = c.branch[:, RATEA].copy()
    for k in s.upgrades:
        lim[k] *= 1 + A.ECON["uprate"]
    if "H" not in p.__dict__:
        p.H = p.L.ptdf_bus(np.arange(len(c.bus)))
    H = p.H
    base = p.L.flows(p.fixed[:, [t]])[:, 0] + H[:, p.gb] @ s.dispatch[:, t]
    if s.re_poi is not None:
        base += H[:, s.re_poi] * float(s.plant.re_mw.iloc[t] + s.plant.discharge.iloc[t] - s.plant.charge.iloc[t])
    if s.load_poi is not None:
        base -= H[:, s.load_poi] * s.load_mw
    per_hz = np.array([rs.droop_share(k, 59.0) if g else 0.0 for k, g in zip(f.fuel, f.gov)]) * f.sn  # MW per Hz
    b, rows, at_fleet = battery(p, s, t, droop), [], H[:, f.bus]
    big = {int(p.gb[k[0]]) for k in rv.plants} | {int(x) for x, y in zip(f.bus, f.fuel) if y == "nuclear"}
    events = [(b, np.flatnonzero(p.gb == b), 1.0) for b in sorted(big)]  # bus, lost units of the plan, share of the plant lost
    if size == "unit":
        rating = c.gen[p.disp, MBASE]
        events = [(int(b), np.array([i]), min(rating[i] / f.sn[f.bus == b][0], 1.0)) for i, b in enumerate(p.gb) if b in f.bus]
        events += [(int(b), np.array([], int), 1.0) for b, k in zip(f.bus, f.fuel) if k == "nuclear"]
    for lost, units, share in events:
        at = f.bus == lost
        mw = f.p[at].sum() if share == 1 or not len(units) else s.dispatch[units, t].sum()
        if mw <= 0.1:
            continue
        own = f.room[at].sum() if share == 1 else (c.gen[p.disp[units], PMAX] - s.dispatch[units, t]).sum()
        room, gain = np.where(at, np.maximum(f.room - own, 0), f.room), np.where(at, 1 - share, 1) * per_hz
        lo, hi = 0.0, 5.0
        batt = lambda d: 0.0 if b is None else min(d / 60 / b["droop"], 1) * b["mw"] - max(0, min(d / 60 / b["droop"], 1) * b["mw"] + b["p0"] - b["mw"])
        for _ in range(60):
            d = (lo + hi) / 2
            lo, hi = (d, hi) if np.minimum(room, gain * d).sum() + batt(d) < mw else (lo, d)
        after = base - H[:, lost] * mw + at_fleet @ np.minimum(room, gain * hi)
        if b is not None:
            after += H[:, s.re_poi] * batt(hi)
        over = np.flatnonzero((np.abs(after) > lim * (1 + 1e-6)) & (np.abs(after) > np.abs(base) + 1))
        worst = int(over[np.argmax(np.abs(after[over]) / lim[over])]) if len(over) else -1
        if limits is not None and len(over):
            for l in np.flatnonzero((np.abs(after) > 0.95 * lim) & (np.abs(after) > np.abs(base) + 1)):
                limits[int(l), lost, t, float(np.sign(after[l]))] = ((after[l] - base[l]) / mw, units, mw - s.dispatch[units, t].sum())
        rows.append(dict(block=t, lost=c.label(lost), lost_mw=mw, settled_hz=60 - hi, lines_over=len(over),
                         worst_pct=100 * abs(after[worst]) / lim[worst] if len(over) else 100 * (np.abs(after) / lim).max(),
                         worst_line=branch_label(c, worst) if len(over) else ""))
    return rows


def job(j):
    p = planner()
    kw = {k: v for k, v in j.items() if k not in ("tag", "load", "re", "bess", "rule", "line_limits", "delivery")}
    if not j.get("line_limits", True):
        p = copy.copy(p)
        p.cap = np.full_like(p.cap, 1e6)
    rv = make_rule(p, j.get("rule"))
    droop = (j.get("rule") or {}).get("bess_droop", rs.BESS_DROOP)
    secured = (j.get("rule") or {}).get("secured", True)
    s, bound = solve(p, j["load"], j["re"], j.get("bess", "none"), rv, j.get("delivery", "unit") if secured and j.get("line_limits", True) else None, droop, **kw)
    if s.dispatch is None:
        raise RuntimeError(f"Cannot rank {j['tag']} ({j['load']}, {j['re']}): {s.status}")
    s.load_mw = kw.get("load_mw", A.PROJECT["load_mw"])
    c, w = p.c, p.prof.weight.values
    low = [rs.worst_nadir(p, t, s.dispatch, rv.commit, rv, bess=battery(p, s, t, droop), tend=40) for t in range(len(w))]
    f = np.array([x[0] for x in low])
    i = int(f.argmin())
    h = rs.held(p, rv, s.dispatch, rv.commit, s.reserve["bess_mw"])
    row = dict(tag=j["tag"], load_poi=j["load"], re_poi=j["re"], load_name=None if j["load"] is None else c.label(j["load"]),
               re_name=None if j["re"] is None else c.label(j["re"]), status=s.status, bess_mw=s.bess_mw, bess_mwh=s.reserve["bess_mwh"] if s.bess_mw else 0.0,
               n_upgrades=len(s.upgrades), overload_mwh=s.overload_mwh, **{f"cost_{k}": v for k, v in s.cost.items()})
    row["objective"], row["loss_limits"] = s.log[-1]["objective"], len(rv.after_loss)
    row["bound_gap_usd"] = row["objective"] - bound
    row.update(lowest_hz=f[i], lowest_block=i, lowest_loss=c.label(low[i][3]), lowest_loss_mw=low[i][4], blocks_below_limit=int((f < rs.F_LIMIT).sum()), blocks_below_target=int((f < TARGET - 1e-3).sum()),
               reserve_twh=float(h["reserve_mw"] @ w / 1e6), bess_reserve_mw=float(s.reserve["bess_mw"] @ w / w.sum()), committed=float(rv.commit.sum(0).mean()))
    both = rs.nuclear_station(p)  # not covered by the rule: both units of the largest nuclear station
    fleets = [rs.schedule_fleet(p, t, s.dispatch, rv.commit, rv) for t in range(len(w))]
    lost = [float(x.p[np.isin(x.bus, both)].sum()) for x in fleets]
    two = [fq.nadir(x, mw, both, bess=battery(p, s, t, droop), tend=40)[0] for t, (x, mw) in enumerate(zip(fleets, lost))]
    row.update(station_loss_mw=max(lost), station_lowest_hz=min(two), station_highest_hz=max(two))
    row["upgrades"] = json.dumps({str(k): [v, branch_label(c, k)] for k, v in s.upgrades.items()}, default=float)
    flows = [r for t in range(len(w)) for r in deliver(p, s, rv, t)] if not j["tag"].startswith(("S:", "W:")) else []
    if flows:
        row.update(delivery_cases=len(flows), delivery_lines_over=int(sum(r["lines_over"] > 0 for r in flows)), delivery_worst_pct=max(r["worst_pct"] for r in flows))
        single = [r for t in range(len(w)) for r in deliver(p, s, rv, t, size="unit")] if secured else []
        row.update(unit_cases=len(single), unit_lines_over=sum(r["lines_over"] > 0 for r in single), unit_worst_pct=max((r["worst_pct"] for r in single), default=np.nan))
    if s.plant is not None and j["re"] is not None:
        row["re_gwh"] = float((s.plant.re_mw * w).sum() / 1e3)
        row["curtailed_pct"] = float(100 * (1 - (s.plant.re_mw * w).sum() / (s.plant.available * w).sum()))
        row["bess_gwh"] = float((s.plant.discharge * w).sum() / 1e3)
    if not j["tag"].startswith(("S:", "W:")):
        np.savez_compressed(OUT / f"plan_{j['tag']}_{j['load']}_{j['re']}.npz", dispatch=s.dispatch, gens=s.gens, upgrades=np.array(sorted(s.upgrades), dtype=int),
                            commit=rv.commit, unit_reserve=h["unit_mw"], units=rv.units, reserve=h["reserve_mw"], loss=h["largest_loss_mw"], nadir=f, bess_reserve=s.reserve["bess_mw"],
                            **{k: s.plant[k].values for k in ("re_mw", "charge", "discharge", "soc") if k in s.plant})
    return row, [dict(tag=j["tag"], load_poi=j["load"], re_poi=j["re"], **r) for r in flows]


def total(t):
    """Annual cost minus the matching reference under the same reserve rule, in million USD."""
    if not np.isfinite(t[[f"cost_{c}" for c in COLS]]).all(axis=None):
        raise ValueError("Incomplete costs")
    refs = {r.tag.split("|")[0]: r for _, r in t[t.tag.str.endswith("|ref")].iterrows()}
    ref0 = t[t.tag == "reference"].iloc[0]
    for c in COLS:
        t[f"net_{c}"] = [(r[f"cost_{c}"] - refs.get(r.tag.split("|")[0], ref0)[f"cost_{c}"]) / 1e6 for _, r in t.iterrows()]
    t["net_cost"] = t[[f"net_{c}" for c in COLS]].sum(axis=1)
    return t


def run(jobs, name):
    rows, flows = [None] * len(jobs), []
    with ProcessPoolExecutor(WORKERS) as ex:
        for i, (row, fl) in enumerate(ex.map(job, jobs)):
            rows[i] = row
            flows += fl
            print(row["tag"], row["load_name"], row["re_name"], row["status"], "bess", row["bess_mw"], row["bess_mwh"], "low", round(row["lowest_hz"], 3), "gap", round(row["bound_gap_usd"]), "cost", round(sum(row["cost_" + k] for k in COLS)), flush=True)
    if flows:
        pd.DataFrame(flows).to_csv(OUT / f"{name}_delivery.csv", index=False)
    return pd.DataFrame(rows)


def alternatives():
    short = json.loads((RESULTS / "siting" / "shortlist.json").read_text())
    L, R = short["load"], short["re"]
    jobs = [{"tag": "reference", "load": None, "re": None}, {"tag": "unsecured", "load": None, "re": None, "rule": {"secured": False}}]
    jobs += [{"tag": "A", "load": l, "re": None} for l in L]
    jobs += [{"tag": t, "load": l, "re": r, "bess": b} for l in L for r in R for t, b in (("B", "none"), ("C", "fixed"), ("F", "sized"))]
    t = total(run(jobs, "alternatives"))
    t.to_csv(OUT / "alternatives.csv", index=False)
    print(t[["tag", "load_name", "re_name", "bess_mw", "bess_mwh", "n_upgrades", "net_cost", "net_fuel", "net_no_load", "net_grid", "net_bess", "lowest_hz", "blocks_below_limit", "delivery_lines_over", "delivery_worst_pct", "bound_gap_usd"]].round(3).to_string())


def calibrate_station():
    """Can the units in service cover both nuclear units at Wadsworth as well? Raises the margin in steps of 10 % until the planning model has no schedule."""
    p = planner()
    grids, k, log = [("no project", None, None), ("campus only", json.loads((RESULTS / "siting" / "shortlist.json").read_text())["load"][0], None)], np.full(len(p.prof), 1.5), []
    rv, spare = rs.rule(p, station=True), p.c.gen[p.disp, PMAX].sum() + p.fixed.sum(0)  # dispatchable capacity minus the net load of each block
    for i in range(20):
        for name, load, re in grids:
            need = k * rv.floor - rv.fixed
            row = dict(round=i, grid=name, margin_max=k.max(), feasible=True, tightest_block=int((spare - need).argmin()), reserve_needed_mw=need[(spare - need).argmin()],
                       spare_capacity_mw=(spare - need).min() + need[(spare - need).argmin()] - (0 if load is None else A.PROJECT["load_mw"]))
            try:
                _, f, _ = calibrate_job((name, load, re, k, False, True))
                row |= dict(lowest_hz=f.min(), highest_hz=f.max(), blocks_below_target=int((f < TARGET).sum()))
            except RuntimeError as e:
                if "nfeasible" not in str(e):
                    raise
                row["feasible"] = False
            log.append(row)
            print(row, flush=True)
        done = all(r["feasible"] and r["blocks_below_target"] == 0 for r in log[-len(grids):])
        if done or not all(r["feasible"] for r in log[-len(grids):]):
            break
        k = np.where(f < TARGET, k * 1.1, k)
    pd.DataFrame(log).assign(loss_mw=rv.floor.max(), covered=done).to_csv(OUT / "station.csv", index=False)


def sensitivity():
    t = pd.read_csv(OUT / "alternatives.csv")
    best = chosen(t, "F")
    site = dict(load=int(best.load_poi), re=int(best.re_poi), bess="sized")
    cheap = lambda k: {"econ": {"bess_per_kwh": 230.0 * k, "bess_per_kw": 120.0 * k}}
    # (name, changes, True if the change also applies to the grid without the project)
    cases = [
        ("capital cost of wires +50 %", {"econ": {"grid_cost_mult": 1.5}}, True),
        ("capital cost of wires -30 %", {"econ": {"grid_cost_mult": 0.7}}, True),
        ("discount rate 6 %", {"econ": {"rate": 0.06}}, True),
        ("discount rate 10 %", {"econ": {"rate": 0.10}}, True),
        ("battery cost -40 %", cheap(0.6), False),
        ("battery cost -60 %", cheap(0.4), False),
        ("battery gives full power at 59.3 Hz", {"rule": {"bess_droop": 0.7 / 60}}, False),
        ("battery cost -60 % and full power at 59.3 Hz", {**cheap(0.4), "rule": {"bess_droop": 0.7 / 60}}, False),
        ("campus 150 MW", {"load_mw": 150.0}, False),
        ("campus 450 MW", {"load_mw": 450.0}, False),
        ("renewables -25 %", {"re_scale": 0.75}, False),
        ("renewables +25 %", {"re_scale": 1.25}, False),
        ("reserve margin +10 %", {"rule": {"margin_scale": 1.1}}, True),
        ("reserve margin -10 %", {"rule": {"margin_scale": 0.9}}, True),
        ("governors on 30 % of thermal plants", {"rule": {"gov_share": 0.3}}, True),
        ("governors on 60 % of thermal plants", {"rule": {"gov_share": 0.6}}, True),
        ("reserve offered at 5 USD/MWh", {"rule": {"price": 5.0}}, True),
        ("no-load fuel -50 %", {"rule": {"no_load_scale": 0.5}}, True),
        ("no reserve rule", {"rule": {"secured": False}}, True),
        ("no line limits", {"line_limits": False}, True),
        ("line limits after a whole plant loss", {"delivery": "plant"}, True),
    ]
    jobs = [dict(tag=f"S:{n}|F", **site, **kw) for n, kw, _ in cases]
    jobs += [dict(tag=f"S:{n}|ref", load=None, re=None, **kw) for n, kw, both in cases if both]
    s = run(jobs, "sensitivity")
    s = total(pd.concat([s, t[t.tag == "reference"]], ignore_index=True))
    s.to_csv(OUT / "sensitivity.csv", index=False)
    print(s[["tag", "bess_mw", "bess_mwh", "n_upgrades", "net_cost", "net_fuel", "net_no_load", "net_grid", "net_bess", "lowest_hz"]].round(3).to_string())


def weather():
    """The two leading generation sites with five years of weather data, under the reserve rule."""
    from .weather import read_weather, weather_blocks

    t = pd.read_csv(OUT / "alternatives.csv")
    load = int(chosen(t, "F").load_poi)
    jobs = [dict(tag=f"W:{year}", load=load, re=site, plant_profiles={site: weather_blocks(d[d.index.year == year]).available_mw.to_numpy()})
            for site, d in read_weather() for year in sorted(set(d.index.year))]
    s = total(pd.concat([run(jobs, "weather"), t[t.tag == "reference"]], ignore_index=True))
    s = s[s.tag != "reference"].assign(year=lambda x: x.tag.str[2:].astype(int))
    s["above_cheapest"] = s.net_cost - s.groupby("year").net_cost.transform("min")
    s.sort_values(["year", "net_cost"]).to_csv(OUT / "weather.csv", index=False)
    print(s[["year", "re_name", "n_upgrades", "re_gwh", "net_cost", "above_cheapest", "bound_gap_usd", "lowest_hz"]].round(3).to_string())


if __name__ == "__main__":
    for step in sys.argv[1:] or ("calibrate", "calibrate_station", "alternatives", "sensitivity", "weather"):
        globals()[step]()
