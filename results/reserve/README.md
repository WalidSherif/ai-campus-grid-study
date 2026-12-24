# Alternatives with primary reserve

**Result.** The first plans had almost no usable primary reserve: losing one plant would take frequency to 55.9 Hz in the
simple model of this folder, and to 58.1 Hz in the full simulation of the first dispatch. Every plan was therefore solved
again with reserve for the loss of all generation at any single connection. Plan F stays the selected arrangement: campus at
7095 Wadsworth, solar and wind at 3088 Abilene, no battery, 4.73 million USD per year above the grid without the project.

The rule costs 89.7 million USD per year on this synthetic grid. The grid without the project needs it as well, so it is
not a cost of the project.

**Correction.** The first version of this study credited the no-load fuel of a unit when it was switched off, but never
charged it when it was on. Units looked cheaper than they are, and Plan F appeared at 1.28 million USD per year. The fuel
cost now contains the no-load part of every committed unit, and all plans, sensitivities and weather years were solved again.
The first design, without the reserve rule, is kept as it was (1.40 million USD per year).

## The rule

Free capacity is not counted as reserve by itself. In each of the 24 operating blocks:

| Condition | Treatment |
|---|---|
| Which plants respond | Only committed plants with an active governor, the same ones as in the dynamic model |
| How much | The smaller of the free capacity and what the droop delivers at 59.3 Hz |
| Loss to cover | All generation at any one connection, up to 1,427 MW, with that plant's own reserve removed |
| Response time | A factor per block (1.58 to 2.50 MW of reserve per MW lost), calibrated with a frequency model until the lowest value is 59.35 Hz ([margin.csv](margin.csv)) |
| Battery | Only a grid-forming battery, up to its droop, free power and one hour of stored energy |
| Lines | After the loss of any single generating unit, with the governor response added, every line stays within its rating |
| Cost | Fuel moved to dearer plants and the no-load fuel of the extra committed plants |

The two units of the nuclear station at Wadsworth connect to separate buses. Losing both at once, 2,587 MW, is **not
covered**: frequency would fall to 58.0 Hz. Covering it needs at least 4,013 MW of reserve at peak, and the committed and idle plants
together have 3,721 MW of free capacity with the campus connected ([station.csv](station.csv)). Responsive load or storage
would have to close that gap.

The loss of a whole plant is covered for frequency but not for line ratings. NERC TPL-001-5.1 lists the loss of all units
at a station as an extreme event, which has to be evaluated and not necessarily secured. It is evaluated here: up to
177 % on one line near Brownsville, in every grid with or without the project. Securing it as well would cost
27 million USD per year and still leave overloads that the model prices at 179 million USD per year.

## Choice of the site

The sites of the first design are kept unless another one is cheaper by more than the solver can leave open. La Grange is
0.38 million USD per year cheaper than Wadsworth for the campus, and the gap is 4.5 million, so Wadsworth stays. For the
plants, Abilene leads Paris by 0.63 million in the design year and by 13.5 to 15.4 million in each of five weather years.

## Files

| File | Content |
|---|---|
| [alternatives.csv](alternatives.csv) | 32 solutions: grid without the project, the same without the reserve rule, plans A, B, C and F at every site |
| [alternatives_delivery.csv](alternatives_delivery.csv) | Line loading after each large plant loss |
| [sensitivity.csv](sensitivity.csv) | 21 changed assumptions, each against its own reference grid |
| [weather.csv](weather.csv) | Weather years 2020 to 2024 at both renewable sites |
| [margin.csv](margin.csv), [margin_rounds.csv](margin_rounds.csv) | Calibration of the factor |
| [station.csv](station.csv) | Attempt to cover both nuclear units |
| `plan_*.npz` | Dispatch, commitment and reserve of every solution |

Columns `net_*` are differences to the reference grid in million USD per year.

## Limits

- The solver closes the integer problem to 1e-5. The bound that includes the relaxed commitment leaves 3.7 to 6.3 million USD
  per year open (`bound_gap_usd`). Smaller differences between two plans are not proven.
- With a reserve margin 10 % lower, frequency falls to 59.294 Hz, below the limit. The calibrated factor has no slack beyond
  the 0.05 Hz between the target and the limit.
- 24 representative blocks, no start-up cost and no ramp limits between blocks.
- Governor shares, droop and the no-load share of fuel are assumptions of the synthetic grid.

Reproduce with `python -m gridstudy.run_all --only reserve`.
