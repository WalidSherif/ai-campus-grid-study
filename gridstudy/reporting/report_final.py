"""Numbers and tables of the report chapters on the improved design. Same rules as report_numbers, which runs these."""
from __future__ import annotations

import json, math

import numpy as np

from ..planning.selection import cheapest, plans
from .report_numbers import EVE, HIGH, LIGHT, PEAK, R, SNAP, T, WORDS, csv, js, one, put, row, sci, tick


def z(v, nd=2):
    """Fixed decimals without a negative zero."""
    t = f"{v:.{nd}f}"
    return t.lstrip("-") if float(t) == 0 else t


def reserve():
    """Plans under the primary reserve rule, their check in ANDES, sensitivities and weather years."""
    a, m = csv("reserve/alternatives.csv"), csv("reserve/margin.csv")
    if (a.blocks_below_limit.drop(a.index[a.tag == "unsecured"]) > 0).any(): raise ValueError("a secured plan misses the limit in the simple model")
    b = plans(a); old = csv("optimize/alternatives.csv").sort_values("net_cost").drop_duplicates("tag").set_index("tag")
    names, out = {"A": "Campus only", "B": "Campus, solar and wind", "C": "B with the full battery, grid-forming", "F": "Wires and battery optimized"}, []
    for t, n in names.items():
        r = b.loc[t]; parts = [r.net_fuel, r.net_no_load, r.net_grid, r.net_bess + r.net_wear + r.net_curtail + r.net_reserve, r.net_overload]
        if not math.isclose(sum(parts), r.net_cost, abs_tol=1e-6): raise ValueError(f"plan {t}: parts do not add up")
        out.append(row(t, n, z(r.bess_mw, 0), *(z(v) for v in parts), z(r.net_cost), z(old.loc[t].net_cost)))
    T["reserveplans"] = out
    ref, free = a[a.tag == "reference"].iloc[0], a[a.tag == "unsecured"].iloc[0]; keys = [c for c in a if c.startswith("cost_") and c != "cost_capex_grid"]      # capital is already in the annual wire cost
    put("RvSecurityCost", (ref[keys].sum() - free[keys].sum()) / 1e6, 0); put("RvUpsRef", WORDS[len(json.loads(ref.upgrades))]); put("RvUpsCap", WORDS[len(json.loads(b.loc["F"].upgrades))].capitalize())
    e = csv("reserve/sensitivity.csv").set_index("tag"); x = e.loc["S:line limits after a whole plant loss|ref"]; y = (x.cost_overload - ref.cost_overload) / 1e6
    put("RvPlantLines", (x[keys].sum() - ref[keys].sum()) / 1e6 - y, 0); put("RvPlantLinesPenalty", y, 0); put("RvUnsecured", free.lowest_hz, 1); put("RvLooseHz", min(e.loc[f"S:reserve margin -10 %|{k}"].lowest_hz for k in ("F", "ref")), 2)
    f = b.loc["F"]
    for k, t in (("F", "F"), ("A", "A"), ("C", "C")): put(f"RvObj{k}", b.loc[t].net_cost, 2)
    put("RvBess", f.bess_mw, 0); put("RvBessMWh", f.bess_mwh, 0); put("RvBatteryAdd", b.loc["C"].net_cost - f.net_cost, 1); put("RvFuelF", f.net_fuel, 2); put("RvNoLoadF", f.net_no_load, 2); put("RvWireF", f.net_grid, 2)
    ups = json.loads(f.upgrades); put("RvUps", WORDS[len(ups)]); put("RvCapex", f.cost_capex_grid / 1e6, 2) if "cost_capex_grid" in f else None
    s = a[a.tag == "F"].set_index(["load_poi", "re_poi"]).net_cost; w = int(f.load_poi)
    for k, i in (("ParisOne", 203), ("ParisTwo", 111), ("Abilene", 311)): put(f"RvSite{k}", s[w, i], 2)
    put("RvGapLo", a.bound_gap_usd.min() / 1e6, 1); put("RvGap", a.bound_gap_usd.max() / 1e6, 1); o = cheapest(a, "F"); put("RvSiteLowest", o.net_cost, 2); put("RvSiteLowestName", o.load_name.split(" ", 1)[1].rsplit(" ", 1)[0].title()); put("RvSiteLead", f.net_cost - o.net_cost, 2); put("RvSiteGap", f.bound_gap_usd / 1e6, 1); put("RvCases", len(a)); put("RvRoomF", f.reserve_twh * 1e6 / 8760, 0); put("RvRoomGrid", ref.reserve_twh * 1e6 / 8760, 0)
    put("RvMarginLo", m.margin.min(), 2); put("RvMarginHi", m.margin.max(), 2); put("RvTarget", js("reserve/margin.json")["target_hz"], 2)
    # both nuclear units of the largest station, which the rule leaves out
    n = csv("reserve/station.csv"); x = n[~n.feasible].iloc[0]
    if n.covered.any(): raise ValueError("the rule can cover the whole station now: rewrite its limits")
    put("RvStation", n.loss_mw.iloc[0], 0); put("RvStationLo", min(ref.station_lowest_hz, f.station_lowest_hz), 1); put("RvStationHi", max(ref.station_highest_hz, f.station_highest_hz), 1); put("RvStationNeed", x.reserve_needed_mw, 0); put("RvStationSpare", x.spare_capacity_mw, 0)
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
    put("RvFarVlo", far.vmin.min(), 2); put("RvFarVhi", far.vmin.max(), 2); put("RvFarLow", int((far.vmin < 0.90).sum()))
    # sensitivity and weather
    q = csv("reserve/sensitivity.csv"); q = q[q.tag.str.endswith("|F")]
    lab = {"capital cost of wires +50 %": r"Wire cost $+$50\,\%", "capital cost of wires -30 %": r"Wire cost $-$30\,\%", "discount rate 6 %": r"Discount rate 6\,\%", "discount rate 10 %": r"Discount rate 10\,\%",
           "battery cost -40 %": r"Battery cost $-$40\,\%", "battery cost -60 %": r"Battery cost $-$60\,\%", "battery gives full power at 59.3 Hz": r"Battery at full power at \qty{59.3}{\hertz}",
           "battery cost -60 % and full power at 59.3 Hz": r"Both, with battery cost $-$60\,\%", "campus 150 MW": r"Campus \qty{150}{\mega\watt}", "campus 450 MW": r"Campus \qty{450}{\mega\watt}",
           "renewables -25 %": r"Solar and wind output $-$25\,\%", "renewables +25 %": r"Solar and wind output $+$25\,\%", "reserve margin +10 %": r"Reserve factor $+$10\,\%", "reserve margin -10 %": r"Reserve factor $-$10\,\%",
           "governors on 30 % of thermal plants": r"Governors on 30\,\% of thermal capacity", "governors on 60 % of thermal plants": r"Governors on 60\,\% of thermal capacity", "reserve offered at 5 USD/MWh": r"Reserve priced at \qty{5}{USD\per\mega\watt\hour}",
           "no-load fuel -50 %": r"No-load fuel $-$50\,\%", "no reserve rule": r"No reserve rule", "no line limits": r"No line limits", "line limits after a whole plant loss": r"Line limits after a whole plant loss"}
    if {x[2:].split("|")[0] for x in q.tag} != set(lab): raise ValueError("the list of reserve sensitivities changed")
    T["reservesensitivity"] = [row("Base assumptions", z(f.bess_mw, 0), z(f.bess_mwh, 0), len(ups), z(f.net_cost), z(f.net_overload))] + [row(lab[r.tag[2:].split("|")[0]], z(r.bess_mw, 0), z(r.bess_mwh, 0), int(r.n_upgrades), z(r.net_cost), z(r.net_overload)) for r in q.itertuples()]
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
    f = csv("standby_options/failure_to_start.csv"); f = f[(f.option == "4x10") & (f.outage == "two trains lost")].sort_values("failure_to_start")
    if f.failure_to_start.tolist() != [0.0013, 0.0066, 0.0165]: raise ValueError("the failure rates changed: rewrite the limits of the standby design")
    for k, v in zip(("Low", "Mid", "High"), f.unserved_equal_share): put(f"SbStart{k}", 100 * v, 1)
    put("SbSplitLow", 100 * f.unserved_any_split.iloc[0], 2); put("SbSplitHigh", 100 * f.unserved_any_split.iloc[-1], 1)
    six = t.loc["6x5"]; put("SbSixDetail", int(70 - six.detailed_categories))
    # generator price at which the new layout costs as much as the old one, all other prices in the middle
    k = csv("standby_options/cost_items.csv"); g = k.item == "generator, USD/kW"; d = lambda n: k[(k.option == n) & ~g].middle.sum(); kw = lambda n: k[(k.option == n) & g].amount.iloc[0]
    put("SbBreakEven", round((d("3x11") - d("4x10")) / (kw("4x10") - kw("3x11")), -1), 0)
    k = csv("standby_options/revised_outage_summary.csv").set_index("kind"); put("SbTransfer", int(k.loc["main + train"].coordinated)); put("SbTransferAll", int(k.loc["main + train"].cases)); put("SbTransferMain", k.loc["main + train"].main_pct, 1); put("SbTwoMain", WORDS[int(k.loc["main + main"].blocks_on_generators)])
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
    put("EcNet", s["plan_f"]["net_musd_yr"], 2)
    gaps = csv("reserve/alternatives.csv"); final_f = gaps[(gaps.tag == "F") & (gaps.load_poi == 1502) & (gaps.re_poi == 311)]; put("EcNetLo", s["plan_f"]["net_musd_yr"] - final_f.bound_gap_usd.iloc[0] / 1e6, 1); put("EcNetHi", s["plan_f"]["net_musd_yr"] + gaps[gaps.tag == "reference"].bound_gap_usd.iloc[0] / 1e6, 1); put("EcCampusOnly", s["campus_only"]["net_musd_yr"], 2); put("EcPlantYear", p["capital_musd_yr"], 2); put("EcPlantOm", p["om_musd_yr"], 2)
    put("EcPlantAll", p["capital_musd_yr"] + p["om_musd_yr"], 1); put("EcAll", s["with_plants_and_om_musd_yr"], 1); put("EcAllEia", s["with_plants_eia_musd_yr"], 1); put("EcNoOm", s["with_plants_musd_yr"], 2)
    put("EcSaving", s["saving_by_plants_musd_yr"], 1); put("EcBreakEven", round(s["breakeven_usd_per_kw"], -1), 0); put("EcSecurity", s["frequency_security_musd_yr"], 0)
    put("EcSupport", s["support"]["annual_musd"], 1); put("EcSupportCapital", s["support"]["capital_musd"], 0); put("EcMargin", s["rating_margin"]["annual_musd"], 1); put("EcMarginCapital", s["rating_margin"]["capital_musd"], 0)
    b = s["standby"]; put("EcStandbyLow", b["capital_musd"][0], 0); put("EcStandbyCapital", b["capital_musd"][1], 0); put("EcStandbyHigh", b["capital_musd"][2], 0); put("EcStandbyYear", b["annual_musd"][1], 0)
    put("EcStandbyBefore", b["before_capital_musd"][1], 0); put("EcLosses", s["campus_losses"]["losses_musd_yr"], 2); put("EcSupplyPrice", s["campus_supply_usd_per_mwh"], 1); put("EcSecondSite", s["second_site"]["above_musd_yr"], 2)
    q = csv("reserve/sensitivity.csv").set_index("tag").net_cost; n = q["S:no line limits|F"]; put("EcNoLimits", n, 1); put("EcCongestion", n - s["plan_f"]["net_musd_yr"], 1)
    w = s["weather"]; put("EcAllWeatherLo", w["with_plants_and_om_musd_yr"][0], 0); put("EcAllWeatherHi", w["with_plants_and_om_musd_yr"][1], 0); put("EcBreakEvenLo", round(w["breakeven_usd_per_kw"][0], -1), 0); put("EcBreakEvenHi", round(w["breakeven_usd_per_kw"][1], -1), 0)
    put("EcBaseCapital", s["baseline_uprates"]["capital_musd"], 0); put("EcBase", s["baseline_uprates"]["annual_musd"], 1); put("EcBaseCount", len(js("optimize/baseline_plan.json")["upgrades"]))
    small = ["capital cost of wires +50 %", "capital cost of wires -30 %", "discount rate 6 %", "discount rate 10 %", "reserve margin +10 %", "reserve margin -10 %", "governors on 30 % of thermal plants", "governors on 60 % of thermal plants"]
    put("EcSmall", max(abs(q[f"S:{k}|F"] - s["plan_f"]["net_musd_yr"]) for k in small), 1)
    y = csv("reserve/weather.csv").pivot(index="year", columns="re_poi", values="re_gwh"); y = y[311] - y[111]; put("EcYieldLo", round(y.min(), -1), 0); put("EcYieldHi", round(y.max(), -1), 0)
    name = {"fuel and generator commitment against the grid without the project": "Fuel and generator commitment, Plan F", "line and transformer uprates against the grid without the project": "Uprates of Plan F",
            "uprates the grid needs before any project": "Uprates of the published grid", "further uprates without the project, before the reserve rule": "Further uprates without the project", "battery": "Battery", "voltage support and common uprates, with or without the project": "Voltage support and common uprates", "primary reserve for the largest single loss, with or without the project": "Primary reserve",
            "ratings that keep every branch below 95 % after an outage, with or without the project": r"Ratings for a \qty{5}{\percent} margin", "capital of the solar and wind plants": "Capital", "fixed operation and maintenance": "Maintenance",
            "standby sets, UPS, distribution: capital and upkeep": "Standby supply and distribution", "losses inside the campus": "Losses inside the campus"}
    if set(c.item) != set(name): raise ValueError("the list of cost items changed")
    new = {t for t in name.values() if t.startswith(("Ratings for", "Primary reserve", "Maintenance", "Losses inside"))}
    if c[c.item.map(name).isin(new)].original_musd_yr.any(): raise ValueError("an item marked as not counted has a cost in the first study")
    put("EcShared", s["support"]["annual_musd"] + s["rating_margin"]["annual_musd"], 1); put("EcSharedAll", c[c.level == "shared grid measures"].revised_musd_yr.sum(), 0)
    out = []
    for level, g in c.groupby("level", sort=False):
        out.append(rf"\multicolumn{{5}}{{@{{}}l}}{{\textit{{{level[0].upper() + level[1:]}}}}}\\")
        out += [row(r"\quad " + name[r.item], "{--}" if name[r.item] in new else z(r.original_musd_yr), z(r.revised_musd_yr), z(r.revised_capital_musd, 0), {"calculated": "calculated", "estimated unit costs": "unit costs", "published average, 2022 USD": "published", "mostly assumed unit costs": "assumed"}[r.status]) for r in g.itertuples()]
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
    # compared settings: network simulation of three faults and the circuit of both plants with the retuned current loop
    d, c, s, first = csv("integrated/fault_candidates.csv"), csv("integrated/fault_circuit.csv"), js("integrated/severe_fault.json"), js("fault_study/selection.json")
    new, old, sel = c[c.current_loop == "retuned"], c[c.current_loop == "original"], s["selected"]
    if (sel, s["on_original_schedule"], first["selected"]) != ("once_1ms", "once", "once"): raise ValueError("another fault control was selected: rewrite the fault chapter")
    if old.circuit_ok.any(): raise ValueError("a setting passes with the first current loop: rewrite the fault chapter")
    ms = lambda t, x: rf"{t}, \qty{{{x}}}{{\milli\second}}"
    lab = {"improved": "Original settings", "quick": ms("Fast path", 2), "quick_1ms": ms("Fast path", 1), "once": ms("Single withdrawal", 2), "once_1ms": ms("Single withdrawal", 1) + " (selected)",
           "quick_over": ms("Fast path", 2) + ", overvoltage response", "once_over": ms("Single withdrawal", 2) + ", overvoltage response", "quick_k1": ms("Fast path", 2) + ", half the gain", "quick_k1_1ms": ms("Fast path", 1) + ", half the gain",
           "once_k1": ms("Single withdrawal", 2) + ", half the gain", "quick_k1_over": "Fast path, half the gain, overvoltage response"}
    if set(d.name) != set(lab): raise ValueError("the list of fault controls changed")
    T["faultcontrols"], ok = [], []
    for n, t in lab.items():
        g, e = d[d.name == n], new[new.name == n]; good = bool(g.accepted.all() and e.circuit_ok.all()); ok += [n] * good
        T["faultcontrols"].append(row(t, int(g.changes.iloc[0]), f"{g.v_poi_peak.max():.3f}", z(one(old, name=n).mode_damping_weaker_pct, 1), z(e.mode_damping_weaker_pct.min(), 1), f"{e.emt_ring_50ms_pu.max():.3f}", tick(good)))
    if set(ok) != set(s["accepted"]): raise ValueError(f"settings that pass both solutions: {ok}")
    r = lambda n, k="original": one(d, name=n, fault=k)
    put("SfNetworkPass", WORDS[len(ok)].capitalize()); put("SfControls", len(lab)); put("SfControlWord", WORDS[len(lab)]); put("SfTie", abs(r("quick_1ms").v_poi_peak - r(sel).v_poi_peak), 4)
    for k, n in (("Old", "improved"), ("New", sel), ("Fast", "quick_1ms"), ("Slow", "quick")):
        put(f"SfPeak{k}", r(n).v_poi_peak, 3); put(f"SfTerm{k}", r(n).v_re_peak, 3)
    g = d[d.name == sel]; top = g.v_poi_peak.max(); put("SfPeakMax", top, 3); put("SfSpare", 1.2 - top, 3); put("SfRestore", 1000 * g.p_restore_s.max(), 0); put("SfFreq", g.f_nadir.min(), 2); put("SfFaultV", r(sel).v_poi_fault, 4)
    w = {n: dict(np.load(R / f"integrated/waves/fault__{n}.npz")) for n in ("improved", sel)}; put("SfQOld", round(w["improved"]["q_re"].max(), -1), 0); put("SfQNew", w[sel]["q_re"][w[sel]["t"] > 1.083].max(), 0)
    # current loop: one plant hides the interaction, two plants show it
    l, h = csv("integrated/fault_current_loop.csv"), csv("integrated/fault_strength.csv"); at = lambda n, k, u, y: one(h, name=n, plants=k, current_loop=u, network_impedance=y).mode_damping_pct
    first_loop, best = one(l, current_loop_hz=300.0, feed_forward_hz=400.0), l[l.selected].iloc[0]
    put("SfLoops", len(l)); put("SfLoopOld", first_loop.current_loop_hz, 0); put("SfForwardOld", first_loop.feed_forward_hz, 0); put("SfLoopNew", best.current_loop_hz, 0); put("SfForwardNew", best.feed_forward_hz, 0)
    from ..stability.rms_solver import REGC          # the settings of the selected control, as the solver uses them
    q = {**REGC, **js("integrated/severe_fault.json")["settings"]}
    if q["quick"] != 2: raise ValueError("the selected control is no longer the single withdrawal: rewrite its description")
    put("SfSetRise", q["vrise"], 1); put("SfSetWindow", q["twin"] * 1e3, 0); put("SfSetFilter", q["thv"] * 1e3, 0)
    if (s["current_loop"]["wc"], s["current_loop"]["ff"]) != (best.current_loop_hz, best.feed_forward_hz): raise ValueError("the circuit uses another current loop than the table")
    put("SfDampOne", at(sel, 1, "original", 1.0), 1); put("SfDampOneWeak", at(sel, 1, "original", 1.5), 1); put("SfDampTwo", first_loop["damping_pct_1"], 1); put("SfDampTwoWeak", first_loop["damping_pct_1.5"], 1); put("SfDampTwoHz", first_loop["mode_hz_1"], 0)
    put("SfDampNew", best["damping_pct_1"], 1); put("SfDampNewTwo", best["damping_pct_2"], 1); put("SfDampFast", one(old, name="quick_1ms").mode_damping_pct, 0); put("SfRingHz", one(old, name="quick_1ms").mode_hz, 0); put("SfDampFastTwo", at("quick_1ms", 2, "retuned", 2.0), 1)
    put("SfFirstLoopStudy", first["current_loop"]["wc"], 0)
    g = h[(h.name == sel) & (h.plants == 2) & (h.current_loop == "retuned") & (h.network_impedance >= 1.75)].sort_values("network_impedance"); x = np.interp(-5, -g.mode_damping_pct, g.network_impedance)
    put("SfLimitZ", x, 1); put("SfLimitScr", np.interp(x, g.network_impedance, g.short_circuit_ratio_both), 1); put("SfScr", one(h, name=sel, plants=2, current_loop="retuned", network_impedance=1.0).short_circuit_ratio_both, 1)
    v = csv("emt/fault_plant/comparison.csv"); put("SfRingNew", v[v.case.isin(["selected", "selected_160"])].ring_50ms_pu.max(), 3); put("SfRingFirst", v[v.case == "selected_first_loop"].ring_50ms_pu.min(), 2); put("SfRingWeak", v[v.case == "selected_weaker"].ring_50ms_pu.max(), 3)
    u = s["circuit_criteria"]; put("SfRingLimit", u["ring_pu"], 2); put("SfDampLimit", u["damping_pct"], 0); put("SfWeaker", u["weaker"], 1)
    # changed conditions around the selected setting
    a = csv("integrated/severe_fault.csv"); names = {"system peak": "System peak", "with the optional battery": "With the optional battery", "original schedule with battery": "First schedule, with the battery", "original schedule without battery": "First schedule, without the battery",
        "every plant on the new model": "New converter model at every plant", "new STATCOMs on the generic model": "New STATCOMs on the generic model", "half the time step": "Half the time step", "rise 0.1 pu": r"Withdrawal after a rise of \qty{0.1}{\pu}", "rise 0.2 pu": r"Withdrawal after a rise of \qty{0.2}{\pu}",
        "rise 0.4 pu": r"Withdrawal after a rise of \qty{0.4}{\pu}", "window 5 ms": r"Fast window of \qty{5}{\milli\second}", "window 20 ms": r"Fast window of \qty{20}{\milli\second}", "short filter 2 ms": r"Short filter of \qty{2}{\milli\second}", "short filter 3 ms": r"Short filter of \qty{3}{\milli\second}",
        "current loop 2 ms": r"Current-loop lag of \qty{2}{\milli\second}", "phase-locked loop 20 Hz": r"Phase-locked loop of \qty{20}{\hertz}", "fault at the campus": "Fault at the campus, high renewables", "fault at the campus, system peak": "Fault at the campus, system peak", "selected control at the project only": "Selected control at the project plant only"}
    if set(a.case) != set(names) | {"original converter model"}: raise ValueError("the list of fault checks changed")
    a = a.set_index("case"); why = {"poi_overvoltage": "overvoltage", "terminal_overvoltage": "terminal overvoltage", "final_state": "final frequency"}
    T["faultchecks"] = [row(t, f"{a.loc[k].v_poi_peak:.3f}", f"{1000 * a.loc[k].p_restore_s:.0f}", f"{a.loc[k].f_nadir:.2f}", "Pass" if a.loc[k].accepted else "Fail (" + why[a.loc[k].failed.split(",")[0].strip()] + ")") for k, t in names.items()]
    failed = [k for k in names if not a.loc[k].accepted]
    if failed != ["rise 0.1 pu", "selected control at the project only"]: raise ValueError(f"other checks fail now: {failed}")
    put("SfChecks", len(names)); put("SfChecksPass", len(names) - len(failed)); put("SfOtherMax", r(sel).v_ehv_max_post, 2); put("SfAllNew", a.loc["every plant on the new model"].v_ehv_max_post, 2); put("SfFirstModel", a.loc["original converter model"].v_poi_peak, 3)
    put("SfNoSupport", csv("fault_study/mitigations.csv").set_index("case").v_poi_peak["k0"], 3)
    put("SfCampusEnd", a.loc["fault at the campus"].f_end, 3); put("SfProjectOnly", a.loc["selected control at the project only"].v_poi_peak, 3); put("SfRiseLow", a.loc["rise 0.1 pu"].v_poi_peak, 3); put("SfGeneric", a.loc["new STATCOMs on the generic model"].v_poi_peak, 3)
    on = a[(a.disturbance == "severe fault") & (a.converters == sel)]; put("SfOwnRise", max(on.own_rise_re.max(), on.own_rise_315.max()), 2)
    x = csv("integrated/fault_current_lag.csv"); y = lambda n, k: one(x, name=n, current_lag_ms=k)
    if [k for k in x.current_lag_ms.unique() if y("improved", k).accepted] != [10.0] or not x[x.name == sel].accepted.all(): raise ValueError("the influence of the current-loop lag changed")
    put("SfLagOld", y("improved", 10.0).v_poi_peak, 2); put("SfLagOldFive", y("improved", 5.0).v_poi_peak, 2)
    from ..stability.reserve_check import support
    put("SfStatcoms", len(support())); put("SfStatcomMvar", sum(support().values()), 0)
    m = csv("fault_study/mitigations.csv").set_index("case"); put("SfCases", len(m)); put("SfFirstCurrent", m.loc["original_coordinated"].i_bess_peak, 2); put("SfFirstPeakRaised", m.loc["original_coordinated"].v_poi_peak, 3)
    x = csv("fault_study/sensitivity.csv")
    if set(x.case) != {first["selected"]}: raise ValueError("the sensitivity runs belong to another control")
    x = x[~x.change.str.startswith(("Imax", "battery Imax", "project plant only"))]; bad = x[~x.accepted]
    if list(bad.change) != ["withdrawal filter 8 ms"]: raise ValueError("other constants fail now: revise the chapter")
    put("SfConstants", len(x)); put("SfConstantsPass", int(x.accepted.sum())); put("SfConstantsMax", x[x.accepted].v_poi_peak.max(), 2); put("SfFilterSlow", bad.v_poi_peak.iloc[0], 3)
    y = csv("fault_study/solver_validation.csv"); put("SfValid", len(y)); put("SfValidHz", y.hz_largest_error.max(), 4); put("SfValidV", y.v_poi_largest_error.max(), 4)


