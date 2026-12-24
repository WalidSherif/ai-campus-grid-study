"""Run the Python workflow from the repository, using the archived vendor exports.

    python -m gridstudy.run_all            # everything
    python -m gridstudy.run_all --from validate
    python -m gridstudy.run_all --only campus,emt

Vendor simulations are separate. See docs/crosscheck/README.md.
"""
from __future__ import annotations
import argparse, subprocess, sys, time

STAGES = [
    ("base", "gridstudy.core.stage_base", "AC base case, reconciliation, N-1 of the existing grid"),
    ("baseline_plan", "gridstudy.planning.stage_baseline_plan", "reference expansion plan without the project"),
    ("siting", "gridstudy.planning.stage_siting", "POI screen, hosting capacity, short-circuit strength"),
    ("optimize", "gridstudy.planning.stage_optimize", "security-constrained DC MILP, alternatives A-F, sensitivities"),
    ("flow_audit", "gridstudy.planning.flow_audit", "reprice archived schedules from nodal flows and all connected DC outages"),
    ("site_check", "gridstudy.planning.site_check", "the two renewable sites compared with the same sun and wind"),
    ("weather", "gridstudy.planning.weather", "five years of ERA5 weather at both candidate sites"),
    ("validate", "gridstudy.steady_state.validate", "AC N-0 / N-1 revalidation of the chosen plans"),
    ("existing", "gridstudy.steady_state.existing", "how many elements stand behind the violations that exist without the project"),
    ("voltage_support", "gridstudy.steady_state.voltage_support", "offline units and a reserve and voltage support alternative"),
    ("thermal_margin", "gridstudy.steady_state.thermal_margin", "Caldwell-Somerville rating sensitivity after voltage support"),
    ("campus_voltage", "gridstudy.steady_state.campus_voltage", "evening support at Sonora for F/C and optional Mabank support for A"),
    ("peak_support", "gridstudy.steady_state.peak_support", "absolute AC limits and support cost in the peak hours"),
    ("peak_margin", "gridstudy.steady_state.peak_margin", "test optional rating increases for near-limit peak flows"),
    ("fault_share", "gridstudy.crosscheck.pf_plan share", "fault-current contributions with Plan F loads and shunts fixed"),
    ("dispatch_check", "gridstudy.stability.dispatch_check", "peak trip and oscillation replay on the costed dispatch"),
    ("dynamics", "gridstudy.stability.stage_dynamics", "fixed-dispatch ANDES benchmark, GFL versus GFM"),
    ("dynamics_long", "gridstudy.stability.stage_dynamics --long", "60 s runs of the trips whose frequency is still falling at 15 s"),
    ("rms_recovery", "gridstudy.stability.rms_recovery", "high-renewable grid-forming fault and numerical checks"),
    ("fault_benchmark", "gridstudy.stability.fault_benchmark", "nine-bus fault with matched machine models"),
    ("stability", "gridstudy.stability.stage_stability", "eigenvalues and PV-curve voltage margin of plan F"),
    ("stabilize", "gridstudy.stability.stabilize", "stabilizers and spread reserve: damping and lowest frequency before and after"),
    ("ai_load", "gridstudy.stability.ai_load", "data center ride-through and AI power swings on the full grid"),
    ("emt", "gridstudy.converter.stage_emt", "averaged EMT, X/R sweep and matched Abilene dip tests at two rating bases"),
    ("campus", "gridstudy.campus_design.campus", "campus load flow, faults, coordination, arc flash, harmonics, redundancy"),
    ("standby", "gridstudy.campus_design.standby", "three independent campus supply trains under combined failures"),
    ("standby_options", "gridstudy.campus_design.standby_options", "standby layouts tested on every placement of two and three outages"),
    ("campus_revised", "gridstudy.campus_design.campus_revised", "campus load flow, faults, protection and harmonics with the chosen standby layout"),
    ("reserve", "gridstudy.planning.stage_reserve", "sites, uprates and battery again, with primary reserve for the largest plant loss"),
    ("reserve_check", "gridstudy.stability.reserve_check", "ANDES trips of the largest plants on the secured dispatch, all 24 blocks"),
    ("frequency_check", "gridstudy.crosscheck.frequency_check export", "events for the MATLAB check of the frequency model"),
    ("fault_study", "gridstudy.stability.fault_study", "severe fault beside the converters: cause, mitigations and equipment duty"),
    ("integrated", "gridstudy.steady_state.integrated", "rating margin and voltage support chosen from the outages at the four main points"),
    ("other_blocks", "gridstudy.steady_state.other_blocks", "outages in the 20 other blocks, with further uprates and bank switching"),
    ("integrated_final", "gridstudy.steady_state.integrated final", "AC outage screen at the four main points with all measures together"),
    ("integrated_dynamics", "gridstudy.stability.integrated_dynamics", "damping, load swings, faults and trips with all measures together"),
    ("converter_base", "gridstudy.stability.converter_base", "the same dynamic runs with every converter setting on the base of its own plant"),
    ("integrated_fault", "gridstudy.stability.integrated_fault", "severe fault on the final configuration and choice of the converter setting"),
    ("fault_plant", "gridstudy.crosscheck.fault_plant prepare", "severe-fault plant case for PSCAD and MATLAB"),
    ("final_check", "gridstudy.crosscheck.final_check export", "PowerFactory and PSS/E exchange files of the final configuration"),
    ("economics", "gridstudy.planning.economics", "final costs by grid, plant and campus level"),
    ("packages", "gridstudy.crosscheck.packages", "PSCAD and ETAP input sheets and target values"),
    ("etap_raw", "gridstudy.crosscheck.etap_raw", "ETAP campus import in PSS/E v30 RAW format"),
    ("vendor_compare", "gridstudy.crosscheck.vendor_compare", "every saved export of a commercial program against Python, both designs"),
    ("report", "gridstudy.reporting.report", "figures, tables and the traceability matrix"),
    ("dashboard", "gridstudy.reporting.dashboard", "interactive page with the results of the final design"),
    ("portfolio", "gridstudy.reporting.portfolio", "the PDF report and the brief, from docs/report/latex and docs/report/tex"),
]

