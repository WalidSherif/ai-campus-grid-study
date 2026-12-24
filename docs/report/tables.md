# Generated tables

Written by `python -m gridstudy.reporting.report` from results/. Do not edit by hand.

## Annual change from the no-project case (USD millions)

| Plan   | Campus           | Renewables       |   Battery MW |   Uprates |     Fuel |   Wires |   Penalty |   Battery |   Objective |
|:-------|:-----------------|:-----------------|-------------:|----------:|---------:|--------:|----------:|----------:|------------:|
| A      | 7095 WADSWORTH 0 | —                |            0 |         2 | 43.62    | 0.47784 |         0 |     0     |     44.098  |
| B      | 7095 WADSWORTH 0 | 3088 ABILENE 1 0 |            0 |         2 |  0.88739 | 0.5088  |         0 |     0     |      1.3962 |
| C      | 7095 WADSWORTH 0 | 3088 ABILENE 1 0 |          200 |         2 |  0.88739 | 0.5088  |         0 |    27.421 |     28.817  |
| F      | 7095 WADSWORTH 0 | 3088 ABILENE 1 0 |            0 |         2 |  0.88739 | 0.5088  |         0 |     0     |      1.3962 |

The table shows the lowest objective per optimized configuration. Renewable capital is priced separately. The overload penalty is a modeling weight. D and E are discussed in the report.

## Incremental AC validation

| Plan   | Snapshot                  | Screen   |   New N-0 |   Material N-1 |   Existing N-1 |   Marginal N-1 |   Islanding |   Unsolved |   New unsolved |
|:-------|:--------------------------|:---------|----------:|---------------:|---------------:|---------------:|------------:|-----------:|---------------:|
| F      | system peak               | pass     |         0 |              0 |           6610 |              0 |         450 |          1 |              0 |
| F      | evening peak              | FAIL     |         1 |              0 |           3733 |           2740 |         450 |          2 |              0 |
| F      | high renewables, low load | pass     |         0 |              0 |             22 |              0 |         450 |          0 |              0 |
| F      | lightest load             | pass     |         0 |              0 |             12 |              0 |         450 |          0 |              0 |
| C      | system peak               | pass     |         0 |              0 |           6610 |              0 |         450 |          1 |              0 |
| C      | evening peak              | FAIL     |         1 |              0 |           3733 |           2740 |         450 |          2 |              0 |
| C      | high renewables, low load | pass     |         0 |              0 |             22 |              0 |         450 |          0 |              0 |
| C      | lightest load             | pass     |         0 |              0 |             12 |              0 |         450 |          0 |              0 |
| A      | system peak               | pass     |         0 |              0 |           6764 |              0 |         450 |          1 |              0 |
| A      | evening peak              | pass     |         0 |              0 |           3721 |              3 |         450 |          2 |              0 |
| A      | high renewables, low load | pass     |         0 |              0 |             27 |              0 |         450 |          0 |              0 |
| A      | lightest load             | pass     |         0 |              0 |             11 |              0 |         450 |          0 |              0 |

The screen compares each plan with the no-project dispatch. Islanding and non-convergence are separate outcomes. See [the full summary](../../results/validate/summary.csv) for voltages, loading and capacitor operations.

## Resource sensitivity at Abilene and Paris 2

| re_name          | equal_resource   |   re_gwh |   n_upgrades |   gap_usd |   above_cheapest_musd | separated   |
|:-----------------|:-----------------|---------:|-------------:|----------:|----------------------:|:------------|
| 3088 ABILENE 1 0 | False            |   2349   |            2 |    628.83 |               0       | False       |
| 2021 PARIS 2 0   | False            |   2315.3 |            1 |   3936    |               0.45735 | True        |
| 3088 ABILENE 1 0 | True             |   2258.6 |            2 |      0    |               0.14775 | True        |
| 2021 PARIS 2 0   | True             |   2258.6 |            1 |      0    |               0       | False       |

## Weather sensitivity, 24 weighted blocks per year

|   Year |   Abilene GWh |   Paris 2 GWh |   Paris 2 minus Abilene, USD millions |
|-------:|--------------:|--------------:|--------------------------------------:|
|   2020 |        1795.6 |        1098.2 |                                12.371 |
|   2021 |        1748   |        1093.5 |                                11.558 |
|   2022 |        1825.4 |        1197.4 |                                11.076 |
|   2023 |        1769.5 |        1124.2 |                                11.438 |
|   2024 |        1747   |        1134.2 |                                10.861 |

[ERA5 data and conversion assumptions](../../data/weather/README.md). Site profiles vary independently of the AC screens below.

## Light-load remedy, absolute main-grid screen

| block                     | case      |   starts |   reserve_mw |    vmin |   vmax |   n0 |   n1 |   unsolved |   islanded | status   |
|:--------------------------|:----------|---------:|-------------:|--------:|-------:|-----:|-----:|-----------:|-----------:|:---------|
| high renewables, low load | reference |        9 |       2839.7 | 0.95688 | 1.0437 |    0 |    0 |          0 |        450 | pass     |
| high renewables, low load | F         |        9 |       2792.9 | 0.95627 | 1.0438 |    0 |    0 |          0 |        450 | pass     |
| lightest load             | reference |       10 |       2574.2 | 0.97093 | 1.0486 |    0 |    0 |          0 |        450 | pass     |
| lightest load             | F         |       10 |       2577.4 | 0.96954 | 1.0483 |    0 |    0 |          0 |        450 | pass     |

Voltage minima and maxima describe intact transmission buses. [Outage records](../../results/voltage_support/outages.csv) include separated load and shunt switching.

## Peak cases with additional support

| block        | case      |   starts |   pmin_shortfall_mw |   reserve_mw |    vmin |   vmax |   intact_max_loading_pct |   n0 |   n1 |   outages |   unsolved |   slack_limit_cases |   islanded |   isolated_load_cases |   max_isolated_load_mw |   min_n1_pu |   max_n1_pu |   max_n1_loading_pct | status   |
|:-------------|:----------|---------:|--------------------:|-------------:|--------:|-------:|-------------------------:|-----:|-----:|----------:|-----------:|--------------------:|-----------:|----------------------:|-----------------------:|------------:|------------:|---------------------:|:---------|
| system peak  | reference |        0 |                   0 |       2679.5 | 0.97459 | 1.0425 |                   85.162 |    0 |    0 |      3206 |          0 |                   0 |        450 |                     5 |                 43.303 |     0.90419 |      1.092  |               99.798 | pass     |
| system peak  | F         |        0 |                   0 |       3068.1 | 0.97463 | 1.0425 |                   85.162 |    0 |    0 |      3206 |          0 |                   0 |        450 |                     5 |                 43.303 |     0.90647 |      1.0925 |               99.772 | pass     |
| evening peak | reference |        2 |                   0 |       3013.8 | 0.97518 | 1.0434 |                   85.162 |    0 |    0 |      3206 |          0 |                   0 |        450 |                     5 |                 40.678 |     0.92202 |      1.0925 |               99.994 | pass     |
| evening peak | F         |        1 |                   0 |       2837.3 | 0.97491 | 1.043  |                   85.162 |    0 |    0 |      3206 |          0 |                   0 |        450 |                     5 |                 40.678 |     0.92009 |      1.0931 |               99.663 | pass     |

