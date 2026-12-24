"""Numbers and tables of the technical report, taken only from results/.

Writes numbers.tex (one macro per quoted value) and tables/*.tex (table bodies) to docs/report/latex.
Values are written without thousands separators, because siunitx adds them.
"""
from __future__ import annotations
import json, math, re, sys
from pathlib import Path
import numpy as np
import pandas as pd
from ..core.grid import RESULTS as R, ROOT

OUT = ROOT / "docs" / "report" / "latex"
PEAK, EVE, HIGH, LIGHT = "system peak", "evening peak", "high renewables, low load", "lightest load"
SNAP = {PEAK: "System peak", EVE: "Evening peak", HIGH: "High renewables", LIGHT: "Lightest load"}
M: dict[str, str] = {}
T: dict[str, list[str]] = {}


def csv(p): return pd.read_csv(R / p)
def js(p): return json.loads((R / p).read_text(encoding="utf-8"))
def one(d, **k):
    for a, b in k.items(): d = d[d[a] == b]
    if len(d) != 1: raise ValueError(f"expected one row for {k}, found {len(d)}")
    return d.iloc[0]


def put(name, value, nd=None):
    """Store one macro. nd = decimals; None keeps text or an integer as it is."""
    if name in M: raise ValueError(f"macro {name} set twice")
    if not re.fullmatch("[A-Za-z]+", name): raise ValueError(f"macro name {name} must be letters only")
    if nd is not None:
        if not np.isfinite(value): raise ValueError(f"{name} is not finite")
        value = f"{value:.{nd}f}"
        if float(value) == 0: value = value.lstrip("-")
    M[name] = str(value)


def sci(v, nd=1):
    """1.3e-6 -> 1.3e-6 in a form siunitx reads."""
    a, b = f"{v:.{nd}e}".split("e")
    return f"{a}e{int(b)}"


def row(*c): return " & ".join(str(x) for x in c) + r" \\"
def tick(ok): return "Pass" if ok else "Fail"
WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")


def branch(label):
    """'Line 3102 ABILENE 3 0 - 3091 ABILENE 1 3 (115/115 kV, 110 MVA)' as readable text."""
    kind, a, b, k1, k2, mva = re.fullmatch(r"(Line|Transformer) \d+ ([A-Z ]+?)(?: \d+)* - \d+ ([A-Z ]+?)(?: \d+)* \((\d+)/(\d+) kV, (\d+) MVA\)", label).groups()
    a, b = a.title(), b.title(); hi, lo = max(int(k1), int(k2)), min(int(k1), int(k2))
    if kind == "Line": return rf"the \qty{{{hi}}}{{\kilo\volt}} line " + (f"within {a}" if a == b else f"from {a} to {b}") + rf" (\qty{{{mva}}}{{\mega\VA}})"
    return rf"the {hi}/{lo}\,kV transformer at {a} (\qty{{{mva}}}{{\mega\VA}})"


# ------------------------------------------------------------------ base case and method
def base():
    b, p = js("base/summary.json"), js("pf/comparison.json")
    n, v = csv("base/n1_status.csv"), csv("base/n1_violations.csv")
    put("BaseDV", sci(b["max_dv_vs_published"])); put("BaseDVpp", sci(b["pandapower"]["max_dv_pu"])); put("BaseLimitDV", b["pandapower"]["pandapower_limit_logic_dv_vs_published"], 4)
    put("BaseLoss", b["pandapower"]["losses_here_mw"], 1); put("BaseLosspp", b["pandapower"]["losses_pandapower_mw"], 1); put("BaseLoad", b["load_mw"], 0)
    put("BaseDVpf", sci(p["qlim"]["max_dv_pu"])); put("BaseDApf", sci(p["qlim"]["max_dangle_deg"]))
    put("BaseVmin", b["v_min"], 3); put("BaseVmax", b["v_max"], 3); put("BaseLd", b["max_loading_pct"], 1)
    put("NBus", b["buses"]); put("NBranch", b["branches"]); put("NGen", b["generators"])
    put("BaseViol", len(v)); put("BaseViolOut", v.outage.nunique()); put("NIsland", int((n.status == "islanded").sum()))
    put("BaseUnsolved", int((n.status == "diverged").sum()))
    bl = js("optimize/baseline_plan.json")
    put("BaselineN", len(bl["upgrades"])); put("BaselineCapex", sum(bl["upgrades"].values()) / 1e6, 0)


# ------------------------------------------------------------------ siting
def siting():
    from .figures import bus
    out = []
    for f, use, names in (("load", "Campus", (7095, 6075, 6062)), ("re", "Solar and wind", (2113, 2021, 3088))):
        d = csv(f"siting/candidates_{f}.csv").set_index("ext")
        for i, n in enumerate(names):
            r = d.loc[n]; cap = "{$\\geq$\\,\\num{2000}}" if "ceiling" in str(r.ac_limit) else f"{r.ac_hosting_mw:.0f}"
            nm = bus(r["name"])
            out.append(row(use if i == 0 else "", f"{nm} ({n})", f"{r.kv:.0f}", cap, f"{r.fault_mva / 1000:.1f}", f"{r.scr_n1:.1f}"))
        if f == "load": out.append(r"\addlinespace")
        if f == "re":
            a = d.loc[3088]; put("SiteSCR", a.scr_n1, 2); put("SiteSCRBatt", a.scr_n1 * 1000 / 200, 0); put("SiteParisSCR", d.loc[2021].scr_n1, 2)
            put("AbileneLimit", float(re.search(r"thermal ([\d.]+)", a.ac_limit).group(1)), 2); put("AbileneAC", a.ac_hosting_mw, 0)
    T["siting"] = out
    j = csv("siting/joint_region.csv"); ok = j[j.secure]
    t = ok[(ok.load_mw * 1.0 + ok.re_mw) == (ok.load_mw + ok.re_mw).max()].iloc[0]
    put("JointLoad", t.load_mw, 0); put("JointRE", t.re_mw, 0); put("JointN", len(j)); put("JointOK", int(j.secure.sum()))
    e = csv("optimize/site_equal_resource.csv")
    q = e[~e.equal_resource]; h = e[e.equal_resource]
    put("SiteGap", q.above_cheapest_musd.max(), 2); put("SiteGapEqual", h.above_cheapest_musd.max(), 2); put("SiteBestEqual", h.sort_values("cost_musd").iloc[0].re_name.split()[1].title())
    put("SiteGWh", q.re_gwh.max() - q.re_gwh.min(), 0)
    put("SiteBest", q.sort_values("cost_musd").iloc[0].re_name.split()[1].title())


