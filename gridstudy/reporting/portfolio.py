"""Build the technical report and the two-page brief from LaTeX: python -m gridstudy.reporting.portfolio

docs/report/latex holds the report: report_numbers and report_figures write its numbers, tables and figures from results/.
docs/report/tex holds the brief, whose numbers are written here. The PDFs go to docs/report.
The engine is Tectonic (https://tectonic-typesetting.github.io): on the PATH, or its full path in the TECTONIC variable.
"""
import json, math, os, re, shutil, subprocess, sys
import numpy as np
import pandas as pd
from ..core.grid import RESULTS, ROOT

DOC = ROOT / "docs" / "report"; TEX = DOC / "tex"; LATEX = DOC / "latex"; PDF = DOC / "Portfolio_Report.pdf"


def matched_swings(study="ai_load"):
    """Compare the last two cycles before 40 s on identical samples at the simulated frequency."""
    folder = RESULTS / study / "waves"
    swings = pd.read_csv(folder.parent / "swing_time.csv")
    square = swings[(swings["shape"] == "square") & (swings.block == "system peak")]
    if len(square) != 2 or square.hz.nunique() != 1 or not square.finished.all():
        raise ValueError("Incomplete or mismatched square-wave runs")
    hz = float(square.hz.iloc[0])
    paths = [folder / f"swing__system_peak__{mode}__{hz:.3f}__square.npz"
             for mode in ("none", "200_MVA_and_above")]
    with np.load(paths[0]) as a, np.load(paths[1]) as b:
        samples = []
        for wave in (a, b):
            t = wave["t"]
            select = (t > 40 - 2 / hz) & (t < 40 - 1e-6)
            samples.append((t[select], wave["tie"][select]))
        t, before = samples[0]
        u, after = samples[1]
        if (len(t) < 2 or t.shape != u.shape or not np.allclose(t, u, atol=1e-6, rtol=0)
                or np.diff(np.r_[40 - 2 / hz, t, 40]).max() > 0.05
                or not np.isfinite([before, after]).all()):
            raise ValueError("Cannot compare swing waveforms over the same two cycles")
        return np.ptp(before) / 2, np.ptp(after) / 2


