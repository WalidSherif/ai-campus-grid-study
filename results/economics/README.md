# Costs of the final configuration

**Result.** Against the same secured grid without the project, Plan F adds 4.73 million USD per year of grid operation and
uprates. That figure leaves out the solar and wind plants and uses the weather year of the design. With output from the
weather of 2020 to 2024 it is 16.7 to 18.4 million. With the capital and maintenance of the plants it is 100 million USD per
year (112 to 114 with those weather years), and 142 million with the 2023 capital costs of the U.S. Energy Information
Administration. The campus alone, without solar and wind, adds 58.0 million.

Costs are kept apart by the party that carries them ([costs.csv](costs.csv)):

| Level | Before (million USD/yr) | Final (million USD/yr) | Final capital (million USD) |
|---|---|---|---|
| Grid operation and uprates of Plan F | 1.40 | 4.78 | -5.0 |
| Solar and wind plants, capital and maintenance | 78.2 (no maintenance) | 95.6 | 880 |
| Campus standby supply, distribution and losses | 172.2 | 151.3 | 1,189 (883 to 2,599) |
| Shared grid measures, needed with or without the project | 120.6 | 251.7 | 1,896 |

Plan F also lowers the penalty for small overloads by 0.04 million USD per year. The planner counts it, which gives the 4.73
million, but it is not money, so the first row leaves it out. The capital is negative because Plan F needs 5 million USD less of uprates than
the secured grid without the project.

The shared measures are the uprates that the published grid needs before any project (73.4), further uprates without the
project (6.4), voltage support and common uprates (47.0), ratings that keep every branch at 95 % or less after an outage (35.3)
and primary reserve (89.7). They are the same with and without the project, so they are listed and not charged to it.

- **Battery.** Not recommended for its savings: the full 200 MW and 800 MWh add 22.9 million USD per year. It pays only
  if its cost falls by about 60 %, and then with one hour of storage.
- **Solar and wind.** They save 53.2 million USD per year of grid cost. Their capital would have to fall to about 503 USD/kW
  to break even, or 310 to 334 USD/kW with the weather of 2020 to 2024, against 1,100 USD/kW assumed.
- **Site.** Abilene leads the second site by 0.63 million USD per year in the weather year of the design, less than the
  proven accuracy of the solver, and by 13.5 to 15.4 million in the five years 2020 to 2024.
- **Assumptions.** [sensitivity.csv](../reserve/sensitivity.csv) changes 21 of them. The size of the campus and of the plants matters most.

`status` in [costs.csv](costs.csv) separates calculated values, unit cost estimates, published averages and assumptions.
No cost was checked against a quotation. Land, taxes, tax credits, power contracts, market revenue, generator start-ups,
stabilizer retrofits, campus buildings, IT equipment and construction financing are left out.

Reproduce with `python -m gridstudy.run_all --only economics`.