def duty():
    """Currents and voltages that the equipment carries in the severe fault, and the same circuit in PSCAD and MATLAB."""
    a = csv("integrated/severe_fault.csv").set_index("case"); b, o = a.loc["with the optional battery"], one(csv("integrated/fault_candidates.csv"), name=js("integrated/severe_fault.json")["selected"], fault="original")
    ka = lambda mva, pu: mva / 34.5 / math.sqrt(3) * pu
    put("DuDemandPlant", o.demand_re_peak, 1); put("DuDemandBattery", b.demand_bess_peak, 1); put("DuTimePlant", 1000 * o.saturated_re_s, 0); put("DuTimeBattery", 1000 * b.saturated_bess_s, 0)
    ms = lambda x: f"{1000 * x:.0f}"
    T["duty"] = [row("Current requested by the control (pu)", f"{o.demand_re_peak:.2f}", f"{b.demand_bess_peak:.2f}"), row("Current after the limiter (pu)", f"{o.i_re_peak:.2f}", f"{b.i_bess_peak:.2f}"), row("Same current (kA)", f"{ka(880, o.i_re_peak):.1f}", f"{ka(220, b.i_bess_peak):.1f}"),
                 row("Time at the limit (ms)", ms(o.saturated_re_s), ms(b.saturated_bess_s)), row("Plant transformer (pu of its rating)", f"{o.i_gsu_re_peak:.2f}", f"{b.i_gsu_bess_peak:.2f}"), row("Terminal voltage after clearing (pu)", f"{o.v_re_peak:.2f}", f"{b.v_bess_peak:.2f}"),
                 row(r"Time above \qty{1.2}{\pu} (ms)", ms(o.v_re_above_1p2_s), ms(b.v_bess_above_1p2_s))]
    d = csv("emt/fault_plant/comparison.csv"); lab = {"improved": "Original, first loop", "selected": "Selected, retuned loop", "selected_160": r"\quad \qty{160}{\milli\second} fault", "selected_weaker": r"\quad weaker network", "selected_first_loop": "Selected, first loop, weaker network"}
    if set(d.case) != set(lab) | {"selected_half_step"}: raise ValueError("the list of circuit cases changed")
    g = lambda c, k: [f"{one(d, case=c, program=p)[k]:.3f}" for p in ("python", "matlab", "pscad")]
    T["dutyprograms"] = [row(t, *g(c, "v_peak"), *g(c, "ring_50ms_pu"), *(f"{float(x):.2f}" for x in g(c, "i_peak"))) for c, t in lab.items()]
    if not d.settled.all(): raise ValueError("a circuit run does not settle")
    n = d[d.program != "python"]; ref = d[d.program == "python"].set_index("case"); base_ = n.case.str.replace("_half_step", "")
    gap = lambda k: np.abs(n[k].to_numpy() - ref.loc[base_, k].to_numpy())
    put("DuProgramDV", gap("v_peak").max(), 3); put("DuProgramDI", gap("i_peak").max(), 2); put("DuRuns", len(d)); q = d[d.case.str.startswith("selected") & (d.case != "selected_first_loop")]
    put("DuInstantI", q.i_peak.max(), 2); put("DuInstantV", d.v_peak_instant.max(), 2); put("DuInstantVNew", q.v_peak_instant.max(), 2); put("DuOver", 100 * (q.i_peak.max() / 1.3 - 1), 0)
    l = csv("integrated/fault_current_loop.csv"); put("DuLoopOld", one(l, current_loop_hz=300.0, feed_forward_hz=400.0).peak_current_pu, 2); put("DuLoopNew", l[l.selected].peak_current_pu.iloc[0], 2)
    h = one(d, case="selected_half_step"); put("DuHalf", abs(h.v_peak - one(d, case="selected", program="pscad").v_peak), 4)