def measures():
    """Numbers of the stabilizer, reserve and AI-load studies."""
    t = pd.read_csv(RESULTS / "stabilize" / "trips.csv"); d = pd.read_csv(RESULTS / "stabilize" / "damping.csv"); v = pd.read_csv(RESULTS / "stabilize" / "reserve.csv"); m = {}
    for p, a in ((True, ""), (False, "Grid")):
        for n, k in (("as planned", "Now"), ("reserve spread", "Spread"), ("reserve spread and raised", "Raised"), ("reserve raised and stabilizers", "Both")):
            m[f"Nadir{k}{a}"] = f"{t[(t.project == p) & (t.measure == n) & (t.event == 'largest unit trip')].f_nadir.iloc[0]:.2f}"
        for b, k in (("system peak", "Peak"), ("high renewables, low load", "Light")):
            for n, j in (("none", "Now"), ("200 MVA and above", "Pss")): m[f"Damp{k}{j}{a}"] = f"{d[(d.project == p) & (d.block == b) & (d.stabilizers == n)].min_damping_pct.iloc[0]:.1f}"
    q = lambda n: d[d.project & (d.block == "system peak") & (d.stabilizers == n)].iloc[0]
    m |= {"DampCoast": f"{q('coast area only').min_damping_pct:.1f}", "DampFive": f"{q('500 MVA and above').min_damping_pct:.1f}", "DampThree": f"{q('300 MVA and above').min_damping_pct:.1f}", "DampBoth": f"{q('200 MVA and above, reserve raised').min_damping_pct:.1f}",
          "NCoast": str(q("coast area only").units), "NFive": str(q("500 MVA and above").units), "NThree": str(q("300 MVA and above").units), "NPss": str(q("200 MVA and above").units)}
    for n, k in (("reserve spread", "Spread"), ("reserve spread and raised", "Raised")):
        r = v[v.project & (v.measure == n)].iloc[0]; m |= {f"Room{k}": f"{r.room_after_mw / 1000:.1f}", f"Cost{k}": f"{round(r.extra_fuel_usd_per_h, -2):,.0f}"}
    m |= {"RoomNow": f"{r.room_before_mw / 1000:.2f}", "RoomUnits": str(int(r.units_with_room_before)), "RespUnits": str(int(r.responsive_units)), "RoomHydro": f"{r.hydro_room_mw / 1000:.2f}"}
    s = pd.read_csv(RESULTS / "ai_load" / "swing_response.csv"); w = pd.read_csv(RESULTS / "ai_load" / "swing_time.csv"); a = pd.read_csv(RESULTS / "ai_load" / "ride_through.csv")
    g = lambda b, n: s[(s.block == b) & (s.stabilizers == n)]; pk = g("system peak", "none"); top = pk.loc[pk.tie_mw_per_mw.idxmax()]; band = pk[pk.tie_mw_per_mw > 2].hz
    fix = s[s.stabilizers != "none"].tie_mw_per_mw.max(); lt = g("high renewables, low load", "none").tie_mw_per_mw.max(); x = lambda n, sh, lo: w[(w.stabilizers == n) & (w["shape"] == sh) & ((w.hz < 0.3) == lo)].iloc[0]
    m |= {"SwingHz": f"{top.hz:.2f}", "SwingGain": f"{top.tie_mw_per_mw:.1f}", "SwingGainFix": f"{fix:.1f}", "SwingGainLight": f"{lt:.1f}", "SwingLo": f"{band.min():.2f}", "SwingHi": f"{band.max():.2f}",
          "SwingSine": f"{x('none', 'sine', False).tie_amp_mw:.0f}", "SwingSineLin": f"{75 * top.tie_mw_per_mw * (1 - math.exp(-q('none').min_damping_pct / 100 * 2 * math.pi * top.hz * 59)):.0f}", "SwingSquare": f"{x('none', 'square', False).tie_amp_mw:.0f}", "SwingSquareFix": f"{x('200 MVA and above', 'square', False).tie_amp_mw:.0f}",
          "SwingSlow": f"{x('none', 'sine', True).tie_amp_mw:.0f}", "SwingSlowLin": f"{75 * pk.tie_mw_per_mw.iloc[(pk.hz - 0.2).abs().argmin()]:.0f}", "TieFlow": f"{x('none', 'sine', True).tie_mw:,.0f}", "SwingLimit": f"{200 / top.tie_mw_per_mw:.0f}", "SwingLimitFix": f"{math.floor(200 / fix / 10) * 10:.0f}"}
    one = a[(a.load_lost_mw > 0) & (a.load_lost_mw < 400)]; big = a[a.load_lost_mw > 400]
    m |= {"RideF": f"{one.f_peak.max():.2f}", "RideV": f"{one.v_campus_peak.max():.2f}", "AreaMW": f"{math.floor(big.load_lost_mw.min() / 10) * 10:,.0f}", "AreaF": f"{big.f_peak.max():.2f}", "AreaV": f"{big.v_grid_peak.max():.2f}", "AreaFPeak": f"{big[big.block == 'system peak'].f_peak.iloc[0]:.2f}", "AreaVPeak": f"{big[big.block == 'system peak'].v_grid_peak.iloc[0]:.2f}"}
    return m