## Abilene dip response at matched fault level and X/R

|   bus |   outage |   fault_mva |   base_mw |    scr |     xr | priority   |   step_us |   v_min_dip |   v_max_dip | recovers   |   t_p95 |
|------:|---------:|------------:|----------:|-------:|-------:|:-----------|----------:|------------:|------------:|:-----------|--------:|
|  3088 |      442 |      4524.3 |       800 | 5.6554 | 9.7846 | Q          |        50 |    0.21541  |     0.99815 | True       |  0.0148 |
|  3088 |      442 |      4524.3 |      1000 | 4.5243 | 9.7846 | Q          |        50 |    0.22658  |     0.99854 | True       |  0.0146 |
|  3088 |      442 |      4524.3 |       800 | 5.6554 | 9.7846 | Q          |        25 |    0.2154   |     0.99908 | True       |  0.0148 |
|  3088 |      442 |      4524.3 |      1000 | 4.5243 | 9.7846 | Q          |        25 |    0.22648  |     0.99927 | True       |  0.0146 |
|  3088 |      442 |      4524.3 |       800 | 5.6554 | 9.7846 | P          |        50 |    0.16593  |     0.99815 | True       |  0.009  |
|  3088 |      442 |      4524.3 |      1000 | 4.5243 | 9.7846 | P          |        50 |    0.026546 |     0.99854 | False      |  —      |
|  3088 |      442 |      4524.3 |       800 | 5.6554 | 9.7846 | P          |        25 |    0.16593  |     0.99908 | True       |  0.009  |
|  3088 |      442 |      4524.3 |      1000 | 4.5243 | 9.7846 | P          |        25 |    0.026546 |     0.99927 | False      |  —      |

## Additional Caldwell–Somerville capacity

| block                     | case      |   outage | outage_label                                                           |   before_pct |   after_pct |
|:--------------------------|:----------|---------:|:-----------------------------------------------------------------------|-------------:|------------:|
| high renewables, low load | reference |     1775 | Line 6063 BRENHAM 1 - 6192 CALDWELL 0 (230/230 kV, 647 MVA)            |       97.878 |      84.923 |
| high renewables, low load | reference |     1920 | Line 6239 ELMENDORF 0 - 6141 SAN ANTONIO 1 0 (500/500 kV, 2400 MVA)    |       95.843 |      95.843 |
| high renewables, low load | reference |     1959 | Line 6161 SEGUIN 1 0 - 7018 NURSERY 0 (500/500 kV, 3146 MVA)           |       97.946 |      97.946 |
| high renewables, low load | reference |     2299 | Line 7058 POINT COMFORT 2 0 - 7042 VICTORIA 2 0 (500/500 kV, 2295 MVA) |       98.839 |      98.839 |
| high renewables, low load | reference |     2354 | Line 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 (500/500 kV, 3442 MVA)  |       97.272 |      97.272 |
| high renewables, low load | reference |     2979 | Line 7414 VICTORIA 1 0 - 7406 POINT COMFORT 1 0 (500/500 kV, 2295 MVA) |       97.182 |      97.182 |
| high renewables, low load | F         |     1773 | Line 7199 CYPRESS 1 0 - 6062 BRENHAM 0 (500/500 kV, 3030 MVA)          |       98.365 |      98.365 |
| high renewables, low load | F         |     1775 | Line 6063 BRENHAM 1 - 6192 CALDWELL 0 (230/230 kV, 647 MVA)            |       99.984 |      84.699 |
| high renewables, low load | F         |     1959 | Line 6161 SEGUIN 1 0 - 7018 NURSERY 0 (500/500 kV, 3146 MVA)           |       95.912 |      95.912 |
| high renewables, low load | F         |     2299 | Line 7058 POINT COMFORT 2 0 - 7042 VICTORIA 2 0 (500/500 kV, 2295 MVA) |       95.621 |      95.621 |
| high renewables, low load | F         |     2354 | Line 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 (500/500 kV, 3442 MVA)  |       95.944 |      95.944 |
| lightest load             | reference |     2354 | Line 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 (500/500 kV, 3442 MVA)  |       98.05  |      98.05  |
| lightest load             | F         |     2354 | Line 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 (500/500 kV, 3442 MVA)  |       96.063 |      96.063 |

## Reoptimized dispatch, peak trip

| block       | project   | measure        | event             | detail                | finished   |   t_end |   f_nadir |   t_nadir |   f_end |   v_swing_last_5s |   seconds |
|:------------|:----------|:---------------|:------------------|:----------------------|:-----------|--------:|----------:|----------:|--------:|------------------:|----------:|
| system peak | True      | as planned     | largest unit trip | 7422 ALVIN 0, 1506 MW | True       |      60 |    58.11  |    58.769 |  58.116 |         0.0042041 |      1669 |
| system peak | True      | reserve spread | largest unit trip | 7422 ALVIN 0, 1506 MW | True       |      60 |    58.222 |    58.998 |  58.228 |         0.0043421 |      1659 |
| system peak | False     | as planned     | largest unit trip | 7422 ALVIN 0, 1507 MW | True       |      60 |    58.547 |    29.534 |  58.658 |         0.0043574 |      1622 |

## Reoptimized dispatch, increased thermal headroom

| block       | project   | measure                   | event             | detail                | finished   |   t_end |   f_nadir |   t_nadir |   f_end |   v_swing_last_5s |   seconds |
|:------------|:----------|:--------------------------|:------------------|:----------------------|:-----------|--------:|----------:|----------:|--------:|------------------:|----------:|
| system peak | True      | reserve spread and raised | largest unit trip | 7422 ALVIN 0, 1508 MW | True       |      60 |     59.69 |    5.7668 |  59.861 |         0.0019921 |       570 |

## Reoptimized dispatch, 40 s square-wave runs

| block       | stabilizers       |    hz | shape   |   swing_mw | finished   |   t_end |   amp_mhz | at                     |   tie_amp_mw |   tie_mw |   v_pp_pct |   seconds |
|:------------|:------------------|------:|:--------|-----------:|:-----------|--------:|----------:|:-----------------------|-------------:|---------:|-----------:|----------:|
| system peak | none              | 0.578 | square  |        150 | True       |      40 |   90.128  | 1073 ODESSA 1 2        |       517.63 |   4915.5 |    2.029   |       307 |
| system peak | 200 MVA and above | 0.578 | square  |        150 | True       |      40 |    6.6878 | 7063 POINT COMFORT 2 5 |        57.83 |   4915.5 |    0.31344 |       503 |

## Reoptimized dispatch, oscillatory damping

| block                     | project   | stabilizers       |   units |   min_damping_pct |   at_hz |   modes_below_5pct |   slowest_hz |   slowest_damping_pct |
|:--------------------------|:----------|:------------------|--------:|------------------:|--------:|-------------------:|-------------:|----------------------:|
| system peak               | True      | none              |       0 |            1.0751 | 0.57794 |                  5 |      0.1053  |                61.451 |
| system peak               | True      | 200 MVA and above |     173 |            7.959  | 1.356   |                  0 |      0.10299 |                52.409 |
| high renewables, low load | True      | none              |       0 |            3.8531 | 0.53646 |                  2 |      0.10417 |                71.151 |
| high renewables, low load | True      | 200 MVA and above |     173 |            7.3628 | 1.3663  |                  0 |      0.10025 |                56.337 |

