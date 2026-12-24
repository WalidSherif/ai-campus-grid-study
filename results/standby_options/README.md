# Standby options and the revised campus

The present block has three trains of 11 generator sets. Six of the 28 maintenance pairs leave load unserved when the
utility is lost at the same time. This folder explains those failures, compares 14 layouts on the same outages, and
gives the electrical design of the chosen one. All values belong to a synthetic conceptual model. Nothing here is a
facility certification.

## The six failures

All six leave one train, whose 11 sets give 11 x 2.7 = 29.7 MW against 50 MW. They cover 1,323 of 5,460 placements.

| Pair | Failed placements | Cause |
|---|---|---|
| bus and bus | 3 of 3 | two 13.8 kV buses dead, their sets stranded |
| bus and generator section | 6 of 9 | one bus dead, all sets of another train lost |
| generator section and generator section | 3 of 3 | all sets of two trains lost |
| bus and LV transformer | 114 of 171 | screening rule: one LV board of 19 counts as a whole train |
| LV transformer and generator section | 114 of 171 | same rule |
| LV transformer and LV transformer | 1,083 of 1,596 | same rule |

The first three rows (12 placements) are a real shortage of 20.3 MW. The other 1,311 placements exist only because the
screen drops a whole train with one LV transformer.

## Two rules

- **Conservative:** the rule of `standby.py`. A lost LV transformer removes its train and the trains share load equally.
- **Detailed:** every LV board, rack cord, static transfer switch and generator set is explicit, solved as a small
  integer program. A linear program gives a physical upper bound, which the detailed rule never exceeds.

Both are reported everywhere. Only the conservative rule decides whether a layout covers a case.

## Comparison (one 50 MW block)

| Layout | Sets | Cases covered, conservative / detailed | Margin, MW | Capital, million USD (low to high) | Criteria |
|---|---|---|---|---|---|
| 3 x 11, present | 33 | 64 / 67 | -20.30 | 227 (162 to 449) | 4 of 7 |
| 3 x 19 | 57 | 70 / 70 | 1.30 | 278 (207 to 610) | 5 of 7 |
| 3 x 20 | 60 | 70 / 70 | 1.98 | 284 (213 to 630) | 6 of 7 |
| 3 x 15 of 4 MW | 45 | 70 / 70 | 1.98 | 282 (211 to 626) | 6 of 7 |
| 3 x 11 and a shared campus reserve of 9 | 34.5 | 70 / 70 | 1.98 | 231 (165 to 460) | 5 of 7 |
| 3 x 10, split switchgear, transfer bus | 30 | 70 / 70 | 1.98 | 222 (157 to 432) | 5 of 7 |
| 4 x 7, split switchgear, transfer bus | 28 | 70 / 70 | 4.00 | 175 (126 to 356) | 5 of 7 |
| 4 x 10, racks on two trains only | 40 | 61 / 61 | 4.00 | 194 (144 to 426) | 3 of 7 |
| **4 x 10, chosen** | **40** | **70 / 70** | **4.00** | **198 (147 to 433)** | **7 of 7** |
| 4 x 11 | 44 | 70 / 70 | 4.72 | 207 (155 to 460) | 7 of 7 |
| 4 x 8 of 4 MW | 32 | 70 / 70 | 4.72 | 202 (151 to 448) | 7 of 7 |
| 5 x 7 | 35 | 70 / 70 | 6.70 | 177 (131 to 386) | 6 of 7 |
| 5 x 7 and a fifth main transformer | 35 | 70 / 70 | 6.70 | 179 (132 to 388) | 6 of 7 |
| 6 x 5 | 30 | 70 / 61 | 4.00 | 157 (115 to 339) | 5 of 7 |

The margin is the capacity left after the worst pair minus 50 MW. The seven criteria are written in `CRITERIA` of
`standby_options.py`; `criteria.csv` holds the value behind each verdict. The fifth-main option was added after the first
ranking, and the criteria were not changed for it.

**Cheaper layouts exist.** Five trains of 7 cost 21 million USD less per block, and 19 million less with a fifth main
transformer. They fail only the criterion that ties each train to its own one of the four main transformers in the grid
connection of this project. Six trains of 5 cost less still, but overload a board and fail nine cases under the detailed rule. If a fifth 500 kV bay were allowed, five trains should be studied again before four are built.
The transfer-bus layouts cost less than their peers but lose 6 to 9 cases when the one normally open path does not close,
and they exceed the 40 kA breaker class. A battery that covers 20.3 MW for 24 h would cost about 343 million USD per block,
so batteries bridge the pickup and do not replace sets.

## Chosen layout: four trains of ten 3 MW sets

Any two trains carry the block: 20 sets give 54.0 MW at 90 % derating and 51.0 MW at the 85 % average output that the data
sheet permits over 24 h. Each block has 40 rack groups of 1.0 MW. Each group has one fixed cord and one cord behind a
static transfer switch, and so reaches three of the four trains. With only two inputs per rack group the layout fails nine cases.
Pickup after two lost trains ends at 50 s, cooling is back at 20 s, and the battery lasts 300 s. Fuel for 24 h
is 41,680 gal per train, 1.0 million gal for the campus. Footprint counts and quantities are in `equipment_schedule.csv`.

## Limits beyond the criteria

- One failed start in either of two surviving trains that share the load equally: 48.6 MW, six pairs fail (three under the
  detailed rule). 4 x 11 passes this case.