def integrated():
    """All improvements in one model."""
    s, f = csv("integrated/security.csv"), csv("integrated/security_before_margin.csv"); g = lambda d, k, c: one(d, block=k, case=c)
    if s.n0.sum() + s.n1.sum() + s.unsolved.sum(): raise ValueError("the final configuration has violations")
    T["insecurity"] = [row(SNAP[k], *(f"{g(d, k, c).n1_loading_pct:.1f}" for c in ("reference", "F") for d in (f, s)), f"{g(s, k, 'F').n1_vmin:.3f}", f"{g(s, k, 'F').n1_vmax:.3f}") for k in (PEAK, EVE, HIGH, LIGHT)]
    put("InCases", int(s.outages.sum())); put("InLoadMax", s.n1_loading_pct.max(), 1); put("InFirstMax", f.n1_loading_pct.max(), 1); put("InFirstViol", int(f[f.case == "F"].n1.sum())); put("InFirstViolRef", int(f[f.case == "reference"].n1.sum())); put("InVmin", s.n1_vmin.min(), 3); put("InVmax", s.n1_vmax.max(), 3)
    put("InIsolated", WORDS[int(s.isolated_load_cases.max())].capitalize()); put("InIsolatedMw", s.max_isolated_load_mw.max(), 0)
    put("InIslanded", int(s.islanded.sum())); put("InCurrentMax", s.n1_current_pct.max(), 1); put("InVminAt", SNAP[s.loc[s.n1_vmin.idxmin()].block]); put("InVminGap", s.n1_vmin.min() - 0.9, 4)
    # the finished design in the 20 blocks that were not used to design it
    o = csv("integrated/other_blocks.csv")
    if o.n0.sum() + o.n1.sum() + o.unsolved.sum(): raise ValueError("an outage in another block breaks a limit: rewrite the paragraph")
    put("InOtherBlocks", o.block.nunique()); put("InOtherCases", int(o.outages.sum())); put("InOtherLoad", o.n1_loading_pct.max(), 1); put("InOtherVmin", o.n1_vmin.min(), 3); put("InOtherVmax", o.n1_vmax.max(), 3); put("InAllCases", int(o.outages.sum() + s.outages.sum()))
    put("InAllVmin", min(o.n1_vmin.min(), s.n1_vmin.min()), 3); put("InAllVmax", max(o.n1_vmax.max(), s.n1_vmax.max()), 3)
    w = csv("integrated/other_blocks_near_limit.csv"); b = w[w.violations_before_switching > 0]; moved = [json.loads(x) for x in w.banks_mvar.dropna()]
    if (b.violations.map(len) > 2).any() or b.banks_mvar.isna().any(): raise ValueError("a violation stays or was solved without a bank: rewrite the paragraph")
    put("InOtherOut", len(b)); put("InOtherLines", b.outage.nunique()); put("InOtherBanks", len({k for x in moved for k in x})); one_bank = sum(len(x) == 1 for x in moved); put("InOtherOne", "all" if one_bank == len(moved) else one_bank)
    put("InOtherLow", b.first_vmin.min(), 2); put("InOtherHigh", b.first_vmax.max(), 2)
    u = csv("integrated/margin_uprates.csv"); put("InUpratesPoints", int((u.found == "design points").sum())); put("InUpratesOther", WORDS[int((u.found == "other blocks").sum())]); put("InOtherLoadBefore", o.loading_before_added_uprates_pct.max(), 1)
    put("InAllLoad", max(o.n1_loading_pct.max(), s.n1_loading_pct.max()), 1); put("InOtherAmps", o.n1_current_pct.max(), 1)
    if (w.max_loading_pct > 95.0).any(): raise ValueError("a branch stays above the target")
    # why the support for the peak hours stays in service, and the bank that then has to open
    from ..steady_state.peak_support import EXTRA
    v = csv("integrated/low_load_voltage.csv"); off, on, end = (v[v.support == k] for k in ("peak devices off", "all devices on", "all devices on, bank at Alice switched"))
    if end.violations.sum() or not on.violations.sum(): raise ValueError("the voltage at low load changed: rewrite the paragraph")
    put("InLowDevices", sum(EXTRA.values()), 0); put("InLowOutages", WORDS[off[off.violations > 0].outage.nunique()]); put("InLowMin", off.min_voltage.min(), 3); put("InLowMax", off.max_voltage.max(), 3); put("InAliceV", on.max_voltage.max(), 3); put("InAliceBank", end.bank_opened_mvar.max(), 0)
    u = csv("integrated/margin_uprates.csv"); put("InUprates", len(u)); put("InMarginAbove", int(f[f.case == "F"].above_margin.max()))
    q = csv("integrated/swing_response.csv").groupby(["block", "stabilizers"]).tie_mw_per_mw.max(); put("InTieHigh", q[(HIGH, "none")], 1); put("InTiePeak", q[(PEAK, "none")], 1); put("InTieFix", q.xs("200 MVA and above", level=1).max(), 2)
    v0 = [csv(f"{k}/outages.csv") for k in ("voltage_support", "peak_support")]; put("InFirstLoadF", max(x[x.case == "F"].max_loading_pct.max() for x in v0), 3)
    if round(max(x.max_loading_pct.max() for x in v0), 3) != 99.994: raise ValueError("the highest loading of the first design is no longer 99.994 %")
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
    last = []
    for b in (PEAK, HIGH):
        with np.load(R / "integrated" / "waves" / f"{b.replace(',', '').replace(' ', '_')}__project__final__renewable_plant_trip.npz") as z:
            last.append(np.ptp(z["f"][z["t"] > z["t"][-1] - 10]))
    put("InTripT", x(PEAK, "renewable plant trip").t_end, 0); put("InTripDrift", np.ceil(max(last) * 1e4) / 1e4, 4)