## Main transformer loading including losses

| layout                         | main_out   |   A1_mw |   A2_mw |   B1_mw |   B2_mw |   A1_mva |   A2_mva |   B1_mva |   B2_mva |   poi_mw |   demand_pct |   main_pct |   mid_pct |   feeder_pct |   poi_pu |   min_pu |   max_pu |   min_tap |   max_tap | status   |
|:-------------------------------|:-----------|--------:|--------:|--------:|--------:|---------:|---------:|---------:|---------:|---------:|-------------:|-----------:|----------:|-------------:|---------:|---------:|---------:|----------:|----------:|:---------|
| paired                         | none       |      75 |      75 |      75 |      75 |   82.612 |   82.612 |   82.612 |   82.612 |   301.42 |       65.789 |     68.843 |    44.469 |       39.697 |   1.0037 |   1.0037 |   1.0372 |    1.0477 |    1.0477 | pass     |
| paired                         | A1         |       0 |      75 |     150 |      75 |    0     |   82.612 |  174.17  |   82.612 |   302.04 |      131.58  |    145.14  |    90.069 |       80.505 |   1.0017 |   1.0017 |   1.0372 |    1.0497 |    1.0913 | FAIL     |
| paired                         | A2         |      75 |       0 |      75 |     150 |   82.612 |    0     |   82.612 |  174.17  |   302.04 |      131.58  |    145.14  |    90.069 |       80.505 |   1.0017 |   1.0017 |   1.0372 |    1.0497 |    1.0913 | FAIL     |
| paired                         | B1         |     150 |      75 |       0 |      75 |  174.17  |   82.612 |    0     |   82.612 |   302.04 |      131.58  |    145.14  |    90.069 |       80.505 |   1.0017 |   1.0017 |   1.0372 |    1.0497 |    1.0913 | FAIL     |
| paired                         | B2         |      75 |     150 |      75 |       0 |   82.612 |  174.17  |   82.612 |    0     |   302.04 |      131.58  |    145.14  |    90.069 |       80.505 |   1.0017 |   1.0017 |   1.0372 |    1.0497 |    1.0913 | FAIL     |
| cross-fed, local transfer only | none       |      75 |      75 |      75 |      75 |   82.612 |   82.612 |   82.612 |   82.612 |   301.42 |       65.789 |     68.843 |    44.469 |       39.697 |   1.0037 |   1.0037 |   1.0372 |    1.0477 |    1.0477 | pass     |
| cross-fed, local transfer only | A1         |       0 |      75 |     125 |     100 |    0     |   82.612 |  142.83  |  112.32  |   301.97 |      109.65  |    119.02  |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0494 |    1.0766 | FAIL     |
| cross-fed, local transfer only | A2         |      75 |       0 |     100 |     125 |   82.612 |    0     |  112.32  |  142.83  |   301.97 |      109.65  |    119.02  |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0494 |    1.0766 | FAIL     |
| cross-fed, local transfer only | B1         |     125 |     100 |       0 |      75 |  142.83  |  112.32  |    0     |   82.612 |   301.97 |      109.65  |    119.02  |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0494 |    1.0766 | FAIL     |
| cross-fed, local transfer only | B2         |     100 |     125 |      75 |       0 |  112.32  |  142.83  |   82.612 |    0     |   301.97 |      109.65  |    119.02  |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0494 |    1.0766 | FAIL     |
| cross-fed, coordinated         | none       |      75 |      75 |      75 |      75 |   82.612 |   82.612 |   82.612 |   82.612 |   301.42 |       65.789 |     68.843 |    44.469 |       39.697 |   1.0037 |   1.0037 |   1.0372 |    1.0477 |    1.0477 | pass     |
| cross-fed, coordinated         | A1         |       0 |     100 |     100 |     100 |    0     |  112.32  |  113.3   |  112.32  |   302.03 |       87.719 |     94.418 |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0628 |    1.0646 | pass     |
| cross-fed, coordinated         | A2         |     100 |       0 |     100 |     100 |  112.32  |    0     |  112.32  |  113.3   |   302.03 |       87.719 |     94.418 |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0628 |    1.0646 | pass     |
| cross-fed, coordinated         | B1         |     100 |     100 |       0 |     100 |  113.3   |  112.32  |    0     |  112.32  |   302.03 |       87.719 |     94.418 |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0628 |    1.0646 | pass     |
| cross-fed, coordinated         | B2         |     100 |     100 |     100 |       0 |  112.32  |  113.3   |  112.32  |    0     |   302.03 |       87.719 |     94.418 |    90.069 |       80.505 |   1.002  |   1.002  |   1.0372 |    1.0628 |    1.0646 | pass     |

## Voltage margin

| case            | block                     | contingency                                         |   v_poi |   margin_mw | limit                  |
|:----------------|:--------------------------|:----------------------------------------------------|--------:|------------:|:-----------------------|
| without project | system peak               | intact grid                                         | 1.0075  |      5171.9 | power flow limit       |
| without project | system peak               | outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 | 0.96694 |      4367.2 | power flow limit       |
| plan F          | system peak               | intact grid                                         | 1.0039  |      5218.8 | power flow limit       |
| plan F          | system peak               | outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 | 0.9678  |      4226.6 | power flow limit       |
| without project | high renewables, low load | intact grid                                         | 1.0059  |      6000   | search ceiling reached |
| without project | high renewables, low load | outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 | 0.96375 |      4609.4 | power flow limit       |
| plan F          | high renewables, low load | intact grid                                         | 1.0027  |      6000   | search ceiling reached |
| plan F          | high renewables, low load | outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0 | 0.96552 |      4304.7 | power flow limit       |

## Eigenvalues

| block                     | mode        | solved   |   states |   unstable_modes |   max_real |   min_damping_pct |   modes_below_5pct |   modes_below_3pct |
|:--------------------------|:------------|:---------|---------:|-----------------:|-----------:|------------------:|-------------------:|-------------------:|
| system peak               | grid alone  | True     |     3586 |                0 | 6.1858e-15 |            1.0979 |                 10 |                  8 |
| system peak               | no battery  | True     |     3596 |                0 | 0          |            1.0751 |                 10 |                  6 |
| system peak               | GFL battery | True     |     3606 |                0 | 6.4568e-14 |            1.0751 |                 10 |                  6 |
| system peak               | GFM battery | True     |     3609 |                0 | 5.9001e-08 |            1.8029 |                 10 |                  6 |
| high renewables, low load | grid alone  | True     |     3586 |                0 | 1.5387e-14 |            3.9457 |                  4 |                  0 |
| high renewables, low load | no battery  | True     |     3596 |                0 | 0          |            3.8531 |                  4 |                  0 |
| high renewables, low load | GFL battery | True     |     3606 |                0 | 1.893e-15  |            3.8531 |                  4 |                  0 |
| high renewables, low load | GFM battery | True     |     3609 |                0 | 4.8962e-08 |            4.3667 |                  4 |                  0 |

## EMT weak-grid limit

