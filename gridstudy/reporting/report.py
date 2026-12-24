"""Stage 9: figures, summary tables and the requirement-to-test traceability matrix, from results/ only.

Draws docs/report/figures (figures.py) and writes docs/report/tables.md and docs/report/traceability.csv.
The narrative report and brief quote these files.
"""
from __future__ import annotations
import json
import numpy as np, pandas as pd
from . import figures
from ..core.grid import RESULTS, ROOT

DOC = ROOT / "docs" / "report"


def rd(p, **kw):
    f = RESULTS / p
    return pd.read_csv(f, **kw) if f.exists() else None


def js(p):
    f = RESULTS / p
    return json.loads(f.read_text()) if f.exists() else None


# ------------------------------------------------------------------ traceability
def case_name(study, block, mode):
    """Short, readable case name, e.g. RMS-peak-GFM."""
    hour = "peak" if "peak" in block else "highRE"
    short = {"grid alone": "grid", "no battery": "none"}.get(mode, mode[:3])
    return f"{study}-{hour}-{short}"


def _rms_summary(runs, extended):
    """Count design events once and check both the original and extended runs."""
    block, mode = runs.iloc[0][["block", "mode"]]
    evidence = "results/dynamics/events.csv"
    all_runs = runs
    if extended is not None:
        extra = extended[(extended.block == block) & (extended["mode"] == mode)]
        if not extra.empty:
            all_runs = pd.concat([runs, extra], ignore_index=True)
            evidence += ", results/dynamics/events_long.csv"

    complete = all_runs[all_runs.finished.eq(True)]
    failed = complete.stable.eq(False).any()
    incomplete = (len(complete) < len(all_runs) or complete.stable.isna().any()
                  or "f_nadir" not in complete or complete.f_nadir.isna().any())
    # A truncated simulation can contain a plausible-looking minimum frequency.
    lo = complete.f_nadir.min() if "f_nadir" in complete else np.nan
    retries = "note" in runs and runs.note.astype("string").str.contains("rerun with", na=False).any()
    result = f"{int((runs.finished & runs.stable).sum())}/{len(runs)} design events completed in step"
    if np.isfinite(lo):
        result += f", minimum {lo:.2f} Hz"
    if retries:
        result += ", fault retried at 0.005 pu reactance"
    if "note" in runs and runs.note.astype("string").str.contains("half the time step", na=False).any():
        result += ", fault at the renewable site repeated with half the time step"
    if failed:
        status = "fail"
    elif incomplete or not np.isfinite(lo):
        status = "inconclusive"
    elif lo < 59.3:
        status = "low frequency"
    else:
        status = "modified fault" if retries else "pass"
    action = "Resolve incomplete simulations before judging recovery" if incomplete else ""
    if not incomplete and lo < 59.3:
        action = "Check fast reserve against the 59.3 Hz screen"
    return result, status, evidence, action


def _dip_summary(emt):
    """Summarize the deep-dip runs separately from the linearized SCR sweep."""
    dips = emt[emt.event == "dip to 0.3 pu, 150 ms"]
    if dips.empty:
        return "No matching dip cases", "not assessed"
    summary = []
    for control, group in dips.groupby("control"):
        counts = group.groupby("scr").ride_through.agg(["sum", "size"])
        rates = ", ".join(f"{scr:g} ({int(row['sum'])}/{int(row['size'])})" for scr, row in counts.iterrows())
        summary.append(f"{control} SCR {rates}")
    if dips.ride_through.isna().any():
        status = "inconclusive"
    elif dips.ride_through.all():
        status = "all tested recover"
    else:
        status = "mixed" if dips.ride_through.any() else "fail"
    return "Recovery by SCR (runs recovered/total). " + ". ".join(summary), status


def _scr_summary(ms, matlab, pscad):
    """Compare the selected POI's N-1 strength with the GFL model thresholds."""
    plan = js("validate/plan_F.json")
    sites = rd("siting/candidates_re.csv")
    limits = {"Python": ms[ms.pll_hz > 0].min_stable_scr}
    paths = ["results/validate/plan_F.json", "results/siting/candidates_re.csv", "results/emt/min_scr.csv"]
    if matlab is not None:
        limits["MATLAB"] = matlab[matlab.pll_hz > 0].min_stable_scr
        paths.append("results/emt/matlab/min_scr.csv")
    if pscad is not None:
        limits["PSCAD"] = pscad[pscad.pll_hz > 0].pscad_min_scr
        paths.append("results/emt/pscad/min_scr.csv")
    evidence = ", ".join(paths)
    if plan is None or sites is None:
        return "Selected POI unavailable", "not assessed", evidence
    site = sites[sites.bus == plan["re_poi"]]
    if len(site) != 1 or not np.isfinite(site.scr_n1.iloc[0]) or site.scr_n1.iloc[0] <= 0:
        return "Selected POI strength unavailable", "not assessed", evidence
    if any(x.empty or not np.isfinite(x).all() for x in limits.values()):
        return "Incomplete GFL threshold sweep", "inconclusive", evidence
    scr = site.scr_n1.iloc[0]
    values = ", ".join(f"{name} {x.max():.2f}" for name, x in limits.items())
    rating = site.fault_mva_n1.iloc[0] / scr
    result = f"Bus {int(site.ext.iloc[0])}, N-1 SCR {scr:.2f} on {rating:,.0f} MW base. GFL thresholds {values}"
    return result, "pass" if scr > max(x.max() for x in limits.values()) else "fail", evidence