def dispatch_numbers():
    """Do not combine the fixed dynamic experiment with the revised dispatch."""
    folder = RESULTS / "dispatch_check"
    selected = json.loads((RESULTS / "validate/plan_F.json").read_text())
    inputs = json.loads((folder / "input.json").read_text())
    if any(selected[key] != inputs[key] for key in ("load_poi", "re_poi", "bess_mw")) or (
        sorted(selected["optimizer_uprates"]) != inputs["final_uprates"]
    ):
        raise ValueError("Peak replay differs from the selected economic plan")
    trips = pd.read_csv(folder / "trips.csv")
    trips = pd.concat([trips, pd.read_csv(folder / "trip_raised.csv")], ignore_index=True)
    if (len(trips) != 4 or not trips.finished.all() or not trips.t_end.ge(60 - 1e-4).all()
            or trips.duplicated(["project", "measure"]).any() or not np.isfinite(trips.f_nadir).all()):
        raise ValueError("A peak trip stopped before 60 s")
    nadir = trips.set_index(["project", "measure"]).f_nadir
    endpoint = trips.set_index(["project", "measure"]).f_end
    if not np.isfinite(endpoint).all() or (endpoint < nadir - 1e-8).any():
        raise ValueError("A final frequency is missing or below the recorded minimum")
    reserve = pd.read_csv(folder / "reserve.csv").iloc[0]
    raised = pd.read_csv(folder / "raised.csv").iloc[0]
    if (not np.isclose(reserve.room_before_mw, raised.room_before_mw)
            or raised.room_after_mw <= reserve.room_after_mw or raised.overloads_after):
        raise ValueError("Review the peak reserve scenarios")
    d = pd.read_csv(folder / "damping.csv")
    damp = d.loc[d.block.eq("system peak")].set_index("stabilizers").min_damping_pct
    scan = pd.read_csv(folder / "swing_response.csv")
    orig = scan[scan.stabilizers == "none"]
    top = orig.loc[orig.tie_mw_per_mw.idxmax()]
    before, after = matched_swings("dispatch_check")
    waves = pd.read_csv(folder / "swing_time.csv").set_index("stabilizers")
    if not np.allclose(waves.hz, top.hz) or not np.allclose(waves.t_end, 40):
        raise ValueError("Peak frequency or run duration changed")
    return {
        "ReplayHz": f"{top.hz:.3f}", "ReplayGain": f"{top.tie_mw_per_mw:.1f}",
        "ReplayBefore": f"{before:.0f}", "ReplayAfter": f"{after:.0f}",
        "ReplayFull": f"{waves.loc['none', 'tie_amp_mw']:.0f}",
        "ReplayFullFix": f"{waves.loc['200 MVA and above', 'tie_amp_mw']:.0f}",
        "ReplayGrid": f"{nadir[False, 'as planned']:.2f}",
        "ReplayPlan": f"{nadir[True, 'as planned']:.2f}",
        "ReplaySpread": f"{nadir[True, 'reserve spread']:.2f}",
        "ReplayEnd": f"{endpoint[True, 'as planned']:.2f}",
        "ReplaySpreadEnd": f"{endpoint[True, 'reserve spread']:.2f}",
        "ReplayRaised": f"{nadir[True, 'reserve spread and raised']:.2f}",
        "ReplayRoom": f"{reserve.room_before_mw / 1000:.2f}",
        "ReplayExtra": f"{raised.room_after_mw / 1000:.2f}",
        "ReplayFuel": f"{raised.extra_fuel_usd_per_h:,.0f}",
        "ReplayPss": str(int(d[(d.block == "system peak") &
                               (d.stabilizers == "200 MVA and above")].units.iloc[0])),
        "ReplayDamping": f"{damp['none']:.2f}",
        "ReplayControl": f"{damp['200 MVA and above']:.2f}",
        **fault_numbers(),
    }


def matched_site_numbers():
    """Require the reported outcomes at both integration steps on each rating base."""
    runs = pd.read_csv(RESULTS / "emt/site_matched.csv")
    grid = pd.MultiIndex.from_product(
        [[800, 1000], ["P", "Q"], [25, 50]], names=["base_mw", "priority", "step_us"]
    )
    data = runs.set_index(grid.names).sort_index()
    expected = [True, True, True, True, False, False, True, True]
    if (not data.index.equals(grid) or data.recovers.tolist() != expected
            or not runs[["bus", "outage", "xr", "fault_mva"]].nunique().eq(1).all()
            or not np.allclose(runs.scr * runs.base_mw, runs.fault_mva)):
        raise ValueError("Review the matched converter tests before publishing")
    site = pd.read_csv(RESULTS / "siting/candidates_re.csv").set_index("ext")
    first = runs.iloc[0]
    if not np.isclose(first.fault_mva, site.at[first.bus, "fault_mva_n1"]):
        raise ValueError("Matched fault level differs from the site screening")
    return {"SitePlantSCR": f"{first.fault_mva / 800:.2f}",
            "SiteCombinedSCR": f"{first.fault_mva / 1000:.2f}",
            "MatchedXR": f"{first.xr:.2f}", "MatchedOutage": str(int(first.outage))}


