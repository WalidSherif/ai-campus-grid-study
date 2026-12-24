"""Numbers and tables of the report chapters on the improved design. Same rules as report_numbers, which runs these."""
from __future__ import annotations

import json, math

import numpy as np

from .report_numbers import EVE, HIGH, LIGHT, PEAK, R, SNAP, T, WORDS, csv, js, one, put, row, sci, tick


def z(v, nd=2):
    """Fixed decimals without a negative zero."""
    t = f"{v:.{nd}f}"
    return t.lstrip("-") if float(t) == 0 else t


def reserve():
    """Plans under the primary reserve rule, their check in ANDES, sensitivities and weather years."""
    a, m = csv("reserve/alternatives.csv"), csv("reserve/margin.csv")
    if (a.blocks_below_limit.drop(a.index[a.tag == "unsecured"]) > 0).any(): raise ValueError("a secured plan misses the limit in the simple model")
    b = a.sort_values("net_cost").drop_duplicates("tag").set_index("tag"); old = csv("optimize/alternatives.csv").sort_values("net_cost").drop_duplicates("tag").set_index("tag")
    names, out = {"A": "Campus only", "B": "Campus, solar and wind", "C": "B with the full battery, grid-forming", "F": "Wires and battery optimized"}, []
    for t, n in names.items():
        r = b.loc[t]; parts = [r.net_fuel, r.net_no_load, r.net_grid + r.net_overload, r.net_bess + r.net_wear + r.net_curtail + r.net_reserve]
        if abs(r.net_overload) > 0.005: raise ValueError(f"plan {t}: the penalty needs its own column")
        if not math.isclose(sum(parts), r.net_cost, abs_tol=1e-6): raise ValueError(f"plan {t}: parts do not add up")
        out.append(row(t, n, z(r.bess_mw, 0), *(z(v) for v in parts), z(r.net_cost), z(old.loc[t].net_cost)))
    T["reserveplans"] = out
    ref, free = a[a.tag == "reference"].iloc[0], a[a.tag == "unsecured"].iloc[0]; keys = [c for c in a if c.startswith("cost_") and c != "cost_capex_grid"]      # capital is already in the annual wire cost
    put("RvSecurityCost", (ref[keys].sum() - free[keys].sum()) / 1e6, 0); put("RvUpsRef", WORDS[len(json.loads(ref.upgrades))]); put("RvUpsCap", WORDS[len(json.loads(b.loc["F"].upgrades))].capitalize())
    e = csv("reserve/sensitivity.csv").set_index("tag"); put("RvPlantLines", (e.loc["S:line limits after a whole plant loss|ref"][keys].sum() - ref[keys].sum()) / 1e6, 0); put("RvUnsecured", free.lowest_hz, 1)
    f = b.loc["F"]
    for k, t in (("F", "F"), ("A", "A"), ("C", "C")): put(f"RvObj{k}", b.loc[t].net_cost, 2)
    put("RvBess", f.bess_mw, 0); put("RvBessMWh", f.bess_mwh, 0); put("RvBatteryAdd", b.loc["C"].net_cost - f.net_cost, 1); put("RvFuelF", f.net_fuel, 2); put("RvNoLoadF", f.net_no_load, 2); put("RvWireF", f.net_grid, 2)
    ups = json.loads(f.upgrades); put("RvUps", WORDS[len(ups)]); put("RvCapex", f.cost_capex_grid / 1e6, 2) if "cost_capex_grid" in f else None
    s = a[a.tag == "F"].set_index(["load_poi", "re_poi"]).net_cost; w = int(f.load_poi)
    for k, i in (("ParisOne", 203), ("ParisTwo", 111), ("Abilene", 311)): put(f"RvSite{k}", s[w, i], 2)
    put("RvGapLo", a.bound_gap_usd.min() / 1e6, 1); put("RvGap", a.bound_gap_usd.max() / 1e6, 1); put("RvSiteOther", a[(a.tag == "F") & (a.load_poi != w)].net_cost.min(), 1); put("RvCases", len(a)); put("RvRoomF", f.reserve_twh * 1e6 / 8760, 0); put("RvRoomGrid", ref.reserve_twh * 1e6 / 8760, 0)
    put("RvMarginLo", m.margin.min(), 2); put("RvMarginHi", m.margin.max(), 2); put("RvTarget", js("reserve/margin.json")["target_hz"], 2)
    # full simulation
    c, u = csv("reserve_check/trips.csv"), js("reserve_check/summary.json")
    if not c.finished.all(): raise ValueError("a check run stopped early")
    put("RvRuns", len(c)); put("RvRunsPass", int(c.above_limit.sum())); put("RvLowProject", c[c.case == "Plan F"].nadir_hz.min(), 2); put("RvLowGrid", c[c.case == "no project"].nadir_hz.min(), 2)
    put("RvErrLo", u["model_error_hz"]["min"], 3); put("RvErrHi", u["model_error_hz"]["max"], 3)
    g = lambda k, p: c[(c.case == p) & (c.block == k)].sort_values("nadir_hz").iloc[0]
    T["reservecheck"] = [row(SNAP[k], *(x for p in ("no project", "Plan F") for x in (f"{g(k, p).lost_mw:.0f}", f"{g(k, p).nadir_hz:.3f}"))) for k in (PEAK, EVE, HIGH, LIGHT)]
    d = a[a.delivery_cases.notna() & (a.tag != "unsecured")]; put("RvDeliveryWorst", d.delivery_worst_pct.max(), 0)
    if d.unit_lines_over.sum(): raise ValueError("a line is overloaded after the loss of a single unit")
    put("RvUnitCases", int(d.unit_cases.sum())); put("RvUnitWorst", d.unit_worst_pct.max(), 0)
    near = c[~c.lost.str.contains("BROWNSVILLE")]; far = c[c.lost.str.contains("BROWNSVILLE")]; e = lambda x: x.fast_nadir_hz - x.nadir_hz
    put("RvErrNearLo", e(near).min(), 3); put("RvErrNearHi", e(near).max(), 3); put("RvErrNear", len(near)); put("RvErrFar", len(far)); put("RvErrFarLo", -e(far).max(), 2); put("RvErrFarHi", -e(far).min(), 2)
    # sensitivity and weather
    q = csv("reserve/sensitivity.csv"); q = q[q.tag.str.endswith("|F")]
    lab = {"capital cost of wires +50 %": r"Wire cost $+$50\,\%", "capital cost of wires -30 %": r"Wire cost $-$30\,\%", "discount rate 6 %": r"Discount rate 6\,\%", "discount rate 10 %": r"Discount rate 10\,\%",
           "battery cost -40 %": r"Battery cost $-$40\,\%", "battery cost -60 %": r"Battery cost $-$60\,\%", "battery gives full power at 59.3 Hz": r"Battery at full power at \qty{59.3}{\hertz}",
           "battery cost -60 % and full power at 59.3 Hz": r"Both, with battery cost $-$60\,\%", "campus 150 MW": r"Campus \qty{150}{\mega\watt}", "campus 450 MW": r"Campus \qty{450}{\mega\watt}",
           "renewables -25 %": r"Solar and wind output $-$25\,\%", "renewables +25 %": r"Solar and wind output $+$25\,\%", "reserve margin +10 %": r"Reserve factor $+$10\,\%", "reserve margin -10 %": r"Reserve factor $-$10\,\%",
           "governors on 30 % of thermal plants": r"Governors on 30\,\% of thermal capacity", "governors on 60 % of thermal plants": r"Governors on 60\,\% of thermal capacity", "reserve offered at 5 USD/MWh": r"Reserve priced at \qty{5}{USD\per\mega\watt\hour}",
           "no-load fuel -50 %": r"No-load fuel $-$50\,\%", "no reserve rule": r"No reserve rule", "no line limits": r"No line limits", "line limits after a whole plant loss": r"Line limits after a whole plant loss"}
    if {x[2:].split("|")[0] for x in q.tag} != set(lab): raise ValueError("the list of reserve sensitivities changed")
    T["reservesensitivity"] = [row("Base assumptions", z(f.bess_mw, 0), z(f.bess_mwh, 0), len(ups), z(f.net_cost))] + [row(lab[r.tag[2:].split("|")[0]], z(r.bess_mw, 0), z(r.bess_mwh, 0), int(r.n_upgrades), z(r.net_cost)) for r in q.itertuples()]
    y = csv("reserve/weather.csv"); e = y.pivot(index="year", columns="re_poi", values="net_cost"); h = y.pivot(index="year", columns="re_poi", values="re_gwh"); d = e[111] - e[311]
    T["reserveweather"] = [row(k, f"{h.loc[k, 311]:.0f}", f"{h.loc[k, 111]:.0f}", z(e.loc[k, 311]), z(e.loc[k, 111]), z(d[k])) for k in e.index]
    put("RvWeatherLo", e[311].min(), 1); put("RvWeatherHi", e[311].max(), 1); put("RvWeatherGapLo", d.min(), 2); put("RvWeatherGapHi", d.max(), 2)


