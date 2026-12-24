"""Numbers and tables of the report chapters on the improved design. Same rules as report_numbers, which runs these."""
from __future__ import annotations

from .report_numbers import T, csv, js, one, put, row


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


STAGES = (standby,)