- Cost: 4 x 10 is cheaper than 3 x 11 only below about 2,030 USD/kW per generator, other prices at their middle values.
- The outage list has no static transfer switches and no UPS modules. Transformer core losses are not included.
- Lowest derating with full supply: 0.833. Highest block load: 54 MW.
- Longest isolation time: 260 s with a new battery and 200 s with 80 % of its energy.
- Triple outages during a utility loss: 24,192 of 152,096 placements fail under the conservative rule, 792 under the detailed rule.
- Two trains already lost, then failures to start: 2.6 % (well maintained) to 28 % (poorly maintained) chance of unserved load
  with equal shares, 0.03 % to 4.2 % if load may be split freely between the two trains.

Common causes such as fuel quality, control software, fire or flood are outside the outage list. So are faults that a static
transfer switch passes from one train to another. Generator jacket heaters are not in the campus load; at an assumed
12 kW per set they would add 2.9 MW.

## Electrical results

| Quantity | Before | After |
|---|---|---|
| Campus intake, MW and Mvar (method of the baseline) | 301.418 and 135.44 | 301.589 and 136.81 |
| Campus intake with all LV transformers, no capacitors | 301.970 and 139.85 | 301.935 and 139.57 |
| Same with four detuned 15 Mvar banks | 301.909 and 70.27 | 301.873 and 69.98 |
| Main transformer, normal and one main out, % | 68.8 and 94.4 | 69.0 and 93.5 |
| 34.5/13.8 kV transformer, normal and one path out, % | 44.5 and 90.1 | 44.6 and 59.6 |
| 13.8 kV fault from the utility, maximum, kA | 21.36 | 13.26 |
| 13.8 kV fault with all sets of a train and the utility, kA | 34.02 | 24.76 |
| 480 V fault, maximum, kA | 58.54 | 55.18 |
| Incident energy at 13.8 kV, main relay trip, cal/cm2 | 14.46 | 8.71 |

"Before" is the saved 2N baseline of `results/campus`. The reported increase of 0.17 MW in the first row comes from the
baseline method, which models one loaded LV board per path and now has 24 paths instead of 12. With every LV
transformer counted, the losses fall slightly. All 407 single and double outages of mains and trains stay within ratings.
A lost main plus a lost train needs a coordinated transfer (72 states, 96.8 % on a main). Two lost mains send two blocks to
their generators. The resonance and the distortion at 34.5 kV do not change, because cable length and main transformers do
not change. Only the active front end with detuned banks meets the limits for voltage distortion and TDD, and even there
orders 23, 25, 35 and 37 exceed the IEEE 519 limit for a single order.

pandapower repeats the load flow within 0.001 % and the faults within 5 %. PSS/E 36.7 repeats the load flow of a file with
three blocks lumped (limit of the Xplore edition) within 0.1 % and the faults within 5 %. The fault differences come
mainly from the IEC 60909 transformer correction factor, which the project method leaves out.

## Files

| File | Content |
|---|---|
| `present_failed_placements.csv`, `present_failure_causes.csv` | the 1,323 placements and their mechanism |
| `comparison.csv`, `criteria.csv`, `placements.csv`, `failed_placements_by_category.csv` | all options |
| `scenarios_present.csv`, `scenarios_revised.csv` | 70 categories before and after |
| `cost_items.csv`, `unit_costs.csv`, `equipment_schedule.csv` | quantities, unit costs with their basis, schedule |
| `pickup.csv`, `margins.csv`, `stress.csv`, `triple_outages.csv`, `failure_to_start.csv`, `battery_assist.csv` | chosen layout beyond the criteria |
| `detailed_rule_check.csv` | detailed rule against the physical bound |
| `revised_*.csv`, `before_after.csv`, `check_*.csv` | electrical design and independent checks |
| `campus_revised_v30.raw` | whole campus, PSS/E version 30, 55 buses |
| `campus_revised_psse_v30.raw` | three detailed blocks, the other three lumped, for PSS/E Xplore |
| `summary.json`, `summary_electrical.json` | main numbers, criteria, references |

Most unit costs other than those of generators and UPS are assumed; `unit_costs.csv` marks them. Buildings, land and
civil work are not included.

## Run

    python -m gridstudy.campus_design.standby_options
    python -m gridstudy.campus_design.campus_revised
    python -m pytest tests/test_standby_options.py

The first command takes about 90 s on an idle computer, the second about 20 s. Neither starts a
commercial program: the saved PSS/E answers are in `check_psse.csv`. Add the word `psse` to the second command to run
PSS/E 36.7 again (needs Python 3.14).

## References

1. Rolls-Royce Solutions, mtu 20V4000 DS3000 generator set data sheet. https://www.globalpwr.com/wp-content/uploads/cut-sheets/gps-mtu-3000-kw-spec-sheet.pdf
2. National Renewable Energy Laboratory, REopt.jl, generator defaults. https://github.com/NREL/REopt.jl
3. BofA Global Research, Who Makes the Data Center, 9 September 2024. https://d28lcup14p4e72.cloudfront.net/273862/8991641/BofA%20-%20Who%20Makes%20the%20Data%20Center.pdf
4. iRecruit, Backup Generator Cost per MW for Data Centers, 19 December 2026. https://www.irecruit.co/insights/backup-generator-cost-per-mw-data-centers-2026-pricing
5. J. Marqusee, S. Ericson and D. Jenket, NREL/TP-5C00-76553, 2020. https://docs.nlr.gov/docs/fy20osti/76553.pdf
6. Industrial Electric Mfg., Metal-Clad Medium Voltage Switchgear, 2025. https://www.iemfg.com/system/uploads/fae/file/asset/70/IEM-ProductSheet-MV-MetalCladSwitchgear-20250402.pdf