def converter_base():
    """Dynamic runs of the final design as made and with all converter settings on the rating of their own plant."""
    t = csv("integrated/converter_base.csv"); a = csv("fault_study/base_audit.csv")
    v = lambda run, q, *words: (lambda x: x[x.case.map(lambda s: all(w in s for w in words))].iloc[0])(t[(t.run == run) & (t.quantity == q)])
    rows = []
    for text, k, d in (("Loss of a unit at Wadsworth, lowest frequency (Hz)", v("plant_losses", "nadir_hz", "WADSWORTH"), 3), ("Loss of the Brownsville plant, lowest frequency (Hz)", v("plant_losses", "nadir_hz", "BROWNSVILLE"), 3),
                       ("Fault at the campus, final frequency at high renewables (Hz)", v("events", "f_end", HIGH, "fault at campus"), 3), ("Loss of the campus, final frequency at high renewables (Hz)", v("events", "f_end", HIGH, "load rejection"), 3)):
        rows.append(row(text, f"{k.as_run:.{d}f}", f"{k.converted:.{d}f}"))
    r = t[(t.run == "ride_through") & t.finished]
    for text, q, d in (("Loss of large loads, highest frequency (Hz)", "f_peak", 3), ("Loss of large loads, highest grid voltage (pu)", "v_grid_peak", 3)):
        rows.append(row(text, f"{r[r.quantity == q].as_run.max():.{d}f}", f"{r[r.quantity == q].converted.max():.{d}f}"))
    T["converterbase"] = rows
    runs = t.drop_duplicates(["run", "case"]); stop = runs[~runs.finished]
    if len(stop) != 1 or "fault at renewable POI" not in stop.case.iloc[0] or HIGH not in stop.case.iloc[0]: raise ValueError(f"other runs stopped than the report says: {stop.case.tolist()}")
    ok = t[t.finished]
    put("CbRuns", len(runs)); put("CbFinished", int(runs.finished.sum())); put("CbLow", ok[ok.quantity == "nadir_hz"].converted.min(), 2); put("CbRideV", r[r.quantity == "v_grid_peak"].converted.max(), 3)
    if ok[ok.quantity == "nadir_hz"].converted.min() < 59.3 or r[r.quantity == "v_grid_peak"].converted.max() > 1.10: raise ValueError("a limit is missed with the converted settings: rewrite the section")
    put("CbRating", 880); put("CbGain", 2.0 * 100 / 880, 2)


