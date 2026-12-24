# Changelog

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