def corrective_tests(add):
    """Keep follow-up designs separate from their archived starting cases."""
    matched = rd("emt/site_matched.csv")
    if matched is not None:
        for base, group in matched.groupby("base_mw"):
            hits = group.groupby("priority").recovers.sum()
            complete = (set(zip(group.priority, group.step_us)) == {
                ("P", 25), ("P", 50), ("Q", 25), ("Q", 50)
            } and len(group) == 4 and group.recovers.notna().all())
            add("US", "Weak grid", f"Voltage dip recovery at {base:,.0f} MW",
                "0.3 pu for 150 ms, matched local outage, two time steps", f"DIP-{base:.0f}",
                f"SCR {group.scr.iloc[0]:.2f}, X/R {group.xr.iloc[0]:.2f}. "
                f"Reactive priority {hits.get('Q', 0)}/2, active priority {hits.get('P', 0)}/2",
                ("pass" if group.recovers.all() else "mixed") if complete else "inconclusive",
                "results/emt/site_matched.csv", "Verify controller and protection with plant data")
    peak = rd("peak_support/corrected.csv")
    if peak is not None:
        pairs = {(name, case) for name in ("system peak", "evening peak") for case in ("reference", "F")}
        complete = (len(peak) == 4 and set(zip(peak.block, peak.case)) == pairs
                    and peak.outages.eq(3206).all())
        bad = int(peak[["n0", "n1", "unsolved", "slack_limit_cases"]].sum().sum())
        add("US", "Steady state", "Test both peak snapshots after commitment and voltage support",
            "Absolute voltage, thermal and reference-generator limits", "VAL-PEAK",
            f"{int(peak.outages.sum()):,} outages, {bad} issues. Peak loading {peak.max_n1_loading_pct.max():.3f} %",
            ("pass" if peak.status.eq("pass").all() and not bad else "fail") if complete else "inconclusive",
            "results/peak_support/corrected.csv, results/peak_support/outages.csv, results/peak_support/capital.json",
            "Confirm commitment, switching sequences and equipment availability")
    option = js("peak_support/rating_sensitivity.json")
    if option:
        add("US", "Steady state", "Test extra thermal margin at both peaks",
            "Recheck every loading above 95 % on both grids", "MARGIN-PK",
            f"{option['rechecked']} replays. {option['initial_peak_pct']:.3f} % to "
            f"{option['revised_upper_bound_pct']:.3f} % maximum for USD {option['capital_usd']/1e6:.2f}M",
            "reported", "results/peak_support/rating_sensitivity.json, results/peak_support/rating_sensitivity.csv",
            "Verify physical line and terminal ratings")
    support = rd("voltage_support/corrected.csv")
    if support is not None:
        fields = ["n0", "n1", "unsolved", "slack_limit_cases"]
        expected = {(b, c) for b in ("high renewables, low load", "lightest load") for c in ("reference", "F")}
        complete = (len(support) == 4 and set(zip(support.block, support.case)) == expected
                    and support.outages.eq(3206).all() and support[fields].notna().all().all())
        failures = int(support[fields].sum().sum())
        ok = not failures and support.status.eq("pass").all()
        add("US", "Steady state", "Check two light-load snapshots on both grids after corrections",
            "Absolute voltage, thermal and slack limits on the main island", "VAL-F-FIX",
            f"{int(support.outages.sum()):,} outages, {failures} violations or unsolved cases. "
            f"{int(support.islanded.sum()):,} islanding outcomes",
            ("pass" if ok else "fail") if complete else "inconclusive",
            "results/voltage_support/corrected.csv, results/voltage_support/outages.csv, results/voltage_support/capital.json",
            "Confirm switching, reserve deliverability and costs. Assess disconnected load separately")
    for tag, bus, folder in (("A", "Mabank", "campus_voltage"),
                             ("F", "Sonora", "campus_voltage/plan_F"),
                             ("C", "Sonora", "campus_voltage/plan_C")):
        evening = js(f"{folder}/summary.json")
        if evening:
            title = "Test optional support at an existing low voltage" if tag == "A" else "Restore evening voltage"
            add("US", "Steady state", f"{title}, Plan {tag}", "Evening incremental criteria", f"VAL-{tag}-FIX" if tag == "A" else f"VAL-{tag}-EVE",
                f"{bus} {evening['original_pu']:.6f} to {evening['corrected_pu']:.6f} pu. "
                f"{evening['n1_project']} material in {evening['outages']:,} outages",
                evening["status"], f"results/{folder}/summary.json, results/{folder}/outages.csv",
                f"Verify reactive margin at {bus}")
    mains = rd("campus/transformer_outages.csv")
    if mains is not None:
        for name, code, label in (("paired", "PAIR", "Original paired feeds"),
                                  ("cross-fed, local transfer only", "LOCAL", "Local transfer only"),
                                  ("cross-fed, coordinated", "MAIN", "Coordinated transfers")):
            group = mains[mains.layout.eq(name) & mains.main_out.ne("none")]
            complete = len(group) == 4 and set(group.main_out) == {"A1","A2","B1","B2"}
            add("US", "Campus redundancy", f"{label}, one main out",
                "AC load flow on surviving mains, 120 MVA each", f"CAMP-{code}",
                f"{group.main_pct.max():.2f} % maximum with losses. {int(group.status.eq('pass').sum())}/4 pass",
                ("pass" if group.status.eq("pass").all() else "fail") if complete else "inconclusive",
                "results/campus/transformer_outages.csv, results/campus/transfers.csv",
                "Check transfer timing, protection interlocks and tap positions")
    feeders = rd("campus/path_outages.csv")
    if feeders is not None:
        add("US", "Campus redundancy", "Retain all six blocks after loss of a feeder", "Revised dual feeds", "CAMP-PATH",
            f"{len(feeders)} cases. Maximum main loading {feeders.main_pct.max():.2f} %",
            "pass" if len(feeders) == feeders.path_out.nunique() == 12 and feeders.status.eq("pass").all() else "fail",
            "results/campus/path_outages.csv")
    audit = rd("optimize/flow_audit.csv")
    if audit is not None:
        error = audit.filter(like="_error_usd").abs()
        complete = len(audit) == 31 and error.shape[1] >= 3 and np.isfinite(error).all().all()
        add("US", "Economics", "Reprice dispatch with full DC flows", "One USD per charge per year", "OPT-FLOWS",
            f"{len(audit)} schedules. Largest difference USD {error.max().max():.5f}",
            ("pass" if error.max().max() <= 1 else "fail") if complete else "inconclusive",
            "results/optimize/flow_audit.csv")
    detail = rd("validate/outages.csv")
    if detail is not None:
        solved = detail.loc[detail.outage.eq(2448)]
        ok = len(solved) >= 12 and solved.lost_load_mw.eq(0).all() and solved.status.eq("islanded").all()
        add("US", "Steady state", "Follow the main island after reference transformer loss",
            "Branch 2448 in each AC comparison", "REF-ISLAND",
            f"{len(solved)} cases. Maximum disconnected demand {solved.lost_load_mw.max():.1f} MW",
            "pass" if ok else "fail", "results/validate/outages.csv")
    margin = js("voltage_support/rating_sensitivity.json")
    if margin:
        add("US", "Steady state", "Check loading margin at high renewable output",
            "Caldwell–Somerville rating sensitivity", "VAL-MARGIN",
            f"{margin['initial_peak_pct']:.3f} % to {margin['revised_upper_bound_pct']:.2f} % peak. "
            f"USD {margin['capital_usd']/1e6:.2f}M extra capital", "reported",
            "results/voltage_support/rating_sensitivity.csv, results/voltage_support/rating_sensitivity.json")
    updated = rd("dispatch_check/trips.csv")
    if updated is not None:
        project = updated[updated.project].set_index("measure")
        start, spread = project.loc["as planned"], project.loc["reserve spread"]
        add("US", "Frequency response", "Replay 60 s trip on revised dispatch",
            "59.3 Hz screen after redistributing thermal reserve", "TRIP-NEW",
            f"Minima {start.f_nadir:.2f} Hz as dispatched and {spread.f_nadir:.2f} Hz with spread reserve. "
            f"At 60 s, {start.f_end:.2f} and {spread.f_end:.2f} Hz respectively",
            ("pass" if spread.f_nadir >= 59.3 else "fail") if updated.finished.all() else "inconclusive",
            "results/dispatch_check/trips.csv, results/dispatch_check/reserve.csv")
    raised = rd("dispatch_check/trip_raised.csv")
    if raised is not None:
        row = raised.iloc[0]
        ok = len(raised) == 1 and row.finished and row.t_end >= 59.999 and np.isfinite(row.f_nadir)
        add("US", "Frequency response", "Increase and redistribute responsive thermal headroom",
            "59.3 Hz after largest generator trip on revised dispatch", "TRIP-PLUS",
            f"Minimum {row.f_nadir:.2f} Hz over {row.t_end:.0f} s with increased headroom",
            ("pass" if row.f_nadir >= 59.3 else "fail") if ok else "inconclusive",
            "results/dispatch_check/trip_raised.csv, results/dispatch_check/raised.csv",
            "Confirm reserve timing, cost and deliverability")
    wave = rd("dispatch_check/swing_time.csv")
    if wave is not None:
        from .portfolio import matched_swings
        first, controlled = matched_swings("dispatch_check")
        add("US", "AI demand", "Compare the same two cycles on revised dispatch",
            "Square wave, common interval before 40 s", "AI-NEW",
            f"{wave.hz.iloc[0]:.3f} Hz. Tie amplitude {first:.0f} MW before and {controlled:.0f} MW after stabilizers",
            "reported", "results/dispatch_check/swing_time.csv, results/dispatch_check/waves")
    standby = js("standby/summary.json")
    if standby:
        add("US", "Campus redundancy", "Serve the original outage cases with three independent trains",
            "Capacity and pickup screen", "CAMP-3PATH",
            f"{standby['failures']} of {standby['events']} cases fail. "
            f"Worst pickup {standby['max_transfer_s']:.0f} s, UPS margin {standby['ups_margin_s']:.0f} s",
            "pass" if standby["events"] == 42 and not standby["failures"] else "fail",
            "results/standby/summary.json, results/standby/comparison.csv, results/standby/pickup.csv",
            "Check three-way load transfer, batteries and auxiliary ride-through")
        add("US", "Campus redundancy", "Add a blackout to the maintenance and fault pairs",
            "Additional stress beyond design cases", "CAMP-3OUT",
            f"{standby['extra_blackout_pair_failures']} of {standby['extra_blackout_pairs']} cases lose IT load",
            "fail" if standby["extra_blackout_pair_failures"] else "pass", "results/standby/blackout_pairs.csv",
            "Review concurrent maintenance and common-mode failures")
        bound = standby.get("capacity_bound")
        if bound:
            add("US", "Campus redundancy", "Estimate one-train capacity for combined failures",
                "Capacity sensitivity only", "CAMP-BOUND",
                f"{bound['sets_per_block']} sets per block. {bound['extra_blackout_pair_failures']}/{bound['extra_blackout_pairs']} "
                f"extra cases lose load. Margin {bound['margin_mw']:.1f} MW",
                "reported", "results/standby/capacity_bound.csv, results/standby/summary.json",
                "Check space, cost, transfers and common-mode failures")
    controlled = rd("optimize/site_equal_resource.csv")
    if controlled is not None:
        sites = controlled.pivot(index="equal_resource", columns="re_poi", values="cost_musd")
        gap = sites[111] - sites[311]
        add("US", "Economics", "Hold resource profiles equal between sites",
            "Fixed campus, no battery", "SITE-SAME",
            f"Paris 2 minus Abilene, USD millions per year. Assumed {gap.loc[False]:+.3f}, "
            f"equal output {gap.loc[True]:+.3f}",
            "reported", "results/optimize/site_equal_resource.csv",
            "Separate resource quality from network costs")
    sites = rd("weather/comparison.csv")
    if sites is not None:
        paired = sites.pivot(index="year", columns="site", values="cost_usd")
        bounds = sites.pivot(index="year", columns="site", values="lower_bound_usd")
        wins = int((paired[311] < bounds[111]).sum())
        add("US", "Economics", "Compare two sites with ERA5 weather proxies", "Fixed campus, no battery", "SITE-ERA5",
            f"Abilene objective below the Paris 2 lower bound in {wins} of {len(paired)} years",
            "reported", "results/weather/comparison.csv, results/weather/blocks.csv, data/weather/README.md",
            "Check chronological production with site measurements")
    recovery = js("rms_recovery/summary.json")
    if recovery:
        origin = recovery["original"]
        add("US", "Dynamic stability", "Check the fault-on voltage solution at the original settings",
            "Positive terminal magnitudes", "GFM-INIT",
            f"At 0.0001 pu fault reactance, renewable terminal magnitude {origin['v_re_terminal']:.6f} pu",
            origin["status"], "results/rms_recovery/original_initialization.csv",
            "Reject nonphysical roots before judging stability")
        for name, title, code in (("retry", "Repeat the 0.005 pu fault", "GFM-RETRY"),
                                  ("setpoint", "Adjust the new inverter only, 0.0001 pu fault", "GFM-VREF"),
                                  ("setpoint_refined", "Refine the time step for the same single inverter change", "GFM-STEP"),
                                  ("coordinated", "Coordinate both inverters, 0.0001 pu fault", "GFM-BOTH")):
            if name not in recovery:
                continue
            record = recovery[name]
            fine = js("rms_recovery/" + name + "_fine.json")
            result = (f"Reached {fine['t_end']:.1f} s. Battery terminal peak {fine['v_bess_terminal_peak']:.3f} pu"
                      if record["step_check"] else "No verified trajectory at both step limits")
            add("US", "Dynamic stability", title, "Rotor and voltage recovery, two step limits", code,
                result, record["status"], "results/rms_recovery/summary.json, results/rms_recovery/events.csv",
                ("Check equipment voltage duty and validated controller models" if record["step_check"]
                 else "Review the other inverter terminal and reject nonphysical voltages"))
        duty = js("rms_recovery/coordinated_fine.json")
        if duty and duty.get("finished") and "bess_current_lower_bound_pu" in duty:
            add("US", "Dynamic stability", "Assess the current implied by the coordinated fault simulation",
                "Lower bound from transformer impedance and voltage magnitudes", "GFM-DUTY",
                f"Peak current at least {duty['bess_current_lower_bound_pu']:.2f} pu on 200 MVA base",
                "screen only", "results/rms_recovery/coordinated_fine.json, results/rms_recovery/README.md",
                "Replay with validated current limiting and protection")
    match = js("fault_benchmark/summary.json")
    if match:
        for key, name in (("psse", "PSS/E"), ("powerfactory", "PowerFactory")):
            metric = match["three_cycle"][key]
            add("US", "Model reconciliation", f"Unsaturated ANDES against {name}",
                "50 ms fault, seven waveform criteria", "BENCH-" + ("PSSE" if key == "psse" else "PF"),
                f"{metric['passed']}/7 pass. Maximum angle error {metric['max_angle_deg']:.3f} degrees",
                "pass" if metric["passed"] == 7 else "fail",
                "results/fault_benchmark/summary.json, results/fault_benchmark/waveforms.csv",
                "Compare saturation and machine equations" if metric["passed"] != 7 else "")
        for trial, title, code in (("three_cycle", "50 ms fault", "MATCH-PF"), ("five_cycle", "five-cycle fault", "LONG-PF")):
            metric = match.get(trial, {}).get("powerfactory_matched")
            if metric:
                add("US", "Model reconciliation", f"Match PowerFactory windings for the {title}",
                    "Seven waveform criteria", code,
                    f"{metric['passed']}/7 pass. Maximum angle error {metric['max_angle_deg']:.3f} degrees",
                    "pass" if metric["passed"] == 7 else "fail",
                    "results/fault_benchmark/summary.json, results/fault_benchmark/waveforms.csv",
                    "Check drift over the post-fault record" if metric["passed"] != 7 else "")