def standby():
    """Campus standby supply: the six failures, the compared layouts and the electrical design of the chosen one."""
    s, e = js("standby_options/summary.json"), js("standby_options/summary_electrical.json")
    t, ba = csv("standby_options/comparison.csv").set_index("option"), csv("standby_options/before_after.csv").set_index("quantity")
    st, cause = csv("standby_options/stress.csv"), csv("standby_options/present_failure_causes.csv")
    if s["chosen"] != "4x10" or not t.loc["4x10"].eligible: raise ValueError("another layout was chosen: rewrite the standby chapter")
    old, new, p = t.loc["3x11"], t.loc["4x10"], s["present"]
    put("SbPairs", p["failed_pairs"]); put("SbFailed", p["failed_placements"]); put("SbRule", p["failed_by_rule_only"]); put("SbReal", p["failed_physically"]); put("SbLeft", p["surviving_mw"], 1); put("SbShort", 50 - p["surviving_mw"], 1)
    pair = csv("standby_options/placements.csv"); put("SbPairPlacements", int(one(pair, option="3x11", event="maintenance pair during utility loss").placements))
    n = s["placements_tested"]; put("SbAll", n["categories"]); put("SbChosenPlacements", n["chosen"]); put("SbTriples", sum(n["triples"].values())); put("SbStress", n["stress"]); put("SbOptions", len(t))
    put("SbSets", int(new.sets_per_block)); put("SbSetsCampus", int(new.sets_campus)); put("SbSetsOld", int(old.sets_per_block)); put("SbMargin", new.margin_mw, 1); put("SbCapacity", new.worst_capacity_mw, 1); put("SbPickup", new.slowest_pickup_s, 0)
    for k, r in (("Old", old), ("New", new), ("Five", t.loc["5x7"])):
        for c, q in (("Low", "low"), ("Mid", "middle"), ("High", "high")): put(f"SbCap{k}{c}", r[f"capital_{q}_musd"], 0)
        put(f"SbYear{k}", r.annual_middle_musd, 1)
    put("SbCampusCapital", 6 * new.capital_middle_musd, 0); put("SbCampusYear", 6 * new.annual_middle_musd, 0); put("SbCampusCapitalOld", 6 * old.capital_middle_musd, 0)
    x = s["triple_outages"]["4x10"]; put("SbTripleN", x["placements"]); put("SbTripleFail", x["conservative_failed"]); put("SbTripleFailDetail", x["detailed_failed"])
    f = one(st[st.option == "4x10"], stress="sets that fail to start in every train", value="1") if st.value.dtype == object else one(st[st.option == "4x10"], stress="sets that fail to start in every train", value=1.0)
    put("SbStartMw", f.worst_capacity_mw, 1); put("SbStartFail", int(f.conservative_failed_pairs)); put("SbStartFailDetail", int(f.detailed_failed_pairs))
    m = csv("standby_options/margins.csv").set_index("quantity"); put("SbDerate", 100 * m.loc["Lowest derating with full supply"].required, 1); put("SbSustained", m.loc["Generation at 85 % of nameplate, MW"].available, 1)
    put("SbStates", e["states"]); put("SbFuel", s["fuel"]["gal_per_block"], 0)
    T["sbcauses"] = [row(r.out.replace("generator switchgear section", "generator section").replace("LV critical transformer", "LV transformer").replace("13.8 kV bus", r"\qty{13.8}{\kilo\volt} bus").replace(" + ", " and "), int(r.placements),
                         "shortage of capacity" if r.kind.startswith("physical") else "rule of the screen") for r in cause.itertuples()]
    keep = ("4x10", "4x8L", "4x11", "5x7", "5x7+M", "6x5", "4x7+T", "3x11", "3x10+T", "3x11+R", "3x19", "3x15L", "3x20", "4x10-2")
    if set(keep) != set(t.index): raise ValueError("the list of standby layouts changed")
    T["sboptions"] = [row(t.loc[k].label.replace(" (present)", ", first design"), f"{t.loc[k].sets_per_block:g}", int(t.loc[k].conservative_categories), f"{t.loc[k].margin_mw:.1f}", f"{t.loc[k].capital_middle_musd:.0f}", f"{t.loc[k].annual_middle_musd:.1f}", int(t.loc[k].criteria_passed)) for k in keep]
    q = lambda k, nd: [f"{ba.loc[k, c]:.{nd}f}" for c in ("before", "after")]
    T["sbdesign"] = [row(name, *q(k, nd)) for name, k, nd in (
        (r"Main transformer, all in service (\%)", "Main transformer, normal, %", 1), (r"Main transformer, one main out (\%)", "Main transformer, one main out, %", 1),
        (r"\qty{34.5}{\kilo\volt} transformer, one path out (\%)", "34.5/13.8 kV transformer, one path out, %", 1), (r"\qty{34.5}{\kilo\volt} cable, one path out (\%)", "34.5 kV cable, one path out, %", 1),
        (r"Fault current, \qty{13.8}{\kilo\volt} bus (kA)", "Three-phase fault, maximum, 13.8 kV block bus, kA", 1), (r"\quad with all sets of a train in parallel (kA)", "13.8 kV fault, all sets of a train with the utility, kA", 1),
        (r"Fault current, \qty{480}{\volt} board (kA)", "Three-phase fault, maximum, 480 V switchboard, kA", 1), (r"Smallest relay grading margin (s)", "Smallest grading margin, s", 2),
        (r"Arc-flash energy, \qty{13.8}{\kilo\volt}, relay trip (cal/cm\textsuperscript{2})", "Incident energy, 13.8 kV block bus, main 51 trip, cal/cm2", 1),
        (r"Arc-flash energy, \qty{480}{\volt}, arc-flash relay (cal/cm\textsuperscript{2})", "Incident energy, 480 V switchboard, zone interlock or arc-flash relay, cal/cm2", 1),
        (r"Current distortion at \qty{500}{\kilo\volt}, chosen filters (\%)", "TDD at the connection point, same case, %", 2))]
    o = csv("standby_options/revised_outage_summary.csv"); put("SbWorstLoad", o[["main_pct", "mid_pct", "feeder_pct"]].max().max(), 1)
    if o.failed.sum(): raise ValueError("a campus outage state fails now")
    i = csv("standby_options/revised_intake.csv"); r = one(i, layout="after", method="all LV transformers at actual load, four detuned banks"); put("SbIntake", r.p_mw, 2); put("SbIntakeQ", r.q_mvar, 1); put("SbLosses", r.losses_mw, 2)
    d = csv("standby_options/check_load_flow.csv"); put("SbCheckLf", d[d.tool.str.startswith("PSS")].difference_pct.abs().max(), 2)
    k = csv("standby_options/check_faults.csv"); k = k[k.case.isin(["minimum", "maximum"])]; put("SbCheckFault", 100 * (k.psse_ka / k.python_ka - 1).abs().max(), 1)