def fault_numbers():
    """Stress on the grid-forming battery in the repeated faults next to it."""
    duty = json.loads((RESULTS / "rms_recovery" / "coordinated_fine.json").read_text(encoding="utf-8"))
    return {"FixVolt": f"{duty['v_bess_terminal_peak']:.2f}", "FixCurrent": f"{duty['bess_current_lower_bound_pu']:.2f}"}


def planning_numbers():
    """Keep the summary consistent with the chosen plans and the objective breakdown."""
    alt = pd.read_csv(RESULTS / "optimize" / "alternatives.csv")
    best = alt.sort_values("net_cost").drop_duplicates("tag").set_index("tag")
    plan, grid = best.loc["F"], best.loc["A"]
    breakdown = ["net_grid", "net_fuel", "net_bess", "net_wear", "net_curtail", "net_overload"]
    for tag in ("A", "B", "C", "F"):
        total = best.loc[tag, breakdown].sum(skipna=False)
        if not math.isclose(total, best.loc[tag, "net_cost"], abs_tol=1e-6):
            raise ValueError(f"Plan {tag} objective does not match its components")
    validation = pd.read_csv(RESULTS / "validate" / "summary.csv")
    chosen = validation[validation.chosen & (validation.tag == "F")]
    if len(chosen) != 4 or chosen.block.nunique() != 4:
        raise ValueError("Plan F must have one selected case for each of four snapshots")
    from ..core.assumptions import ECON
    baseline = json.loads((RESULTS / "optimize/baseline_plan.json").read_text())
    fixed = best.loc["C"]
    rates = pd.read_csv(RESULTS / "optimize/flow_audit.csv")
    if len(rates) != len(alt) or rates.filter(like="_error_usd").abs().max().max() > 1:
        raise ValueError("Economic flow audit is incomplete")
    same = pd.read_csv(RESULTS / "optimize/site_equal_resource.csv")
    controlled = same[same.equal_resource].set_index("re_poi")
    if (len(controlled) != 2 or not controlled.loc[311, "separated"]
            or not np.isclose(controlled.loc[311, "re_gwh"], controlled.loc[111, "re_gwh"])):
        raise ValueError("Review the controlled site comparison")
    ac_rows = {}
    blocks = ["system peak", "evening peak", "high renewables, low load", "lightest load"]
    for tag in ("A", "C", "F"):
        sub = validation[validation.chosen & validation.tag.eq(tag)].set_index("block")
        for label, block in zip(("Peak", "Evening", "High", "Light"), blocks):
            row = sub.loc[block]
            ac_rows[f"AC{tag}{label}"] = (
                f"{row.n0_new} & {row.n1_project} & {row.n1_preexisting:,} & "
                f"{row.n1_marginal:,} & {row.n1_unresolved} & {row.status.title()}"
            )
    return ac_rows | {
        "BaseCount": str(len(baseline["upgrades"])),
        "BaseCapital": f"{baseline['cost']['capex_grid']/1e6:.2f}",
        "PlanBattery": f"{fixed.net_cost:.2f}",
        "PlanPremium": f"{fixed.net_cost + ECON['gfm_adder']*fixed.net_bess:.2f}",
        "PlanAddStorage": f"{fixed.net_cost - plan.net_cost:.2f}",
        "PlanRefCost": f"{best.loc['reference','cost_overload']:,.0f}",
        "PlanGap": f"{alt.gap_usd.max():,.0f}",
        "PlanSiteGap": f"{controlled.loc[311, 'above_cheapest_musd']:.3f}",
        "PlanObjective": f"{plan.net_cost:.2f}",
        "GridObjective": f"{grid.net_cost:.2f}",
        "PlanFuel": f"{plan.net_fuel:.3f}",
        "PlanWire": f"{plan.net_grid:.3f}",
        "PlanDirect": f"{plan.net_fuel + plan.net_grid:.2f}",
        "PlanPenalty": f"{round(plan.net_overload, 3) + 0.0:.3f}",
        "PlantFuelSaving": f"{grid.net_fuel - plan.net_fuel:.2f}",
        "MarginalCount": f"{int(chosen.n1_marginal.sum()):,}",
        "SharedUnsolved": str(int(chosen.n1_unresolved_preexisting.sum())),
    }