| control   |   pll_hz |   xr |   min_stable_scr |   tested_down_to |
|:----------|---------:|-----:|-----------------:|-----------------:|
| GFL       |        5 |    5 |             2.5  |              1.1 |
| GFL       |       10 |    5 |             2.6  |              1.1 |
| GFL       |       20 |    5 |             2.85 |              1.1 |
| GFM       |        0 |    5 |             1.1  |              1.1 |
| GFL       |        5 |   10 |             2.6  |              1.1 |
| GFL       |       10 |   10 |             2.7  |              1.1 |
| GFL       |       20 |   10 |             2.9  |              1.1 |
| GFM       |        0 |   10 |             1.1  |              1.1 |
| GFL       |        5 |   20 |             2.6  |              1.1 |
| GFL       |       10 |   20 |             2.7  |              1.1 |
| GFL       |       20 |   20 |             2.95 |              1.1 |
| GFM       |        0 |   20 |             1.1  |              1.1 |

## Campus fault duty

| case                   | bus                      |    kv |   ik3_ka |   ik2_ka |      xr |   peak_ka |   breaker_ka |   duty_pct | status   |
|:-----------------------|:-------------------------|------:|---------:|---------:|--------:|----------:|-------------:|-----------:|:---------|
| maximum                | 34.5 kV campus bus       | 34.5  |   17.566 |   15.212 | 37.882  |    47.829 |         31.5 |     55.764 | pass     |
| maximum                | 34.5 kV block switchgear | 34.5  |   16.63  |   14.402 | 20.428  |    43.89  |         31.5 |     52.795 | pass     |
| maximum                | 13.8 kV block bus        | 13.8  |   21.362 |   18.5   | 25.714  |    57.162 |         40   |     53.406 | pass     |
| maximum                | 480 V switchboard        |  0.48 |   58.54  |   50.697 |  8.0671 |   140.38  |         85   |     68.871 | pass     |
| minimum                | 34.5 kV campus bus       | 34.5  |   15.149 |   13.119 | 35.85   |    41.162 |         31.5 |     48.091 | pass     |
| minimum                | 34.5 kV block switchgear | 34.5  |   14.381 |   12.455 | 20.295  |    37.938 |         31.5 |     45.655 | pass     |
| minimum                | 13.8 kV block bus        | 13.8  |   16.755 |   14.51  | 22.563  |    44.5   |         40   |     41.888 | pass     |
| minimum                | 480 V switchboard        |  0.48 |   52.137 |   45.152 |  8.1138 |   125.13  |         85   |     61.338 | pass     |
| standby, all sets      | 13.8 kV block bus        | 13.8  |   21.964 |   19.022 |  —      |     —     |         40   |     54.911 | pass     |
| standby, half the sets | 13.8 kV block bus        | 13.8  |   10.459 |    9.058 |  —      |     —     |         40   |     26.148 | pass     |

## Campus harmonics

| option                              | spectrum           |   cap_mvar |   detune |   thd_34kv_pct |   limit_34kv |   thd_hv_pct |   limit_hv |   tdd_hv_pct |   tdd_limit |   isc_over_il |   resonance_h | orders_over       |   worst_order |   worst_order_pct |   worst_order_limit | totals   | status   |
|:------------------------------------|:-------------------|-----------:|---------:|---------------:|-------------:|-------------:|-----------:|-------------:|------------:|--------------:|--------------:|:------------------|--------------:|------------------:|--------------------:|:---------|:---------|
| no capacitors                       | active front end   |          0 |     0    |         4.439  |            5 |       1.3115 |        1.5 |       3.3283 |         2.5 |        30.234 |         27.05 | 5 11 23 25 35 37  |            35 |           0.32778 |                0.15 | FAIL     | FAIL     |
| no capacitors                       | 12-pulse rectifier |          0 |     0    |        19.143  |            5 |       5.6559 |        1.5 |      10.638  |         2.5 |        30.234 |         27.05 | 11 13 23 25 35 37 |            23 |           4.0814  |                0.3  | FAIL     | FAIL     |
| 15 Mvar plain capacitor per section | active front end   |         15 |     0    |         7.0729 |            5 |       2.0897 |        1.5 |       9.5146 |         2.5 |        30.234 |          6.65 | 5 7               |             7 |           8.3707  |                2    | FAIL     | FAIL     |
| 15 Mvar plain capacitor per section | 12-pulse rectifier |         15 |     0    |         6.7918 |            5 |       2.0066 |        1.5 |       7.53   |         2.5 |        30.234 |          6.65 | 5 7 11 13         |            11 |           3.4231  |                1    | FAIL     | FAIL     |
| 15 Mvar detuned 7 % per section     | active front end   |         15 |     0.07 |         3.5943 |            5 |       1.0619 |        1.5 |       2.2352 |         2.5 |        30.234 |         30.9  | 23 25 35 37       |            35 |           0.41943 |                0.15 | pass     | FAIL     |
| 15 Mvar detuned 7 % per section     | 12-pulse rectifier |         15 |     0.07 |        14.789  |            5 |       4.3694 |        1.5 |       7.6998 |         2.5 |        30.234 |         30.9  | 11 13 23 25 35 37 |            23 |           2.8064  |                0.3  | FAIL     | FAIL     |

## Fixed-dispatch RMS events, 15 s runs