def economics():
    """Cost of the final configuration by the party that carries it."""
    s, c = js("economics/summary.json"), csv("economics/costs.csv"); p = s["plants"]
    put("EcNet", s["plan_f"]["net_musd_yr"], 2); put("EcCampusOnly", s["campus_only"]["net_musd_yr"], 2); put("EcPlantYear", p["capital_musd_yr"], 2); put("EcPlantOm", p["om_musd_yr"], 2)
    put("EcPlantAll", p["capital_musd_yr"] + p["om_musd_yr"], 1); put("EcAll", s["with_plants_and_om_musd_yr"], 1); put("EcAllEia", s["with_plants_eia_musd_yr"], 1); put("EcNoOm", s["with_plants_musd_yr"], 2)
    put("EcSaving", s["saving_by_plants_musd_yr"], 1); put("EcBreakEven", round(s["breakeven_usd_per_kw"], -1), 0); put("EcSecurity", s["frequency_security_musd_yr"], 0)
    put("EcSupport", s["support"]["annual_musd"], 1); put("EcSupportCapital", s["support"]["capital_musd"], 0); put("EcMargin", s["rating_margin"]["annual_musd"], 1); put("EcMarginCapital", s["rating_margin"]["capital_musd"], 0)
    b = s["standby"]; put("EcStandbyLow", b["capital_musd"][0], 0); put("EcStandbyCapital", b["capital_musd"][1], 0); put("EcStandbyHigh", b["capital_musd"][2], 0); put("EcStandbyYear", b["annual_musd"][1], 0)
    put("EcStandbyBefore", b["before_capital_musd"][1], 0); put("EcLosses", s["campus_losses"]["losses_musd_yr"], 2); put("EcSupplyPrice", s["campus_supply_usd_per_mwh"], 1); put("EcSecondSite", s["second_site"]["above_musd_yr"], 2)
    q = csv("reserve/sensitivity.csv").set_index("tag").net_cost; n = q["S:no line limits|F"]; put("EcNoLimits", n, 1); put("EcCongestion", n - s["plan_f"]["net_musd_yr"], 1)
    y = csv("reserve/weather.csv").pivot(index="year", columns="re_poi", values="re_gwh"); y = y[311] - y[111]; put("EcYieldLo", round(y.min(), -1), 0); put("EcYieldHi", round(y.max(), -1), 0)
    name = {"fuel and generator commitment against the grid without the project": "Fuel and generator commitment, Plan F", "line and transformer uprates against the grid without the project": "Uprates of Plan F",
            "battery": "Battery", "voltage support and common uprates, with or without the project": "Voltage support and common uprates", "primary reserve for the largest plant loss, with or without the project": "Primary reserve",
            "ratings that keep every branch below 95 % after an outage, with or without the project": r"Ratings for a \qty{5}{\percent} margin", "capital of the solar and wind plants": "Capital", "fixed operation and maintenance": "Maintenance",
            "standby sets, UPS, distribution: capital and upkeep": "Standby supply and distribution", "losses inside the campus": "Losses inside the campus"}
    if set(c.item) != set(name): raise ValueError("the list of cost items changed")
    new = {t for t in name.values() if t.startswith(("Ratings for", "Primary reserve", "Maintenance", "Losses inside"))}
    if c[c.item.map(name).isin(new)].original_musd_yr.any(): raise ValueError("an item marked as not counted has a cost in the first study")
    put("EcShared", s["support"]["annual_musd"] + s["rating_margin"]["annual_musd"], 1)
    out = []
    for level, g in c.groupby("level", sort=False):
        out.append(rf"\multicolumn{{5}}{{@{{}}l}}{{\textit{{{level[0].upper() + level[1:]}}}}}\\")
        out += [row(r"\quad " + name[r.item], "{--}" if name[r.item] in new else z(r.original_musd_yr), z(r.revised_musd_yr), z(r.revised_capital_musd, 0), {"calculated": "calculated", "estimated unit costs": "unit costs", "published average": "published", "mostly assumed unit costs": "assumed"}[r.status]) for r in g.itertuples()]
    T["costlevels"] = out


