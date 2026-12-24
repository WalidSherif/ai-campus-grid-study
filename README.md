# Interconnection Study of a 300 MW AI Data Center

**800 MW of solar and wind generation on a 2,000-bus synthetic Texas grid**

Walid Sherif Saeed · 2026

[![Study verification](https://github.com/WalidSherif/ai-campus-grid-study/actions/workflows/study.yml/badge.svg)](https://github.com/WalidSherif/ai-campus-grid-study/actions/workflows/study.yml)

This repository holds the models, saved results, tests and report source of a conceptual interconnection study. It selects connection points for a 300 MW AI data center campus, 500 MW of solar, 300 MW of wind and an optional 200 MW / 800 MWh battery. It then designs the grid reserve, the converter control and the campus supply, and tests them together.

The network is [Texas A&M's synthetic ACTIVSg2000 case](https://electricgrids.engr.tamu.edu/electric-grid-test-cases/activsg2000/). All results are benchmark screens. They do not establish feasibility on ERCOT or authorize equipment selection.

## Contents

1. [Documents](#documents)
2. [Main results](#main-results)
3. [Repository structure](#repository-structure)
4. [Installation and tests](#installation-and-tests)
5. [Reproducing the results](#reproducing-the-results)
6. [Study map](#study-map)
7. [Scope and limitations](#scope-and-limitations)
8. [Citation and license](#citation-and-license)

## Documents

| Document | Content |
|---|---|
| [Technical report (PDF)](docs/report/Portfolio_Report.pdf) | Method, first design, improved design, verification, cost and limitations |
| [Executive brief (PDF)](docs/report/Executive_Brief.pdf) | Two-page summary, also as a [web page](docs/report/brief.md) |
| [Dashboard](docs/dashboard/index.html) | Results of the final design as one interactive page. Download it and open it in a browser |
| [Technical review](docs/review.md) | Problems found, causes, corrections and what remains open |
| [Requirements and evidence matrix](docs/report/traceability.csv) | Each requirement with its result, status and source file |
| [Comparison with commercial programs](docs/crosscheck/README.md) | PowerFactory, PSS/E, ETAP, MATLAB and PSCAD |

## Main results

The campus connects at **Wadsworth 500 kV** and the plants at **Abilene 230 kV**, with nine network uprates and **no battery**. This plan is called Plan F.

A first design was selected on annual cost and tested. The tests exposed weaknesses. Each was traced to its cause, corrected and tested again on one common configuration.

| Test of the final design | First design | Final design | Limit | Evidence |
|---|---|---|---|---|
| Lowest frequency after the loss of a large plant | 58.11 Hz | 59.32 Hz in 96 runs | 59.3 Hz | [reserve_check](results/reserve_check/README.md) |
| Voltage after the severe fault at the converters | no solution | 1.186 pu | 1.20 pu | [fault_study](results/fault_study/README.md), [integrated](results/integrated/README.md) |
| Highest loading in 153,888 outage cases, all 24 blocks | 99.994 % | 95.0 % of the MVA rating | 95 % target | [integrated](results/integrated/README.md) |
| Lowest damping of grid oscillations | 1.08 % | 7.6 % with stabilizers | 5 % | [damping.csv](results/integrated/damping.csv) |
| Standby cases that lose load, of 28 | 6 | 0 | 0 | [standby_options](results/standby_options/README.md) |
| Frequency after a fault at the campus, low load | not tested | 60.018 Hz | 60 ± 0.02 Hz | [severe_fault.csv](results/integrated/severe_fault.csv) |

![Grid frequency after the loss of the largest plant. The first schedule falls below 59.3 Hz and the secured schedule stays above it, without and with the project.](docs/report/latex/figures/reserve_frequency.png)

*Frequency after the loss of the largest plant at system peak, (a) without and (b) with the project.*

### Frequency security

The first planning model had no reserve rule. The new rule counts only the reserve that governors deliver before the frequency reaches 59.3 Hz, for the loss of any single plant and in all 24 operating blocks. It costs the grid USD 90 million per year, with or without the project. The two nuclear units at Wadsworth count as two plants. They feed the same 500 kV bus as the campus, and the loss of both is not covered and would take the frequency to about 58.0 Hz ([method](results/reserve/README.md)).

### Severe fault beside the converters

On the first schedule the first converter model has no solution during this fault, at any time step. On the final one it solves only with settings that ANDES leaves on a wrong base, and the voltage is then above the limit. A model with a current limit solves it with the original fault and set points. The voltage then rises to 1.401 pu when the fault clears, because the plant still supports a voltage that has already returned. Withdrawing the support once keeps it at 1.184 pu, and at 1.186 pu in the hardest of three faults.

An existing wind plant shares this connection. A circuit model of both plants showed that their current loops disturb each other and lose their damping on a weaker network, so the loops were retuned as well.

![Voltage at the connection and plant current during the severe fault, with the original settings and with the selected control.](docs/report/latex/figures/fault_waveforms.png)

*Severe fault: (a) voltage at the connection and (b) plant current.*

The margin is only 0.014 pu and rests on assumed converter data. The existing wind plant beside the connection needs the same control and current loop. Without them the voltage reaches 1.234 pu.

### Campus supply

Each 50 MW block has four independent trains of ten 3 MW generators. All 42 original failure cases and all 28 maintenance pairs are covered, in each of the 9,702 placements of the failed parts. Some triple failures can still interrupt load. With two trains out, one failed generator start can as well, if the other two share the load equally.

![Generator capacity left for every pair of lost elements, first and revised design.](docs/report/latex/figures/outage_matrix.png)

*Generator capacity in MW left in one block after each pair of losses during a utility outage. The block needs 50 MW.*

### Cost per year

| Scope | USD million |
|---|---:|
| Grid cost of Plan F, compared with the secured grid without the project | 4.73 |
| The same, with capital and maintenance of the solar and wind plants | 100.4 |
| Grid cost of the campus alone | 57.96 |
| Standby supply and distribution of the campus | 151 |
| Shared grid measures, needed with or without the project | 251.7 |

The plants cost more than they save. They break even only below about USD 500 per kW, against USD 1,100 assumed. The solver proves the USD 4.73 million only to within USD 0.2 to 9.9 million. Without line limits the grid cost would be USD 6.0 million, which suggests that the plants relieve some congestion. With output from five years of weather data, Plan F costs USD 16.7 to 18.4 million per year before plant capital, and Abilene leads Paris by USD 13.5 to 15.4 million. La Grange would be USD 0.4 million cheaper than Wadsworth for the campus, which is less than the accuracy of the solver. All levels are in [results/economics](results/economics/README.md).

### Campus load swings

Without stabilizers, a campus load that swings at a natural frequency of the grid excites large oscillations. With stabilizers on all units of 200 MVA and above, a 150 MW swing at the worst frequency moves the grid frequency by 17 mHz ([integrated](results/integrated/README.md)).

### Verification

Five commercial programs were run on the final design. PowerFactory agrees within 2.2e-5 pu on 2,000 buses and solves the same 320 outages. MATLAB and PSCAD agree within 0.003 pu on the voltage in the severe fault circuit. All programs share the input data, so they check the calculation and not the data. The stability runs of the whole grid exist in Python only. See the [comparison guide](docs/crosscheck/README.md).

## Repository structure

```text
.
├── .github/workflows/     Automatic tests and figure rebuild
├── data/                  Input data: control benchmark, weather, optional local grid case
├── docs/
│   ├── crosscheck/        Comparison guide, input sheets and target values
│   ├── dashboard/         Interactive page with the final results
│   ├── report/            PDF report and brief, LaTeX source, figures, tables, evidence matrix
│   └── review.md          Technical review
├── gridstudy/             Study code
│   ├── core/              Grid data, AC and DC load flow, outage checks, linear stability tools
│   ├── planning/          Site screening, expansion planning with reserve, weather, economics
│   ├── steady_state/      AC checks, voltage support, rating margins, outages of the final design
│   ├── stability/         Time simulations, eigenvalues, stabilizers, severe fault, load swings
│   ├── converter/         Averaged converter model, grid strength limits, voltage dips
│   ├── campus_design/     Load flow, faults, protection, harmonics, feeders, standby supply
│   ├── crosscheck/        Exchange files and scripts for the commercial programs
│   ├── reporting/         Figures, tables, evidence matrix, dashboard and PDF build
│   └── run_all.py         Entry point for every study stage
├── results/               Saved results, one folder per study
└── tests/                 Tests of the models, the saved results and the report
```

[results/README.md](results/README.md) lists each results folder with the module that writes it.

## Installation and tests

Use 64-bit Python 3.14 on Windows. The repository includes the study outputs and commercial exports used for the report. The tests and figure rebuild run without commercial software.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m gridstudy.run_all --list
```

## Reproducing the results

| Goal | Command from the repository root |
|---|---|
| Check the saved results and commercial comparisons | `.\.venv\Scripts\python -m pytest tests -q` |
| Solve all plans with the reserve rule | `.\.venv\Scripts\python -m gridstudy.run_all --only reserve` |
| Simulate the plant losses on the secured schedule | `.\.venv\Scripts\python -m gridstudy.run_all --only reserve_check` |
| Repeat the severe fault study | `.\.venv\Scripts\python -m gridstudy.run_all --only fault_study,integrated_fault` |
| Repeat the standby study and the campus design | `.\.venv\Scripts\python -m gridstudy.run_all --only standby_options,campus_revised` |
| Test the final configuration | `.\.venv\Scripts\python -m gridstudy.run_all --only integrated,other_blocks,integrated_final,integrated_dynamics,converter_base,integrated_fault` |
| Recalculate the costs | `.\.venv\Scripts\python -m gridstudy.run_all --only economics` |
| Compare the saved vendor exports again | `.\.venv\Scripts\python -m gridstudy.run_all --only vendor_compare` |
| Repeat the first design | `.\.venv\Scripts\python -m gridstudy.run_all --only baseline_plan,optimize,flow_audit,site_check,weather,validate` |
| Rebuild figures, tables, evidence matrix and dashboard | `.\.venv\Scripts\python -m gridstudy.run_all --only report,dashboard` |
| Rebuild both PDF files | `.\.venv\Scripts\python -m gridstudy.run_all --only portfolio` |
| Run the entire default workflow | `.\.venv\Scripts\python -m gridstudy.run_all` |
| Compare a fresh run in another folder with these results | `.\.venv\Scripts\python -m gridstudy.compare_runs <folder>` ([result of the last repeat](results/reproduction/README.md)) |

The PDF stage needs [Tectonic](https://tectonic-typesetting.github.io/) on the PATH (or its full path in `TECTONIC`), or a TeX distribution with `latexmk` and XeLaTeX. The full workflow takes several hours and up to 5 GB of memory for each parallel simulation. `--list` shows every stage.

For the published benchmark, leave `data/raw/` free of MATPOWER cases. A local `.m` file takes priority over the packaged case. The original case checksum is in [the base summary](results/base/summary.json). A changed case, assumption or dispatch needs new vendor exports and a review of the text. The default workflow reads saved commercial results and never launches those programs.

## Study map

| Study | Implementation | Scope |
|---|---|---|
| Network and outages | [AC solver](gridstudy/core/acpf.py) · [DC sensitivities](gridstudy/core/linear.py) · [Security](gridstudy/core/security.py) | Reactive limits, pandapower reconciliation, islanding and non-convergence |
| Siting and expansion | [Siting](gridstudy/planning/stage_siting.py) · [MILP](gridstudy/planning/optimize.py) · [Validation](gridstudy/steady_state/validate.py) | First design: 24 weighted blocks, 30 combinations of site and plan, 10 sensitivities, four AC snapshots |
| Reserve and cost | [Planning with reserve](gridstudy/planning/stage_reserve.py) · [Economics](gridstudy/planning/economics.py) | Commitment, governor response, delivery after an outage, 21 sensitivities, five weather years |
| Dynamics | [ANDES events](gridstudy/stability/stage_dynamics.py) · [Stabilizers](gridstudy/stability/stabilize.py) · [AI load](gridstudy/stability/ai_load.py) | Generator trips, faults, load transfer, forced oscillations and mitigation |
| Severe fault | [Study](gridstudy/stability/fault_study.py) · [Network solver](gridstudy/stability/rms_solver.py) · [Circuit model](gridstudy/stability/fault_emt.py) | Cause, converter model with current limit, control selection, equipment duty |
| Final configuration | [Outages](gridstudy/steady_state/integrated.py) · [Dynamics](gridstudy/stability/integrated_dynamics.py) · [Severe fault](gridstudy/stability/integrated_fault.py) | All measures together |
| Converter controls | [Python](gridstudy/converter/emt.py) · [MATLAB](gridstudy/crosscheck/matlab/) · [PSCAD](gridstudy/crosscheck/pscad/) | Grid-following and grid-forming control, voltage dips and weak-grid stability |
| Campus | [First design](gridstudy/campus_design/campus.py) · [Standby layouts](gridstudy/campus_design/standby_options.py) · [Revised design](gridstudy/campus_design/campus_revised.py) | Load flow, faults, relay grading, incident energy, harmonics and redundancy |
| Reporting | [Tables](docs/report/tables.md) · [Figures](docs/report/figures/) · [Report source](docs/report/latex/) · [Brief source](docs/report/tex/) | Rebuilt from the saved study results, with engineering interpretation in the report source |

## Scope and limitations

- **Data.** The [weather sensitivity](data/weather/README.md) uses hourly ERA5 reanalysis via [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Key inputs live in [assumptions.py](gridstudy/core/assumptions.py). The renewable profiles, load shapes, generator and converter parameters, fault data and equipment costs are illustrative. The [commercial guide](docs/crosscheck/README.md) documents the coverage and limits of each comparison, the exchange files and which steps require a licensed installation.
- **Converters.** Generic models are not adequate for the design of ride-through functions. A real plant needs the validated model of its supplier. Other converter plants of the grid keep the first model, and short voltage peaks of up to 1.33 pu remain near them in the severe fault. Unbalanced faults were not studied with the new model.
- **Reserve.** One plant is lost at a time. The loss of a whole plant can overload a line to 178 %, with or without the project. Secondary control and load shedding are not modeled.
- **Shared measures.** The grid itself needs reserve, stabilizers, voltage support and 50 further uprates. They are priced separately and not charged to the project. After 143 of the 153,888 outage cases an existing capacitor bank has to switch automatically to keep the voltage within its limits.
- **Harmonics.** No tested combination of campus converters and capacitors meets every IEEE 519 limit for single harmonic orders.
- **First design.** The report keeps it, because it shows how the final one was found. Its commercial runs are not used as evidence for the final design.
- **Requirements not met.** The [evidence matrix](docs/report/traceability.csv) records failed and inconclusive checks next to the passed ones.

## Citation and license

Cite this work with the entry in [CITATION.cff](CITATION.cff). The code and documentation are released under the [MIT License](LICENSE). The grid case and weather data keep their own terms, listed in [THIRD_PARTY.md](THIRD_PARTY.md). See [CONTRIBUTING.md](CONTRIBUTING.md) before changing code or results and [CHANGELOG.md](CHANGELOG.md) for the version history.
