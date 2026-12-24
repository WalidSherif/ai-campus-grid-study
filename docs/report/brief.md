# Connecting a 300 MW AI campus to a 2,000-bus grid

**Walid Sherif Saeed** · December 2026 · [Two-page brief](Executive_Brief.pdf) · [Technical report](Portfolio_Report.pdf) · [Evidence matrix](traceability.csv)

**With 500 MW of solar and 300 MW of wind specified**, the economic model selects Wadsworth 500 kV for the load and Abilene 230 kV for generation. It uprates the Abilene 115 kV line and the Thompsons transformer. The model selects no battery. A separate AC test identifies evening voltage support at Sonora.

**If the campus can buy power from the grid**, campus-only Plan A costs less at the assumed price of USD 1,100/kW for the plants. The synthetic grid, representative dispatch days and generic equipment models support a planning comparison. Utility feasibility, equipment ratings and protection settings remain unverified.

## What the costs cover

| Option | Annual increase, USD millions | Basis |
|---|---:|---|
| A · Campus only | 44.10 | Additional Seguin and Thompsons capacity |
| B · Campus, solar and wind | 1.40 | Same result as F to the precision shown |
| C · B plus grid-following storage | 28.82 | Fixed 200 MW / 800 MWh battery |
| D · Grid-forming storage | 29.64 | Estimate with a 3% premium on the battery charge |
| E · Additional reactive support | — | Evaluated separately in AC |
| F · Optimize wires and storage | 1.40 | Fuel and wires before renewable capital |
| F with plant capital and Sonora support | **79.60** | Includes generation capital and one 5 Mvar source |

The [comparison](../../results/optimize/alternatives.csv) starts with 160 common rating increases. The no-project reference additionally includes Seguin, rated 223.5 MVA in both economic and AC models. Fuel increases by USD 0.887M per year for F and wires by USD 0.509M. Both schedules incur the same USD 178,937 overload penalty. A [merit-order comparison](../../results/optimize/fuel_value.csv) without line limits gives a larger incremental fuel charge of USD 4.83M. [Independent DC calculations](../../results/optimize/flow_audit.csv) check the full shift factors and charges for every schedule.

The [plant capital charge](../../results/optimize/plant_cost.json) is USD 78.17M annually. It raises F to USD 79.56M before local support. The modeled break-even plant cost is USD 601/kW. The comparison excludes new generation maintenance, external revenues, tax credits and allocation of shared reinforcements.

**Resource sensitivity.** Abilene leads Paris 2 by USD 0.46M per year on the assumed profiles. [Equal resource inputs](../../results/optimize/site_equal_resource.csv) give Paris 2 a numerical advantage of USD 0.148M per year. Under [2020–2024 ERA5 weather](../../results/weather/comparison.csv), Abilene leads by USD 10.86M to 12.37M annually. With this weather estimate of plant output, which is conservative, F costs USD 10.8M to 12.2M per year before plant capital instead of USD 1.40M. [City proxies and averaging](../../data/weather/README.md) limit what this says about a real parcel.

## Grid security and corrective actions