# ------------------------------------------------------------------ planning
def planning():
    a = csv("optimize/alternatives.csv"); b = a.sort_values("net_cost").drop_duplicates("tag").set_index("tag"); p = js("optimize/plant_cost.json")
    names = {"A": "Campus only", "B": "Campus, solar and wind", "C": "B with a grid-following battery", "F": "Wires and battery optimized"}
    out = []
    for t, n in names.items():
        r = b.loc[t]
        if abs(r.net_overload) > 0.005: raise ValueError(f"plan {t}: the penalty differs from the reference, so the table needs its column back")
        parts = [r.net_fuel, r.net_grid + r.net_overload, r.net_bess + r.net_wear + r.net_curtail]
        if not math.isclose(sum(parts), r.net_cost, abs_tol=1e-6): raise ValueError(f"plan {t}: parts do not add up")
        z = lambda v: f"{v:.2f}" if abs(v) >= 0.005 else "0.00"
        out.append(row(t, n, f"{r.bess_mw:.0f}", *(z(v) for v in parts), z(r.net_cost)))
    T["alternatives"] = out
    f, g, c = b.loc["F"], b.loc["A"], b.loc["C"]
    put("ObjF", f.net_cost, 2); put("ObjA", g.net_cost, 2); put("ObjC", c.net_cost, 2); put("ObjB", b.loc["B"].net_cost, 2)
    put("ObjD", c.net_cost + 0.03 * c.net_bess, 2); put("FuelF", f.net_fuel, 2); put("WireF", f.net_grid, 2); put("PenF", f.net_overload, 2)
    put("DirectF", f.net_fuel + f.net_grid, 2); put("FuelSave", g.net_fuel - f.net_fuel, 2); put("BatteryAdd", c.net_cost - f.net_cost, 2)
    put("SaveF", p["saving_musd_yr"], 2); put("BreakEven", round(p["breakeven_usd_per_kw"], -1), 0); put("PlantKW", p["plant_usd_per_kw"], 0)
    put("PlantCapital", p["plant_capital_musd"], 0); put("PlantYear", p["plant_musd_yr"], 2); put("AllIn", p["net_with_plants_musd_yr"], 2)
    put("EnergyF", f.re_gwh, 0); put("SaveMWh", p["saving_usd_per_mwh"], 0); put("BatteryF", f.bess_mw, 0)
    if not a.converged.all() if "converged" in a else False: raise ValueError("a planning case did not converge")
    put("GapUSD", math.ceil(a.gap_usd.max()), 0); put("NCases", len(a)); put("NSites", a[a.tag == "F"].shape[0])
    ups = json.loads(f.upgrades); put("NUpF", len(ups)); put("NUpFWord", WORDS[len(ups)] + (" branch upgrade" if len(ups) == 1 else " branch upgrades")); put("CapexF", f.cost_capex_grid / 1e6, 2)
    put("UpF", " and ".join(branch(v[1]) for v in ups.values()) or "none")
    ref = a[a.tag == "reference"].iloc[0]; put("NUpRef", int(ref.n_upgrades))
    s = csv("optimize/sensitivity.csv"); s = s[s.tag.str.endswith("|F")]
    lab = {"capital cost of wires +50 %": r"Wire cost $+$50\,\%", "capital cost of wires -30 %": r"Wire cost $-$30\,\%", "battery cost -40 %": r"Battery cost $-$40\,\%", "battery cost -60 %": r"Battery cost $-$60\,\%",
           "discount rate 6 %": r"Discount rate 6\,\%", "discount rate 10 %": r"Discount rate 10\,\%", "campus 150 MW": r"Campus \qty{150}{\mega\watt}", "campus 450 MW": r"Campus \qty{450}{\mega\watt}",
           "renewables -25 %": r"Solar and wind output $-$25\,\%", "renewables +25 %": r"Solar and wind output $+$25\,\%"}
    out = [row(r"Base assumptions", f"{f.bess_mw:.0f}", len(ups), f"{f.net_cost:.2f}")]
    for _, r in s.iterrows(): out.append(row(lab[r.tag[2:].split("|")[0]], f"{r.bess_mw:.0f}", int(r.n_upgrades), f"{r.net_cost:.2f}"))
    T["sensitivity"] = out
    put("SensBattery", s.bess_mw.max(), 0)
    x = {k: one(s, tag=f"S:{k}|F").net_cost for k in lab}
    put("SensWire", max(abs(x[k] - f.net_cost) for k in list(lab)[:2] + list(lab)[4:6]), 2)
    put("SensREup", x["renewables +25 %"] - f.net_cost, 2); put("SensREdown", x["renewables -25 %"] - f.net_cost, 2)
    ks = [f"cost_{k}" for k in ("grid", "bess", "fuel", "wear", "curtail", "overload")]; put("WireOwn", f.cost_grid / 1e6, 2); put("WireRef", ref.cost_grid / 1e6, 2)
    if abs(f.cost_wear) > 1 or abs(c.cost_wear) > 1: raise ValueError("a battery now operates: rewrite the section on its value")
    from ..core import assumptions as A
    from ..core.grid import load_case, GSTAT, PMAX
    q = load_case(); z = np.isin(np.array(q.fuel), A.DISPATCHABLE) & (q.gen[:, GSTAT] > 0); mc = (q.gencost[:, 5] + q.gencost[:, 4] * q.gen[:, PMAX])[z]
    put("McLo", np.percentile(mc, 5), 1); put("McHi", np.percentile(mc, 95), 1); put("McMid", np.median(mc), 0)
    put("BessSpread", np.median(mc) / A.ECON["bess_eff"] ** 2 + A.ECON["bess_wear"] - np.median(mc), 0)
    v = csv("optimize/fuel_value.csv"); h = v.weight; mwh = v.plant_mw @ h; need = v.campus_mw @ h
    if abs(v.plan_fuel_usd_h @ h / 1e6 - f.net_fuel) > 0.001: raise ValueError("fuel_value.csv does not match Plan F")
    put("CampusGWh", need / 1e3, 0); put("PlantShort", (need - mwh) / 1e3, 0); put("CampusPrice", v.campus_fuel_usd_h @ h / need, 1)
    put("PlantValue", (v.campus_fuel_usd_h - v.plan_fuel_usd_h) @ h / mwh, 1); put("FuelNoLimits", v.plan_fuel_no_limits_usd_h @ h / 1e6, 2)
    if not float(M["PlantValue"]) > float(M["CampusPrice"]) or not float(M["FuelNoLimits"]) > float(M["FuelF"]): raise ValueError("rewrite the paragraph on congestion")
    w = csv("weather/comparison.csv"); wc = w[w.site == 311].cost_usd / 1e6 - ref[ks].sum() / 1e6; put("WeatherPlanLo", wc.min(), 1); put("WeatherPlanHi", wc.max(), 1)
    put("WeatherAllLo", wc.min() + p["plant_musd_yr"], 0); put("WeatherAllHi", wc.max() + p["plant_musd_yr"], 0)
    en = csv("weather/energy.csv"); cf = lambda s, k, mw: 100 * en[en.site == s][k].sum() * 1000 / (mw * en[en.site == s].hours.sum())
    put("CfWindA", cf(311, "wind_gwh", 300), 0); put("CfWindP", cf(111, "wind_gwh", 300), 0); put("CfPvA", cf(311, "pv_gwh", 500), 0); put("CfPvP", cf(111, "pv_gwh", 500), 0)
    k = csv("weather/turbine.csv"); put("CfWindATen", 100 * one(k, site=311, rated_m_s=10).wind_cf, 0); put("CfWindPTen", 100 * one(k, site=111, rated_m_s=10).wind_cf, 0)
    if abs(100 * one(k, site=311, rated_m_s=12).wind_cf - cf(311, "wind_gwh", 300)) > 1e-6: raise ValueError("the turbine check used other weather data")
    from ..planning.optimize import profiles, RESOURCE
    pr = profiles(); put("CfWindAssumed", 100 * (pr.wind @ pr.weight) / pr.weight.sum() * RESOURCE[3][0], 0); put("CfPvAssumed", 100 * (pr.pv @ pr.weight) / pr.weight.sum() * RESOURCE[3][1], 0)
    e = w.pivot(index="year", columns="site", values="re_gwh"); u = w.pivot(index="year", columns="site", values="cost_usd"); d = (u[111] - u[311]) / 1e6
    T["weather"] = [row(y, f"{e.loc[y, 311]:.0f}", f"{e.loc[y, 111]:.0f}", f"{d[y]:.2f}") for y in d.index]
    put("WeatherLow", d.min(), 2); put("WeatherHigh", d.max(), 2); put("WeatherGap", math.ceil(w.gap_usd.max() / 1e3), 0); put("WeatherSep", int(w[w.site == 111].separated.sum()))
    short = 100 * (1 - e[311] / f.re_gwh); put("WeatherShortLo", short.min(), 0); put("WeatherShortHi", short.max(), 0)