| block                     | mode        | event                  | outcome         |   t_end | nadir    |   rocof_hz_s |   v_campus_min |   max_angle_deg |
|:--------------------------|:------------|:-----------------------|:----------------|--------:|:---------|-------------:|---------------:|----------------:|
| system peak               | grid alone  | largest unit trip      | in step         |      15 | 58.86 Hz |  -0.12331    |        1.0006  |          59.731 |
| system peak               | grid alone  | fault at campus POI    | in step         |      15 | 59.86 Hz |   0.13741    |        0.78515 |         108.79  |
| system peak               | grid alone  | fault at renewable POI | in step         |      15 | 59.98 Hz |   0.022835   |        1.0025  |          61.424 |
| system peak               | no battery  | largest unit trip      | in step         |      15 | 58.86 Hz |  -0.1224     |        0.99873 |          60.838 |
| system peak               | no battery  | fault at campus POI    | in step         |      15 | 59.90 Hz |   0.14414    |        0.78483 |         102.46  |
| system peak               | no battery  | fault at renewable POI | in step         |      15 | 59.98 Hz |   0.020361   |        1.0011  |          62.269 |
| system peak               | no battery  | campus load rejection  | in step         |      15 | 60.00 Hz |   0.028499   |        1.0067  |          62.663 |
| system peak               | no battery  | renewable plant trip   | in step         |      15 | 59.79 Hz |  -0.02744    |        1.0023  |          61.216 |
| system peak               | GFL battery | largest unit trip      | in step         |      15 | 58.86 Hz |  -0.1224     |        0.99873 |          60.838 |
| system peak               | GFL battery | fault at campus POI    | in step         |      15 | 59.90 Hz |   0.14414    |        0.78484 |         102.46  |
| system peak               | GFL battery | fault at renewable POI | in step         |      15 | 59.98 Hz |   0.020589   |        1.0011  |          62.257 |
| system peak               | GFL battery | campus load rejection  | in step         |      15 | 60.00 Hz |   0.028499   |        1.0067  |          62.662 |
| system peak               | GFL battery | renewable plant trip   | in step         |      15 | 59.79 Hz |  -0.02679    |        1.0023  |          61.216 |
| system peak               | GFM battery | largest unit trip      | in step         |      15 | 58.95 Hz |  -0.12209    |        0.99899 |          60.838 |
| system peak               | GFM battery | fault at campus POI    | in step         |      15 | 59.91 Hz |   0.14382    |        0.78483 |         102.48  |
| system peak               | GFM battery | fault at renewable POI | in step         |      15 | 59.98 Hz |   0.011507   |        1.0016  |          62.226 |
| system peak               | GFM battery | campus load rejection  | in step         |      15 | 60.00 Hz |   0.02839    |        1.0068  |          62.611 |
| system peak               | GFM battery | renewable plant trip   | in step         |      15 | 59.81 Hz |  -0.025221   |        1.0025  |          61.216 |
| high renewables, low load | grid alone  | largest unit trip      | in step         |      15 | 59.60 Hz |  -0.12564    |        1.0021  |          63.984 |
| high renewables, low load | grid alone  | fault at campus POI    | in step         |      15 | 59.97 Hz |   0.052057   |        0.79317 |         126.12  |
| high renewables, low load | grid alone  | fault at renewable POI | in step         |      15 | 59.99 Hz |   0.0068791  |        1.0051  |          62.895 |
| high renewables, low load | no battery  | largest unit trip      | in step         |      15 | 59.60 Hz |  -0.1259     |        1.0005  |          62.541 |
| high renewables, low load | no battery  | fault at campus POI    | in step         |      15 | 59.98 Hz |   0.060494   |        0.79632 |         121.64  |
| high renewables, low load | no battery  | fault at renewable POI | in step (retry) |      15 | 59.99 Hz |  -0.00063438 |        1.0042  |          60.964 |
| high renewables, low load | no battery  | campus load rejection  | in step         |      15 | 60.00 Hz |   0.024898   |        1.0064  |          63.178 |
| high renewables, low load | no battery  | renewable plant trip   | in step         |      15 | 59.85 Hz |  -0.053311   |        0.99889 |          63.581 |
| high renewables, low load | GFL battery | largest unit trip      | in step         |      15 | 59.60 Hz |  -0.1259     |        1.0005  |          62.541 |
| high renewables, low load | GFL battery | fault at campus POI    | in step         |      15 | 59.98 Hz |   0.060495   |        0.79632 |         121.64  |
| high renewables, low load | GFL battery | fault at renewable POI | in step (retry) |      15 | 59.99 Hz |  -0.00077041 |        1.0043  |          60.954 |
| high renewables, low load | GFL battery | campus load rejection  | in step         |      15 | 60.00 Hz |   0.024898   |        1.0064  |          63.179 |
| high renewables, low load | GFL battery | renewable plant trip   | in step         |      15 | 59.85 Hz |  -0.052895   |        0.99894 |          63.561 |
| high renewables, low load | GFM battery | largest unit trip      | in step         |      15 | 59.62 Hz |  -0.12565    |        1.0008  |          62.393 |
| high renewables, low load | GFM battery | fault at campus POI    | in step         |      15 | 59.98 Hz |   0.060661   |        0.79632 |         121.64  |
| high renewables, low load | GFM battery | fault at renewable POI | in step (retry) |      15 | 59.99 Hz |  -0.0056473  |        1.0039  |          61.102 |
| high renewables, low load | GFM battery | campus load rejection  | in step         |      15 | 60.00 Hz |   0.024831   |        1.0064  |          63.181 |
| high renewables, low load | GFM battery | renewable plant trip   | in step         |      15 | 59.86 Hz |  -0.050439   |        0.99919 |          63.447 |

Retries used a fault reactance of 0.005 pu after the original fault failed to solve.

## Fixed-dispatch RMS events, 60 s extensions

| block       | mode        | event                | outcome   |   t_end | nadir    |   rocof_hz_s |   v_campus_min |   max_angle_deg |
|:------------|:------------|:---------------------|:----------|--------:|:---------|-------------:|---------------:|----------------:|
| system peak | grid alone  | largest unit trip    | in step   |      60 | 58.60 Hz |    -0.12331  |        1.0006  |          59.731 |
| system peak | no battery  | largest unit trip    | in step   |      60 | 58.57 Hz |    -0.1224   |        0.99873 |          60.838 |
| system peak | GFL battery | largest unit trip    | in step   |      60 | 58.57 Hz |    -0.1224   |        0.99873 |          60.838 |
| system peak | GFM battery | largest unit trip    | in step   |      60 | 58.78 Hz |    -0.12209  |        0.99899 |          60.838 |
| system peak | no battery  | renewable plant trip | in step   |      60 | 59.78 Hz |    -0.02744  |        1.0023  |          61.216 |
| system peak | GFM battery | renewable plant trip | in step   |      60 | 59.81 Hz |    -0.025221 |        1.0025  |          61.216 |

## Follow-up to the high-renewable grid-forming fault

| run                   |   xf_pu |   setpoint | admissible   | finished   |   t_end |   f_nadir |   v_bess_terminal_peak |
|:----------------------|--------:|-----------:|:-------------|:-----------|--------:|----------:|-----------------------:|
| original              |  0.0001 |     1.0306 | False        | False      |  1.0001 |     —     |                 1.0306 |
| retry                 |  0.005  |     1.0306 | True         | True       | 15      |    59.994 |                 1.4743 |
| retry_fine            |  0.005  |     1.0306 | True         | True       | 15      |    59.994 |                 1.4746 |
| setpoint              |  0.0001 |     1.05   | False        | False      | 15      |     —     |                 1.4395 |
| setpoint_fine         |  0.0001 |     1.05   | False        | False      | 15      |     —     |                 1.44   |
| setpoint_refined      |  0.0001 |     1.05   | False        | False      | 15      |     —     |                 1.4395 |
| setpoint_refined_fine |  0.0001 |     1.05   | False        | False      | 15      |     —     |                 1.44   |
| coordinated           |  0.0001 |     1.05   | True         | True       | 15      |    59.991 |                 1.4399 |
| coordinated_fine      |  0.0001 |     1.05   | True         | True       | 15      |    59.991 |                 1.4401 |

A numerical endpoint on a rejected voltage trajectory cannot establish stability. The [run notes](../../results/rms_recovery/README.md) describe each change.

## Nine-bus fault duration by machine model

| Representation     |   Last stable, ms |   First unstable, ms |
|:-------------------|------------------:|---------------------:|
| andes_original     |              53.3 |                 63.3 |
| andes_fixed_power  |              63.3 |                 73.3 |
| andes_leakage_flux |              83.3 |                103.3 |
| andes_winding      |              83.3 |                103.3 |
| psse               |              63.3 |                 73.3 |
| powerfactory       |              83.3 |                103.3 |

## Traceability matrix

