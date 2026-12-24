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
- Outage screen of the final design in the 20 blocks outside the four main operating points, with automatic switching of existing capacitor banks.
- Dashboard as one local web page.

### Changed

- The report has two parts, the first design and the final one. The brief uses the same numbers.
- 50 uprates hold every branch at 95 % of its MVA rating or less after an outage in all 24 blocks. 6 of them come from the 20 other blocks, where one line reached 99.6 %.
- The reactive support for the peak hours stays in service all year, and the existing capacitor bank at Alice opens after the loss of the line to Bishop.
- The current loop of the project plant and of the neighboring wind plant is retuned.
- The PDF files build with Tectonic or with TeX Live.
- The plant loss check trips the two largest plants in all 24 operating blocks.

### Corrected

- The severe fault failed because the generic converter model has no solution, and not because of the solver settings.
- The condition numbers of the fault study start from a fixed seed. Without it a repeat run gave values up to 36 % apart.
- A first control change passed the network simulation and oscillated at 156 Hz in the circuit model. It was replaced, and the circuit check became part of the acceptance rule.
- The difference of up to 5 % in ground faults comes from the default zero-sequence magnetizing branch of PowerFactory.
- The circuit model holds both plants of the Abilene connection. With the project plant alone it had accepted a current loop that loses its damping with the neighbor.
- The new static compensators use the converter model with a current limit.
- The reserve rule credited the no-load fuel of a unit without charging it. All plans, sites, sensitivities and weather years were solved again.
- Plan F costs USD 4.73M per year with the reserve rule. The earlier USD 1.40M had no reserve.
- The exported grid carries the second rating step of the line from Sinton to Skidmore.
- The power flow could keep a unit at a reactive limit that no longer applied and still report a solution. It happened in one of the 24 blocks. A flow whose limits do not settle now counts as not converged.
- Capacitor banks that were opened for a high voltage close again when the voltage falls below 0.95 pu.
- ANDES leaves five converter settings on 100 MVA. The 18 critical runs of the final design were repeated with converted settings (`converter_base`).
- The MATLAB frequency model cuts a valve at its limit within the time step.
- Every stage of the pipeline runs after the stages whose results it reads, and a test checks the order.
- `python -m gridstudy.compare_runs` can mark files that a new run did not write.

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