# ------------------------------------------------------------------ AC security
def security():
    v = csv("validate/summary.csv"); v = v[v.chosen.astype(bool)]
    out = []
    for i, tag in enumerate(("F", "C", "A")):
        for j, b in enumerate(SNAP):
            r = one(v, tag=tag, block=b)
            out.append(row(tag if j == 0 else "", SNAP[b], int(r.n0_new), int(r.n1_project), int(r.n1_marginal), int(r.n1_preexisting), int(r.n1_unresolved), int(r.n1_unresolved_project), tick(r.status == "pass")))
        if i < 2: out.append(r"\addlinespace")
    T["ac"] = out
    f = v[v.tag == "F"]; put("Marginal", int(f.n1_marginal.sum())); put("SharedUnsolved", int(f.n1_unresolved_preexisting.sum())); put("NewUnsolved", int(f.n1_unresolved_project.sum()))
    put("NewIntact", int(f.n0_new.sum())); put("NewMaterial", int(f.n1_project.sum())); put("EvePre", int(one(f, block=EVE).n1_preexisting)); put("PeakPre", int(one(f, block=PEAK).n1_preexisting))
    put("EveAll", int(one(f, block=EVE).n1_violations)); put("EveMarg", int(one(f, block=EVE).n1_marginal)); put("PeakMarg", int(one(f, block=PEAK).n1_marginal)); put("IslandF", int(f.n1_islanding.iloc[0]))
    put("PassF", int((f.status == "pass").sum())); put("PassA", int((v[v.tag == "A"].status == "pass").sum())); put("PassC", int((v[v.tag == "C"].status == "pass").sum()))
    x = csv("validate/existing.csv"); bus = lambda s: re.sub(r"^\d+ | \d+$", "", s).title()
    for b, a in ((PEAK, "Peak"), (EVE, "Eve")):
        r = one(x, tag="F", block=b); put(f"ExElem{a}", int(r.elements)); put(f"ExTop{a}", int(r.top1_outages)); put(f"ExNext{a}", int(r.top2_outages))
        if (bus(r.top1), bus(r.top2)) != ("San Angelo 1", "Miles") or r.violations != one(f, block=b).n1_preexisting: raise ValueError("other buses dominate now: rewrite the text on existing violations")
    put("ExLow", one(x, tag="F", block=PEAK).lowest_reference, 3)
    put("ExLowEvening", one(x, tag="F", block=EVE).lowest_reference, 3)
    i = csv("validate/summary_idle_units_off.csv"); i = i[(i.tag == "F") & (i.iteration == 0)]
    put("IdleHigh", int(one(i, block=HIGH).n1_project)); put("IdleLight", int(one(i, block=LIGHT).n1_project)); put("IdleFail", int((i.status != "pass").sum())); put("IdlePeak", int(one(i, block=PEAK).n1_project)); put("IdleEve", int(one(i, block=EVE).n1_project))
    put("IdleNewUnsolved", WORDS[int(i.n1_unresolved_project.sum())])
    c, d, k = csv("voltage_support/corrected.csv"), csv("voltage_support/outages.csv"), js("voltage_support/capital.json")
    c2, d2, k2 = csv("peak_support/corrected.csv"), csv("peak_support/outages.csv"), js("peak_support/capital.json")
    cols = ["block", "case", "starts", "reserve_mw", "n0", "n1", "unsolved", "status"]; c = pd.concat([c2[cols], c[cols]]); d = pd.concat([d2, d])
    if not c.status.eq("pass").all() or d.status.eq("diverged").any() or len(c) != 8: raise ValueError("the support package no longer passes")
    out = []
    for b in (PEAK, EVE, HIGH, LIGHT):
        for n, (cs, lab) in enumerate((("reference", "No project"), ("F", "Plan F"))):
            r, q = one(c, block=b, case=cs), d[(d.block == b) & (d.case == cs)]
            out.append(row(SNAP[b] if n == 0 else "", lab, int(r.starts), f"{r.reserve_mw:.0f}", f"{q.min_voltage.min():.3f}", f"{q.max_voltage.max():.3f}", f"{q.max_loading_pct.max():.3f}", int(r.n0 + r.n1 + r.unsolved)))
        if b != LIGHT: out.append(r"\addlinespace")
    T["support"] = out
    put("SupPass", int((c.status == "pass").sum())); put("SupCases", len(c)); put("SupQ", k2["combined_statcom_mvar"]); put("SupSites", k2["combined_locations"]); put("SupLines", k2["combined_uprates"])
    put("SupCapital", k2["combined_capital_usd"] / 1e6, 2); put("SupAnnual", k2["combined_annual_usd"] / 1e6, 2)
    x, y = js("voltage_support/rating_sensitivity.json"), js("peak_support/rating_sensitivity.json"); put("SupMaxLoad", d.max_loading_pct.max(), 3)
    put("OptLines", 1 + len(y["upgrades"])); put("OptCapital", y["combined_margin_capital_usd"] / 1e6, 2); put("SupLostN", int((d.isolated_load_mw > 0).sum()))
    y2 = max(x["revised_upper_bound_pct"], max(v for q, v in y.items() if q.endswith("upper_bound_pct") or q == "revised_peak_pct")) if any(q.endswith("upper_bound_pct") or q == "revised_peak_pct" for q in y) else None
    if y2 is None: raise ValueError(f"no revised bound among {list(y)}")
    put("OptMax", y2, 2); put("SupOutages", len(d)); put("SupIsland", int(d.status.eq("islanded").sum())); put("SupLost", d.isolated_load_mw.max(), 1)
    put("SupReserve", k["reserve_target_mw"], 0); put("SupStartsMin", int(c.starts.min())); put("SupStartsMax", int(c.starts.max()))
    a = js("campus_voltage/summary.json")
    put("MabankRef", a["reference_pu"], 4); put("MabankWas", a["original_pu"], 4); put("MabankFix", a["corrected_pu"], 4)
    s = js("campus_voltage/plan_F/summary.json"); e = one(f, block=EVE)
    if s["status"] != "pass" or s["n0_new"] or s["n1_project"] or s["n1_unresolved_project"]: raise ValueError("the evening remedy of Plan F no longer passes")
    put("SonoraRef", s["reference_pu"], 4); put("SonoraWas", s["original_pu"], 5); put("SonoraFix", s["corrected_pu"], 3); put("SonoraQ", s["statcom_mvar"], 0); put("SonoraUSD", s["annual_usd"], 0); put("SonoraMarg", int(s["n1_marginal"]))
    objective = csv("optimize/alternatives.csv").query("tag == 'F'").net_cost.min()
    put("ObjFFix", objective + s["annual_usd"] / 1e6, 2)
    put("AllInFixed", js("optimize/plant_cost.json")["net_with_plants_musd_yr"] + s["annual_usd"] / 1e6, 2)
    m = csv("validate/marginal.csv"); m = m[(m.tag == "F") & (m.block == EVE)]; top = m.element.value_counts(); q = m[m.element == top.index[0]]
    if len(m) != int(e.n1_marginal): raise ValueError("marginal list does not match the summary")
    put("MargTop", int(top.iloc[0])); put("MargBus", re.fullmatch(r"\d+ ([A-Z ]+?)(?: \d+)*", q.label.iloc[0]).group(1).title()); put("MargShift", math.ceil((q.value - q.value_before).abs().max() * 1e4) / 1e4, 4)


def faults():
    f = csv("pf/plan_F/poi_faults.csv"); p = csv("pf/plan_F/poi_project_share.csv")
    out = []
    lab = {"synchronous only": "Synchronous machines only", "existing converters": "With the existing converters", "all converters": "With the project as well"}
    for b, n in ((7095, r"Wadsworth, \qty{500}{\kilo\volt}"), (3088, r"Abilene, \qty{230}{\kilo\volt}")):
        q = p[p.bus == b]
        for i, (_, r) in enumerate(q.iterrows()):
            out.append(row(n if i == 0 else "", str(r.sources).replace("_", " ").capitalize(), f"{r.k3_ka:.1f}", f"{r.k2_ka:.1f}", f"{r.k1_ka:.1f}", f"{r.k2e_ka:.1f}"))
        if b == 7095: out.append(r"\addlinespace")
    T["faults"] = out
    q = p[p.bus == 3088]; put("FaultRise", 100 * (q.k3_ka.iloc[-1] / q.k3_ka.iloc[-2] - 1), 0); put("FaultRiseG", 100 * (q.k1_ka.iloc[-1] / q.k1_ka.iloc[-2] - 1), 0)