| region   | case_id              | requirement                                                                                                       | result                                                                                                                                   | status                     |
|:---------|:---------------------|:------------------------------------------------------------------------------------------------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------|:---------------------------|
| US       | BASE-0               | Base case matches published solution; investigate dV > 0.005 pu                                                   | max dV 6.6e-05 pu vs MATPOWER; pandapower 1.3e-06 pu                                                                                     | pass                       |
| US       | PF-LF-1              | Commercial-tool load flow agrees with project engine                                                              | PowerFactory 15.1, 2000 buses: max dV 2.2e-05 pu, max dAngle 1.7e-04 deg                                                                 | pass                       |
| US       | PF-RMS-1             | Nine-bus RMS traces meet comparison tolerances                                                                    | Fault duration at the stability limit. PowerFactory 83.3-103.3 ms, ANDES 53.3-63.3 ms. 14/14 trace checks failed                         | fail                       |
| US       | PSSE-RMS-1           | Third tool on the same benchmark                                                                                  | PSS/E fault duration at the stability limit 63.3-73.3 ms                                                                                 | reported                   |
| US       | PF-PLANF             | Sampled outages solve in both programs                                                                            | PowerFactory, 4 snapshots. Max dV 2.2e-05 pu. 240/240 solve in PowerFactory. Max loading difference 0.00061 points                       | pass                       |
| US       | PF-SC-2000           | Compare fault impedance and ground current                                                                        | PowerFactory Z1 at 2,000 buses, max 0.002 %. Ground current at 1,551 buses, 0.16 % median, 5.2 % worst                                   | reported                   |
| US       | PSSE-GRID            | Independent load flow and N-1 in PSS/E                                                                            | 28-bus equivalent: max dV 1.3e-07 pu; 29/30 sampled outages solve                                                                        | reported                   |
| US       | PSSE-SC              | Campus faults in a third tool                                                                                     | -2.4 to +0.9 % against PowerFactory                                                                                                      | reported                   |
| US       | ETAP-LF              | Campus load flow in ETAP                                                                                          | 31 buses, max difference 0.00001 points. Lowest voltage 95.01 % with nominal taps                                                        | reported                   |
| US       | ETAP-SC              | Campus faults in ETAP, two standards                                                                              | Max difference 3.0e-05 % (IEC), 3.2e-05 % (ANSI)                                                                                         | reported                   |
| US       | ETAP-AF              | Incident energy at main-breaker clearing                                                                          | 480 V 16.8, 13.8 kV 10.7 cal/cm2 (2002 edition 18.0, 12.5)                                                                               | reported (screening)       |
| US       | PF-HARM              | Same harmonic verdict in both programs                                                                            | PowerFactory: 6/6 verdicts identical, 6/6 on the totals alone; max TDD difference 0.69 points                                            | pass                       |
| US       | MAT-EMT              | Three-phase converter model with sampled control                                                                  | MATLAB GFL limit SCR 2.65-3.15, 32/32 dip and single-phase fault runs recover                                                            | reported                   |
| US       | PSCAD-EMT            | Third EMT model, in PSCAD: three-phase, sampled control, switching                                                | PSCAD: GFL limit SCR 2.70-3.20, within 0.05 of MATLAB; 32/32 fault runs recover                                                          | reported                   |
| US       | VAL-F-N0             | No new N-0 violation at 0.95-1.05 pu and rated loading                                                            | 1 new violation in 4 snapshots                                                                                                           | fail                       |
| US       | VAL-F-N1             | No material project N-1 violation or new non-convergence                                                          | 0 material, 2740 marginal, 0 new unsolved. Up to 6,610 pre-existing per snapshot                                                         | pass                       |
| US       | VAL-C-N0             | No new N-0 violation at 0.95-1.05 pu and rated loading                                                            | 1 new violation in 4 snapshots                                                                                                           | fail                       |
| US       | VAL-C-N1             | No material project N-1 violation or new non-convergence                                                          | 0 material, 2740 marginal, 0 new unsolved. Up to 6,610 pre-existing per snapshot                                                         | pass                       |
| US       | VAL-A-N0             | No new N-0 violation at 0.95-1.05 pu and rated loading                                                            | 0 new violations in 4 snapshots                                                                                                          | pass                       |
| US       | VAL-A-N1             | No material project N-1 violation or new non-convergence                                                          | 0 material, 3 marginal, 0 new unsolved. Up to 6,764 pre-existing per snapshot                                                            | pass                       |
| US       | VAL-F-OFF            | Plan F with idle generators offline                                                                               | 3 of 4 snapshots fail with idle units offline                                                                                            | fail                       |
| US       | PV-syst-intact       | Report the P-V convergence margin                                                                                 | Initial POI voltage 1.004 pu. Last solution at +5219 MW (intact grid, system peak)                                                       | reported                   |
| US       | PV-syst-outage       | Report the P-V convergence margin                                                                                 | Initial POI voltage 0.968 pu. Last solution at +4227 MW (outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0, system peak)               | reported                   |
| US       | PV-high-intact       | Report the P-V convergence margin                                                                                 | Initial POI voltage 1.003 pu. Last solution at +6000 MW (search ceiling) (intact grid, high renewables, low load)                        | reported                   |
| US       | PV-high-outage       | Report the P-V convergence margin                                                                                 | Initial POI voltage 0.966 pu. Last solution at +4305 MW (outage of 7058 POINT COMFORT 2 0 - 7095 WADSWORTH 0, high renewables, low load) | reported                   |
| US       | EIG-peak-grid        | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 1.1 % (grid alone, system peak)                                                                              | below screening value      |
| US       | EIG-peak-none        | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 1.1 % (no battery, system peak)                                                                              | below screening value      |
| US       | EIG-peak-GFL         | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 1.1 % (GFL battery, system peak)                                                                             | below screening value      |
| US       | EIG-peak-GFM         | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 1.8 % (GFM battery, system peak)                                                                             | below screening value      |
| US       | EIG-highRE-grid      | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 3.9 % (grid alone, high renewables, low load)                                                                | below screening value      |
| US       | EIG-highRE-none      | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 3.9 % (no battery, high renewables, low load)                                                                | below screening value      |
| US       | EIG-highRE-GFL       | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 3.9 % (GFL battery, high renewables, low load)                                                               | below screening value      |
| US       | EIG-highRE-GFM       | No unstable mode; damping at least 5 % (screening value)                                                          | 0 unstable, minimum damping 4.4 % (GFM battery, high renewables, low load)                                                               | below screening value      |
| US       | RMS-highRE-GFL       | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 59.60 Hz, fault retried at 0.005 pu reactance                                               | modified fault             |
| US       | RMS-highRE-GFM       | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 59.62 Hz, fault retried at 0.005 pu reactance                                               | modified fault             |
| US       | RMS-highRE-grid      | Synchronism and 59.3 Hz frequency screen                                                                          | 3/3 design events completed in step, minimum 59.60 Hz                                                                                    | pass                       |
| US       | RMS-highRE-none      | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 59.60 Hz, fault retried at 0.005 pu reactance                                               | modified fault             |
| US       | RMS-peak-GFL         | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 58.57 Hz                                                                                    | low frequency              |
| US       | RMS-peak-GFM         | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 58.78 Hz, fault at the renewable site repeated with half the time step                      | low frequency              |
| US       | RMS-peak-grid        | Synchronism and 59.3 Hz frequency screen                                                                          | 3/3 design events completed in step, minimum 58.60 Hz                                                                                    | low frequency              |
| US       | RMS-peak-none        | Synchronism and 59.3 Hz frequency screen                                                                          | 5/5 design events completed in step, minimum 58.57 Hz                                                                                    | low frequency              |
| US       | PSS-highRE-none      | Damping at least 5 % with stabilizers on units of 200 MVA and above                                               | minimum among sampled modes 7.4 % with 173 stabilizers (high renewables, low load)                                                       | pass                       |
| US       | PSS-peak-none        | Damping at least 5 % with stabilizers on units of 200 MVA and above                                               | minimum among sampled modes 7.8 % with 173 stabilizers (system peak)                                                                     | pass                       |
| US       | RES-SPREAD           | Lowest frequency above 59.3 Hz after losing the largest plant                                                     | lowest frequency 59.37 Hz at system peak (reserve spread, earlier dispatch)                                                              | pass                       |
| US       | RES-RAISED           | Lowest frequency above 59.3 Hz after losing the largest plant                                                     | lowest frequency 59.69 Hz at system peak (reserve spread and raised, earlier dispatch)                                                   | pass                       |
| US       | AI-SWING             | Aggregate tie-line gain at most one at sampled frequencies                                                        | peak linear gain 9.2 MW per MW without stabilizers, 0.9 with                                                                             | pass with stabilizers only |
| US       | AI-RIDE              | Campus transfer. Voltage <= 1.10 pu from 50 ms after final clearing                                               | Peak frequency 60.24 Hz, transmission voltage 1.08 pu                                                                                    | pass                       |
| US       | AI-AREA              | Area transfer. Voltage <= 1.10 pu from 50 ms after final clearing                                                 | Peak frequency 60.47 Hz, transmission voltage 1.11 pu                                                                                    | fail                       |
| US       | EMT-LVRT             | Recovery after a 0.3 pu, 150 ms source dip                                                                        | Recovery by SCR (runs recovered/total). GFL SCR 2 (0/6), 3 (3/6), 5 (6/6), 10 (6/6). GFM SCR 2 (6/6), 3 (6/6), 5 (6/6), 10 (6/6)         | mixed                      |
| US       | EMT-SCR              | POI SCR above the sampled GFL thresholds                                                                          | Bus 3088, N-1 SCR 4.52 on 1,000 MW base. GFL thresholds Python 2.95, MATLAB 3.15, PSCAD 3.20                                             | pass                       |
| US       | CAMP-SC              | Maximum fault current within breaker interrupting rating                                                          | worst duty 69 % (480 V switchboard)                                                                                                      | pass                       |
| US       | CAMP-SC-PF           | Independent check of campus fault currents                                                                        | PowerFactory +0.4 to +7.3 % against the Python model; worst duty 71 %                                                                    | pass                       |
| US       | CAMP-PROT            | Grade devices at selected currents with >= 0.30 s margin                                                          | Minimum at selected points 0.30 s                                                                                                        | screen only                |
| US       | CAMP-AF              | Report incident energy, clearing time and mode                                                                    | worst 18.8 cal/cm2 at 480 V switchboard (main short-time trip); 34.5 kV outside model range                                              | reported (screening)       |
| US       | CAMP-HARM            | Voltage THD, current TDD and every current order at the PCC within limits                                         | 0/6 options meet all limits; 1/6 meet THD and TDD, with orders 23 25 35 37 above their own limit                                         | fail                       |
| US       | CAMP-RED-4-to-make-3 | Maintain IT load for single failures with utility available                                                       | 1/7 single failures lose IT load (13.8 kV bus)                                                                                           | fail                       |
| US       | CAMP-RED-2N          | Maintain IT load for single failures with utility available                                                       | 0/7 single failures lose IT load                                                                                                         | pass                       |
| US       | CAMP-BACKUP          | Maintain IT load under a single failure during utility loss                                                       | 1/7 scenarios lose IT load                                                                                                               | fail                       |
| US       | CAMP-MAINT           | Maintain IT load under a failure during maintenance                                                               | 3/28 scenarios lose IT load                                                                                                              | fail                       |
| US       | OPT-ECON             | Compare annual objectives against the no-project case                                                             | 4 configurations, 30 site cases, 10 sensitivities. Includes penalties. Renewable capital priced separately                               | reported                   |
| US       | DIP-800              | Voltage dip recovery at 800 MW                                                                                    | SCR 5.66, X/R 9.78. Reactive priority 2/2, active priority 2/2                                                                           | pass                       |
| US       | DIP-1000             | Voltage dip recovery at 1,000 MW                                                                                  | SCR 4.52, X/R 9.78. Reactive priority 2/2, active priority 0/2                                                                           | mixed                      |
| US       | VAL-PEAK             | Test both peak snapshots after commitment and voltage support                                                     | 12,824 outages, 0 issues. Peak loading 99.994 %                                                                                          | pass                       |
| US       | MARGIN-PK            | Test extra thermal margin at both peaks                                                                           | 104 replays. 99.994 % to 98.789 % maximum for USD 81.54M                                                                                 | reported                   |
| US       | VAL-F-FIX            | Check two light-load snapshots on both grids after corrections                                                    | 12,824 outages, 0 violations or unsolved cases. 1,800 islanding outcomes                                                                 | pass                       |
| US       | VAL-A-FIX            | Test optional support at an existing low voltage, Plan A                                                          | Mabank 0.949801 to 0.960467 pu. 0 material in 3,206 outages                                                                              | pass                       |
| US       | VAL-F-EVE            | Restore evening voltage, Plan F                                                                                   | Sonora 0.949978 to 0.958074 pu. 0 material in 3,206 outages                                                                              | pass                       |
| US       | VAL-C-EVE            | Restore evening voltage, Plan C                                                                                   | Sonora 0.949978 to 0.958074 pu. 0 material in 3,206 outages                                                                              | pass                       |
| US       | CAMP-PAIR            | Original paired feeds, one main out                                                                               | 145.14 % maximum with losses. 0/4 pass                                                                                                   | fail                       |
| US       | CAMP-LOCAL           | Local transfer only, one main out                                                                                 | 119.02 % maximum with losses. 0/4 pass                                                                                                   | fail                       |
| US       | CAMP-MAIN            | Coordinated transfers, one main out                                                                               | 94.42 % maximum with losses. 4/4 pass                                                                                                    | pass                       |
| US       | CAMP-PATH            | Retain all six blocks after loss of a feeder                                                                      | 12 cases. Maximum main loading 93.60 %                                                                                                   | pass                       |
| US       | OPT-FLOWS            | Reprice dispatch with full DC flows                                                                               | 31 schedules. Largest difference USD 0.15633                                                                                             | pass                       |
| US       | REF-ISLAND           | Follow the main island after reference transformer loss                                                           | 12 cases. Maximum disconnected demand 0.0 MW                                                                                             | pass                       |
| US       | VAL-MARGIN           | Check loading margin at high renewable output                                                                     | 99.984 % to 98.84 % peak. USD 8.67M extra capital                                                                                        | reported                   |
| US       | TRIP-NEW             | Replay 60 s trip on revised dispatch                                                                              | Minima 58.11 Hz as dispatched and 58.22 Hz with spread reserve. At 60 s, 58.12 and 58.23 Hz respectively                                 | fail                       |
| US       | TRIP-PLUS            | Increase and redistribute responsive thermal headroom                                                             | Minimum 59.69 Hz over 60 s with increased headroom                                                                                       | pass                       |
| US       | AI-NEW               | Compare the same two cycles on revised dispatch                                                                   | 0.578 Hz. Tie amplitude 508 MW before and 57 MW after stabilizers                                                                        | reported                   |
| US       | CAMP-3PATH           | Serve the original outage cases with three independent trains                                                     | 0 of 42 cases fail. Worst pickup 50 s, UPS margin 250 s                                                                                  | pass                       |
| US       | CAMP-3OUT            | Add a blackout to the maintenance and fault pairs                                                                 | 6 of 28 cases lose IT load                                                                                                               | fail                       |
| US       | CAMP-BOUND           | Estimate one-train capacity for combined failures                                                                 | 57 sets per block. 0/28 extra cases lose load. Margin 1.3 MW                                                                             | reported                   |
| US       | SITE-SAME            | Hold resource profiles equal between sites                                                                        | Paris 2 minus Abilene, USD millions per year. Assumed +0.457, equal output -0.148                                                        | reported                   |
| US       | SITE-ERA5            | Compare two sites with ERA5 weather proxies                                                                       | Abilene objective below the Paris 2 lower bound in 5 of 5 years                                                                          | reported                   |
| US       | GFM-INIT             | Check the fault-on voltage solution at the original settings                                                      | At 0.0001 pu fault reactance, renewable terminal magnitude -0.003105 pu                                                                  | inconclusive               |
| US       | GFM-RETRY            | Repeat the 0.005 pu fault                                                                                         | Reached 15.0 s. Battery terminal peak 1.475 pu                                                                                           | pass                       |
| US       | GFM-VREF             | Adjust the new inverter only, 0.0001 pu fault                                                                     | No verified trajectory at both step limits                                                                                               | inconclusive               |
| US       | GFM-STEP             | Refine the time step for the same single inverter change                                                          | No verified trajectory at both step limits                                                                                               | inconclusive               |
| US       | GFM-BOTH             | Coordinate both inverters, 0.0001 pu fault                                                                        | Reached 15.0 s. Battery terminal peak 1.440 pu                                                                                           | pass                       |
| US       | GFM-DUTY             | Assess the current implied by the coordinated fault simulation                                                    | Peak current at least 5.46 pu on 200 MVA base                                                                                            | screen only                |
| US       | BENCH-PSSE           | Unsaturated ANDES against PSS/E                                                                                   | 7/7 pass. Maximum angle error 0.016 degrees                                                                                              | pass                       |
| US       | BENCH-PF             | Unsaturated ANDES against PowerFactory                                                                            | 0/7 pass. Maximum angle error 29.923 degrees                                                                                             | fail                       |
| US       | MATCH-PF             | Match PowerFactory windings for the 50 ms fault                                                                   | 7/7 pass. Maximum angle error 0.116 degrees                                                                                              | pass                       |
| US       | LONG-PF              | Match PowerFactory windings for the five-cycle fault                                                              | 7/7 pass. Maximum angle error 0.845 degrees                                                                                              | pass                       |
| US       | FIN-RES              | Frequency at least 59.3 Hz after the loss of any single plant                                                     | 96/96 runs above the limit, lowest 59.32 Hz                                                                                              | pass                       |
| US       | FIN-STATION          | Frequency at least 59.3 Hz after the loss of both units of the largest nuclear station                            | 2,587 MW lost, lowest 58.0 Hz                                                                                                            | fail                       |
| US       | FIN-DELIV            | Reserve reaches the load without overload after the loss of any single unit                                       | 103,774 cases, highest loading 98 %                                                                                                      | pass                       |
| US       | FIN-FAULT            | Severe fault: voltage at the connection at most 1.20 pu, power back within 1 s                                    | highest 1.186 pu, power back in 57 ms, three faults                                                                                      | pass                       |
| US       | FIN-FAST             | Severe fault: no lasting fast oscillation in the circuit model                                                    | 0.005 pu left after 50 ms, damping 15.8 % on the weaker network                                                                          | pass                       |
| US       | FIN-CAMPUS           | Frequency back within 0.02 Hz after a fault at the campus, low load                                               | 60.018 Hz at the end                                                                                                                     | pass                       |
| US       | FIN-N1               | Every branch at most 95 % loaded and voltage within 0.90-1.10 pu after any outage                                 | 25,648 outage cases, highest loading 95.0 %, voltage 0.900-1.093 pu                                                                      | pass                       |
| US       | FIN-N1-REST          | The same limits in the 20 other blocks, with existing capacitor banks switched after an outage where needed       | 128,240 outage cases, highest loading 94.6 %, voltage 0.900-1.099 pu                                                                     | pass                       |
| US       | FIN-AREA             | All large loads of the area leave: grid voltage at most 1.10 pu from 50 ms after clearing                         | highest 1.098 pu, frequency up to 60.31 Hz                                                                                               | pass                       |
| US       | FIN-BASE             | Critical runs repeated with every converter setting on its plant rating                                           | 17/18 runs finish, lowest frequency 59.32 Hz                                                                                             | reported                   |
| US       | FIN-DAMP             | Damping at least 5 % (screening value)                                                                            | lowest 7.6 % with stabilizers                                                                                                            | pass                       |
| US       | FIN-STANDBY          | Campus supplied in every original case and every maintenance pair                                                 | 70 categories, 9,702 placements, 0 categories lose load                                                                                  | pass                       |
| US       | FIN-PF               | Final configuration solves in PowerFactory                                                                        | max dV 2.2e-05 pu; 320/320 outages solve                                                                                                 | pass                       |
| US       | FIN-ETAP             | Revised campus load flow in ETAP                                                                                  | 55 buses, max dV 3.9e-07 pu                                                                                                              | reported                   |
| US       | FIN-EMT              | Severe fault circuit in PSCAD and MATLAB                                                                          | voltage peak of the selected control within 0.0008 pu of Python                                                                          | reported                   |
| US       | FIN-COST             | Annual cost by owner                                                                                              | USD 100.4 million per year with the plants, estimated unit costs                                                                         | reported                   |
| US       | PROC-US              | Large-load and generation interconnection studies follow the TSP/ERCOT process                                    | study methods mirror the steady-state, short-circuit and stability screens; no ERCOT data or approval                                    | not assessed               |
| UAE      | UAE-STEA             | Transmission planning and security criteria for the 50 Hz system                                                  | Texas benchmark is 60 Hz; no 50 Hz case built                                                                                            | not assessed               |
| UAE      | UAE-CONN             | Connection conditions for large loads and generating plants, including fault ride-through and reactive capability | Texas benchmark is 60 Hz; no 50 Hz case built                                                                                            | not assessed               |
| UAE      | UAE-POWE             | Harmonic and flicker limits at the connection point                                                               | Texas benchmark is 60 Hz; no 50 Hz case built                                                                                            | not assessed               |
| UAE      | UAE-FREQ             | Frequency range and response at 50 Hz; recalculate inertia, governor and PLL settings                             | Texas benchmark is 60 Hz; no 50 Hz case built                                                                                            | not assessed               |
| UAE      | UAE-PROT             | Fault levels and protection requirements of the network operator                                                  | Texas benchmark is 60 Hz; no 50 Hz case built                                                                                            | not assessed               |