def traceability():
    base = js("base/summary.json"); pf = js("pf/comparison.json"); rms = js("pf/rms_summary.json")
    val = rd("validate/summary.csv"); pv = rd("stability/voltage_margin.csv"); eig = rd("stability/eigenvalues.csv")
    dyn = rd("dynamics/events.csv"); emt = rd("emt/cases.csv"); ms = rd("emt/min_scr.csv")
    camp = js("campus/summary.json"); fa = rd("campus/faults.csv"); af = rd("campus/arc_flash.csv"); hm = rd("campus/harmonics.csv")
    co = rd("campus/coordination.csv"); red = rd("campus/redundancy.csv"); alt = rd("optimize/alternatives.csv"); sen = rd("optimize/sensitivity.csv")
    rows = []

    def add(region, area, req, clause, case, result, status, evidence, action=""):
        rows.append(dict(region=region, area=area, requirement=req, clause=clause, case_id=case, result=result, status=status, evidence=evidence, corrective_action=action))

    add("US", "Model reconciliation", "Base case matches published solution; investigate dV > 0.005 pu", "Project criterion", "BASE-0",
        f"max dV {base['max_dv_vs_published']:.1e} pu vs MATPOWER; pandapower {base['pandapower']['max_dv_pu']:.1e} pu",
        "pass" if base["max_dv_vs_published"] <= 0.005 and base["pandapower"]["passed"] else "fail", "results/base/summary.json")
    add("US", "Model reconciliation", "Commercial-tool load flow agrees with project engine", "Project criterion", "PF-LF-1",
        f"PowerFactory 15.1, 2000 buses: max dV {pf['qlim']['max_dv_pu']:.1e} pu, max dAngle {pf['qlim']['max_dangle_deg']:.1e} deg", "pass" if pf["passed"] else "fail", "results/pf/comparison.json")
    # The sweep stores simulation timestamps. The fault starts after t = 0.
    def elapsed_ms(bracket):
        return "-".join(f"{(t - rms['fault_applied_s']) * 1000:.1f}" for t in bracket) + " ms"

    comparison = rd("pf/rms_comparison.csv")
    result = f"Fault duration at the stability limit. PowerFactory {elapsed_ms(rms['cct_powerfactory'])}, ANDES {elapsed_ms(rms['cct_andes'])}"
    status, evidence = "not assessed", "results/pf/rms_summary.json"
    if comparison is not None and not comparison.empty:
        failed = comparison.status.str.startswith("FAIL", na=False).sum()
        result += f". {failed}/{len(comparison)} trace checks failed"
        status = "fail" if failed else ("pass" if comparison.status.eq("pass").all() else "inconclusive")
        evidence += ", results/pf/rms_comparison.csv"
    add("US", "Model reconciliation", "Nine-bus RMS traces meet comparison tolerances", "Project criterion", "PF-RMS-1",
        result, status, evidence, "Investigate the difference between models")
    ck = js("psse/ninebus_cct.json"); lf = rd("pf/plan_F/comparison_loadflow_n1.csv"); fl = rd("pf/plan_F/comparison_faults.csv"); pg = rd("psse/comparison_grid.csv"); pc = rd("psse/comparison_campus.csv")
    el = rd("etap/comparison_loadflow.csv"); ei = rd("etap/comparison_SC_IEC_Max.csv"); ea = rd("etap/comparison_SC_ANSI.csv"); hc = rd("pf/harmonics/comparison.csv"); mm = rd("emt/matlab/min_scr.csv"); md = rd("emt/matlab/dips.csv")
    if ck:
        add("US", "Model reconciliation", "Third tool on the same benchmark", "Project criterion", "PSSE-RMS-1", f"PSS/E fault duration at the stability limit {elapsed_ms(ck['psse'])}", "reported", "results/psse/ninebus_cct.json, results/pf/rms_summary.json",
            "Investigate the difference between models")
    if lf is not None:
        matched = (lf.outages_solved_pf == lf.outages) & (lf.outages_solved_python == lf.outages)
        add("US", "Model reconciliation", "Sampled outages solve in both programs", "Project criterion", "PF-PLANF",
            f"PowerFactory, {len(lf)} snapshots. Max dV {lf.max_dv_pu.max():.1e} pu. {lf.outages_solved_pf.sum()}/{lf.outages.sum()} solve in PowerFactory. Max loading difference {lf.n1_max_dloading_pct.max():.5f} points",
            "pass" if len(lf) and matched.all() else "fail", "results/pf/plan_F/comparison_loadflow_n1.csv", "60 outages per snapshot")
    if fl is not None:
        z = fl[fl.quantity.str.contains("Z1")].max_pct.max(); k1 = fl[fl.quantity == "line-to-ground current"]
        add("US", "Fault duty", "Compare fault impedance and ground current", "IEC 60909 / complete method", "PF-SC-2000", f"PowerFactory Z1 at 2,000 buses, max {z:.3f} %. Ground current at {k1.buses.min():,} buses, {k1.median_pct.max():.2f} % median, {k1.max_pct.max():.1f} % worst", "reported", "results/pf/plan_F/comparison_faults.csv", "zero-sequence data are typical ratios, not utility data")
    if pg is not None:
        add("US", "Model reconciliation", "Independent load flow and N-1 in PSS/E", "Project criterion", "PSSE-GRID", f"28-bus equivalent: max dV {pg.max_dv_pu.max():.1e} pu; {pg.solved_psse.sum()}/{pg.outages.sum()} sampled outages solve", "reported", "results/psse/comparison_grid.csv", "PSS/E Xplore is limited to 50 buses")
    if pc is not None:
        add("US", "Fault duty", "Campus faults in a third tool", "IEC 60909-0, PSS/E 36.7", "PSSE-SC", f"{pc.psse_vs_pf_pct.min():+.1f} to {pc.psse_vs_pf_pct.max():+.1f} % against PowerFactory", "reported", "results/psse/comparison_campus.csv")
    if el is not None:
        add("US", "Campus", "Campus load flow in ETAP", "Project criterion", "ETAP-LF", f"{len(el)} buses, max difference {(el.etap_pct - el.python_pct).abs().max():.5f} points. Lowest voltage {el.etap_pct.min():.2f} % with nominal taps", "reported", "results/etap/comparison_loadflow.csv", "main transformers need on-load tap changers holding 34.5 kV at 1.02 pu")
    if ei is not None and ea is not None:
        dm = lambda t: t[[c for c in t if c.startswith("diff")]].abs().max().max()
        add("US", "Fault duty", "Campus faults in ETAP, two standards", "IEC 60909-0 and ANSI C37", "ETAP-SC", f"Max difference {dm(ei):.1e} % (IEC), {dm(ea):.1e} % (ANSI)", "reported", "results/etap/comparison_SC_IEC_Max.csv, results/etap/comparison_SC_ANSI.csv")
        arc = rd("etap/comparison_arc_flash.csv")
        if arc is not None:
            buses = arc.set_index("bus", verify_integrity=True)
            low, medium = (buses.loc[bus] for bus in ("BLK1A-480V", "BLK1A-13"))
            add("US", "Arc flash", "Incident energy at main-breaker clearing", "IEEE 1584-2018, ETAP 19", "ETAP-AF",
                f"480 V {low.etap_2018_cal:.1f}, 13.8 kV {medium.etap_2018_cal:.1f} cal/cm2 (2002 edition {low.etap_2002_cal:.1f}, {medium.etap_2002_cal:.1f})",
                "reported (screening)", "results/etap/comparison_arc_flash.csv", "Verify clearing times and equipment geometry with the responsible engineer")
    if hc is not None:
        add("US", "Harmonics", "Same harmonic verdict in both programs", "IEEE 519", "PF-HARM", f"PowerFactory: {(hc.pf_status == hc.python_status).sum()}/{len(hc)} verdicts identical, {(hc.pf_totals == hc.python_totals).sum()}/{len(hc)} on the totals alone; max TDD difference {(hc.pf_tdd_hv - hc.python_tdd_hv).abs().max():.2f} points", "pass" if len(hc) and hc.pf_status.eq(hc.python_status).all() else "fail", "results/pf/harmonics/comparison.csv")
    if mm is not None and md is not None:
        w = mm[mm.pll_hz > 0].min_stable_scr
        add("US", "Weak grid", "Three-phase converter model with sampled control", "Project criterion", "MAT-EMT", f"MATLAB GFL limit SCR {w.min():.2f}-{w.max():.2f}, {int(md.rides_through.sum())}/{len(md)} dip and single-phase fault runs recover", "reported", "results/emt/matlab/min_scr.csv, results/emt/matlab/dips.csv",
            "GFM slips a pole at SCR 20 after a deep dip before recovering; holding its angle cures that but fails for single-phase faults at SCR 10-20, so the limiter needs supplier proof")
    ps = rd("emt/pscad/min_scr.csv"); pd3 = rd("emt/pscad/comparison_dips.csv")
    if ps is not None and pd3 is not None:
        w = ps[ps.pll_hz > 0]
        add("US", "Weak grid", "Third EMT model, in PSCAD: three-phase, sampled control, switching", "Project criterion", "PSCAD-EMT", f"PSCAD: GFL limit SCR {w.pscad_min_scr.min():.2f}-{w.pscad_min_scr.max():.2f}, within {(ps.pscad_min_scr - ps.matlab_min_scr).abs().max():.2f} of MATLAB; {int(pd3.rides_through_pscad.sum())}/{len(pd3)} fault runs recover",
            "reported", "results/emt/pscad/min_scr.csv, results/emt/pscad/comparison_dips.csv", "PSCAD shares the MATLAB control method")
    if val is not None:
        last = val[val.chosen] if "chosen" in val else val.sort_values("iteration").groupby(["tag", "block"]).tail(1)
        for tag in last.tag.unique():
            g = last[last.tag == tag]
            n0 = int(g.n0_new.fillna(0).sum()); n1p = int(g.n1_project.fillna(0).sum())
            unr = int(g.get("n1_unresolved_project", g.n1_unresolved).fillna(0).sum())
            missing = (set(g.block) != {"system peak", "evening peak", "high renewables, low load", "lightest load"}
                       or len(g) != 4 or not g.status.isin(["pass", "FAIL"]).all()
                       or g[["n0_new", "n1_project", "n1_unresolved"]].isna().any().any())
            n0_st = "fail" if n0 else ("inconclusive" if missing else "pass")
            n1_st = "fail" if n1p or unr else ("inconclusive" if missing else "pass")
            add("US", "Steady state", "No new N-0 violation at 0.95-1.05 pu and rated loading", "Project screen, NERC TPL-001 P0 analogy", f"VAL-{tag}-N0",
                f"{n0} new violation{'s' if n0 != 1 else ''} in {len(g)} snapshots", n0_st, "results/validate/summary.csv",
                "Investigate new intact violations" if n0 else "")
            add("US", "Steady state", "No material project N-1 violation or new non-convergence", "Project screen, 0.90-1.10 pu, 0.005 pu or 30 MVA materiality", f"VAL-{tag}-N1",
                f"{n1p} material, {int(g.n1_marginal.sum())} marginal, {unr} new unsolved. Up to {int(g.n1_preexisting.fillna(0).max()):,} pre-existing per snapshot",
                n1_st, "results/validate/summary.csv", "Review islanding and unresolved outages separately")
    idle = rd("validate/summary_idle_units_off.csv")
    if idle is not None:
        initial = idle[(idle.tag == "F") & (idle.iteration == 0)]
        failed = int(initial.status.eq("FAIL").sum())
        add("US", "Steady state", "Plan F with idle generators offline", "Costed dispatch, original upgrades", "VAL-F-OFF",
            f"{failed} of {len(initial)} snapshots fail with idle units offline", "fail" if failed else "reported",
            "results/validate/summary_idle_units_off.csv", "Model unit commitment and reactive support at light load")
    if pv is not None:
        for _, r in pv[pv.case == "plan F"].iterrows():
            ceiling = " (search ceiling)" if r.limit == "search ceiling reached" else ""
            solved = np.isfinite(r.v_poi) and np.isfinite(r.margin_mw)
            result = (f"Initial POI voltage {r.v_poi:.3f} pu. Last solution at +{r.margin_mw:.0f} MW{ceiling}"
                      if solved else "Base power flow did not converge")
            add("US", "Voltage stability", "Report the P-V convergence margin", "Project screen only", f"PV-{r.block[:4]}-{r.contingency[:6]}",
                f"{result} ({r.contingency}, {r.block})", "reported" if solved else "inconclusive", "results/stability/voltage_margin.csv",
                "Assess voltage and thermal limits separately before estimating usable capacity")
    if eig is not None:
        for _, r in eig.iterrows():
            if not r.solved:
                add("US", "Small-signal", "Check modes and damping", "Project criterion", case_name("EIG", r.block, r["mode"]),
                    "Operating point did not solve", "inconclusive", "results/stability/eigenvalues.csv")
                continue
            add("US", "Small-signal", "No unstable mode; damping at least 5 % (screening value)", "Project criterion", case_name("EIG", r.block, r["mode"]),
                f"{r.unstable_modes} unstable, minimum damping {r.min_damping_pct:.1f} % ({r['mode']}, {r.block})",
                "pass" if r.unstable_modes == 0 and r.min_damping_pct >= 5 else ("fail" if r.unstable_modes else "below screening value"), "results/stability/eigenvalues.csv",
                "Assess stabilizer coverage across the grid" if r.min_damping_pct < 5 else "")
    if dyn is not None:
        extended = rd("dynamics/events_long.csv")
        for (blk, mode), g in dyn.groupby(["block", "mode"]):
            add("US", "RMS dynamics", "Synchronism and 59.3 Hz frequency screen", "Illustrative events with five-cycle fault clearing",
                case_name("RMS", blk, mode), *_rms_summary(g, extended))
    sd, st_, sw, rt = rd("stabilize/damping.csv"), rd("stabilize/trips.csv"), rd("ai_load/swing_response.csv"), rd("ai_load/ride_through.csv")
    if sd is not None:
        for b, g in sd[sd.project & (sd.stabilizers == "200 MVA and above")].groupby("block"):
            z = g.min_damping_pct.iloc[0]
            add("US", "Small-signal", "Damping at least 5 % with stabilizers on units of 200 MVA and above", "Project criterion", case_name("PSS", b, "no battery"), f"minimum among sampled modes {z:.1f} % with {g.units.iloc[0]} stabilizers ({b})", "pass" if z >= 5 else "below screening value", "results/stabilize/damping.csv", "grid measure, for the transmission owner")
    if st_ is not None:
        for n, k in (("reserve spread", "spread"), ("reserve spread and raised", "raised")):
            trip = st_[st_.project & (st_.block == "system peak") & (st_.measure == n) & (st_.event == "largest unit trip")]
            lo = trip.f_nadir.min()
            result, status = "No complete peak-hour run", "inconclusive"
            if len(trip) == 1 and trip.finished.eq(True).all() and np.isfinite(lo):
                result, status = f"lowest frequency {lo:.2f} Hz at system peak ({n}, earlier dispatch)", "pass" if lo > 59.3 else "fail"
            add("US", "RMS dynamics", "Lowest frequency above 59.3 Hz after losing the largest plant", "Project criterion", f"RES-{k.upper()}", result, status, "results/stabilize/trips.csv", "grid measure, for the system operator")
    if sw is not None:
        g = sw[sw.stabilizers == "none"].tie_mw_per_mw.max(); h = sw[sw.stabilizers != "none"].tie_mw_per_mw.max()
        status = "pass with stabilizers only" if g > 1 >= h else ("pass" if max(g, h) <= 1 else "fail")
        add("US", "AI load", "Aggregate tie-line gain at most one at sampled frequencies", "Project criterion", "AI-SWING", f"peak linear gain {g:.1f} MW per MW without stabilizers, {h:.1f} with", status if np.isfinite([g, h]).all() else "inconclusive", "results/ai_load/swing_response.csv", "Validate waveform-specific limits before operation")
    if rt is not None:
        campus_mw = rt.loc[rt.behaviour == "returns", "load_lost_mw"].min()
        for label, key, o in (("Campus", "AI-RIDE", rt[rt.load_lost_mw == campus_mw]),
                              ("Area", "AI-AREA", rt[rt.load_lost_mw > campus_mw])):
            complete = not o.empty and o.finished.eq(True).all() and o[["v_grid_peak", "f_peak"]].notna().all().all()
            status = ("pass" if o.v_grid_peak.max() <= 1.10 else "fail") if complete else "inconclusive"
            result = f"Peak frequency {o.f_peak.max():.2f} Hz, transmission voltage {o.v_grid_peak.max():.2f} pu" if complete else "Incomplete load transfer runs"
            add("US", "AI load", f"{label} transfer. Voltage <= 1.10 pu from 50 ms after final clearing", "Project criterion", key, result, status, "results/ai_load/ride_through.csv")
    if emt is not None:
        add("US", "IBR ride-through", "Recovery after a 0.3 pu, 150 ms source dip", "Generic averaged converter model", "EMT-LVRT",
            *_dip_summary(emt), "results/emt/cases.csv", "Test the selected POI strength with supplier models")
    if ms is not None:
        add("US", "Weak grid", "POI SCR above the sampled GFL thresholds", "Project criterion", "EMT-SCR", *_scr_summary(ms, mm, ps))
    if fa is not None:
        add("US", "Fault duty", "Maximum fault current within breaker interrupting rating", "IEC 60909-0 (method); ratings per IEEE C37", "CAMP-SC",
            f"worst duty {fa.duty_pct.max():.0f} % ({fa.loc[fa.duty_pct.idxmax(), 'bus']})", "pass" if (fa.status == "pass").all() else "fail", "results/campus/faults.csv")
    if co is not None:
        pfc = rd("pf/campus_sc_comparison.csv")
        if pfc is not None:
            add("US", "Fault duty", "Independent check of campus fault currents", "IEC 60909-0, PowerFactory 15.1", "CAMP-SC-PF",
                f"PowerFactory {pfc.diff_pct.min():+.1f} to {pfc.diff_pct.max():+.1f} % against the Python model; worst duty {pfc.pf_duty_pct.max():.0f} %",
                "pass" if (pfc.status == "pass").all() else "fail", "results/pf/campus_sc_comparison.csv",
                "add motor contribution to 34.5 kV faults in the hand model")
        add("US", "Protection", "Grade devices at selected currents with >= 0.30 s margin", "Project criterion; IEEE C37.112 inverse-time curves", "CAMP-PROT",
            f"Minimum at selected points {co.margin_s.min():.2f} s", "screen only" if co.margin_s.min() >= 0.3 else "fail", "results/campus/coordination.csv", "Verify full device curves and clearing times")
    if af is not None:
        w = af.loc[af.e_cal.idxmax()]
        add("US", "Arc flash", "Report incident energy, clearing time and mode", "IEEE 1584-2002 screen with assumed clearing times", "CAMP-AF",
            f"worst {w.e_cal:.1f} cal/cm2 at {w.bus} ({w.clearing}); 34.5 kV outside model range", "reported (screening)", "results/campus/arc_flash.csv",
            "Verify actual clearing times before assessing protection")
    if hm is not None:
        best, total = hm[hm.status == "pass"], hm[hm.totals == "pass"]
        add("US", "Harmonics", "Voltage THD, current TDD and every current order at the PCC within limits", "IEEE 519, 500 kV PCC, limits per order of the 2014 edition", "CAMP-HARM",
            f"{len(best)}/{len(hm)} options meet all limits; {len(total)}/{len(hm)} meet THD and TDD, with orders {total.orders_over.iloc[0] if len(total) else '-'} above their own limit", "pass" if len(best) else "fail",
            "results/campus/harmonics.csv", "Measured spectra and a filter for the orders from 23")
    if red is not None:
        for topo, g in red.groupby("topology", sort=False):
            single = g[g.event == "single failure"]
            lost = single[~single.it_supplied]
            evidence = "results/campus/redundancy.csv"
            add("US", "Campus redundancy", "Maintain IT load for single failures with utility available", "Project criterion", f"CAMP-RED-{topo}",
                f"{len(lost)}/{len(single)} single failures lose IT load" + (f" ({', '.join(lost.out)})" if len(lost) else ""),
                "pass" if len(single) and not len(lost) else "fail", evidence)
            if topo == "2N":
                for event, code in [("single failure during utility loss", "BACKUP"), ("failure during maintenance", "MAINT")]:
                    subset = g[g.event == event]
                    add("US", "Campus redundancy", f"Maintain IT load under a {event}", "2N stress test", f"CAMP-{code}",
                        f"{int((~subset.it_supplied).sum())}/{len(subset)} scenarios lose IT load",
                        "pass" if len(subset) and subset.it_supplied.all() else "fail", evidence,
                        "Verify surviving paths and standby capacity under combined outages")
    if alt is not None:
        cases = alt[alt.tag != "reference"]
        scenarios = 0 if sen is None else int(sen.tag.str.endswith("|F").sum())
        add("US", "Economics", "Compare annual objectives against the no-project case", "Project criterion", "OPT-ECON",
            f"{cases.tag.nunique()} configurations, {len(cases)} site cases, {scenarios} sensitivities. Includes penalties. Renewable capital priced separately",
            "reported", "results/optimize/alternatives.csv, results/optimize/sensitivity.csv, results/optimize/plant_cost.json")
    corrective_tests(add)
    from .report_final import requirements       # rows of the final design
    requirements(add)
    add("US", "Interconnection process", "Large-load and generation interconnection studies follow the TSP/ERCOT process", "ERCOT Planning Guide s.5 (generation), large-load interconnection process",
        "PROC-US", "study methods mirror the steady-state, short-circuit and stability screens; no ERCOT data or approval", "not assessed", "docs/report/Portfolio_Report.pdf", "formal study by the TSP and ERCOT")
    # UAE applicability register: separate 50 Hz exercise, never a compliance claim
    for area, req in (("Steady state", "Transmission planning and security criteria for the 50 Hz system"),
                      ("Connection", "Connection conditions for large loads and generating plants, including fault ride-through and reactive capability"),
                      ("Power quality", "Harmonic and flicker limits at the connection point"),
                      ("Frequency", "Frequency range and response at 50 Hz; recalculate inertia, governor and PLL settings"),
                      ("Protection", "Fault levels and protection requirements of the network operator")):
        add("UAE", area, req, "Abu Dhabi DoE / TRANSCO codes; clause to be taken from the current edition", "UAE-" + area[:4].upper(),
            "Texas benchmark is 60 Hz; no 50 Hz case built", "not assessed", "docs/report/Portfolio_Report.pdf", "build a 50 Hz illustrative case before any comparison")
    t = pd.DataFrame(rows)
    t.to_csv(DOC / "traceability.csv", index=False)
    return t