def voltage():
    v = csv("stability/voltage_margin.csv"); out = []
    for k, b in enumerate((PEAK, HIGH)):
        for case, lab in (("without project", "No project"), ("plan F", "Plan F")):
            for c, g in (("intact grid", "Intact"), ("outage", "One line out")):
                r = v[(v.block == b) & (v.case == case) & v.contingency.str.startswith(c)].iloc[0]
                m = "{$\\geq$\\,\\num{6000}}" if "ceiling" in r.limit else f"{round(r.margin_mw, -1):.0f}"
                out.append(row(SNAP[b] if (case, c) == ("without project", "intact grid") else "", lab, g, f"{r.v_poi:.3f}", m))
        if k == 0: out.append(r"\addlinespace")
    T["voltage"] = out
    q = v[(v.block == PEAK) & (v.case == "plan F")]
    put("PVintact", round(q[q.contingency == "intact grid"].margin_mw.iloc[0], -1), 0); put("PVout", round(q[q.contingency != "intact grid"].margin_mw.iloc[0], -1), 0)
    z = np.load(R / "stability/pv_curves.npz"); k = [x for x in z.files if x.startswith("plan_F|system_peak|") and not x.endswith("intact")][0]; c = z[k]
    i = int(np.flatnonzero(c[:, 1] < 0.90)[0]); put("PVninety", c[i, 0], 0); put("PVninetyV", c[i, 1], 3)


# ------------------------------------------------------------------ dynamics
def dynamics():
    e, l = csv("dynamics/events.csv"), csv("dynamics/events_long.csv")
    put("NRuns", len(e)); note = e.note.astype("string"); hard = note.str.contains("0.005 pu", na=False), note.str.contains("half the time step", na=False)
    if (len(e) != 36 or e.duplicated(["block", "mode", "event"]).any()
            or not e.finished.eq(True).all() or not e.stable.eq(True).all()
            or [int(h.sum()) for h in hard] != [3, 1]
            or set(e[hard[0] | hard[1]].event) != {"fault at renewable POI"}
            or set(e[hard[0]].block) != {HIGH} or set(e[hard[1]].block) != {PEAK}):
        raise ValueError("The outcome of the 36 runs changed. Review the text.")
    g = csv("stability/eigenvalues.csv"); out = []
    for m, n in (("grid alone", "No project"), ("no battery", "Project, no battery"), ("GFL battery", "Project, grid-following battery"), ("GFM battery", "Project, grid-forming battery")):
        c = [n]
        for b in (PEAK, HIGH):
            r = one(g, block=b, mode=m); c += [f"{json.loads(r.least_damped)[0][0]:.2f}", f"{r.min_damping_pct:.2f}"]
        out.append(row(*c))
    w = csv("dispatch_check/damping.csv"); f = lambda b, m: one(g, block=b, mode=m).min_damping_pct
    if any(abs(f(b, "no battery") - one(w, block=b, stabilizers="none").min_damping_pct) > 0.01 or not 0 < f(b, "grid alone") - f(b, "no battery") < 0.1 for b in (PEAK, HIGH)): raise ValueError("eigenvalues are not on the final dispatch")
    T["modes"] = out; put("NStates", int(g.states.min())); put("NStatesMax", int(g.states.max())); put("NUnstable", int(g.unstable_modes.sum()))
    def nadir(b, m, ev):
        # Only the peak generator trip has a 60 s replay for every configuration.
        long = b == PEAK and ev == "largest unit trip"
        result = one(l if long else e, block=b, mode=m, event=ev)
        if not result.finished or not np.isclose(result.t_end, 60 if long else 15):
            raise ValueError(f"Unmatched simulation length for {b}, {m}, {ev}")
        return result
    out = []
    for ev, lab in (("largest unit trip", "Largest unit lost"), ("renewable plant trip", "Project solar and wind lost")):
        for i, b in enumerate((PEAK, HIGH)):
            c = [lab if i == 0 else "", SNAP[b]]
            for m in ("grid alone", "no battery", "GFL battery", "GFM battery"):
                c.append("{--}" if (m == "grid alone" and ev != "largest unit trip") else f"{nadir(b, m, ev).f_nadir:.2f}")
            out.append(row(*c))
        out.append(r"\addlinespace")
    for i, b in enumerate((PEAK, HIGH)):
        c = ["Campus load lost (peak value)" if i == 0 else "", SNAP[b], "{--}"]
        for m in ("no battery", "GFL battery", "GFM battery"): c.append(f"{nadir(b, m, 'campus load rejection').f_peak:.2f}")
        out.append(row(*c))
    T["events"] = out
    q = e[e.event == "fault at campus POI"]; put("FaultVmin", q[q["mode"] != "grid alone"].v_campus_min.min(), 2); put("FaultAngle", q.max_angle_deg.max(), 0)
    s = csv("stabilize/reserve.csv"); t = csv("stabilize/trips.csv"); d = csv("stabilize/damping.csv")
    n = lambda p, m: one(t, project=p, measure=m, event="largest unit trip").f_nadir
    k = lambda p, b, m: one(d, project=p, block=b, stabilizers=m)
    for m, a in (("as planned", "Now"), ("reserve spread", "Spread"), ("reserve spread and raised", "Raised"), ("reserve raised and stabilizers", "Both")):
        put(f"Nadir{a}", n(True, m), 2); put(f"Nadir{a}Grid", n(False, m), 2)
    put("UnitMW", re.search(r"(\d+) MW", one(t, project=False, measure="as planned", event="largest unit trip").detail).group(1))
    for b, a in ((PEAK, "Peak"), (HIGH, "High")):
        for m, c in (("none", "Now"), ("200 MVA and above", "Pss")): put(f"Damp{a}{c}", k(True, b, m).min_damping_pct, 1)
    put("DampBoth", k(True, PEAK, "200 MVA and above, reserve raised").min_damping_pct, 1); put("NPss", int(k(True, PEAK, "200 MVA and above").units))
    r1, r2 = one(s, project=True, measure="reserve spread"), one(s, project=True, measure="reserve spread and raised")
    put("RoomNow", r1.room_before_mw / 1000, 2); put("RoomUnits", int(r1.units_with_room_before)); put("RespUnits", int(r1.responsive_units)); put("RoomHydro", r1.hydro_room_mw / 1000, 2)
    put("RoomRaised", r2.room_after_mw / 1000, 2); put("CostSpread", round(r1.extra_fuel_usd_per_h, -2), 0); put("CostRaised", round(r2.extra_fuel_usd_per_h, -2), 0)
    put("OverRaisedGrid", int(one(s, project=False, measure="reserve spread and raised").overloads_after)); put("OverRaised", int(r2.overloads_after))
    T["measures"] = [row("As dispatched", f"{r1.room_before_mw / 1000:.2f}", f"{n(True, 'as planned'):.2f}", M["DampPeakNow"], "0"),
                     row(f"Same reserve on {M['RespUnits']} units", f"{r1.room_after_mw / 1000:.2f}", f"{n(True, 'reserve spread'):.2f}", "{not run}", M["CostSpread"]),
                     row("Reserve spread and raised", f"{r2.room_after_mw / 1000:.2f}", f"{n(True, 'reserve spread and raised'):.2f}", "{not run}", M["CostRaised"]),
                     row(f"Raised, with {M['NPss']} stabilizers", f"{r2.room_after_mw / 1000:.2f}", f"{n(True, 'reserve raised and stabilizers'):.2f}", M["DampBoth"], M["CostRaised"])]
    T["stabilizers"] = [row(lab, int(k(True, PEAK, m).units), f"{k(True, PEAK, m).min_damping_pct:.1f}", f"{k(True, HIGH, m).min_damping_pct:.1f}")
                        for m, lab in (("none", "None"), ("500 MVA and above", r"Units of \qty{500}{\mega\VA} and above"), ("coast area only", "Units in the coast area only"), ("300 MVA and above", r"Units of \qty{300}{\mega\VA} and above"), ("200 MVA and above", r"Units of \qty{200}{\mega\VA} and above"))]
    x = csv("rms_recovery/events.csv").set_index("run"); a, b = x.loc["retry"], x.loc["retry_fine"]; c = x.loc["coordinated_fine"]
    T["recovery"] = [row("Lowest frequency (Hz)", f"{a.f_nadir:.4f}", f"{b.f_nadir:.4f}", f"{c.f_nadir:.4f}"), row("Largest rotor deviation (degrees)", f"{a.max_angle_deg:.2f}", f"{b.max_angle_deg:.2f}", f"{c.max_angle_deg:.2f}"),
                     row("Battery terminal voltage peak (pu)", f"{a.v_bess_terminal_peak:.3f}", f"{b.v_bess_terminal_peak:.3f}", f"{c.v_bess_terminal_peak:.3f}"),
                     row("Battery current, lower bound (pu)", f"{a.bess_current_lower_bound_pu:.2f}", f"{b.bess_current_lower_bound_pu:.2f}", f"{c.bess_current_lower_bound_pu:.2f}")]
    z = {m: nadir(PEAK, m, "largest unit trip").f_nadir for m in ("no battery", "GFL battery", "GFM battery")}; put("NadirGfm", z["GFM battery"], 2)
    if abs(z["GFL battery"] - z["no battery"]) > 0.02 or not z["no battery"] + 0.05 < z["GFM battery"] < 59.3: raise ValueError("the effect of the battery on frequency changed: rewrite the text")
    for q, s in ((PEAK, "Peak"), (HIGH, "High")): put(f"DampGfm{s}", f(q, "GFM battery"), 1)
    put("RetryV", b.v_bess_terminal_peak, 2); put("CoordV", c.v_bess_terminal_peak, 2); put("CoordI", c.bess_current_lower_bound_pu, 2); put("RetryI", b.bess_current_lower_bound_pu, 2)