def corrective_numbers():
    """Reconcile the supplemental designs before quoting them in the brief."""
    def read(name):
        return json.loads((RESULTS / name).read_text(encoding="utf-8"))

    cap = read("voltage_support/capital.json")
    peak_cost = read("peak_support/capital.json")
    thermal = read("peak_support/rating_sensitivity.json")
    light_margin = read("voltage_support/rating_sensitivity.json")
    peak = pd.read_csv(RESULTS / "peak_support/corrected.csv")
    if len(peak) != 4 or not peak.outages.eq(3206).all() or not peak.status.eq("pass").all():
        raise ValueError("Reassess the peak support experiment before publishing")
    if not math.isclose(peak_cost["combined_capital_usd"],
                        cap["capital_usd"] + peak_cost["capital_usd"], abs_tol=0.01):
        raise ValueError("Peak and light-load equipment totals disagree")
    campus = read("campus_voltage/summary.json")
    sonora = read("campus_voltage/plan_F/summary.json")
    v = pd.read_csv(RESULTS / "voltage_support/corrected.csv")
    d = pd.read_csv(RESULTS / "voltage_support/outages.csv")
    full = pd.concat([d, pd.read_csv(RESULTS / "peak_support/outages.csv")], ignore_index=True)
    for _, group in full.groupby(["block", "case"]):
        if (sorted(group.outage) != list(range(3206)) or not group.violations.eq("[]").all()
                or not group.status.isin(["ok", "islanded"]).all()
                or not group.min_voltage.ge(0.90 - 1e-6).all()
                or not group.max_voltage.le(1.10 + 1e-6).all()
                or not group.max_loading_pct.le(100).all()):
            raise ValueError("Incomplete or out-of-bounds main-grid record")
    if len(full) != 8 * 3206 or not math.isclose(thermal["initial_peak_pct"], full.max_loading_pct.max()):
        raise ValueError("Verify coverage and limiting thermal event")
    if (len(v) != 4 or not v.status.eq("pass").all() or len(d) != 4 * 3206
            or campus["status"] != "pass" or sonora["status"] != "pass" or d.status.eq("diverged").any()):
        raise ValueError("Review the corrective design narrative after changed AC results")
    site = pd.read_csv(RESULTS / "weather/comparison.csv")
    costs = site.pivot(index="year", columns="site", values="cost_usd")
    gap = (costs[111] - costs[311]) / 1e6
    if len(gap) != 5 or not site.loc[site.site == 111, "separated"].all() or gap.min() <= 0:
        raise ValueError("Review the weather sensitivity after changed site results")
    grid = pd.read_csv(RESULTS / "optimize/alternatives.csv")
    rows = {}
    for label, block in (("System", "system peak"), ("Evening", "evening peak")):
        for case, tag in (("reference", "Ref"), ("F", "Plan")):
            record = peak[(peak.block == block) & (peak.case == case)].iloc[0]
            rows[f"Results{label}{tag}"] = (
                f"{record.reserve_mw:,.0f} & {record.min_n1_pu:.4f}--{record.max_n1_pu:.4f}"
                f" & {record.max_n1_loading_pct:.2f}"
            )
    for label, block in (("High", "high renewables, low load"), ("Light", "lightest load")):
        for case, tag in (("reference", "Ref"), ("F", "Plan")):
            part = d[(d.block == block) & (d.case == case)]
            meta = v[(v.block == block) & (v.case == case)].iloc[0]
            if len(part) != 3206 or not part.outage.is_unique:
                raise ValueError("Incomplete outage coverage in the corrective screen")
            rows[f"Results{label}{tag}"] = (f"{meta.reserve_mw:,.0f} & {part.min_voltage.min():.4f}--"
                                             f"{part.max_voltage.max():.4f} & {part.max_loading_pct.max():.2f}")
    return rows | {
        "SupportCapital": f"{cap['capital_usd']/1e6:.2f}",
        "SupportAnnual": f"{cap['annual_usd']/1e6:.2f}",
        "PeakCapital": f"{peak_cost['capital_usd']/1e6:.2f}",
        "CombinedCapital": f"{peak_cost['combined_capital_usd']/1e6:.2f}",
        "CombinedAnnual": f"{peak_cost['combined_annual_usd']/1e6:.2f}",
        "CombinedOutages": f"{len(d) + int(peak.outages.sum()):,}",
        "PeakMvar": f"{peak_cost['statcom_mvar']:,}",
        "PeakLocations": str(peak_cost["locations"]),
        "CombinedRatings": str(peak_cost["combined_uprates"]),
        "PeakLargest": f"{peak.max_n1_loading_pct.max():.3f}",
        "PeakBound": f"{thermal['revised_upper_bound_pct']:.3f}",
        "PeakOption": f"{thermal['capital_usd']/1e6:.2f}",
        "CombinedOption": f"{thermal['combined_margin_capital_usd']/1e6:.2f}",
        "CombinedLimit": f"{max(light_margin['revised_upper_bound_pct'], thermal['revised_upper_bound_pct']):.2f}",
        "CombinedTotal": f"{(peak_cost['combined_capital_usd']+thermal['combined_margin_capital_usd'])/1e6:.2f}",
        "CombinedLost": f"{full.isolated_load_mw.max():.1f}",
        "CombinedIsolated": str(int(full.isolated_load_mw.gt(0).sum())),
        "CombinedQ": f"{peak_cost['combined_statcom_mvar']:,}",
        "CombinedBuses": str(peak_cost['combined_locations']),
        "SupportQ": f"{cap['statcom_mvar']:,}",
        "SupportOutages": f"{len(d):,}",
        "SupportIslands": f"{int(d.status.eq('islanded').sum()):,}",
        "SupportLost": f"{d.isolated_load_mw.max():.1f}",
        "MabankFix": f"{campus['corrected_pu']:.6f}",
        "SonoraFix": f"{sonora['corrected_pu']:.6f}",
        "SonoraAnnual": f"{sonora['annual_usd']:,.0f}",
        "SonoraMarginal": f"{sonora['n1_marginal']:,}",
        "PlanFixed": f"{grid.loc[grid.tag == 'F', 'net_cost'].min() + sonora['annual_usd']/1e6:.2f}",
        "PlanAllFixed": f"{read('optimize/plant_cost.json')['net_with_plants_musd_yr'] + sonora['annual_usd']/1e6:.2f}",
        "GridFixed": f"{grid.loc[grid.tag == 'A', 'net_cost'].min() + campus['annual_usd']/1e6:.2f}",
        "WeatherLow": f"{gap.min():.2f}",
        "WeatherHigh": f"{gap.max():.2f}",
        **weather_cost(),
    }