def commercial():
    """Commercial programs on the final configuration."""
    a, b, n = csv("pf/final/comparison_loadflow_n1.csv"), csv("psse/final/comparison_grid.csv"), csv("pf/final/comparison_faults.csv")
    if (a.outages_solved_pf != a.outages).any(): raise ValueError("PowerFactory left an outage unsolved")
    et, pc, mf = js("etap/revised/summary.json"), js("pf/campus_revised/summary.json"), js("reserve_check/matlab/summary.json"); put("CvMatlabDf", f"{mf['max_wave_difference_hz']:.1e}".replace("e-0", "e-")); emt = csv("emt/fault_plant/comparison.csv")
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
        row("MATLAB", rf"Loss of a plant, {mf['events']} events", "Frequency", su(mf["max_wave_difference_hz"]) + r"\,Hz"), row("", "Severe fault circuit, both plants", "Voltage, one cycle", f"{gap('matlab', 'v_peak'):.3f}" + r"\,pu"), r"\addlinespace",
        row("PSCAD", "Severe fault circuit, both plants", "Voltage, one cycle", f"{gap('pscad', 'v_peak'):.3f}" + r"\,pu"), row("", "", "Reactive power", f"{gap('pscad', 'q_end'):.4f}" + r"\,pu at the end")]
    put("CvOutages", int(a.outages.sum())); put("CvDV", sci(a.max_dv_pu.max())); put("CvSlgMax", slg.max_pct.max(), 1); put("CvSlgMed", slg.median_pct.max(), 2); put("CvPsseBuses", int(b.buses.max())); put("CvPsseSolved", int(b.solved_psse.sum())); put("CvPsseOut", int(b.outages.sum())); put("CvPsseDV", sci(max(b.max_dv_pu.max(), b.n1_max_dv_pu.max())))
    # the same outage in PowerFactory and in the outage screen
    from ..crosscheck.final_check import SEVERE; from ..crosscheck.pf_plan import SLUG
    worst = a.set_index("hour").n1_worst_loading_pct; k = worst.idxmax(); q = csv(f"pf/final/{SLUG[k]}_n1_pf.csv"); q = q.loc[q.max_loading.idxmax()]; h = one(csv("integrated/outages.csv"), block=k, case="F", outage=int(q.k))
    put("CvPfWorst", q.max_loading, 1); put("CvHereWorst", h.max_loading_pct, 1); put("CvPfWorstAt", SNAP[k].lower()); put("CvPerPoint", int(a.outages.max())); put("CvSevere", SEVERE)
    gc = csv("pf/final/ground_fault_cause.csv"); put("CvSlgFixed", gc[gc.magnetizing_times_leakage > 0].max_pct.max(), 2)
    cf = csv("pf/campus_revised/comparison_faults.csv"); put("CvCampusFault", cf.difference_pct.max(), 1); put("CvCampusFaultMotor", (100 * (cf.pf_ka / cf.pandapower_ka - 1).abs()).max(), 1)
    put("CvLimitI", gap("pscad", "i_peak"), 2)
    br = csv("standby_options/revised_faults.csv").set_index(["case", "bus"]).breaker_ka; j = cf[cf.case == "maximum"]; put("CvBreaker", max(100 * r.pf_ka / br[r.case, r.bus] for r in j.itertuples()), 0); put("CvEtapBuses", et["buses"]); put("CvStates", pc["states"])
    st = csv("pf/campus_revised/states_python.csv").out; singles = int((~st.str.contains("+", regex=False) & (st != "none")).sum()); put("CvSingles", singles); put("CvPairs", int(st.str.contains("+", regex=False).sum())); put("CvPairsAll", math.comb(singles, 2))
    p = csv("pf/final/poi_faults.csv"); v = lambda bus, conv: p[(p.bus == bus) & (p.converters == conv)].iloc[0]; put("CvPoiCampus", v(7095, True).k3_pf_ka, 1); put("CvPoiPlant", v(3088, True).k3_pf_ka, 1); put("CvPoiPlantNo", v(3088, False).k3_pf_ka, 1)