# ------------------------------------------------------------------ AI load
def ai():
    a, s, w, d = csv("ai_load/ride_through.csv"), csv("ai_load/swing_response.csv"), csv("ai_load/swing_time.csv"), csv("stabilize/damping.csv")
    out = []
    for beh, lab, big in (("stays connected", "Campus stays connected", 0), ("returns", "Campus transfers and ramps back", 0), ("leaves", "Campus leaves at the first dip", 0), ("counts dips", "Campus leaves at the third dip", 0), ("leaves", "Whole area leaves", 1)):
        c = []
        for b in (PEAK, HIGH):
            r = a[(a.block == b) & (a.behaviour == beh) & ((a.load_lost_mw > 400) == bool(big))].iloc[0]
            if b == PEAK: lost = r.load_lost_mw
            c += [f"{r.f_peak:.2f}", f"{r.v_grid_peak:.2f}"]
        out.append(row(lab, f"{round(lost, -1):.0f}", *c))
    T["ride"] = out
    b1, b2 = a[(a.load_lost_mw > 0) & (a.load_lost_mw < 400)], a[a.load_lost_mw > 400]
    put("RideF", b1.f_peak.max(), 2); put("RideV", b1.v_grid_peak.max(), 2); put("AreaMW", math.floor(b2.load_lost_mw.min() / 10) * 10, 0); put("AreaF", b2.f_peak.max(), 2); put("AreaV", b2.v_grid_peak.max(), 2)
    g = lambda b, n: s[(s.block == b) & (s.stabilizers == n)]
    pk = g(PEAK, "none"); top = pk.loc[pk.tie_mw_per_mw.idxmax()]; band = pk[pk.tie_mw_per_mw > 2].hz; fix = s[s.stabilizers != "none"].tie_mw_per_mw.max()
    x = lambda n, sh, lo: w[(w.stabilizers == n) & (w["shape"] == sh) & ((w.hz < 0.3) == lo)].iloc[0]
    z = one(d, project=True, block=PEAK, stabilizers="none").min_damping_pct / 100
    put("SwingHz", top.hz, 2); put("SwingGain", top.tie_mw_per_mw, 1); put("SwingGainFix", fix, 1); put("SwingGainHigh", g(HIGH, "none").tie_mw_per_mw.max(), 1); put("SwingLo", band.min(), 2); put("SwingHi", band.max(), 2)
    lin = 75 * top.tie_mw_per_mw * (1 - math.exp(-z * 2 * math.pi * top.hz * 59))
    put("SwingSine", x("none", "sine", False).tie_amp_mw, 0); put("SwingSineLin", lin, 0); put("SwingDiff", 100 * (float(M["SwingSineLin"]) / float(M["SwingSine"]) - 1), 0)
    put("SwingSquare", x("none", "square", False).tie_amp_mw, 0); put("SwingSquareFix", x("200 MVA and above", "square", False).tie_amp_mw, 0)
    put("SwingSlow", x("none", "sine", True).tie_amp_mw, 0); put("SwingSlowLin", 75 * pk.tie_mw_per_mw.iloc[(pk.hz - 0.2).abs().argmin()], 0)
    put("TieFlow", x("none", "sine", True).tie_mw, 0); put("SwingLimit", 200 / top.tie_mw_per_mw, 0); put("NHz", len(pk))
    from .portfolio import matched_swings
    p, q = matched_swings(); put("SwingMatched", p, 0); put("SwingMatchedFix", q, 0)


# ------------------------------------------------------------------ converters
def emt():
    c = csv("emt/matlab/comparison_min_scr.csv"); f = c[c.control == "GFL"]; k = ["min_stable_scr_python", "min_stable_scr_matlab", "min_stable_scr_pscad"]
    put("GFLmin", f[k].min().min(), 2); put("GFLmax", f[k].max().max(), 2); g = c[c.control == "GFM"]; put("GFMmax", g[k].max().max(), 1)
    out = []
    for h in (5, 10, 20):
        for i, x in enumerate((5, 10, 20)):
            r = one(f, pll_hz=h, xr=x); out.append(row(rf"Grid-following, \qty{{{h}}}{{\hertz}}" if i == 0 else "", x, *(f"{r[j]:.2f}" for j in k)))
        out.append(r"\addlinespace")
    for i, x in enumerate((5, 10, 20)):
        r = one(g, xr=x); out.append(row("Grid-forming" if i == 0 else "", x, *(f"{r[j]:.2f}" for j in k)))
    T["scr"] = out
    d = f[k[1]] - f[k[0]]; e = f[k[2]] - f[k[0]]; put("ScrLo", min(d.min(), e.min()), 2); put("ScrHi", max(d.max(), e.max()), 2); put("ScrMP", (c[k[1]] - c[k[2]]).abs().max(), 2)
    q = csv("emt/pscad/comparison_dips.csv"); s = csv("emt/pscad/scr_runs.csv"); put("PscadRuns", len(q) + len(s)); put("DipCases", len(q)); put("DipBoth", int((q.rides_through_pscad.astype(bool) & q.rides_through_matlab.astype(bool)).sum()))
    put("DipDV", math.ceil((q.v_fault_pscad - q.v_fault_matlab).abs().max() * 1000) / 1000, 3)
    cols = ["t"] + [f"gfl_scr{k}" for k in (3, 5, 10)] + [f"gfm_scr{k}" for k in (2, 3, 5, 10, 20)]
    m, p = pd.read_csv(R / "emt/matlab/wave_event1_pwm0.csv", names=cols), csv("emt/pscad/wave_dip.csv")      # the dip lasts from 1.9 to 2.05 s
    def during(k): return [d.loc[d.t.between(1.95, 2.049), c].to_numpy() for d, c in ((m, f"gfl_scr{k}"), (p, f"gfl_scr{k}_event1"))]
    v3, v5 = during(3), during(5); put("DipSwingHi", max(v.max() for v in v3), 2); put("DipFive", np.mean([v.mean() for v in v5]), 2)
    if max(np.ptp(v) for v in v5) > 0.02 or max(v.min() for v in v3) > 0.02: raise ValueError("the voltage swing in the dip changed: rewrite the text")
    y = v3[0] - v3[0].mean(); f0 = np.fft.rfftfreq(8 * len(y), 1e-4)[np.abs(np.fft.rfft(y * np.hanning(len(y)), 8 * len(y))).argmax()]; put("DipSwingHz", round(f0, -1), 0)
    a = csv("emt/cases.csv"); a = a[(a.control == "GFL") & (a.scr == 3) & a.event.str.startswith("dip to 0.3")]
    if set(a[a.priority == "Q"].ride_through) != {True} or set(a[a.priority == "P"].ride_through) != {False}: raise ValueError("the averaged model changed at an SCR of 3")
    d = csv("emt/site_dip.csv"); d = d[d.site]; q1, q2 = d[d.priority == "Q"], d[d.priority == "P"]; put("SiteDipLo", q1.v_min_dip.min(), 2); put("SiteDipHi", q1.v_max_dip.max(), 2)
    if not q1.recovers.all() or list(q2.sort_values("xr").recovers) != [True, False, False]: raise ValueError("the recovery at the site changed: rewrite the text on the limiter")
    from .portfolio import matched_site_numbers
    matched = matched_site_numbers()
    if matched["SiteCombinedSCR"] != M["SiteSCR"]:
        raise ValueError("The converter test and the selected site have different ratings")
    put("SiteXR", matched["MatchedXR"])
    put("SitePlantSCR", matched["SitePlantSCR"])
    put("MatchedOutage", matched["MatchedOutage"])
    put("DipDampLo", 100 * a.damping.min(), 0); put("DipDampHi", 100 * a.damping.max(), 0)
    z, y = csv("emt/matlab/freeze.csv"), csv("emt/matlab/freeze_other_faults.csv"); held = "angle held, current reference clamped"
    def cell(d, sel):
        d = d[sel]; lo, hi = d.settling_ms.min() / 1000, d.settling_ms.max() / 1000; slip = (d.p_min_after < 0).any()
        return (f"{lo:.2f}" if len(d) == 1 or f"{lo:.2f}" == f"{hi:.2f}" else f"{lo:.2f}--{hi:.2f}") + (" (pole slip)" if slip else "")
    out = []
    for lab, lo, hi in (("2 to 10", 2, 10), ("20", 20, 20)):
        r = z.scr.between(lo, hi); out.append(row("Three-phase dip" if lo == 2 else "", lab, cell(z, r & (z.control == "as designed")), cell(z, r & (z.control == held)), cell(y, y.scr.between(lo, hi) & (y.case_ == "dip switching held+clamped"))))
    out.append(r"\addlinespace")
    for lab, lo, hi in (("2 to 5", 2, 5), ("10", 10, 10), ("20", 20, 20)):
        r = y.scr.between(lo, hi); out.append(row("Single-phase fault" if lo == 2 else "", lab, cell(y, r & (y.case_ == "1-phase averaged as designed")), cell(y, r & (y.case_ == "1-phase averaged held+clamped")), cell(y, r & (y.case_ == "1-phase switching held+clamped"))))
    T["slip"] = out
    r = one(z, control="as designed", scr=20); put("SlipP", r.p_min_after, 1); put("SlipT", r.settling_ms / 1000, 1)
    v = csv("emt/cases.csv"); v = v[(v.control == "GFL") & v.event.astype(str).str.contains("dip|sag|fault", case=False)] if v.control.dtype == object else v


