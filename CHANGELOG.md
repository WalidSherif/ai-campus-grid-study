# Changelog

## 2.0.0 (2026-12-24)

The first design of version 1.0.0 is kept as the baseline (tag `baseline-v1.0`). Version 2 corrects its weaknesses and tests the final design as one configuration.

### Added

- Operating reserve for the loss of any plant in the planning model, with a delivery check after the loss of any generating unit.
- Converter model with a current limit, its own network solver, a circuit model of the plant and a control that withdraws the voltage support once.
- Fourteen standby layouts tested in every placement of two and three outages, and the electrical design of the selected one.
- Outage study, damping, load swings, faults and ride-through of the final configuration.
- Costs by grid, plants and campus, with excluded items listed.
- Runs of the final design in PowerFactory, PSS/E, ETAP, MATLAB and PSCAD, and one stage that repeats all comparisons.
- Dashboard as one local web page.

### Changed

- The report has two parts, the first design and the final one. The brief uses the same numbers.
- 32 uprates hold every branch at 95 % of its rating after an outage.
- The PDF files build with Tectonic or with TeX Live.
- The plant loss check trips the two largest plants in all 24 operating blocks.

### Corrected

- The severe fault failed because the generic converter model has no solution, and not because of the solver settings.
- A first control change passed the network simulation and oscillated at 156 Hz in the circuit model. It was replaced, and the circuit check became part of the acceptance rule.
- The difference of up to 5 % in ground faults comes from the default zero-sequence magnetizing branch of PowerFactory.
- Plan F costs USD 1.28M per year with the reserve rule. The earlier USD 1.40M had no reserve.

## 1.0.0 (2026-12-24)

### Added

- Checks of the existing grid's violations, the turbine model, the generation balance after a trip, the matched voltage dip and the fuel cost without line limits.
- License, citation file, third-party notices, contribution rules and an index of the saved results.

### Changed

- Study modules are grouped by topic under `gridstudy/`. Commands of the form `python -m gridstudy.run_all` are unchanged.
- The report states the annual cost with regional weather profiles and explains the low fuel cost of Plan F by congestion.

### Corrected

- The droop of the grid-forming battery used the wrong power base. All cases with this battery were rerun.
- Dynamic runs now detect a false zero-voltage solution and repeat the step with half the time step.
- The error of the linear load swing estimate is 27%, not 21%.

## 0.2.0 (2026-12-24)

- Technical report rewritten as a formal LaTeX document.

## 0.1.0 (2026-12-24)

- First complete version of the study, with models, saved results, commercial comparisons and tests.