def fault():
    """Severe fault: why the first model has no solution, the compared settings and the chosen one on the final configuration."""
    p, b = js("fault_study/root_cause.json"), csv("fault_study/existence_boundary.csv"); q = p["proof"]
    if q["roots_found"] or q["poi_voltage_upper_bound"] >= q["poi_voltage_needed"]: raise ValueError("the first model has a solution now: rewrite the cause")
    put("SfNeed", q["poi_voltage_needed"], 5); put("SfHave", q["poi_voltage_upper_bound"], 5); put("SfStarts", q["starts"]); put("SfRoot", q["andes_frozen"]["v_re_terminal"], 4); put("SfRootResidual", sci(q["andes_frozen"]["max_g"], 0))
    for k, plant in (("Plant", "project plant"), ("Wind", "bus 3092 plant")):
        g = b[(b.plant == plant) & (b.q_mvar < 0)].sort_values("q_mvar", ascending=False); put(f"SfAbsorb{k}", np.interp(1e-4, g.xf_min_solver, -g.q_mvar), 0)
    put("SfAbsorbed", -p["initial"]["q_in_model_mvar"], 0)
    f = b[(b.iq_pu < 0) & (b.xf_min_formula > 5e-5)]; put("SfFormulaErr", 100 * (f.xf_min_solver / f.xf_min_formula - 1).abs().max(), 0)
    d, c, s = csv("integrated/fault_candidates.csv"), csv("integrated/fault_circuit.csv"), js("integrated/severe_fault.json")
    if not (s["selected"] == s["on_original_schedule"] == "once"): raise ValueError("another fault control was selected: rewrite the fault chapter")
    lab = {"improved": "Original settings", "quick": r"Fast path, \qty{2}{\milli\second}", "quick_1ms": r"Fast path, \qty{1}{\milli\second}", "quick_over": r"Fast path, \qty{2}{\milli\second}, and overvoltage response",
           "quick_k1": r"Fast path, \qty{2}{\milli\second}, half the gain", "quick_k1_1ms": r"Fast path, \qty{1}{\milli\second}, half the gain", "quick_k1_over": "Fast path, half the gain, overvoltage response", "once": "Single withdrawal (selected)"}
    if set(d.name) != set(lab): raise ValueError("the list of fault controls changed")
    T["faultcontrols"] = []
    for n, t in lab.items():
        g, e = d[d.name == n], c[c.name == n]
        T["faultcontrols"].append(row(t, int(g.changes.iloc[0]), f"{g.v_poi_peak.max():.3f}", f"{e.emt_ring_50ms_pu.max():.3f}", z(e.mode_damping_pct.min(), 1), z(e.mode_damping_weaker_pct.min(), 1), tick(g.accepted.all() and e.circuit_ok.all())))
    ok = [n for n in lab if d[d.name == n].accepted.all() and c[c.name == n].circuit_ok.all()]
    if ok != ["once"]: raise ValueError(f"settings that pass both solutions: {ok}")
    put("SfNetworkPass", WORDS[sum(d[d.name == n].accepted.all() for n in lab)].capitalize()); put("SfControls", len(lab)); put("SfControlWord", "eight" if len(lab) == 8 else len(lab))
    r = lambda n, k="original": one(d, name=n, fault=k)
    for k, n in (("Old", "improved"), ("New", "once"), ("Fast", "quick_1ms"), ("Slow", "quick")):
        put(f"SfPeak{k}", r(n).v_poi_peak, 3); put(f"SfTerm{k}", r(n).v_re_peak, 3)
    put("SfPeakMax", d[d.name == "once"].v_poi_peak.max(), 3); put("SfRestore", 1000 * d[d.name == "once"].p_restore_s.max(), 0); put("SfFreq", d[d.name == "once"].f_nadir.min(), 2); put("SfFaultV", r("once").v_poi_fault, 4)
    w = {n: dict(np.load(R / f"integrated/waves/fault__{n}.npz")) for n in ("improved", "once")}; put("SfQOld", round(w["improved"]["q_re"].max(), -1), 0); put("SfQNew", w["once"]["q_re"][w["once"]["t"] > 1.083].max(), 0)
    v = csv("emt/fault_plant/comparison.csv"); fast, new = v[v.case == "quick_1ms"], v[v.case == "once"]
    put("SfRing", fast.ring_50ms_pu.min(), 2); put("SfRingHz", fast.ring_hz.mean(), 0); put("SfRingNew", new.ring_50ms_pu.max(), 3); put("SfRingWeak", v[v.case == "once_weaker"].ring_50ms_pu.max(), 2)
    h = csv("integrated/fault_strength.csv"); g = h[h.name == "once"].sort_values("network_impedance"); x = np.interp(0, -g.mode_damping_pct[g.network_impedance >= 0.75], g.network_impedance[g.network_impedance >= 0.75])
    put("SfDampNew", one(g, network_impedance=1.0).mode_damping_pct, 0); put("SfDampFast", one(h, name="quick_1ms", network_impedance=1.0).mode_damping_pct, 0); put("SfLimitZ", x, 1)
    put("SfLimitScr", np.interp(x, g.network_impedance, g.short_circuit_ratio), 1); put("SfScr", one(g, network_impedance=1.0).short_circuit_ratio, 1)
    u = s["circuit_criteria"]; put("SfRingLimit", u["ring_pu"], 2); put("SfDampLimit", u["damping_pct"], 0); put("SfWeaker", u["weaker"], 1)
    # changed conditions around the selected setting
    a = csv("integrated/severe_fault.csv"); names = {"system peak": "System peak", "with the optional battery": "With the optional battery", "original schedule with battery": "First schedule, with the battery", "original schedule without battery": "First schedule, without the battery",
        "every plant on the new model": "New converter model at every plant", "half the time step": "Half the time step", "rise 0.1 pu": r"Withdrawal after a rise of \qty{0.1}{\pu}", "rise 0.3 pu": r"Withdrawal after a rise of \qty{0.3}{\pu}", "window 5 ms": r"Fast window of \qty{5}{\milli\second}",
        "window 20 ms": r"Fast window of \qty{20}{\milli\second}", "short filter 1 ms": r"Short filter of \qty{1}{\milli\second}", "short filter 3 ms": r"Short filter of \qty{3}{\milli\second}", "current loop 2 ms": r"Current-loop lag of \qty{2}{\milli\second}", "phase-locked loop 20 Hz": r"Phase-locked loop of \qty{20}{\hertz}",
        "fault at the campus": "Fault at the campus, high renewables", "fault at the campus, system peak": "Fault at the campus, system peak", "selected control at the project only": "Selected control at the project plant only"}
    if set(a.case) != set(names) | {"original converter model"}: raise ValueError("the list of fault checks changed")
    a = a.set_index("case"); why = {"poi_overvoltage": "overvoltage", "terminal_overvoltage": "terminal overvoltage", "final_state": "final frequency"}
    T["faultchecks"] = [row(t, f"{a.loc[k].v_poi_peak:.3f}", f"{1000 * a.loc[k].p_restore_s:.0f}", f"{a.loc[k].f_nadir:.2f}", "Pass" if a.loc[k].accepted else "Fail (" + why[a.loc[k].failed.split(",")[0].strip()] + ")") for k, t in names.items()]
    put("SfChecks", len(names)); put("SfChecksPass", int(a.loc[list(names)].accepted.sum())); put("SfOtherMax", r("once").v_ehv_max_post, 2); put("SfAllNew", a.loc["every plant on the new model"].v_ehv_max_post, 2); put("SfFirstModel", a.loc["original converter model"].v_poi_peak, 3)
    put("SfCampusEnd", a.loc["fault at the campus"].f_end, 3)
    m = csv("fault_study/mitigations.csv").set_index("case"); put("SfCases", len(m)); put("SfFirstCurrent", m.loc["original_coordinated"].i_bess_peak, 2); put("SfFirstPeakRaised", m.loc["original_coordinated"].v_poi_peak, 3)
    x = csv("fault_study/sensitivity.csv")
    if set(x.case) != {"once"}: raise ValueError("the sensitivity runs belong to another control")
    x = x[~x.change.str.startswith(("Imax", "battery Imax", "project plant only"))]; put("SfConstants", len(x)); put("SfConstantsMax", x.v_poi_peak.max(), 2)
    if not x.accepted.all(): raise ValueError("a changed constant now fails: revise the chapter")
    put("SfProjectOnly", a.loc["selected control at the project only"].v_poi_peak, 3)
    put("SfOwnRise", 1.3 * 0.10 * 880 / 800, 2)
    y = csv("fault_study/solver_validation.csv"); put("SfValid", len(y)); put("SfValidHz", y.hz_largest_error.max(), 4); put("SfValidV", y.v_poi_largest_error.max(), 4)