# ------------------------------------------------------------------ campus
def campus():
    from ..campus_design import campus as cp
    d = cp.D; f = csv("campus/faults.csv"); h = csv("campus/harmonics.csv"); q = csv("campus/redundancy.csv"); a = csv("campus/arc_flash.csv"); c = csv("campus/coordination.csv"); lf = csv("campus/loadflow.csv"); sm = js("campus/summary.json")
    p = csv("pf/campus_sc_comparison.csv")
    out = []
    for b in ("34.5 kV campus bus", "34.5 kV block switchgear", "13.8 kV block bus", "480 V switchboard"):
        x, n = one(f, case="maximum", bus=b), one(f, case="minimum", bus=b); y = p[(p.bus == b) & (p.case == "maximum")]
        nm = re.sub(r"([\d.]+) (kV|V) ", lambda m: rf"\qty{{{m.group(1)}}}{{{chr(92) + 'kilo' if m.group(2) == 'kV' else ''}\volt}} ", b)
        out.append(row(nm, f"{n.ik3_ka:.1f}", f"{x.ik3_ka:.1f}", f"{y.pf_ik3_ka.iloc[0]:.1f}", f"{x.breaker_ka:.1f}", f"{100 * max(x.ik3_ka, y.pf_ik3_ka.iloc[0]) / x.breaker_ka:.0f}"))
    T["campusfaults"] = out; put("DutyMax", max(p.pf_duty_pct.max(), f[f.case == "maximum"].duty_pct.max()), 0); put("PfLow", p.diff_pct.min(), 1); put("PfHigh", p.diff_pct.max(), 1)
    lab = {"no capacitors": "None", "15 Mvar plain capacitor per section": "Plain", "15 Mvar detuned 7 % per section": r"Detuned, 7\,\%"}
    T["harmonics"] = [row(lab[r.option], "Active front end" if "active" in r.spectrum else "12-pulse rectifier", f"{r.thd_34kv_pct:.1f}", f"{r.thd_hv_pct:.1f}", f"{r.tdd_hv_pct:.2f}", tick(r.totals == "pass"), str(r.orders_over).replace(" ", ", ")) for _, r in h.iterrows()]
    ok = h[h.totals == "pass"]
    if len(ok) != 1 or (h.status == "pass").any(): raise ValueError("the harmonic verdicts changed: rewrite the section")
    ok = ok.iloc[0]; put("HarmTDD", ok.tdd_hv_pct, 2); put("HarmOrders", str(ok.orders_over).replace(" ", ", ")); put("HarmWorst", ok.worst_order); put("HarmWorstPct", ok.worst_order_pct, 2); put("HarmWorstLimit", ok.worst_order_limit, 2); put("HarmRes", h[h.option.str.contains("plain")].resonance_h.iloc[0], 1); put("IscIl", h.isc_over_il.iloc[0], 0)
    from ..campus_design.campus import order_limit
    full = h.isc_over_il.iloc[0] * csv("siting/candidates_load.csv").fault_mva.iloc[0] / (0.7 * csv("siting/candidates_load.csv").fault_mva_n1.iloc[0]); put("HarmRatioFull", full, 0); put("HarmLimitFull", order_limit(int(ok.worst_order), full), 2)
    if ok.worst_order_pct <= order_limit(int(ok.worst_order), full): raise ValueError("the worst order passes with the full fault level: rewrite the text")
    af = lambda b, w: a[(a.fault == "maximum") & (a.bus == b) & a.clearing.str.contains(w)].iloc[0]
    put("ArcSlow", af("480 V switchboard", "short-time").e_cal, 1); put("ArcFast", af("480 V switchboard", "relay").e_cal, 1); put("ArcMV", af("13.8 kV block bus", "main 51").e_cal, 1); put("ArcMVfast", af("13.8 kV block bus", "relay").e_cal, 1)
    s2, m2, u2 = (q[(q.topology == "2N") & (q.event == e)] for e in ("single failure", "failure during maintenance", "single failure during utility loss"))
    s4, m4, u4 = (q[(q.topology != "2N") & (q.event == e)] for e in ("single failure", "failure during maintenance", "single failure during utility loss"))
    n = lambda x: f"{int((~x.it_supplied.astype(bool)).sum())} of {len(x)}"
    sb = js("standby/summary.json"); ev = sb["by_event"]; t3 = lambda k: f"{ev[k]['failures']} of {ev[k]['cases']}"
    T["redundancy"] = [row("One failure, utility available", n(s4), n(s2), t3("single failure")), row("One failure during utility loss", n(u4), n(u2), t3("single failure during utility loss")),
                       row("One failure during maintenance", n(m4), n(m2), t3("failure during maintenance")), row("Maintenance, one failure and utility loss", "{--}", "{--}", f"{sb['extra_blackout_pair_failures']} of {sb['extra_blackout_pairs']}")]
    put("TwoNLoss", int((~s2.it_supplied.astype(bool)).sum() + (~u2.it_supplied.astype(bool)).sum() + (~m2.it_supplied.astype(bool)).sum())); put("RedCases", len(s2) + len(u2) + len(m2))
    put("SetsThree", sb["sets_per_block"]); put("SetsTwo", sb["baseline_sets_per_block"]); put("PickupThree", sb["max_transfer_s"], 0); put("SetsBound", sb["capacity_bound"]["sets_per_block"]); put("BoundMargin", sb["capacity_bound"]["margin_mw"], 1)
    put("ThreeMin", sb["min_blackout_mw"], 1); put("ExtraFail", sb["extra_blackout_pair_failures"]); put("ExtraAll", sb["extra_blackout_pairs"]); put("UpsMargin", sb["ups_margin_s"], 0)
    put("GenPickup", sm["generators"]["transfer_complete_s"], 0); put("UpsTime", sm["generators"]["ups_autonomy_s"], 0)
    z = csv("campus/path_outages.csv")
    if not z.status.eq("pass").all(): raise ValueError("a feeder outage fails")
    put("PathN", len(z)); put("PathMain", z.main_pct.max(), 1); z = csv("campus/transformer_outages.csv"); out = []
    for lay, lb in (("paired", "Paired feeders"), ("cross-fed, local transfer only", "Cross-fed, local transfer"), ("cross-fed, coordinated", "Cross-fed, coordinated transfer")):
        g = z[z.layout == lay]; w = g[g.main_out != "none"]
        out.append(row(lb, f"{g[g.main_out == 'none'].main_pct.iloc[0]:.1f}", f"{w.main_pct.max():.1f}", f"{w.mid_pct.max():.1f}", f"{w.min_pu.min():.3f}", tick((w.status == 'pass').all())))
    T["mains"] = out; best = z[(z.layout == "cross-fed, coordinated") & (z.main_out != "none")]; pr = z[(z.layout == "paired") & (z.main_out != "none")]
    put("MainN", z[z.main_out == "none"].main_pct.max(), 1); put("MainPaired", pr.main_pct.max(), 1); put("MainCross", best.main_pct.max(), 1); put("CampusVmin", best.min_pu.min(), 3); put("CampusVmax", best.max_pu.max(), 3)
    e = csv("etap/comparison_arc_flash.csv"); l = csv("etap/comparison_loadflow.csv")
    T["arc"] = [row(r"\qty{480}{\volt} switchboard" if r.kv < 1 else r"\qty{13.8}{\kilo\volt} block bus", f"{r.clearing_s:.2f}", f"{r.fault_ka:.1f}", f"{r.python_2002_cal:.2f}", f"{r.etap_2002_cal:.2f}", f"{r.etap_2018_cal:.2f}") for _, r in e.sort_values("kv").iterrows()]
    put("EtapVmin", l.etap_pct.min(), 1); put("EtapBuses", len(l))
    T["campusdesign"] = [row("Main transformers", f"{d['main_n']} in service", rf"\qty{{{d['main_mva']:.0f}}}{{\mega\VA}}, 500/34.5\,kV, {100 * d['main_z']:.0f}\,\% impedance"),
                         row("Block transformers", f"{d['mid_n']} per block", rf"\qty{{{d['mid_mva']:.0f}}}{{\mega\VA}}, 34.5/13.8\,kV, {100 * d['mid_z']:.0f}\,\% impedance"),
                         row("Low-voltage transformers, critical", f"{2 * cp.sizing()[1]['n_lv_crit']} per block", rf"\qty{{{d['lv_mva']:.0f}}}{{\mega\VA}}, 13.8/0.48\,kV, {100 * d['lv_z']:.2f}\,\% impedance"),
                         row("UPS modules", f"{2 * cp.sizing()[1]['ups']} per block", rf"\qty{{{d['ups_mva']:.1f}}}{{\mega\VA}}, {d['ups_autonomy_min']:.0f}\,min of storage"),
                         row("Standby generators", f"{cp.sizing()[1]['gens']} per block", rf"\qty{{{d['gen_mw']:.0f}}}{{\mega\watt}}, used at {100 * d['gen_derate']:.0f}\,\% of rating"),
                         row("Cooling motors", "1 group per block", rf"\qty{{{d['motor_mw']:.0f}}}{{\mega\watt}} electrical input")]
    put("ITblock", cp.sizing()[1]["it"], 0)


