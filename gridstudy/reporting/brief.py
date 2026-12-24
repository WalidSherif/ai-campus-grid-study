"""Publish the Markdown companion from the same reconciled evidence as both PDFs."""
import json

import pandas as pd

from ..core.grid import RESULTS, ROOT


def write_brief(m):
    def read(relative):
        return json.loads((RESULTS / relative).read_text(encoding="utf-8"))

    lines = read("voltage_support/rating_sensitivity.json")
    before = pd.read_csv(RESULTS / "validate/summary_idle_units_off.csv")
    counts = before.set_index("block").n1_project
    site = pd.read_csv(RESULTS / "optimize/site_equal_resource.csv")
    nominal = site.loc[~site.equal_resource].set_index("re_poi")
    same = site.loc[site.equal_resource].set_index("re_poi")
    equal = same.loc[111, "cost_musd"] - same.loc[311, "cost_musd"]
    preferred = "Abilene" if equal > 0 else "Paris 2"
    peak = pd.read_csv(RESULTS / "dispatch_check/reserve.csv").iloc[0]
    annual = read("optimize/plant_cost.json")
    fuel = pd.read_csv(RESULTS / "optimize/fuel_value.csv")
    no_limits = fuel.plan_fuel_no_limits_usd_h @ fuel.weight / 1e6
    text = f"""# Connecting a 300 MW AI campus to a 2,000-bus grid

**Walid Sherif Saeed** · December 2026 · [Two-page brief](Executive_Brief.pdf) · [Technical report](Portfolio_Report.pdf) · [Evidence matrix](traceability.csv)

**With 500 MW of solar and 300 MW of wind specified**, the economic model selects Wadsworth 500 kV for the load and Abilene 230 kV for generation. It uprates the Abilene 115 kV line and the Thompsons transformer. The model selects no battery. A separate AC test identifies evening voltage support at Sonora.

**If the campus can buy power from the grid**, campus-only Plan A costs less at the assumed price of USD {m['PlantKW']}/kW for the plants. The synthetic grid, representative dispatch days and generic equipment models support a planning comparison. Utility feasibility, equipment ratings and protection settings remain unverified.

## What the costs cover

| Option | Annual increase, USD millions | Basis |
|---|---:|---|
| A · Campus only | {m['GridObjective']} | Additional Seguin and Thompsons capacity |
| B · Campus, solar and wind | {m['PlanObjective']} | Same result as F to the precision shown |
| C · B plus grid-following storage | {m['PlanBattery']} | Fixed 200 MW / 800 MWh battery |
| D · Grid-forming storage | {m['PlanPremium']} | Estimate with a 3% premium on the battery charge |
| E · Additional reactive support | — | Evaluated separately in AC |
| F · Optimize wires and storage | {m['PlanObjective']} | Fuel and wires before renewable capital |
| F with plant capital and Sonora support | **{m['PlanAllFixed']}** | Includes generation capital and one 5 Mvar source |

The [comparison](../../results/optimize/alternatives.csv) starts with {m['BaseCount']} common rating increases. The no-project reference additionally includes Seguin, rated 223.5 MVA in both economic and AC models. Fuel increases by USD {m['PlanFuel']}M per year for F and wires by USD {m['PlanWire']}M. Both schedules incur the same USD {m['PlanRefCost']} overload penalty. A [merit-order comparison](../../results/optimize/fuel_value.csv) without line limits gives a larger incremental fuel charge of USD {no_limits:.2f}M. [Independent DC calculations](../../results/optimize/flow_audit.csv) check the full shift factors and charges for every schedule.

The [plant capital charge](../../results/optimize/plant_cost.json) is USD {m['PlantYear']}M annually. It raises F to USD {m['AllIn']}M before local support. The modeled break-even plant cost is USD {annual['breakeven_usd_per_kw']:.0f}/kW. The comparison excludes new generation maintenance, external revenues, tax credits and allocation of shared reinforcements.

**Resource sensitivity.** Abilene leads Paris 2 by USD {nominal.loc[111,'above_cheapest_musd']:.2f}M per year on the assumed profiles. [Equal resource inputs](../../results/optimize/site_equal_resource.csv) give {preferred} a numerical advantage of USD {abs(equal):.3f}M per year. Under [2020–2024 ERA5 weather](../../results/weather/comparison.csv), Abilene leads by USD {m['WeatherLow']}M to {m['WeatherHigh']}M annually. With this weather estimate of plant output, which is conservative, F costs USD {m['WeatherPlanLow']}M to {m['WeatherPlanHigh']}M per year before plant capital instead of USD {m['PlanObjective']}M. [City proxies and averaging](../../data/weather/README.md) limit what this says about a real parcel.

## Grid security and corrective actions

- **Original screen.** Across [four snapshots](../../results/validate/summary.csv), F has one new intact low voltage, no material project outage violations, {m['MarginalCount']} marginal crossings and {m['SharedUnsolved']} outages that also fail to solve without the project. Of the marginal crossings, 2,739 occur at Miles. [Transformer outage 2448](../../results/validate/outages.csv) isolates the original reference machine. The solver evaluates the 1,999-bus main grid.
- **Evening voltage.** A [5 Mvar source at Sonora](../../results/campus_voltage/plan_F/summary.json) raises 0.949978 to {m['SonoraFix']} pu. The annualized cost is USD {m['SonoraAnnual']}. For A, the [Mabank low voltage](../../results/campus_voltage/summary.json) already exists in the reference. Optional local support raises it to {m['MabankFix']} pu and the annual objective to USD {m['GridFixed']}M.
- **Generator availability.** [Disconnecting idle machines](../../results/validate/summary_idle_units_off.csv) produces {int(counts['system peak'])} material peak outage violations. The high-renewable and lightest-load counts are {int(counts['high renewables, low load'])} and {int(counts['lightest load'])}. The [light-load remedy](../../results/voltage_support/corrected.csv) enforces online thermal minima and adds {m['SupportQ']} Mvar at 16 buses, six rating increases and contingency-specific switching. It meets main-grid limits across {m['SupportOutages']} outages on both grids. Of {m['SupportIslands']} islanding records, 20 isolate demand, up to {m['SupportLost']} MW.
- **Margin and cost.** The light-load package costs [USD {m['SupportCapital']}M](../../results/voltage_support/capital.json) before operating and switching costs. Caldwell–Somerville reaches {lines['initial_peak_pct']:.3f}% after outage 1775. Raising that line from 98 to 147 MVA costs an additional [USD {lines['capital_usd']/1e6:.2f}M](../../results/voltage_support/rating_sensitivity.json) and reduces the light-load maximum across both grids to {lines['revised_upper_bound_pct']:.2f}%.
- **Peak and combined support.** A [peak extension](../../results/peak_support/README.md) adds {m['PeakMvar']} Mvar and nine uprates. Across {m['CombinedOutages']} corrected outage cases on both grids, all energized main islands meet the limits and {m['CombinedIsolated']} cases isolate demand, up to {m['CombinedLost']} MW. Together the two packages cost USD {m['CombinedCapital']}M and include Sonora once. Loading reaches {m['PeakLargest']}% in the evening reference. [Five further uprates](../../results/peak_support/rating_sensitivity.json) plus Caldwell–Somerville cost USD {m['CombinedOption']}M extra and limit loading to {m['CombinedLimit']}% at unchanged impedance.

## Operating risks

**Frequency and AI workloads.** After the [Alvin plant trip](../../results/dispatch_check/trips.csv), the revised dispatch reaches a minimum of {m['ReplayPlan']} Hz and ends at {m['ReplayEnd']} Hz. Redistributing thermal reserve across {int(peak.responsive_units)} units gives a minimum of {m['ReplaySpread']} Hz and a final reading of {m['ReplaySpreadEnd']} Hz at 60 seconds. [Increasing thermal headroom](../../results/dispatch_check/trip_raised.csv) from {m['ReplayRoom']} to {m['ReplayExtra']} GW gives {m['ReplayRaised']} Hz at an additional USD {m['ReplayFuel']} in fuel for the hour. The [sinusoidal tie response](../../results/dispatch_check/swing_response.csv) peaks at {m['ReplayGain']} MW per MW near {m['ReplayHz']} Hz. Over the same two cycles before 40 seconds, stabilizers reduce [square-wave amplitude](../../results/dispatch_check/waves/) from {m['ReplayBefore']} to {m['ReplayAfter']} MW at 30 Hz sampling. The AC support package and the reserve change were tested separately.

**Converter response.** The [matched voltage-dip test](../../results/emt/site_matched.csv) uses X/R {m['MatchedXR']} from the outage that gives the weakest connection. At 800 MW (SCR {m['SitePlantSCR']}), the averaged model recovers under either current priority. At 1,000 MW (SCR {m['SiteCombinedSCR']}), only reactive current priority recovers. Both time steps give the same classification.

**Fixed control benchmark.** All [36 events](../../results/dynamics/events.csv) finish in step. Four faults next to the inverters needed a larger fault reactance or a smaller time step. The most severe fault at high renewable output and the original settings remains inconclusive. A [coordinated replay](../../results/rms_recovery/README.md) reaches 15 seconds at two step sizes. Battery terminal voltage reaches {m['FixVolt']} pu and current is at least {m['FixCurrent']} pu on the 200 MVA transformer base. Validate the current limiter and protection response before drawing ride-through conclusions.

**Campus continuity.** [Paired feeds](../../results/campus/transformer_outages.csv) reach 145.14% of main transformer rating after one loss. Rerouting two B feeds and transferring an extra half-block reduces the maximum to 94.42%. The [12 feeder outages](../../results/campus/path_outages.csv) reach 93.60%. The [three-train alternative](../../results/standby/summary.json) serves 42 original scenarios with 33 generators per block. Adding a blackout to a maintenance outage and a further failure defeats six of 28 combinations.

## Evidence and limits

The [commercial comparisons](../crosscheck/README.md) use saved exports from the original benchmark. The new dispatch and revised feeder routing have separate Python checks. [Matched nine-bus models](../../results/fault_benchmark/summary.json) reproduce the vendor stability brackets, while the underlying machine representations still give different limits. The [technical review](../review.md) records what remains conditional.
"""
    (ROOT / "docs/report/brief.md").write_text(text, encoding="utf-8")