def duty():
    """Currents and voltages that the equipment carries in the severe fault, and the same circuit in PSCAD and MATLAB."""
    a = csv("integrated/severe_fault.csv").set_index("case"); b, o = a.loc["with the optional battery"], one(csv("integrated/fault_candidates.csv"), name="once", fault="original")
    ka = lambda mva, pu: mva / 34.5 / math.sqrt(3) * pu
    put("DuDemandPlant", o.demand_re_peak, 1); put("DuDemandBattery", b.demand_bess_peak, 1); put("DuTimePlant", 1000 * o.saturated_re_s, 0); put("DuTimeBattery", 1000 * b.saturated_bess_s, 0)
    ms = lambda x: f"{1000 * x:.0f}"
    T["duty"] = [row("Current requested by the control (pu)", f"{o.demand_re_peak:.2f}", f"{b.demand_bess_peak:.2f}"), row("Current after the limiter (pu)", f"{o.i_re_peak:.2f}", f"{b.i_bess_peak:.2f}"), row("Same current (kA)", f"{ka(880, o.i_re_peak):.1f}", f"{ka(220, b.i_bess_peak):.1f}"),
                 row("Time at the limit (ms)", ms(o.saturated_re_s), ms(b.saturated_bess_s)), row("Plant transformer (pu of its rating)", f"{o.i_gsu_re_peak:.2f}", f"{b.i_gsu_bess_peak:.2f}"), row("Terminal voltage after clearing (pu)", f"{o.v_re_peak:.2f}", f"{b.v_bess_peak:.2f}"),
                 row(r"Time above \qty{1.2}{\pu} (ms)", ms(o.v_re_above_1p2_s), ms(b.v_bess_above_1p2_s))]
    d = csv("emt/fault_plant/comparison.csv"); lab = {"improved": "Original settings", "quick_1ms": "Fast path, rejected", "once": "Single withdrawal", "once_160": r"\quad \qty{160}{\milli\second} fault", "once_weaker": r"\quad weaker network"}
    g = lambda c, k: [f"{one(d, case=c, program=p)[k]:.3f}" for p in ("python", "matlab", "pscad")]
    T["dutyprograms"] = [row(t, *g(c, "v_peak"), *g(c, "ring_50ms_pu"), *(f"{float(x):.2f}" for x in g(c, "i_peak"))) for c, t in lab.items()]
    if not d.settled.all(): raise ValueError("a circuit run does not settle")
    n = d[d.program != "python"]; ref = d[d.program == "python"].set_index("case"); base_ = n.case.str.replace("_half_step", ""); near = ~base_.eq("once_weaker").to_numpy()
    dv = (n.v_peak.to_numpy() - ref.loc[base_].v_peak.to_numpy()); put("DuProgramDV", np.abs(dv[near]).max(), 3); put("DuProgramDVWeak", np.abs(dv[~near]).max(), 3); put("DuRuns", len(d))
    put("DuInstantI", n.i_peak.max(), 2); put("DuInstantV", n.v_peak_instant.max(), 2); put("DuOver", 100 * (n.i_peak.max() / 1.3 - 1), 0)
    h = one(d, case="once_half_step"); put("DuHalf", abs(h.v_peak - one(d, case="once", program="pscad").v_peak), 4)


