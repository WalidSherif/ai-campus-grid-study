# Technical review

**Decision.** If the campus must bring 500 MW of solar and 300 MW of wind, Wadsworth and Abilene are the candidates for detailed study. If the plants are optional, a campus supplied from the grid is cheaper. The final design passes its tests on one common configuration, some of them with thin margins. All results belong to a synthetic grid with typical equipment data.

The study was made in two rounds. The first design was selected on annual cost and then tested. This review lists what the tests found, what was changed and what remains open. The [report](report/Portfolio_Report.pdf) treats the first design in Part I and the final one in Part II.

## Problems found and corrected

| Problem | Cause | Correction | Before | After | Checked by |
|---|---|---|---|---|---|
| Frequency after the loss of the largest plant | The planning model had no reserve rule. Free capacity was mistaken for reserve | Reserve that governors deliver in time, for the loss of any single plant, in every block | 58.11 Hz | 59.32 Hz | [Full simulation](../results/reserve_check/README.md), MATLAB for the frequency model |
| Severe fault does not solve | The generic converter model has no network solution at the instant of the fault on the first schedule. On the final one it solves with 1.295 pu, above the limit, and stops when all its settings are converted to the plant rating | Converter model with a current limit. Fault, duration and set points unchanged | no solution | solves | [Closed form and two solvers](../results/fault_study/README.md) |
| Voltage after the severe fault | The plant still supports the voltage after it has returned | One withdrawal of the support when the voltage returns | 1.403 pu | 1.186 pu | [Network simulation](../results/integrated/README.md), PSCAD and MATLAB for the circuit |
| Fast oscillation after the severe fault | The project plant and the existing wind plant share one connection, and their current loops disturb each other | Current loop of 500 Hz with a slower voltage feed-forward, at both plants | damping -4.5 % on a weaker network | 15.8 % | [Circuit model](../results/integrated/fault_circuit.csv), PSCAD and MATLAB |
| Six of 28 maintenance pairs lose load | One train of eleven generators is left | Four trains of ten generators | 6 of 28 | 0 of 28 | [All 9,702 placements](../results/standby_options/README.md) |
| Almost no loading margin | Ratings were chosen to meet 100 % | 50 uprates for a target of 95 % | 99.994 % | 95.0 % | [153,888 outage cases](../results/integrated/README.md), PowerFactory for 320 |
| Voltage at low load with the new dispatch | Support for the peak hours was switched off | The devices stay in service all year, and one existing capacitor bank opens after an outage | 0.887 to 1.104 pu | 0.900 to 1.093 pu | [Outages before and after](../results/integrated/low_load_voltage.csv) |
| Measures were tested one by one | Separate studies | One configuration for all tests | not tested | tested | [integrated](../results/integrated/README.md) |
| Costs mixed different owners | No common account | Grid, plant, campus and shared costs kept apart | USD 1.40M for Plan F | USD 4.73M, or 100.4M with the plants | [economics](../results/economics/README.md) |

**Nine corrections had to be corrected.** A later review of the improved design found errors that changed its numbers. All affected studies were repeated.

- **Fuel cost.** The rule for the reserve credited the no-load fuel of a unit but never charged it. With the full fuel cost Plan F costs USD 4.73M per year, not 1.28M.
- **Two plants in the circuit.** The circuit model first held the project plant alone and accepted the original current loop. With the neighboring wind plant every control lost its damping on a weaker network. The loop was retuned, and the choice was repeated with a written rule. Five of eleven settings pass, and the single withdrawal with a filter of 1 ms is selected. Its lead over the permanent fast path is only 0.0002 pu, but it keeps more damping on a weak network. All settings are in the [results](../results/integrated/fault_candidates.csv).
- **New static compensators.** They used a converter model without a current limit. They now use the same model and control as the plants.
- **One rating in the export.** The line from Sinton to Skidmore needs two rating steps, and the files for PowerFactory had only the first. The outage study itself was right. The files were corrected and PowerFactory repeated all outages.
- **A false power flow solution.** In one of the 24 blocks the solver kept about 100 units at their absorbing limit, with voltages down to 0.80 pu, and reported a solution. It stopped releasing units after seven rounds. The rule was corrected, and a flow whose limits do not settle now counts as not converged. The four main operating points were not affected.
- **Capacitor switching.** Opening every bank near a high voltage left buses below 0.95 pu in ten blocks that had no outage study. Banks now close again where the voltage is low.
- **Outages in the other 20 blocks.** The final design was first tested at four operating points. In the other blocks 143 of 128,240 outage cases ended outside the voltage limits, at 0.83 to 1.13 pu, and one line reached 99.6 % of its rating. Existing capacitor banks now switch after such an outage, and six more branches are uprated. All 153,888 cases of the 24 blocks pass.
- **Converter settings in ANDES.** The program leaves five settings of the generic converter model on 100 MVA, so an 880 MVA plant supported the voltage during a fault with a gain of 0.23 instead of 2.0. The 18 runs of the final design in which this matters most were repeated with converted settings. 17 finish and miss no limit, and the lowest frequency stays at 59.32 Hz. The other one is the severe fault, which the generic model cannot solve. The remaining ANDES runs were not repeated ([comparison](../results/integrated/converter_base.csv)).
- **MATLAB valve limit.** The MATLAB copy of the frequency model let a turbine valve pass its limit within one time step. The difference was below 0.0001 Hz. It is now cut at the limit, and the two programs agree within 1.7e-6 Hz.

