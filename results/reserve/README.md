# Alternatives with primary reserve

**Result.** The first plans had almost no usable primary reserve: losing one plant would take frequency to 55.4 Hz in the
simple model of this folder, and to 58.1 Hz in the full simulation of the first dispatch. Every plan was therefore solved
again with reserve for the loss of any plant. Plan F stays the cheapest arrangement: campus at 7095 Wadsworth, solar and
wind at 3088 Abilene, no battery, 1.28 million USD per year above the grid without the project (1.40 before).

The rule costs 96 million USD per year on this synthetic grid. The grid without the project needs it as well, so it is
not a cost of the project.

## The rule

Free capacity is not counted as reserve by itself. In each of the 24 operating blocks:

| Condition | Treatment |
|---|---|
| Which plants respond | Only committed plants with an active governor, the same ones as in the dynamic model |
| How much | The smaller of the free capacity and what the droop delivers at 59.3 Hz |
| Loss to cover | Any one plant, up to about 1,510 MW, with that plant's own reserve removed |
| Response time | A factor per block (1.68 to 2.37 MW of reserve per MW lost), calibrated with a frequency model until the lowest value is 59.35 Hz ([margin.csv](margin.csv)) |
| Battery | Only a grid-forming battery, up to its droop, free power and one hour of stored energy |
| Lines | After the loss of any single generating unit, with the governor response added, every line stays within its rating |
| Cost | Fuel moved to dearer plants and the no-load fuel of the extra committed plants |

The loss of a whole plant is covered for frequency but not for line ratings. NERC TPL-001-5.1 lists the loss of all units
at a station as an extreme event, which has to be evaluated and not necessarily secured. It is evaluated here: up to
177 % on one line near Brownsville, in every grid with or without the project. Securing it as well would cost about
200 million USD per year.

## Files

| File | Content |
|---|---|
| [alternatives.csv](alternatives.csv) | 32 solutions: grid without the project, the same without the reserve rule, plans A, B, C and F at every site |
| [alternatives_delivery.csv](alternatives_delivery.csv) | Line loading after each large plant loss |
| [sensitivity.csv](sensitivity.csv) | 21 changed assumptions, each against its own reference grid |
| [weather.csv](weather.csv) | Weather years 2020 to 2024 at both renewable sites |
| [margin.csv](margin.csv), [margin_rounds.csv](margin_rounds.csv) | Calibration of the factor |
| `plan_*.npz` | Dispatch, commitment and reserve of every solution |

Columns `net_*` are differences to the reference grid in million USD per year.

## Limits

- The solver closes the integer problem to 1e-5. The bound that includes the relaxed commitment leaves 4 to 6 million USD
  per year open (`bound_gap_usd`). Differences below about 1 million, such as Abilene against Paris in one weather year,
  are therefore smaller than the proven accuracy. The five weather years favor Abilene by 11 to 12.5 million.
- 24 representative blocks, no start-up cost and no ramp limits between blocks.
- Governor shares, droop and the no-load share of fuel are assumptions of the synthetic grid.

Reproduce with `python -m gridstudy.run_all --only reserve`.