def integrated():
    """All improvements in one model."""
    s, f = csv("integrated/security.csv"), csv("integrated/security_before_margin.csv"); g = lambda d, k, c: one(d, block=k, case=c)
    if s.n0.sum() + s.n1.sum() + s.unsolved.sum(): raise ValueError("the final configuration has violations")
    T["insecurity"] = [row(SNAP[k], *(f"{g(d, k, c).n1_loading_pct:.1f}" for c in ("reference", "F") for d in (f, s)), f"{g(s, k, 'F').n1_vmin:.3f}", f"{g(s, k, 'F').n1_vmax:.3f}") for k in (PEAK, EVE, HIGH, LIGHT)]
    put("InCases", int(s.outages.sum())); put("InLoadMax", s.n1_loading_pct.max(), 1); put("InFirstMax", f.n1_loading_pct.max(), 1); put("InFirstViol", WORDS[int(f[f.case == "F"].n1.sum())]); put("InVmin", s.n1_vmin.min(), 3); put("InVmax", s.n1_vmax.max(), 3)
    put("InIsolated", WORDS[int(s.isolated_load_cases.max())].capitalize()); put("InIsolatedMw", s.max_isolated_load_mw.max(), 0)
    u = csv("integrated/margin_uprates.csv"); put("InUprates", len(u)); put("InMarginAbove", int(f[f.case == "F"].above_margin.max()))
    d = csv("integrated/damping.csv"); k = lambda b, p, m: one(d, block=b, project=p, stabilizers=m)
    T["indamping"] = [row(SNAP[b], *(f"{k(b, p, m).min_damping_pct:.2f}" for p in (False, True) for m in ("none", "200 MVA and above"))) for b in (PEAK, HIGH)]
    put("InDamp", d[d.stabilizers != "none"].min_damping_pct.min(), 1); put("InDampNo", d[(d.stabilizers == "none") & d.project].min_damping_pct.min(), 2); put("InPssPeak", int(k(PEAK, True, "200 MVA and above").units)); put("InPssHigh", int(k(HIGH, True, "200 MVA and above").units))
    e, r, w = csv("integrated/events.csv"), csv("integrated/ride_through.csv"), csv("integrated/swing_time.csv")
    if not (e.finished.all() and r.finished.all() and w.finished.all()): raise ValueError("a run of the final configuration stopped early")
    names = {"fault at campus POI": "Fault at the campus", "fault at renewable POI": "Fault at Abilene", "campus load rejection": "Loss of the campus", "renewable plant trip": "Loss of solar and wind"}
    x = lambda b, n: one(e, block=b, project=True, event=n); fm = lambda q: [f"{q.f_nadir:.3f}", f"{q.f_end:.3f}"]
    T["inevents"] = [row(t, *fm(x(PEAK, n)), *fm(x(HIGH, n))) for n, t in names.items()]
    y = lambda b, m, area=False: (lambda q: q[(q.load_lost_mw > 1000) == area].iloc[0])(r[(r.block == b) & (r.behaviour == m)])
    beh = (("stays connected", False, "Campus stays connected"), ("returns", False, "Campus leaves and returns"), ("leaves", False, "Campus leaves"), ("counts dips", False, "Campus leaves after repeated dips"), ("leaves", True, "All large loads of the area leave"))
    T["inride"] = [row(t, *(v for b in (PEAK, HIGH) for v in (f"{y(b, m, a).load_lost_mw:.0f}", f"{y(b, m, a).f_peak:.2f}", f"{y(b, m, a).v_grid_peak:.3f}"))) for m, a, t in beh]
    put("InEventLow", e.f_nadir.min(), 2); put("InRidePeak", r.f_peak.max(), 2); put("InRideV", r.v_grid_peak.max(), 3); put("InRuns", len(e) + len(r) + len(w)); put("InAreaLo", r[r.load_lost_mw > 1000].load_lost_mw.min(), 0); put("InAreaHi", r.load_lost_mw.max(), 0)
    q = csv("integrated/swing_response.csv"); top = lambda b, m: q[(q.block == b) & (q.stabilizers == m)].mhz_per_mw.max(); put("InSwingPeak", top(PEAK, "none"), 2); put("InSwingHigh", top(HIGH, "none"), 2); put("InSwingFix", max(top(b, "200 MVA and above") for b in (PEAK, HIGH)), 2)
    put("InSwingMhz", w.amp_mhz.max(), 0); put("InSwingHz", w.hz.iloc[0], 1); put("InSwingMw", w.swing_mw.iloc[0], 0); put("InTrip", x(PEAK, "renewable plant trip").f_nadir, 2); put("InTripHigh", x(HIGH, "renewable plant trip").f_nadir, 2)