def requirements(add):
    """Rows of the traceability matrix for the final design."""
    ok = lambda x: "pass" if x else "fail"; US, P = "US", "Project criterion"
    c, s = csv("reserve_check/trips.csv"), js("integrated/severe_fault.json"); a = csv("integrated/fault_candidates.csv"); a = a[a.name == s["selected"]]
    add(US, "Final design", "Frequency at least 59.3 Hz after the loss of any single plant", P, "FIN-RES", f"{int(c.above_limit.sum())}/{len(c)} runs above the limit, lowest {c.nadir_hz.min():.2f} Hz", ok(c.above_limit.all()), "results/reserve_check/trips.csv")
    n = csv("reserve/station.csv"); h = csv("reserve/alternatives.csv"); h = h[h.tag != "unsecured"]
    add(US, "Final design", "Frequency at least 59.3 Hz after the loss of both units of the largest nuclear station", "Extreme event, BAL-003 loss", "FIN-STATION", f"{n.loss_mw.iloc[0]:,.0f} MW lost, lowest {h.station_lowest_hz.min():.1f} Hz", ok(n.covered.any()), "results/reserve/station.csv", "Responsive load or storage is needed, the generators have too little free capacity")
    u = h[h.unit_cases.notna()]
    add(US, "Final design", "Reserve reaches the load without overload after the loss of any single unit", P, "FIN-DELIV", f"{int(u.unit_cases.sum()):,} cases, highest loading {u.unit_worst_pct.max():.0f} %", ok(not u.unit_lines_over.sum()), "results/reserve/alternatives.csv", "Loss of a whole plant can overload lines and is reported, not constrained")
    add(US, "Final design", "Severe fault: voltage at the connection at most 1.20 pu, power back within 1 s", "PRC-029-2", "FIN-FAULT", f"highest {a.v_poi_peak.max():.3f} pu, power back in {1000 * a.p_restore_s.max():.0f} ms, three faults", ok(a.accepted.all()), "results/integrated/fault_candidates.csv", "Repeat with the validated model of the supplier")
    e = csv("integrated/fault_circuit.csv"); e = e[(e.name == s["selected"]) & (e.current_loop == "retuned")]
    add(US, "Final design", "Severe fault: no lasting fast oscillation in the circuit model", P, "FIN-FAST", f"{e.emt_ring_50ms_pu.max():.3f} pu left after 50 ms, damping {e.mode_damping_weaker_pct.min():.1f} % on the weaker network", ok(e.circuit_ok.all()), "results/integrated/fault_circuit.csv")
    v = csv("integrated/severe_fault.csv").set_index("case").loc["fault at the campus"]
    add(US, "Final design", "Frequency back within 0.02 Hz after a fault at the campus, low load", P, "FIN-CAMPUS", f"{v.f_end:.3f} Hz at the end", ok(v.accepted), "results/integrated/severe_fault.csv", "Model secondary frequency control")
    g = csv("integrated/security.csv"); add(US, "Final design", "Every branch at most 95 % loaded and voltage within 0.90-1.10 pu after any outage", P, "FIN-N1", f"{int(g.outages.sum()):,} outage cases, highest loading {g.n1_loading_pct.max():.1f} %, voltage {g.n1_vmin.min():.3f}-{g.n1_vmax.max():.3f} pu", ok(not (g.n0.sum() + g.n1.sum() + g.unsolved.sum())), "results/integrated/security.csv")
    g = csv("integrated/other_blocks.csv"); add(US, "Final design", "The same limits in the 20 other blocks, with existing capacitor banks switched after an outage where needed", P, "FIN-N1-REST", f"{int(g.outages.sum()):,} outage cases, highest loading {g.n1_loading_pct.max():.1f} %, voltage {g.n1_vmin.min():.3f}-{g.n1_vmax.max():.3f} pu", ok(not (g.n0.sum() + g.n1.sum() + g.unsolved.sum())), "results/integrated/other_blocks.csv")
    r = csv("integrated/ride_through.csv"); r = r[r.load_lost_mw > 1000]; add(US, "Final design", "All large loads of the area leave: grid voltage at most 1.10 pu from 50 ms after clearing", P, "FIN-AREA", f"highest {r.v_grid_peak.max():.3f} pu, frequency up to {r.f_peak.max():.2f} Hz", ok(r.finished.all() and r.v_grid_peak.max() <= 1.10), "results/integrated/ride_through.csv")
    t = csv("integrated/converter_base.csv"); u = t.drop_duplicates(["run", "case"]); add(US, "Final design", "Critical runs repeated with every converter setting on its plant rating", P, "FIN-BASE", f"{int(u.finished.sum())}/{len(u)} runs finish, lowest frequency {t[t.finished & (t.quantity == 'nadir_hz')].converted.min():.2f} Hz", "reported", "results/integrated/converter_base.csv", "The fault that stops is studied with the current-limited model")
    d = csv("integrated/damping.csv"); d = d[d.stabilizers != "none"]; add(US, "Final design", "Damping at least 5 % (screening value)", P, "FIN-DAMP", f"lowest {d.min_damping_pct.min():.1f} % with stabilizers", ok(d.min_damping_pct.min() >= 5), "results/integrated/damping.csv")
    r = csv("standby_options/scenarios_revised.csv"); lost = int((r.conservative_failed > 0).sum())
    add(US, "Final design", "Campus supplied in every original case and every maintenance pair", P, "FIN-STANDBY", f"{len(r)} categories, {int(r.placements.sum()):,} placements, {lost} categories lose load", ok(not lost), "results/standby_options/scenarios_revised.csv", "Some triple outages and failed starts lose load")
    f = csv("pf/final/comparison_loadflow_n1.csv"); add(US, "Final design", "Final configuration solves in PowerFactory", P, "FIN-PF", f"max dV {f.max_dv_pu.max():.1e} pu; {int(f.outages_solved_pf.sum())}/{int(f.outages.sum())} outages solve", ok((f.outages_solved_pf == f.outages).all()), "results/pf/final/comparison_loadflow_n1.csv")
    k = js("etap/revised/summary.json"); add(US, "Final design", "Revised campus load flow in ETAP", P, "FIN-ETAP", f"{k['buses']} buses, max dV {k['max_voltage_difference_pu']:.1e} pu", "reported", "results/etap/revised/summary.json")
    x = csv("emt/fault_plant/comparison.csv"); w = x[(x.case == "selected") & (x.program != "python")].v_peak - one(x, case="selected", program="python").v_peak
    add(US, "Final design", "Severe fault circuit in PSCAD and MATLAB", P, "FIN-EMT", f"voltage peak of the selected control within {w.abs().max():.4f} pu of Python", "reported", "results/emt/fault_plant/comparison.csv")
    add(US, "Final design", "Annual cost by owner", P, "FIN-COST", f"USD {js('economics/summary.json')['with_plants_and_om_musd_yr']:.1f} million per year with the plants, estimated unit costs", "reported", "results/economics/summary.json")


STAGES = (reserve, standby, economics, fault, duty, integrated, converter_base, commercial)
