# Technical review and remaining limitations

**Decision.** If the campus must include 500 MW of solar and 300 MW of wind, advance Wadsworth–Abilene as a candidate for detailed study. If generation ownership is optional, the campus alone has the lower modeled annual cost. The comparison uses a synthetic grid, representative days and illustrative equipment models.

## How the corrections affect the decision

| Question | Evidence | Interpretation |
|---|---|---|
| Does the least-cost plan build storage? | The [31 schedules](../results/optimize/alternatives.csv) and [ten sensitivities](../results/optimize/sensitivity.csv) give Plan F zero storage, even at a 60% battery cost reduction. | This is a dispatch and congestion comparison. It omits separate revenue for frequency services and resilience. |
| How much does the project add? | F adds USD 0.887M in fuel and USD 0.509M in wires annually. [Plant capital](../results/optimize/plant_cost.json) and Sonora support raise this to USD 79.60M. Campus-only A adds USD 44.10M, or USD 44.14M with optional support. | Shared reinforcement, start costs, plant maintenance, service revenue and incentives are outside the comparison. |
| Which renewable site wins? | Abilene leads by USD 0.457M on assumed output. With [the same profiles](../results/optimize/site_equal_resource.csv), Paris 2 leads by USD 0.148M. Five [weather years](../results/weather/comparison.csv) favor Abilene by USD 10.86M to 12.37M annually. | The ranking depends on production. The 24 weighted blocks smooth hourly extremes. The joint hosting diagram uses a different bus, Paris 1. |
| Is the transformer arrangement redundant? | [Paired feeds](../results/campus/transformer_outages.csv) reach 145.14% on the surviving main. Cross-feeding blocks 5 and 6 alone still gives 119.0%. A further 25 MW transfer limits the maximum to 94.42%. The [twelve feeder outages](../results/campus/path_outages.csv) reach 93.60%. | The transfer requires coordinated switching with ties open. Timing, tap dynamics and interlocks remain to be verified. |
| Can the plant maintain standby service? | The [three-train alternative](../results/standby/summary.json) passes the original 42 cases. Adding utility loss to the maintenance pairs defeats six of 28 combinations. A [capacity sensitivity](../results/standby/capacity_bound.csv) passes with 57 sets per block. | Eleven 3 MW sets in each of three independent trains cover the original cases. The larger option leaves just 1.3 MW in the hardest case. Both require ride-through of auxiliaries and independent transfer paths. |

## Economics and AC reconciliation

The [common plan](../results/optimize/baseline_plan.json) includes 160 rating increases costing USD 875.35M. Freezing those branches prevents a second charge for the same work. The no-project reference separately uprates Seguin from 149 to 223.5 MVA. Each AC model carries its own costed ratings. The 0.5% baseline solver gap target is separate from the 0.0001% target used to compare project schedules.

The optimizer retains the full flow sensitivities. It prices the worst intact or connected-outage excess on each branch once in each weighted block. After outage 319, Boerne–Fredericksburg reaches 95.331 MW against a 95 MW planning limit on a 100 MVA line. Plan F and the reference both incur about USD 178,937 per year in penalties. The incremental penalty is zero. An [independent flow calculation](../results/optimize/flow_audit.csv) reproduces the charges across all 31 schedules within USD 0.16 per year.

The [base grid](../results/base/n1_violations.csv) has nine violations under seven different branch outages. Opening transformer 2448 isolates the original reference generator. The solver selects a balancing generator on the main load island, checks its active and reactive limits and evaluates the remaining 1,999 buses.

The [three-plan comparison](../results/validate/outages.csv) covers 38,472 outage records. Plan F has one new intact evening violation, no material project outage violations, [2,740 marginal crossings](../results/validate/marginal.csv) and three non-convergences shared with the reference. Of the marginal crossings, 2,739 occur at Miles. The study uses 0.005 pu or 30 MVA as its materiality threshold.

- At [Sonora](../results/campus_voltage/plan_F/summary.json), 5 Mvar raises 0.949978 to 0.958074 pu. The device reaches its limit and costs USD 39,972 per year. Repeating all evening outages gives zero new material or marginal crossings. Two unresolved cases also fail without the project. [Plan C](../results/campus_voltage/plan_C/summary.json) has the same result.
- The [Mabank](../results/campus_voltage/summary.json) low voltage in A already occurs without the campus. Optional support raises it to 0.960467 pu.
- [Disconnecting idle units](../results/validate/summary_idle_units_off.csv) reveals 12 material peak violations under outages 814 and 815, 213 at high renewable output and three at lightest load. The original economic screen relaxes thermal minima and permits idle machines to regulate voltage and supply small balancing injections.

## Shared corrective design

The [light-load cases](../results/voltage_support/corrected.csv) restore online minima, start nine or ten units and include 1,840 Mvar at 16 buses, six uprates and switched capacitor sections. The [peak cases](../results/peak_support/README.md) add 750 Mvar at 18 sites and nine uprates. Corrective controls include a 0.98 pu Uvalde target after outage 296 and removal of 62.5 Mvar at Fort Worth after outage 891.