def commercial():
    """Commercial programs on the final configuration."""
    a, b, n = csv("pf/final/comparison_loadflow_n1.csv"), csv("psse/final/comparison_grid.csv"), csv("pf/final/comparison_faults.csv")
    if (a.outages_solved_pf != a.outages).any(): raise ValueError("PowerFactory left an outage unsolved")
    et, pc, mf = js("etap/revised/summary.json"), js("pf/campus_revised/summary.json"), js("reserve_check/matlab/summary.json"); emt = csv("emt/fault_plant/comparison.csv")
    if pc["converged"] != pc["states"]: raise ValueError("a campus state did not converge in PowerFactory")
    slg, llg = n[n.quantity == "line-to-ground current"], n[n.quantity == "double line-to-ground current"]; lf = csv("standby_options/check_load_flow.csv"); lf = lf[lf.tool.str.startswith("PSS")]
    su = lambda v: rf"\num{{{sci(v)}}}"; ref = emt[emt.program == "python"].set_index("case")
    def gap(p, k): q = emt[emt.program == p]; return float(np.abs(q[k].to_numpy() - ref.loc[q.case.str.replace("_half_step", ""), k].to_numpy()).max())
    T["cvfinal"] = [
        row("PowerFactory", r"Grid load flow, \num{2000} buses, four operating points", "Voltage", su(a.max_dv_pu.max()) + r"\,pu"), row("", rf"Grid outages, {int(a.outages.sum())} cases", "Loading", f"{a.n1_max_dloading_pct.max():.3f} points"),
        row("", r"Grid faults, \num{2000} buses", "Impedance", rf"{n[n.quantity == 'fault impedance Z1'].max_pct.max():.3f}\,\%"), row("", rf"Ground faults, \num{{{int(slg.buses.max())}}} buses", "Current", rf"{slg.median_pct.max():.2f}\,\% median, {slg.max_pct.max():.1f}\,\% worst"),
        row("", rf"Campus load flow, {pc['states']} outage states", "Voltage", su(pc["max_voltage_difference_pu"]) + r"\,pu"), row("", "Campus faults", "Current", rf"$-{abs(pc['fault_difference_pct'][0]):.1f}$ to {pc['fault_difference_pct'][1]:.1f}\,\%"), r"\addlinespace",
        row("PSS/E", rf"Grid equivalent, {int(b.buses.max())} buses, two operating points", "Voltage", su(b.max_dv_pu.max()) + r"\,pu"), row("", rf"Grid outages, {int(b.solved_psse.sum())} of {int(b.outages.sum())} solved", "Voltage", su(b.n1_max_dv_pu.max()) + r"\,pu"),
        row("", "Campus load flow", "Voltage", rf"{lf.difference_pct.abs().max():.2f}\,\%"), r"\addlinespace",
        row("ETAP", rf"Campus load flow, {et['buses']} buses", "Voltage", su(et["max_voltage_difference_pu"]) + r"\,pu"), row("", rf"Campus faults, IEC 60909, {et['fault_buses']} buses", "Current", su(max(et["max_fault_difference_pct"].values())) + r"\,\%"), r"\addlinespace",
        row("MATLAB", rf"Loss of a plant, {mf['events']} events", "Frequency", su(mf["max_wave_difference_hz"]) + r"\,Hz"), row("", "Severe fault, five cases", "Voltage, one cycle", f"{gap('matlab', 'v_peak'):.3f}" + r"\,pu"), r"\addlinespace",
        row("PSCAD", "Severe fault, five cases", "Voltage, one cycle", f"{gap('pscad', 'v_peak'):.3f}" + r"\,pu"), row("", "", "Reactive power", f"{gap('pscad', 'q_end'):.4f}" + r"\,pu at the end")]
    put("CvOutages", int(a.outages.sum())); put("CvDV", sci(a.max_dv_pu.max())); put("CvSlgMax", slg.max_pct.max(), 1); put("CvSlgMed", slg.median_pct.max(), 2); put("CvPsseBuses", int(b.buses.max())); put("CvPsseSolved", int(b.solved_psse.sum())); put("CvPsseOut", int(b.outages.sum()))
    worst = a.set_index("hour").n1_worst_loading_pct; h = csv("integrated/security.csv").query("case == 'F'").set_index("block").n1_loading_pct; k = worst.idxmax(); put("CvPfWorst", worst[k], 1); put("CvHereWorst", h[k], 1)
    gc = csv("pf/final/ground_fault_cause.csv"); put("CvSlgFixed", gc[gc.magnetizing_times_leakage > 0].max_pct.max(), 2)
    cf = csv("pf/campus_revised/comparison_faults.csv"); put("CvCampusFault", cf.difference_pct.max(), 1); put("CvCampusFaultMotor", (100 * (cf.pf_ka / cf.pandapower_ka - 1).abs()).max(), 1)
    put("CvLimitI", gap("pscad", "i_peak"), 2)
    br = csv("standby_options/revised_faults.csv").set_index(["case", "bus"]).breaker_ka; j = cf[cf.case == "maximum"]; put("CvBreaker", max(100 * r.pf_ka / br[r.case, r.bus] for r in j.itertuples()), 0); put("CvEtapBuses", et["buses"]); put("CvStates", pc["states"])
    p = csv("pf/final/poi_faults.csv"); v = lambda bus, conv: p[(p.bus == bus) & (p.converters == conv)].iloc[0]; put("CvPoiCampus", v(7095, True).k3_pf_ka, 1); put("CvPoiPlant", v(3088, True).k3_pf_ka, 1); put("CvPoiPlantNo", v(3088, False).k3_pf_ka, 1)