def weather_cost():
    """Annual cost of Plan F, before plant capital, with output estimated from weather data."""
    a = pd.read_csv(RESULTS / "optimize/alternatives.csv")
    parts = [f"cost_{k}" for k in ("grid", "bess", "fuel", "wear", "curtail", "overload")]
    reference = a[a.tag == "reference"].iloc[0][parts].sum()
    years = pd.read_csv(RESULTS / "weather/comparison.csv")
    cost = (years[years.site == 311].cost_usd - reference) / 1e6
    return {"WeatherPlanLow": f"{cost.min():.1f}", "WeatherPlanHigh": f"{cost.max():.1f}"}


def numbers():
    """LaTeX macros for the EMT results and the plant cost, so the text cannot drift from the files."""
    c = pd.read_csv(RESULTS / "emt" / "matlab" / "comparison_min_scr.csv"); f = c[c.control == "GFL"]; cols = [k for k in c if k.startswith("min_stable")]
    m = {"GFLmin": f"{f[cols].min().min():.1f}", "GFLmax": f"{f[cols].max().max():.1f}" if round(f[cols].max().max(), 1) >= f[cols].max().max() else f"{f[cols].max().max():.2f}"}
    has = "min_stable_scr_pscad" in c
    for k, h in zip("abcd", (5, 10, 20, 0)):
        g = c[c.pll_hz == h].sort_values("xr"); m["PS" + k] = " / ".join(f"{v:.2f}" if h else f"{v:.1f}" for v in g.min_stable_scr_pscad) if has else "--"
    d = RESULTS / "emt" / "pscad" / "comparison_dips.csv"
    if d.exists():
        d = pd.read_csv(d); s = pd.read_csv(RESULTS / "emt" / "pscad" / "scr_runs.csv"); m["PSCADruns"] = str(len(d) + len(s))
        far = math.ceil((d.v_fault_pscad - d.v_fault_matlab).abs().max() * 1000) / 1000      # rounded up: "within" must hold
        nm, np_ = int(d.rides_through_matlab.sum()), int(d.rides_through_pscad.sum())
        both = f"Both programs show eventual recovery in all {nm} cases." if nm == np_ == len(d) else f"The plant recovers in {nm} cases in MATLAB and {np_} in PSCAD."
        m["PSCADdips"] = (rf"The {len(d)} cases in each program cover a dip to 0.3 pu and a single-phase fault, with an averaged and a switching bridge, GFL from SCR 3 to 10 and GFM from SCR 2 to 20. "
                          rf"{both}  The voltage during the fault agrees within {far:.3f} pu in every case.")
        m["PSCADindep"] = (r"PSCAD solves the electrical network with its own method and library parts, but its control block uses the same control method as the MATLAB model. "
                           r"The agreement therefore confirms the network solution and the time stepping, not the choice of control gains.")
    else: m |= {"PSCADruns": "--", "PSCADdips": "", "PSCADindep": ""}
    p = json.loads((RESULTS / "optimize" / "plant_cost.json").read_text())
    m |= {"Saving": f"{p['saving_musd_yr']:.2f}", "SavingMWh": f"{p['saving_usd_per_mwh']:.0f}", "BreakEven": f"{round(p['breakeven_usd_per_kw'], -1):.0f}", "PlantKW": f"{p['plant_usd_per_kw']:,.0f}",
          "PlantCapital": f"{p['plant_capital_musd']:.0f}", "PlantYear": f"{p['plant_musd_yr']:.2f}", "AllIn": f"{p['net_with_plants_musd_yr']:.2f}"}
    before, after = matched_swings()
    m |= {"SwingMatched": f"{before:.0f}", "SwingMatchedFix": f"{after:.0f}"}
    m |= planning_numbers()
    m |= dispatch_numbers()
    m |= matched_site_numbers()
    m |= corrective_numbers()
    m |= measures()
    from .brief import write_brief
    write_brief(m)
    (TEX / "numbers.tex").write_text("".join(rf"\newcommand{{\{k}}}{{{v}}}" + "\n" for k, v in m.items()), encoding="utf-8")


def engine():
    e = os.environ.get("TECTONIC") or shutil.which("tectonic")
    if not e: raise SystemExit("LaTeX engine not found: install Tectonic, or set TECTONIC to the path of tectonic.exe")
    return e


def compile_pdf(source, destination, folder=None):
    folder = folder or TEX
    r = subprocess.run([engine(), "-X", "compile", source], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace"); log = r.stdout + r.stderr
    if r.returncode:
        sys.exit(f"Tectonic could not build {source} (exit {r.returncode})\n{log[-4000:].strip()}")
    for line in log.splitlines():
        if line.startswith("warning") and "accessing absolute path" not in line:
            print(line)
    (folder / source).with_suffix(".pdf").replace(destination)
    print("wrote", destination, destination.stat().st_size, "bytes")


def main():
    from . import report_figures, report_numbers
    if report_numbers.main() or report_figures.main(): sys.exit("The report was not rebuilt: a number or figure is missing")
    numbers()
    compile_pdf("report.tex", PDF, LATEX)
    compile_pdf("brief.tex", DOC / "Executive_Brief.pdf")


if __name__ == "__main__":
    main()