# ------------------------------------------------------------------ verification
def verify():
    l, f, g, c = csv("pf/plan_F/comparison_loadflow_n1.csv"), csv("pf/plan_F/comparison_faults.csv"), csv("psse/comparison_grid.csv"), csv("psse/comparison_campus.csv")
    put("PfDV", sci(l.max_dv_pu.max())); put("PfOut", int(l.outages.sum())); put("PfSolved", int(l.outages_solved_pf.sum())); put("PfLd", sci(l.n1_max_dloading_pct.max())); put("PfFlow", l.max_dflow_mva.max(), 2)
    k = set()
    for s in ("peak", "evening", "highre", "light"): k |= set(csv(f"pf/plan_F/{s}_n1_pf.csv").k)
    put("PfBranches", len(k))
    z, s = f[f.quantity.str.contains("Z1")], f[f.quantity == "line-to-ground current"]; put("PfZ", z.max_pct.max(), 3); put("PfSlg", s.max_pct.max(), 1); put("PfSlgMed", s.median_pct.max(), 2); put("PfSlgN", int(s.buses.iloc[0]))
    put("PsseBuses", int(g.buses.iloc[0])); put("PsseOut", int(g.outages.sum())); put("PsseSolved", int(g.solved_psse.sum())); put("PsseDV", sci(g.max_dv_pu.max())); put("PsseCampus", c.psse_vs_pf_pct.abs().max(), 1)
    e = csv("etap/comparison_loadflow.csv"); put("EtapDV", sci((e.etap_pct - e.python_pct).abs().max())); put("EtapIEC", sci(csv("etap/comparison_SC_IEC_Max.csv").filter(regex="^diff_").abs().max().max()))
    put("EtapArc", csv("etap/comparison_arc_flash.csv").diff_2002_pct.abs().max(), 2)
    h = csv("pf/harmonics/comparison.csv"); put("HarmDiff", (h.pf_tdd_hv - h.python_tdd_hv).abs().max(), 2)
    b = js("fault_benchmark/summary.json"); n = csv("psse/comparison_ninebus.csv").set_index("machine"); q = b["cct_duration_ms"]; rg = lambda k: f"{q[k][0]:.1f}--{q[k][1]:.1f}"
    pk = b["three_cycle_peak_deg"]
    T["ninebus"] = [row("PowerFactory", f"{pk['powerfactory']:.1f}", rg("powerfactory")), row("PSS/E", f"{pk['psse']:.1f}", rg("psse")), r"\addlinespace", row("ANDES, first comparison", f"{pk['andes_original']:.1f}", rg("andes_original")),
                    row("ANDES, matched to PSS/E", f"{pk['andes_fixed_power']:.1f}", rg("andes_fixed_power")), row("ANDES, matched to PowerFactory", f"{pk['andes_winding']:.1f}", rg("andes_winding"))]
    for a, k in (("CctPF", "powerfactory"), ("CctPSSE", "psse"), ("CctAndes", "andes_original")): put(a + "lo", q[k][0], 1); put(a + "hi", q[k][1], 1)
    put("NinePsseErr", b["three_cycle"]["psse"]["max_angle_deg"], 2); put("NinePfErr", b["three_cycle"]["powerfactory_matched"]["max_angle_deg"], 2); put("NinePfLong", b["five_cycle"]["powerfactory_matched"]["max_angle_deg"], 2)
    if b["three_cycle"]["psse"]["passed"] != 7 or b["three_cycle"]["powerfactory_matched"]["passed"] != 7 or b["five_cycle"]["powerfactory_matched"]["passed"] != 7: raise ValueError("nine-bus narrative needs review")


ESC = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "<": r"$<$", ">": r"$>$"}


