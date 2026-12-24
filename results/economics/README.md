# Costs of the final configuration

**Result.** Against the same secured grid without the project, Plan F adds 1.28 million USD per year of grid operation and
uprates. That figure leaves out the solar and wind plants. With their capital and maintenance it is 96.9 million USD per
year, and 139 million with the 2023 capital costs of the U.S. Energy Information Administration. The campus alone,
without solar and wind, adds 44.5 million.

Costs are kept apart by the party that carries them ([costs.csv](costs.csv)):

| Level | Before (million USD/yr) | Final (million USD/yr) | Final capital (million USD) |
|---|---|---|---|
| Grid operation and uprates of Plan F | 1.40 | 1.28 | 12.5 |
| Solar and wind plants, capital and maintenance | 78.2 (no maintenance) | 95.6 | 880 |
| Campus standby supply, distribution and losses | 172.2 | 151.2 | 1,189 (883 to 2,599) |
| Shared grid measures, needed with or without the project | 47.0 | 163.7 | 789 |

The shared measures are voltage support (47.0), ratings that keep every branch below 95 % after an outage (20.3) and
primary reserve (96.4). They are the same with and without the project, so they are listed and not charged to it.

- **Battery.** Not recommended for its savings: the full 200 MW and 800 MWh add 22.8 million USD per year. It pays only
  if its cost falls by about 60 %, and then with one hour of storage.
- **Solar and wind.** They save 43.2 million USD per year of fuel. Their capital would have to fall to about 360 USD/kW
  to break even on fuel alone, against 1,100 USD/kW assumed.
- **Site.** Abilene leads the second site by 0.52 million USD per year in the weather year of the design, less than the
  proven accuracy of the solver, and by 11.0 to 12.5 million in the five years 2020 to 2024.
- **Line limits.** The preferred site depends on them. See [sensitivity.csv](sensitivity.csv) for 21 changed assumptions.

`status` in [costs.csv](costs.csv) separates calculated values, unit cost estimates, published averages and assumptions.
No cost was checked against a quotation. Land, taxes, tax credits, power contracts, market revenue, generator start-ups,
stabilizer retrofits, campus buildings, IT equipment and construction financing are left out.

Reproduce with `python -m gridstudy.run_all --only economics`.