# Keep the standalone exporters accessible without rebuilding the figures twice
# or requiring a vendor workbook for the default workflow.
OPTIONAL = [
    ("etap_check", "gridstudy.crosscheck.etap_check", "ETAP comparison only, part of vendor_compare"),
    ("harm_check", "gridstudy.crosscheck.harm_check", "PowerFactory harmonics comparison only, part of vendor_compare"),
    ("figures", "gridstudy.reporting.figures", "report figures only"),
    ("etap_model", "gridstudy.crosscheck.etap_model", "legacy workbook experiment, requires an ETAP template"),
]


def main(argv=None):
    names = [s[0] for s in STAGES]
    available = {name: (mod, what) for name, mod, what in STAGES + OPTIONAL}
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--from", dest="start", choices=names, help="first default stage to run")
    group.add_argument("--only", help="comma-separated stages in execution order")
    group.add_argument("--list", action="store_true", help="show stages without running them")
    a = ap.parse_args(argv)
    if a.list:
        for name, (_, what) in available.items():
            print(f"{name:18} {what}" + (" (optional)" if name not in names else ""))
        return
    todo = names
    if a.only is not None:
        todo = [n.strip() for n in a.only.split(",")]
        for name in todo:
            if name not in available:
                ap.error(f"unknown stage {name!r}. Use --list to see available stages.")
    elif a.start:
        todo = names[names.index(a.start):]
    for name in todo:
        mod, what = available[name]
        print(f"\n=== {name}: {what}", flush=True)
        t0 = time.time()
        # each stage in its own interpreter: the ANDES and process-pool stages need a fresh __main__ guard
        r = subprocess.run([sys.executable, "-m", *mod.split()])
        if r.returncode:
            sys.exit(f"stage {name} failed (exit {r.returncode})")
        print(f"=== {name} done in {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
