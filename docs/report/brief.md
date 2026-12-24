# Connecting a 300 MW AI data center to a 2,000-bus grid

**Walid Sherif Saeed** · December 2026 · [Two-page brief](Executive_Brief.pdf) · [Technical report](Portfolio_Report.pdf) · [Evidence matrix](traceability.csv)

The study connects a 300 MW campus, 500 MW of solar and 300 MW of wind to the synthetic ACTIVSg2000 grid. The grid is synthetic and many data are typical values, so the results rank alternatives and do not approve a real connection.

## Result

The campus connects at Wadsworth 500 kV and the plants at Abilene 230 kV, with nine network uprates and no battery ([alternatives](../../results/reserve/alternatives.csv)).

| Cost per year | USD million | Scope |
|---|---:|---|
| Campus with solar and wind, grid cost only | 4.73 | Fuel, commitment and lines, compared with the grid without the project |
| The same, with capital and maintenance of the plants | 100.4 | Plants at an assumed USD 1,100 per kW |
| Campus supplied from the grid | 57.96 | No new plants |
| Campus with solar, wind and all plant costs, output from weather data | 112 to 114 | Five weather years, the more realistic range |
| Standby supply of the campus | 151 | Separate and assumed, range of capital USD 883 to 2,599 million |

The plants pay for themselves on fuel savings only below about USD 500 per kW, or USD 310 to 330 with the weather data. The grid cost of USD 4.73 million is low because the plants relieve congestion: without line limits it would be USD 6.0 million. All cost levels are in [results/economics](../../results/economics/README.md).

## Tests of the final design

All tests use one configuration ([results/integrated](../../results/integrated/README.md)).

| Test | Result | Limit | Status |
|---|---|---|---|
| Loss of all generation at one connection | At least 59.32 Hz in 96 runs | 59.3 Hz | Pass |
| Severe fault at the converters | At most 1.186 pu, power back in 57 ms | 1.20 pu, 1 s | Pass |
| Single outages in all 24 blocks, 153,888 cases | Loading at most 95.0 %, voltage 0.900 to 1.099 pu | 95 % target, 0.90 to 1.10 pu | Pass |
| Damping, with stabilizers | At least 7.6 % | 5 % screen | Pass |
| Campus standby supply | All 42 original cases and 28 maintenance pairs supplied | No lost load | Pass |
| Fault at the campus, low load | Frequency settles at 60.018 Hz | 0.02 Hz band | Pass |

## What was corrected

- **Frequency.** The first schedule fell to 58.11 Hz after the loss of the largest plant, because the planning model had no reserve rule. The new rule counts only the reserve that governors deliver in time, and it covers the loss of any single plant. It costs the grid USD 90 million per year with or without the project ([reserve](../../results/reserve/README.md), [check](../../results/reserve_check/README.md)).
- **Severe fault.** On the first schedule the first converter model has no solution during the fault, at any time step. A model with a current limit solves it. With the original control the voltage then reaches 1.401 pu. Withdrawing the voltage support once, when the voltage returns, holds it at 1.186 pu. A circuit model showed that the plant and the wind plant next to it disturb each other through their common connection, so their current loops were retuned as well ([fault study](../../results/fault_study/README.md)).
- **Standby supply.** With three trains per block, 6 of 28 maintenance cases lost load. Four trains of ten generators cover all of them in all 9,702 placements of the failed parts ([layouts](../../results/standby_options/README.md)).
- **Loading.** One line of the first design reached 99.994 % after an outage. 50 common uprates keep every branch at 95.0 % or less in all 24 blocks of the year.

## Verification

| Program | Final design | Largest difference |
|---|---|---|
| PowerFactory 15.1 | 2,000-bus load flow, 320 outages, faults, campus | 2.2e-5 pu on the grid |
| PSS/E 36.7 | 26-bus equivalent with outages, and campus | 2.9e-5 pu on the equivalent |
| ETAP 19 | Campus load flow and faults, 55 buses | below 1e-6 pu |
| MATLAB R2024b | 16 plant losses and the severe fault circuit | 1.7e-6 Hz, 0.003 pu |
| PSCAD 4.5 | Severe fault circuit | 0.003 pu |

The programs share the input data, so they check the calculation and not the data. The stability runs of the whole grid exist in Python only. The [comparison guide](../crosscheck/README.md) lists every run and its limits.

## Limits

- Converter, governor, fault and cost data are typical values. The margin in the severe fault is 0.014 pu.
- The existing wind plant beside the Abilene connection needs the same control and current loop. Without the new control the voltage reaches 1.234 pu.
- The loss of both nuclear units at Wadsworth together is not covered. The frequency would fall to 58.0 to 58.2 Hz, and the grid has too little free capacity to prevent it without responsive load.
- The grid itself needs the 50 uprates, voltage support with some further uprates (USD 547 million together) and stabilizers. These shared measures are priced separately, except the stabilizers, which are not priced.
- Loss of a whole plant can overload a line to 178 %, with or without the project.
- Some triple failures can still interrupt the campus. With two trains out, one failed generator start can as well.

The [technical review](../review.md) gives the reasoning behind these points.