def esc(s):
    s = "" if pd.isna(s) else str(s)
    for x, y in ((" %", "\u2009%"), ("max dV", "largest voltage difference"), ("Max dV", "Largest voltage difference"), ("Below screening value", "Below screen"), ("max dAngle", "angle"), ("cal/cm2", "cal/cm²"), ("CCT", "critical clearing time"), ("investigate dV", "investigate differences"), ("<=", "≤"), (">=", "≥"), ("0/6", "0 of 6")): s = s.replace(x, y)
    s = re.sub(r"outage of \d+ POINT COMFORT 2 0 - \d+ WADSWORTH 0", "Point Comfort to Wadsworth out", s)
    s = re.sub(r"(?<![\w.])-(?=\d)", "\u2212", s); s = re.sub(r"(?<=\d)-(?=\d)", "–", s); s = "".join(ESC.get(c, c) for c in s).replace("≤", r"$\leq$").replace("≥", r"$\geq$").replace("\u2009", r"\,").replace("\u2212", "$-$").replace("²", r"\textsuperscript{2}")
    return re.sub(r"(\d(?:\.\d+)?)e[-–]0?(\d+)", r"$\1\\times10^{-\2}$", s)


def matrix():
    t = pd.read_csv(ROOT / "docs/report/traceability.csv"); u = t[t.region == "US"]
    T["trace"] = [row(r"\texttt{" + esc(r.case_id) + "}", esc(r.requirement), esc(r.result), esc(str(r.status).capitalize())) for _, r in u.iterrows()]
    put("NTrace", len(u)); put("NTraceUAE", int((t.region == "UAE").sum()))


def replay():
    """The headline dynamic cases repeated on the dispatch of the selected plan."""
    from .portfolio import matched_swings
    f, i = js("validate/plan_F.json"), js("dispatch_check/input.json")
    if sorted(f["optimizer_uprates"]) != sorted(i["final_uprates"]) or f["re_poi"] != i["re_poi"]: raise ValueError("the replay used another plan")
    t, d, s, v = csv("dispatch_check/trips.csv"), csv("dispatch_check/damping.csv"), csv("dispatch_check/swing_response.csv"), csv("dispatch_check/reserve.csv").iloc[0]
    if not t.finished.all(): raise ValueError("a replay stopped early")
    n = lambda p, m: one(t, project=p, measure=m).f_nadir
    put("NewNadirGrid", n(False, "as planned"), 2); put("NewNadir", n(True, "as planned"), 2); put("NewSpread", n(True, "reserve spread"), 2)
    put("NewSpreadEnd", one(t, project=True, measure="reserve spread").f_end, 2)
    z = lambda b, k: one(d, block=b, stabilizers=k).min_damping_pct
    put("NewDamp", z(PEAK, "none"), 2); put("NewDampPss", z(PEAK, "200 MVA and above"), 2)
    o = s[s.stabilizers == "none"]; top = o.loc[o.tie_mw_per_mw.idxmax()]; put("NewHz", top.hz, 3); put("NewGain", top.tie_mw_per_mw, 1); put("NewGainFix", s[s.stabilizers != "none"].tie_mw_per_mw.max(), 1)
    p, q = matched_swings("dispatch_check"); put("NewSwing", p, 0); put("NewSwingFix", q, 0); put("NewRoom", v.room_before_mw / 1000, 2); put("NewRoomUnits", int(v.units_with_room_before))
    r0, r2, t2 = csv("dispatch_check/reserve_reference.csv").iloc[0], csv("dispatch_check/raised.csv").iloc[0], csv("dispatch_check/trip_raised.csv").iloc[0]
    if not t2.finished: raise ValueError("the raised-reserve replay stopped early")
    w = {k: np.load(R / f"dispatch_check/waves/system_peak__project__{k}__largest_unit_trip.npz") for k in ("as_planned", "reserve_spread")}
    slope = {k: 60 * np.polyfit(z["t"][z["t"] > 50], z["f"][z["t"] > 50], 1)[0] for k, z in w.items()}
    if not (one(t, project=False, measure="as planned").t_nadir < 40 and slope["reserve_spread"] < slope["as_planned"] < 0): raise ValueError("the frequency recovers now: rewrite the text on the final dispatch")
    g0 = one(csv("dispatch_check/balance.csv"), project=True, measure="as planned"); put("NewHydro", g0.hydro_mw / 1000, 2)
    put("NewTrip", g0.lost_mw, 0)
    put("NewThermal", g0.thermal_mw, 0)
    put("NewHydroMW", g0.hydro_mw, 0)
    put("NewShare", 100 * (g0.thermal_mw + g0.hydro_mw) / g0.lost_mw, 0)
    if abs(g0.thermal_mw + g0.hydro_mw - g0.lost_mw) > 0.03 * g0.lost_mw or g0.thermal_mw < 0.98 * v.room_before_mw: raise ValueError("the governors no longer balance the lost plant: rewrite the explanation")
    put("NewSpreadRate", -slope["reserve_spread"], 1)
    put("NewRoomGrid", r0.room_before_mw / 1000, 2); put("NewRoomRaised", r2.room_after_mw / 1000, 2); put("NewRaised", t2.f_nadir, 2); put("NewCostRaised", round(r2.extra_fuel_usd_per_h, -2), 0)
    old = csv("stabilize/reserve.csv"); put("RoomNowGrid", one(old, project=False, measure="reserve spread").room_before_mw / 1000, 2)
    put("NewDiff", n(False, "as planned") - n(True, "as planned"), 2); x = csv("stabilize/trips.csv"); x = x[(x.event == "largest unit trip") & (x.measure == "as planned")].set_index("project").f_nadir; put("OldDiff", x[False] - x[True], 2); put("NewNadirTime", one(t, project=True, measure="as planned").t_nadir, 0); put("NewEnd", one(t, project=True, measure="as planned").f_end, 2)
    g = lambda a, b: f"{float(a):{b}}"
    T["replay"] = [
        row(r"Reserve on responsive units, no project (\unit{\giga\watt})", M["RoomNowGrid"], M["NewRoomGrid"]), row(r"Reserve on responsive units, with the project (\unit{\giga\watt})", M["RoomNow"], M["NewRoom"]), r"\addlinespace",
        row(r"Lowest frequency in \qty{60}{\second}, no project (Hz)", M["NadirNowGrid"], M["NewNadirGrid"]), row(r"Lowest frequency in \qty{60}{\second}, with the project (Hz)", M["NadirNow"], M["NewNadir"]),
        row(r"\quad same reserve spread over all units (Hz)", M["NadirSpread"], M["NewSpread"]), row(rf"\quad reserve raised to about {float(M['NewRoomRaised']):.1f}\,GW and spread (Hz)", M["NadirRaised"], M["NewRaised"]),
        r"\addlinespace", row(r"Lowest damping, no stabilizers (\%)", M["DampPeakNow"], M["NewDamp"]), row(rf"Lowest damping, {M['NPss']} stabilizers (\%)", M["DampPeakPss"], M["NewDampPss"]),
        r"\addlinespace", row("Largest amplification of a load swing", M["SwingGain"], M["NewGain"]), row(r"Swing on the lines, no stabilizers (\unit{\mega\watt})", M["SwingMatched"], M["NewSwing"]), row(r"Swing on the lines, with stabilizers (\unit{\mega\watt})", M["SwingMatchedFix"], M["NewSwingFix"])]


STAGES = (base, siting, planning, security, faults, voltage, dynamics, ai, replay, emt, campus, verify, matrix)


def main(out=OUT):
    out = Path(out); (out / "tables").mkdir(parents=True, exist_ok=True); M.clear(); T.clear(); bad = 0
    from .report_final import STAGES as FINAL       # imported here because that module uses the helpers above
    for f in STAGES + FINAL:
        try: f()
        except Exception as e: bad += 1; print(f"{f.__name__}: {type(e).__name__}: {e}")
    (out / "numbers.tex").write_text("% Written by gridstudy.reporting.report_numbers from results/. Do not edit.\n" + "".join(rf"\newcommand{{\{k}}}{{{v}}}" + "\n" for k, v in M.items()), encoding="utf-8")
    for k, v in T.items(): (out / "tables" / f"{k}.tex").write_text("\n".join(v) + "\n", encoding="utf-8")
    print(len(M), "numbers,", len(T), "tables,", bad, "stage(s) failed")
    return bad


if __name__ == "__main__":
    from gridstudy.reporting.report_numbers import main as run     # the module that report_final fills, not this copy of it
    sys.exit(run())