def tables(trace):
    out = ["# Generated tables", "", "Written by `python -m gridstudy.reporting.report` from results/. Do not edit by hand.", ""]
    def md(df, title):
        clean = df.astype(object).where(df.notna(), None)
        out.extend([f"## {title}", "", clean.to_markdown(index=False, floatfmt=".5g", missingval="—"), ""])
    a = rd("optimize/alternatives.csv")
    if a is not None:
        b = a[a.tag != "reference"].sort_values("net_cost").drop_duplicates("tag").sort_values("tag")
        columns = {"tag": "Plan", "load_name": "Campus", "re_name": "Renewables",
                   "bess_mw": "Battery MW", "n_upgrades": "Uprates", "net_fuel": "Fuel",
                   "net_grid": "Wires", "net_overload": "Penalty", "net_bess": "Battery",
                   "net_cost": "Objective"}
        md(b[list(columns)].rename(columns=columns), "Annual change from the no-project case (USD millions)")
        out.extend(["The table shows the lowest objective per optimized configuration. Renewable capital is priced separately. "
                    "The overload penalty is a modeling weight. D and E are discussed in the report.", ""])
    v = rd("validate/summary.csv")
    if v is not None:
        last = v[v.chosen] if "chosen" in v else v.sort_values("iteration").groupby(["tag", "block"]).tail(1)
        columns = {"tag": "Plan", "block": "Snapshot", "status": "Screen", "n0_new": "New N-0",
                   "n1_project": "Material N-1", "n1_preexisting": "Existing N-1",
                   "n1_marginal": "Marginal N-1", "n1_islanding": "Islanding",
                   "n1_unresolved": "Unsolved", "n1_unresolved_project": "New unsolved"}
        md(last[list(columns)].rename(columns=columns), "Incremental AC validation")
        out.extend(["The screen compares each plan with the no-project dispatch. Islanding and non-convergence are separate outcomes. "
                    "See [the full summary](../../results/validate/summary.csv) for voltages, loading and capacitor operations.", ""])
    site_check = rd("optimize/site_equal_resource.csv")
    if site_check is not None:
        md(site_check[["re_name", "equal_resource", "re_gwh", "n_upgrades",
                       "gap_usd", "above_cheapest_musd", "separated"]],
           "Resource sensitivity at Abilene and Paris 2")
    w = rd("weather/comparison.csv")
    if w is not None:
        energy = w.pivot(index="year", columns="site", values="re_gwh")
        costs = w.pivot(index="year", columns="site", values="cost_usd")
        md(pd.DataFrame({"Year": energy.index, "Abilene GWh": energy[311], "Paris 2 GWh": energy[111],
                         "Paris 2 minus Abilene, USD millions": (costs[111] - costs[311])/1e6}),
           "Weather sensitivity, 24 weighted blocks per year")
        out.extend(["[ERA5 data and conversion assumptions](../../data/weather/README.md). Site profiles vary independently of the AC screens below.", ""])
    support = rd("voltage_support/corrected.csv")
    if support is not None:
        md(support[["block", "case", "starts", "reserve_mw", "vmin", "vmax", "n0", "n1", "unsolved", "islanded", "status"]],
           "Light-load remedy, absolute main-grid screen")
        out.extend(["Voltage minima and maxima describe intact transmission buses. "
                    "[Outage records](../../results/voltage_support/outages.csv) include separated load and shunt switching.", ""])
    for p, title in (("peak_support/corrected.csv", "Peak cases with additional support"),
                     ("emt/site_matched.csv", "Abilene dip response at matched fault level and X/R"),
                     ("voltage_support/rating_sensitivity.csv", "Additional Caldwell–Somerville capacity"),
                     ("dispatch_check/trips.csv", "Reoptimized dispatch, peak trip"),
                     ("dispatch_check/trip_raised.csv", "Reoptimized dispatch, increased thermal headroom"),
                     ("dispatch_check/swing_time.csv", "Reoptimized dispatch, 40 s square-wave runs"),
                     ("dispatch_check/damping.csv", "Reoptimized dispatch, oscillatory damping"),
                     ("campus/transformer_outages.csv", "Main transformer loading including losses"),
                     ("stability/voltage_margin.csv", "Voltage margin"), ("stability/eigenvalues.csv", "Eigenvalues"), ("emt/min_scr.csv", "EMT weak-grid limit"),
                     ("campus/faults.csv", "Campus fault duty"), ("campus/harmonics.csv", "Campus harmonics")):
        d = rd(p)
        if d is not None: md(d.drop(columns=[c for c in ("least_damped",) if c in d]), title)
    for path, title in (("dynamics/events.csv", "Fixed-dispatch RMS events, 15 s runs"), ("dynamics/events_long.csv", "Fixed-dispatch RMS events, 60 s extensions")):
        d = rd(path)
        if d is not None:
            d["outcome"] = np.where(d.finished, np.where(d.stable, "in step", "unstable"), "incomplete")
            retry = d.note.astype("string").str.contains("rerun with", na=False)
            d.loc[retry, "outcome"] += " (retry)"
            d["nadir"] = d.f_nadir.map(lambda value: f"{value:.2f} Hz", na_action="ignore")
            d.loc[~d.finished, "nadir"] = ""
            md(d[["block", "mode", "event", "outcome", "t_end", "nadir", "rocof_hz_s", "v_campus_min", "max_angle_deg"]], title)
            if retry.any():
                out.extend(["Retries used a fault reactance of 0.005 pu after the original fault failed to solve.", ""])
    retry = rd("rms_recovery/events.csv")
    if retry is not None:
        md(retry[["run", "xf_pu", "setpoint", "admissible", "finished", "t_end", "f_nadir", "v_bess_terminal_peak"]],
           "Follow-up to the high-renewable grid-forming fault")
        out.extend(["A numerical endpoint on a rejected voltage trajectory cannot establish stability. "
                    "The [run notes](../../results/rms_recovery/README.md) describe each change.", ""])
    bench = js("fault_benchmark/summary.json")
    if bench:
        md(pd.DataFrame([{"Representation": label, "Last stable, ms": bounds[0], "First unstable, ms": bounds[1]}
                         for label, bounds in bench["cct_duration_ms"].items()]), "Nine-bus fault duration by machine model")
    md(trace[["region", "case_id", "requirement", "result", "status"]], "Traceability matrix")
    (DOC / "tables.md").write_text("\n".join(out), encoding="utf-8")


def main():
    figures.main()
    t = traceability()
    tables(t)
    print(t.status.value_counts().to_string())
    print("wrote", DOC)


if __name__ == "__main__":
    main()