- **Original screen.** Across [four snapshots](../../results/validate/summary.csv), F has one new intact low voltage, no material project outage violations, 2,740 marginal crossings and 3 outages that also fail to solve without the project. Of the marginal crossings, 2,739 occur at Miles. [Transformer outage 2448](../../results/validate/outages.csv) isolates the original reference machine. The solver evaluates the 1,999-bus main grid.
- **Evening voltage.** A [5 Mvar source at Sonora](../../results/campus_voltage/plan_F/summary.json) raises 0.949978 to 0.958074 pu. The annualized cost is USD 39,972. For A, the [Mabank low voltage](../../results/campus_voltage/summary.json) already exists in the reference. Optional local support raises it to 0.960467 pu and the annual objective to USD 44.14M.
- **Generator availability.** [Disconnecting idle machines](../../results/validate/summary_idle_units_off.csv) produces 12 material peak outage violations. The high-renewable and lightest-load counts are 213 and 3. The [light-load remedy](../../results/voltage_support/corrected.csv) enforces online thermal minima and adds 1,840 Mvar at 16 buses, six rating increases and contingency-specific switching. It meets main-grid limits across 12,824 outages on both grids. Of 1,800 islanding records, 20 isolate demand, up to 23.4 MW.
- **Margin and cost.** The light-load package costs [USD 310.07M](../../results/voltage_support/capital.json) before operating and switching costs. Caldwell–Somerville reaches 99.984% after outage 1775. Raising that line from 98 to 147 MVA costs an additional [USD 8.67M](../../results/voltage_support/rating_sensitivity.json) and reduces the light-load maximum across both grids to 98.84%.
- **Peak and combined support.** A [peak extension](../../results/peak_support/README.md) adds 750 Mvar and nine uprates. Across 25,648 corrected outage cases on both grids, all energized main islands meet the limits and 40 cases isolate demand, up to 43.3 MW. Together the two packages cost USD 546.86M and include Sonora once. Loading reaches 99.994% in the evening reference. [Five further uprates](../../results/peak_support/rating_sensitivity.json) plus Caldwell–Somerville cost USD 90.21M extra and limit loading to 98.84% at unchanged impedance.

## Operating risks

**Frequency and AI workloads.** After the [Alvin plant trip](../../results/dispatch_check/trips.csv), the revised dispatch reaches a minimum of 58.11 Hz and ends at 58.12 Hz. Redistributing thermal reserve across 131 units gives a minimum of 58.22 Hz and a final reading of 58.23 Hz at 60 seconds. [Increasing thermal headroom](../../results/dispatch_check/trip_raised.csv) from 0.84 to 3.92 GW gives 59.69 Hz at an additional USD 8,930 in fuel for the hour. The [sinusoidal tie response](../../results/dispatch_check/swing_response.csv) peaks at 8.8 MW per MW near 0.578 Hz. Over the same two cycles before 40 seconds, stabilizers reduce [square-wave amplitude](../../results/dispatch_check/waves/) from 508 to 57 MW at 30 Hz sampling. The AC support package and the reserve change were tested separately.

**Converter response.** The [matched voltage-dip test](../../results/emt/site_matched.csv) uses X/R 9.78 from the outage that gives the weakest connection. At 800 MW (SCR 5.66), the averaged model recovers under either current priority. At 1,000 MW (SCR 4.52), only reactive current priority recovers. Both time steps give the same classification.

**Fixed control benchmark.** All [36 events](../../results/dynamics/events.csv) finish in step. Four faults next to the inverters needed a larger fault reactance or a smaller time step. The most severe fault at high renewable output and the original settings remains inconclusive. A [coordinated replay](../../results/rms_recovery/README.md) reaches 15 seconds at two step sizes. Battery terminal voltage reaches 1.44 pu and current is at least 5.46 pu on the 200 MVA transformer base. Validate the current limiter and protection response before drawing ride-through conclusions.

**Campus continuity.** [Paired feeds](../../results/campus/transformer_outages.csv) reach 145.14% of main transformer rating after one loss. Rerouting two B feeds and transferring an extra half-block reduces the maximum to 94.42%. The [12 feeder outages](../../results/campus/path_outages.csv) reach 93.60%. The [three-train alternative](../../results/standby/summary.json) serves 42 original scenarios with 33 generators per block. Adding a blackout to a maintenance outage and a further failure defeats six of 28 combinations.

## Evidence and limits

The [commercial comparisons](../crosscheck/README.md) use saved exports from the original benchmark. The new dispatch and revised feeder routing have separate Python checks. [Matched nine-bus models](../../results/fault_benchmark/summary.json) reproduce the vendor stability brackets, while the underlying machine representations still give different limits. The [technical review](../review.md) records what remains conditional.