Both grids meet main-island limits across 25,648 corrected outages. Of 3,600 islanding events, 40 isolate demand, up to 43.3 MW. A pass on the energized grid does not guarantee supply to disconnected loads.

| Equipment scenario | Capital, USD millions | Annual capital recovery, USD millions | Maximum loading |
|---|---:|---:|---:|
| [Shared package](../results/peak_support/capital.json) including Sonora once | 546.86 | 47.02 | 99.994% |
| Shared package plus [one light-load](../results/voltage_support/rating_sensitivity.json) and [five peak](../results/peak_support/rating_sensitivity.json) rating increases | 637.07 | 54.58 | At most 98.84% |

The limiting branch is Lufkin–Willis in the no-project evening case after outage 1379. The optional ratings were checked against all 117 cases over 95%. They assume unchanged impedances. The shared package applies to both grids and has no assigned campus share. A joint commitment, switching and reserve study would be needed to price operating changes.


## Operating limits

**Frequency.** In the [revised 60-second trip](../results/dispatch_check/trips.csv), the minimum is 58.55 Hz without the project. With it, the minimum is 58.11 Hz and the endpoint is 58.12 Hz. A [static governor calculation](../results/dispatch_check/balance.csv) accounts for about 98% of the lost 1,506 MW at the final frequency. Redistributing reserve gives a minimum of 58.22 Hz and an endpoint of 58.23 Hz. The downward trend during the last ten seconds leaves the eventual frequency uncertain. The study omits load shedding. [Increasing responsive thermal headroom](../results/dispatch_check/raised.csv) from 836 to 3,924 MW gives [59.69 Hz](../results/dispatch_check/trip_raised.csv) at an additional USD 8,930 in fuel for that hour. Governor response and total online headroom are different quantities. This dynamic run uses the economic dispatch before the shared AC measures. The two remedies have yet to be tested together.

**Oscillations.** With the same capacitor settings, the [full eigenvalue method](../results/stability/eigenvalues.csv) and [selected-mode calculation](../results/dispatch_check/damping.csv) agree on minimum damping of 1.08% at peak. The model with 173 stabilizers gives 7.96%. The peak tie response is 8.8 MW per MW at 0.578 Hz. In the square-wave test, half the peak-to-peak flow change over two cycles before 40 seconds is 508 MW before and 57 MW after controls on matching [30 Hz samples](../results/dispatch_check/waves/). The [full integration records](../results/dispatch_check/swing_time.csv) give 518 and 58 MW. Individual line limits require separate checks.

**Voltage margin.** The [P–V curve](../results/stability/voltage_margin.csv) ends at numerical non-convergence or the search ceiling. After the Point Comfort–Wadsworth outage, voltage reaches about 0.881 pu at an additional 3,250 MW. The last converged point around 4,227 MW cannot serve as a connection rating.

**Converter response.** The [weakest adjacent outage](../results/emt/site_matched.csv) gives a 4,524 MVA fault level at Abilene and X/R of 9.78. For a 150 ms dip to 0.3 pu, the averaged model recovered under either current priority at 800 MW. On the 1,000 MW base, only reactive priority recovered. Integration steps of 50 and 25 microseconds gave the same results. The [fault-current comparison](../results/pf/plan_F/poi_project_share.csv) holds Plan F loads, topology and shunt settings fixed while varying converter contributions.

**Faults.** The [fixed control benchmark](../data/control_benchmark/README.md) preserves the 36-event comparison. All 36 finish in step, four of them with a larger fault reactance or a smaller time step. The [refined retry](../results/rms_recovery/README.md) gives a 1.47 pu battery-terminal peak. At the original fault severity, changing two inverter targets yields 1.44 pu and at least 5.46 pu current on the 200 MVA transformer base. The original settings remain unverified. The [nine-bus comparison](../results/fault_benchmark/summary.json) reproduces each vendor’s stability bracket after matching its respective machine representation.

**Campus.** The nominal 300 MW excludes local network losses. Intake reaches 301.42 MW in normal operation and 302.03 MW after a coordinated main transfer. Each block includes 40 MW of IT demand, 1.67 MW of UPS losses, 8 MW of electrical cooling load and 0.33 MW of auxiliaries. The power-flow, standby and fault screens omit several physical failure mechanisms and require manufacturer and utility data for design.

## Verification scope

The rerun covered the common expansion, site screening, all primary economic schedules, cost sensitivities, equal production and weather comparisons, AC and corrective screens, campus transfers, voltage margin, eigenanalysis and key dynamic cases. The [commercial comparison guide](crosscheck/README.md) identifies the archived exports. The revised dispatch and campus changes have Python checks. The original vendor studies and fixed-dispatch control matrix remain separately identified benchmarks.

The [evidence matrix](report/traceability.csv) preserves failures, incomplete simulations and unassessed requirements. A passing regression test means the model or reporting check behaved as expected. It does not convert a failed engineering scenario into a pass.