## Cases that fail

| Case | Result | Limit | Reason |
|---|---|---|---|
| Selected control at the project plant only | 1.234 pu | 1.20 pu | The wind plant beside the connection needs the same change |
| Withdrawal after a rise of 0.1 pu instead of 0.3 pu | 1.226 pu | 1.20 pu | The current of the plant raises its own terminal by about 0.14 pu during the fault |
| Loss of both nuclear units at Wadsworth | 58.0 Hz | 59.3 Hz | The rule covers one plant. The spare capacity of the grid is 292 MW too small to cover the station |
| Single harmonic orders at the campus | orders 23, 25, 35 and 37 | IEEE 519 | No tested combination of converters and capacitors meets every limit |
| Loss of a whole plant, line loading | up to 178 % | 100 % | An extreme event in NERC TPL-001-5.1, reported and not secured. It occurs with and without the project |

The [evidence matrix](report/traceability.csv) records these next to the checks that pass, and keeps the failed checks of the first design.

## How far the evidence reaches

**Site and plan.** Plan F is the cheapest plan with solar and wind, but Plan B, which has no optional parts, is only USD 0.01M per year above it. Abilene leads the second site by USD 0.63M per year in the design year. The solver leaves up to USD 6.3M per year unproven, so this lead alone does not decide. The lead of USD 13.5M to 15.4M in five weather years does. For the campus, La Grange is USD 0.4M cheaper than Wadsworth, also within the accuracy of the solver. Wadsworth was kept because all further tests belong to it. With equal output at both sites Paris was slightly cheaper in the [first study](../results/optimize/site_equal_resource.csv).

**Cost.** The grid cost is small because the fuel that the plants save almost pays for the campus. Without line limits it would be USD 6.0M per year. Unit costs are estimates and no quotation was obtained. Standby supply has the widest range, USD 883M to 2,599M of capital.

**Frequency.** The lowest value of 96 runs is 59.317 Hz without the project and 59.321 Hz with it, so the margin is 0.017 Hz. The simple model of the planner stays within 0.038 Hz of the full simulation, and the design target leaves 0.05 Hz for this error. After the loss of Brownsville the simple model is 0.19 to 0.31 Hz too low, which is on the safe side: the voltage falls there, and the load falls with it. The weakest bus ends below 0.90 pu in eight of these 14 runs, with and without the project.

**Outage voltage.** The lowest voltage after an outage is 0.9001 pu and the highest 1.0993 pu, against limits of 0.90 and 1.10. The screen stops switching as soon as the limit is met, so these cases have no margin. A real grid needs an automatic bank control or an operating procedure.

**Severe fault.** The margin is 0.014 pu with assumed converter data. In 29 of 30 runs that change one model constant on the first schedule, the voltage stays at 1.18 pu or less. A withdrawal filter of 8 ms fails with 1.220 pu. The damping falls below 5 % when the network impedance rises to about 2.4 times the study value. Other converter plants keep the generic model, with short voltage peaks of up to 1.33 pu near them.

**Equipment duty.** The limiter holds the plant at 1.30 pu and the optional battery at 1.50 pu of converter rating. The circuit models show 1.40 pu of current and 1.26 pu of terminal voltage for a moment. A supplier has to confirm both.

**Stability.** Stabilizers on all units of 200 MVA and above are required. Without them the lowest damping is 0.02 %.

**Standby supply.** The original 42 cases and the 28 maintenance pairs are covered in every placement. Triple outages are outside the criterion: 24,192 of 152,096 placements lose load. With two trains out that share the load equally, one failed start in either remaining train is enough for six of the pairs to lose load, because 48.6 MW are left for 50 MW.

## Findings of the first design that still apply

- The published grid has nine violations after seven different outages. The common plan removes them with 160 rating increases, which are charged to both grids.
- Idle units must be switched off in the outage study. Leaving them connected hides low voltages, because they regulate voltage without being committed.
- Light load needs voltage support: 1,840 Mvar at 16 buses, and 750 Mvar at 18 further sites for the peak hours.
- Reactive current priority is needed at Abilene after the weakest single outage. With active priority the converter does not recover on the 1,000 MW rating.
- In the nine-bus test, PowerFactory and PSS/E give different stability limits because their machine models differ. ANDES reproduces both after [matching the equations](../results/fault_benchmark/README.md).
- The network of the first campus design needs a cross-feed and one shifted half block to survive the loss of a main transformer. In the final design each main transformer section feeds one of the four trains, and a transfer is still needed in 72 of the 96 cases that combine a lost main with a lost train.

## Verification

Five commercial programs were run on the final design. The [comparison guide](crosscheck/README.md) lists every run, its largest difference and what it does not cover. Agreement confirms the calculation. It does not confirm the input data, which all programs share. Whole-grid stability, damping and load swings exist in Python only.

A passing regression test means that the stored result and the statement about it agree. It does not turn a failed engineering case into a pass.