def requirements(add):
    """Rows of the traceability matrix for the final design."""
    ok = lambda x: "pass" if x else "fail"; US, P = "US", "Project criterion"
    c, s = csv("reserve_check/trips.csv"), js("integrated/severe_fault.json"); a = csv("integrated/fault_candidates.csv"); a = a[a.name == s["selected"]]
    add(US, "Final design", "Frequency at least 59.3 Hz after the loss of any large plant", P, "FIN-RES", f"{int(c.above_limit.sum())}/{len(c)} runs above the limit, lowest {c.nadir_hz.min():.2f} Hz", ok(c.above_limit.all()), "results/reserve_check/trips.csv")
    u = csv("reserve/alternatives.csv"); u = u[u.unit_cases.notna() & (u.tag != "unsecured")]
    add(US, "Final design", "Reserve reaches the load without overload after the loss of any single unit", P, "FIN-DELIV", f"{int(u.unit_cases.sum()):,} cases, highest loading {u.unit_worst_pct.max():.0f} %", ok(not u.unit_lines_over.sum()), "results/reserve/alternatives.csv", "Loss of a whole plant can overload lines and is reported, not constrained")
    add(US, "Final design", "Severe fault: voltage at the connection at most 1.20 pu, power back within 1 s", "PRC-029-2", "FIN-FAULT", f"highest {a.v_poi_peak.max():.3f} pu, power back in {1000 * a.p_restore_s.max():.0f} ms, three faults", ok(a.accepted.all()), "results/integrated/fault_candidates.csv", "Repeat with the validated model of the supplier")
    e = csv("integrated/fault_circuit.csv"); e = e[e.name == s["selected"]]
    add(US, "Final design", "Severe fault: no lasting fast oscillation in the circuit model", P, "FIN-FAST", f"{e.emt_ring_50ms_pu.max():.3f} pu left after 50 ms, damping {e.mode_damping_weaker_pct.min():.1f} % on the weaker network", ok(e.circuit_ok.all()), "results/integrated/fault_circuit.csv")
    v = csv("integrated/severe_fault.csv").set_index("case").loc["fault at the campus"]
    add(US, "Final design", "Frequency back within 0.02 Hz after a fault at the campus, low load", P, "FIN-CAMPUS", f"{v.f_end:.3f} Hz at the end", ok(v.accepted), "results/integrated/severe_fault.csv", "Model secondary frequency control")
    g = csv("integrated/security.csv"); add(US, "Final design", "Every branch at most 95 % loaded and voltage within 0.90-1.10 pu after any outage", P, "FIN-N1", f"{int(g.outages.sum()):,} outage cases, highest loading {g.n1_loading_pct.max():.1f} %, voltage {g.n1_vmin.min():.3f}-{g.n1_vmax.max():.3f} pu", ok(not (g.n0.sum() + g.n1.sum() + g.unsolved.sum())), "results/integrated/security.csv")
    d = csv("integrated/damping.csv"); d = d[d.stabilizers != "none"]; add(US, "Final design", "Damping at least 5 % (screening value)", P, "FIN-DAMP", f"lowest {d.min_damping_pct.min():.1f} % with stabilizers", ok(d.min_damping_pct.min() >= 5), "results/integrated/damping.csv")
    r = csv("standby_options/scenarios_revised.csv"); lost = int((r.conservative_failed > 0).sum())
    add(US, "Final design", "Campus supplied in every original case and every maintenance pair", P, "FIN-STANDBY", f"{len(r)} categories, {int(r.placements.sum()):,} placements, {lost} categories lose load", ok(not lost), "results/standby_options/scenarios_revised.csv", "Some triple outages and failed starts lose load")
    f = csv("pf/final/comparison_loadflow_n1.csv"); add(US, "Final design", "Final configuration solves in PowerFactory", P, "FIN-PF", f"max dV {f.max_dv_pu.max():.1e} pu; {int(f.outages_solved_pf.sum())}/{int(f.outages.sum())} outages solve", ok((f.outages_solved_pf == f.outages).all()), "results/pf/final/comparison_loadflow_n1.csv")
    k = js("etap/revised/summary.json"); add(US, "Final design", "Revised campus load flow in ETAP", P, "FIN-ETAP", f"{k['buses']} buses, max dV {k['max_voltage_difference_pu']:.1e} pu", "reported", "results/etap/revised/summary.json")
    x = csv("emt/fault_plant/comparison.csv"); w = x[(x.case == "once") & (x.program != "python")].v_peak - one(x, case="once", program="python").v_peak
    add(US, "Final design", "Severe fault circuit in PSCAD and MATLAB", P, "FIN-EMT", f"voltage peak of the selected control within {w.abs().max():.4f} pu of Python", "reported", "results/emt/fault_plant/comparison.csv")
    add(US, "Final design", "Annual cost by owner", P, "FIN-COST", f"USD {js('economics/summary.json')['with_plants_and_om_musd_yr']:.1f} million per year with the plants, estimated unit costs", "reported", "results/economics/summary.json")


STAGES = (reserve, standby, economics, fault, duty, integrated, commercial)
