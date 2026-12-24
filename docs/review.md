# Technical review

**Decision.** If the campus must bring 500 MW of solar and 300 MW of wind, Wadsworth and Abilene are the candidates for detailed study. If the plants are optional, a campus supplied from the grid is cheaper. The final design passes every project criterion on one common configuration except one. All results belong to a synthetic grid with typical equipment data.

The study was made in two rounds. The first design was selected on annual cost and then tested. This review lists what the tests found, what was changed and what remains open. The [report](report/Portfolio_Report.pdf) treats the first design in Part I and the final one in Part II.

## Problems found and corrected

| Problem | Cause | Correction | Before | After | Checked by |
|---|---|---|---|---|---|
| Frequency after the loss of the largest plant | The planning model had no reserve rule. Free capacity was mistaken for reserve | Reserve that governors deliver in time, for the loss of any plant, in every block | 58.11 Hz | 59.33 Hz | [Full simulation](../results/reserve_check/README.md), MATLAB for the frequency model |
| Severe fault does not solve | The generic converter model has no network solution at the instant of the fault | Converter model with a current limit. Fault, duration and set points unchanged | no solution | solves | [Closed form and two solvers](../results/fault_study/README.md) |
| Voltage after the severe fault | The plant still supports the voltage after it has returned | One withdrawal of the support when the voltage returns | 1.384 pu | 1.185 pu | [Network simulation](../results/integrated/README.md), PSCAD and MATLAB for the circuit |
| Six of 28 maintenance pairs lose load | One train of eleven generators is left | Four trains of ten generators | 6 of 28 | 0 of 28 | [All 9,702 placements](../results/standby_options/README.md) |
| Almost no loading margin | Ratings were chosen to meet 100 % | 32 uprates for a target of 95 % | 99.994 % | 95.0 % | [25,648 outages](../results/integrated/security.csv), PowerFactory for 240 |
| Measures were tested one by one | Separate studies | One configuration for all tests | not tested | tested | [integrated](../results/integrated/README.md) |
| Costs mixed different owners | No common account | Grid, plant, campus and shared costs kept apart | USD 1.40M for Plan F | USD 1.28M, or 96.9M with the plants | [economics](../results/economics/README.md) |

**One correction had to be corrected.** The first control change for the severe fault used a permanent fast path with a filter of 1 ms. It met every criterion in the network simulation and was selected. The circuit model then showed a lasting oscillation at 156 Hz. The circuit check is now part of the acceptance rule, and the single withdrawal is the only one of eight settings that passes both. The rejected setting stays in the [results](../results/integrated/fault_candidates.csv).

## Criteria that are not met

| Case | Result | Limit | Reason |
|---|---|---|---|
| Fault at the campus, low load | Frequency settles at 60.025 Hz | 0.02 Hz band | Secondary frequency control is not modeled |
| Selected control at the project plant only | 1.222 pu | 1.20 pu | The wind plant beside the connection needs the same change |
| Withdrawal after a rise of 0.1 pu instead of 0.2 pu | 1.223 pu | 1.20 pu | The current of the plant raises its own terminal by about 0.14 pu during the fault |
| Loss of a whole plant, line loading | up to 177 % | 100 % | An extreme event in NERC TPL-001-5.1, reported and not secured. It occurs with and without the project |

The [evidence matrix](report/traceability.csv) records these next to the checks that pass, and keeps the failed checks of the first design.

## How far the evidence reaches

**Site and plan.** Plan F is the cheapest plan with solar and wind, but Plan B, which has no optional parts, is only USD 0.02M per year above it. Abilene leads the second site by USD 0.52M per year in the design year. The solver leaves up to USD 5.9M per year unproven, so this lead alone does not decide. The lead of USD 10.97M to 12.52M in five weather years does. With equal output at both sites Paris was slightly cheaper in the [first study](../results/optimize/site_equal_resource.csv).

**Cost.** The grid cost is low because the plants relieve congestion. Without line limits it would be USD 4.8M per year. Unit costs are estimates and no quotation was obtained. Standby supply has the widest range, USD 883M to 2,599M of capital.

**Frequency.** The simple model of the planner stays within 0.024 Hz of the full simulation. After the loss of Brownsville it is 0.24 to 0.28 Hz too low, which is on the safe side: the voltage falls there, and the load falls with it.

**Severe fault.** The margin is 0.015 pu with assumed converter data. Changing each of 30 model constants one at a time keeps the voltage at 1.18 pu or less on the first schedule. The control loses its damping when the network impedance rises to about 1.9 times the study value. Other converter plants keep the generic model, with short voltage peaks of up to 1.33 pu near them.

**Equipment duty.** The limiter holds the plant at 1.30 pu and the optional battery at 1.50 pu of converter rating. The circuit models show 1.39 pu of current and 1.39 pu of terminal voltage for a moment. A supplier has to confirm both.

**Stability.** Stabilizers on all units of 200 MVA and above are required. Without them the lowest damping is 0.02 %.

**Standby supply.** The original 42 cases and the 28 maintenance pairs are covered in every placement. Triple outages are outside the criterion: 24,192 of 152,096 placements lose load. If one generator fails to start in each remaining train, six of the pairs lose load as well, because 48.6 MW are left for 50 MW.

## Findings of the first design that still apply

- The published grid has nine violations after seven different outages. The common plan removes them with 160 rating increases, which are charged to both grids.
- Idle units must be switched off in the outage study. Leaving them connected hides low voltages, because they regulate voltage without being committed.
- Light load needs voltage support: 1,840 Mvar at 16 buses, and 750 Mvar at 18 further sites for the peak hours.
- Reactive current priority is needed at Abilene after the weakest single outage. With active priority the converter does not recover on the 1,000 MW rating.
- In the nine-bus test, PowerFactory and PSS/E give different stability limits because their machine models differ. ANDES reproduces both after [matching the equations](../results/fault_benchmark/README.md).
- The network of the first campus design needs a cross-feed and one shifted half block to survive the loss of a main transformer. The final design keeps this.

## Verification

Five commercial programs were run on the final design. The [comparison guide](crosscheck/README.md) lists every run, its largest difference and what it does not cover. Agreement confirms the calculation. It does not confirm the input data, which all programs share. Whole-grid stability, damping and load swings exist in Python only.

A passing regression test means that the stored result and the statement about it agree. It does not turn a failed engineering case into a pass.
