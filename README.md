# Connecting a 300 MW AI campus to a 2,000-bus grid

**Walid Sherif Saeed** · Transmission planning, power system dynamics and industrial electrical design

[Two-page executive brief](docs/report/Executive_Brief.pdf) · [Technical report](docs/report/Portfolio_Report.pdf) · [Study findings](docs/report/brief.md) · [Evidence matrix](docs/report/traceability.csv) · [Commercial comparisons](docs/crosscheck/README.md)

Where should a 300 MW data center, 500 MW of solar and 300 MW of wind connect? Does a 200 MW / 800 MWh battery earn its cost? And what happens when the entire campus changes its demand in step with a natural grid oscillation?

This study combines a Python AC power-flow solver, mixed-integer transmission planning, full-network dynamic simulations and converter and campus models. The network is [Texas A&M’s synthetic ACTIVSg2000 case](https://electricgrids.engr.tamu.edu/electric-grid-test-cases/activsg2000/). All results are benchmark screens. They do not establish feasibility on ERCOT or authorize equipment selection.

## A campus load swing can excite the grid

![Left, the transfer response peaks at 0.58 Hz. Right, aggregate tie-line oscillations grow without stabilizers and stay smaller with them.](docs/report/figures/dispatch_swings.png)

At system peak, each megawatt of sinusoidal variation in campus demand near **0.578 Hz** produces **8.8 MW of variation in net flow into the coastal area**. When the campus alternates between 150 and 300 MW, stabilizers on 173 units reduce this swing from **508 to 57 MW**. The comparison uses the same two cycles before 40 seconds, sampled at 30 Hz. [Full-resolution results](results/dispatch_check/swing_time.csv) give 518 and 58 MW. The [waveforms](results/dispatch_check/waves/) and [calculation](gridstudy/reporting/portfolio.py) make the sampling effect reproducible.

## Planning decision

With 500 MW of solar and 300 MW of wind specified, the lowest modeled annual cost occurs at **Wadsworth 500 kV** for the campus and **Abilene 230 kV** for the plants. The model increases ratings on the Abilene 115 kV line and Thompsons 115/230 kV transformer and selects **no battery**. All project costs below are relative to the reoptimized grid without the campus.

| Finding | Why it matters | Evidence |
|---|---|---|
| The economics depend on plant ownership. | Plan F adds USD 0.887M in fuel and USD 0.509M in wires per year. The reference and F have equal modeled overload penalties. Plant capital and Sonora support bring F to USD 79.60M annually, compared with USD 44.10M for the campus alone. | [Alternatives](results/optimize/alternatives.csv) · [Independent DC audit](results/optimize/flow_audit.csv) · [Plant costs](results/optimize/plant_cost.json) |
| One evening voltage crosses the limit. | At Sonora, a 5 Mvar unit raises 0.949978 to 0.958074 pu. All 3,206 evening outages were repeated. The two unsolved outages also fail in the reference. Mabank already falls below 0.95 pu in the no-project case. | [Before](results/validate/summary.csv) · [After](results/campus_voltage/plan_F/blocks.csv) |
| Light-load operation needs grid support. | Both grids meet main-island limits over 12,824 light-load outage runs with USD 310.07M of shared measures. One line reaches 99.984%. An optional USD 8.67M uprate reduces peak loading across the two grids to 98.84%. | [Corrected cases](results/voltage_support/corrected.csv) · [Thermal margin](results/voltage_support/rating_sensitivity.json) |
| At peak the limiting line has almost no spare capacity. | Shared measures totaling USD 546.86M, including the light-load package and Sonora, bring all 25,648 main-grid outage cases within limits. Forty cases isolate demand. The highest line loading is 99.994%. Six optional uprates costing USD 90.21M reduce the overall upper bound to 98.84%. | [Peak checks](results/peak_support/README.md) · [Optional ratings](results/peak_support/rating_sensitivity.json) |
| The converter rating changes the dip result. | At the weakest adjacent outage, the averaged grid-following model recovers with either current priority on the 800 MW base. On a 1,000 MW base it recovers only with reactive priority. Both time steps agree. | [Matched voltage-dip runs](results/emt/site_matched.csv) |
| Transformer redundancy depends on routing. | With the original wiring, a main outage loads its partner to 145.14%. Cross-feeding blocks 5 and 6 and shifting an additional half-block reduces this to 94.42%. All 12 feeder-loss scenarios also pass. | [Main outages](results/campus/transformer_outages.csv) · [Feeder outages](results/campus/path_outages.csv) |
| The renewable-site comparison favors Abilene. | In each of five weather years, Abilene has a lower modeled objective than Paris 2. The annual gap is USD 10.86M to 12.37M. With [identical output profiles](results/optimize/site_equal_resource.csv), Paris 2 leads by USD 0.148M per year. | [Annual comparison](results/weather/comparison.csv) · [Data and assumptions](data/weather/README.md) |
| A third supply train covers the four original campus failures. | Each 50 MW block needs 33 generators and three independent load paths. Six tougher blackout combinations exhaust that capacity. | [Outage cases](results/standby/comparison.csv) · [Capacity sensitivity](results/standby/capacity_bound.csv) |
| Redistributing reserve alone misses the 59.3 Hz target. | The Alvin trip gives a 58.11 Hz minimum (58.12 Hz at 60 s). Redistributing thermal reserve gives a 58.22 Hz minimum (58.23 Hz at 60 s). Increasing responsive thermal headroom from 0.84 to 3.92 GW gives 59.69 Hz at USD 8,930 more fuel for that hour. This dynamic test precedes the AC support package. | [Peak trip](results/dispatch_check/trips.csv) · [Increased reserve](results/dispatch_check/trip_raised.csv) · [Cost](results/dispatch_check/raised.csv) |

![A1 loss with the original and revised load transfers.](docs/report/figures/campus_transfer.png)

The six blocks each draw 40 MW for IT, 1.67 MW in UPS losses, 8 MW for cooling and 0.33 MW for auxiliaries. Local network losses raise modeled intake to 301.42 MW in normal service. The transmission study uses a nominal 300 MW demand.

![Annual differences in the site objective and the effects of voltage support on Plan F.](docs/report/figures/decision_checks.png)

**What the fault tests show** · Matching the machine equations in ANDES reproduces each vendor’s nine-bus clearing bracket and all [seven short-fault waveform criteria](results/fault_benchmark/summary.json) per tool. The longer PowerFactory test also passes all seven checks. The two vendor models give different stability limits. On the full grid, the [0.005 pu fault retry](results/rms_recovery/README.md) reaches 15 seconds with a 1.47 pu battery terminal peak. The more severe 0.0001 pu fault gives a nonphysical voltage at its original settings. With two inverter targets set to 1.05 pu, it reaches 15 seconds with a 1.44 pu terminal peak. The implied peak current is at least 5.46 pu on the transformer base. Verify the hardware current limit and protection response. The [technical review](docs/review.md) separates these results from their design implications.

## Reproduce the evidence

Use 64-bit Python 3.14 on Windows. The repository includes the study outputs and commercial exports used for the report. The tests and figure rebuild run without commercial software.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m gridstudy.run_all --list
```

| Goal | Command from the repository root |
|---|---|
| Check saved commercial comparisons | `.\.venv\Scripts\python -m pytest tests/test_commercial.py tests/test_crosschecks.py -q` |
| Recompute the costed network and independent flow audit | `.\.venv\Scripts\python -m gridstudy.run_all --only baseline_plan,optimize,flow_audit,site_check` |
| Replay corrective AC cases | `.\.venv\Scripts\python -m gridstudy.run_all --only validate,existing,campus_voltage,voltage_support,thermal_margin,peak_support,peak_margin` |
| Reproduce converter and fault-current checks | `.\.venv\Scripts\python -m gridstudy.run_all --only emt,fault_share` |
| Replay the revised peak trip and load swings | `.\.venv\Scripts\python -m gridstudy.run_all --only dispatch_check` |
| Recheck weather and standby cases | `.\.venv\Scripts\python -m gridstudy.run_all --only weather,standby` |
| Reproduce both fault investigations | `.\.venv\Scripts\python -m gridstudy.run_all --only fault_benchmark,rms_recovery` |
| Rebuild figures, tables and evidence matrix | `.\.venv\Scripts\python -m gridstudy.run_all --only report` |
| Rebuild both PDFs from the tables and figures | `.\.venv\Scripts\python -m gridstudy.run_all --only portfolio` |
| Rerun the published base case | `.\.venv\Scripts\python -m gridstudy.run_all --only base` |
| Start the Python workflow from AC validation | `.\.venv\Scripts\python -m gridstudy.run_all --from validate` |
| Run the entire default Python workflow | `.\.venv\Scripts\python -m gridstudy.run_all` |

The PDF stage requires [Tectonic](https://tectonic-typesetting.github.io/) on the PATH or the full executable path in `TECTONIC`. Its first build may download LaTeX resources. The default workflow can take hours. It regenerates the economic, AC, weather, campus and operating studies, then rebuilds the report. The two specialist fault investigations are optional stages. Their saved evidence is included.

**Scope of the reruns.** The [fixed control benchmark](data/control_benchmark/README.md) retains the original inputs for the 36-event battery comparison, waveform diagnostics and control sensitivities. The [revised dispatch replay](results/dispatch_check/) independently repeats the key trip, damping and oscillation comparisons. Commercial programs were not rerun for the revised design. See the [comparison guide](docs/crosscheck/README.md) for the exact scope of each saved export.

For the published benchmark, leave `data/raw/` free of MATPOWER cases. A local `.m` file takes priority over the packaged case. The original case checksum is in [the base summary](results/base/summary.json). Changing the case, assumptions or dispatch requires new vendor exports and a review of the narrative. The default workflow reads saved commercial results and never launches those programs.

## How the study fits together

| Study | Implementation | Scope |
|---|---|---|
| Network and outages | [AC solver](gridstudy/core/acpf.py) · [DC sensitivities](gridstudy/core/linear.py) · [Security](gridstudy/core/security.py) | Reactive limits, pandapower reconciliation, islanding and non-convergence |
| Siting and expansion | [Siting](gridstudy/planning/stage_siting.py) · [MILP](gridstudy/planning/optimize.py) · [Validation](gridstudy/steady_state/validate.py) | Three assumed days, 24 weighted blocks, 30 site/configuration combinations, 10 sensitivities, four AC snapshots |
| Dynamics | [ANDES events](gridstudy/stability/stage_dynamics.py) · [Stabilizers](gridstudy/stability/stabilize.py) · [AI load](gridstudy/stability/ai_load.py) | Generator trips, faults, load transfer, forced oscillations and mitigation |
| Converter controls | [Python](gridstudy/converter/emt.py) · [MATLAB](gridstudy/crosscheck/matlab/) · [PSCAD](gridstudy/crosscheck/pscad/) | Grid-following and grid-forming control, voltage dips and weak-grid stability |
| Campus | [Campus study](gridstudy/campus_design/campus.py) · [ETAP exchange](gridstudy/crosscheck/etap_raw.py) | Load flow, faults, relay grading, incident energy, harmonics and redundancy |
| Reporting | [Tables](docs/report/tables.md) · [Figures](docs/report/figures/) · [Report source](docs/report/latex/) · [Brief source](docs/report/tex/) | Rebuilt from the saved study results, with engineering interpretation in the report source |

The [weather sensitivity](data/weather/README.md) uses hourly ERA5 reanalysis via [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Key inputs live in [assumptions.py](gridstudy/core/assumptions.py). The renewable profiles, load shapes, generator and converter parameters, fault data and equipment costs are illustrative. The [commercial guide](docs/crosscheck/README.md) documents the coverage and limits of each comparison, the exchange files and which steps require a licensed installation.
