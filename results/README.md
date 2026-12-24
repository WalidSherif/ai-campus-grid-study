# Saved results

Each folder holds the output of one study. The report, the figures and the tests read these files. The files are written by the listed modules and are not edited by hand. Run a stage with `python -m gridstudy.run_all --only <stage>`.

| Folder | Content | Stage | Module |
|---|---|---|---|
| [base](base/) | Base case, comparison with the published solution, outages of the existing grid | `base` | [stage_base.py](../gridstudy/core/stage_base.py) |
| [siting](siting/) | Connection point screening, hosting capacity, short-circuit strength | `siting` | [stage_siting.py](../gridstudy/planning/stage_siting.py) |
| [optimize](optimize/) | Reference plan, alternatives A to F, sensitivities, cost audit | `baseline_plan`, `optimize`, `flow_audit`, `site_check` | [stage_optimize.py](../gridstudy/planning/stage_optimize.py) |
| [weather](weather/) | Site comparison with five years of weather data | `weather` | [weather.py](../gridstudy/planning/weather.py) |
| [validate](validate/) | AC checks of the selected plans | `validate`, `existing` | [validate.py](../gridstudy/steady_state/validate.py) |
| [voltage_support](voltage_support/) | Light-load voltage support and rating margin | `voltage_support`, `thermal_margin` | [voltage_support.py](../gridstudy/steady_state/voltage_support.py) |
| [campus_voltage](campus_voltage/) | Evening voltage support at Sonora and Mabank | `campus_voltage` | [campus_voltage.py](../gridstudy/steady_state/campus_voltage.py) |
| [peak_support](peak_support/) | Peak-hour limits, support cost and optional ratings | `peak_support`, `peak_margin` | [peak_support.py](../gridstudy/steady_state/peak_support.py) |
| [dynamics](dynamics/) | Trips and faults with three battery options | `dynamics`, `dynamics_long` | [stage_dynamics.py](../gridstudy/stability/stage_dynamics.py) |
| [stability](stability/) | Eigenvalues and voltage stability margin | `stability` | [stage_stability.py](../gridstudy/stability/stage_stability.py) |
| [stabilize](stabilize/) | Stabilizers and spread reserve | `stabilize` | [stabilize.py](../gridstudy/stability/stabilize.py) |
| [ai_load](ai_load/) | Data center ride-through and load swings | `ai_load` | [ai_load.py](../gridstudy/stability/ai_load.py) |
| [dispatch_check](dispatch_check/) | Trip and oscillation runs on the costed dispatch | `dispatch_check` | [dispatch_check.py](../gridstudy/stability/dispatch_check.py) |
| [rms_recovery](rms_recovery/) | Fault recovery with high renewable output | `rms_recovery` | [rms_recovery.py](../gridstudy/stability/rms_recovery.py) |
| [fault_benchmark](fault_benchmark/) | Nine-bus fault with matched machine models | `fault_benchmark` | [fault_benchmark.py](../gridstudy/stability/fault_benchmark.py) |
| [emt](emt/) | Converter model, grid strength limits, voltage dips, MATLAB and PSCAD runs | `emt` | [stage_emt.py](../gridstudy/converter/stage_emt.py) |
| [campus](campus/) | Campus load flow, faults, protection, harmonics, feeder routing | `campus` | [campus.py](../gridstudy/campus_design/campus.py) |
| [standby](standby/) | Standby supply under combined failures | `standby` | [standby.py](../gridstudy/campus_design/standby.py) |
| [reserve](reserve/) | Alternatives, sensitivities and weather years with primary reserve | `reserve` | [stage_reserve.py](../gridstudy/planning/stage_reserve.py) |
| [reserve_check](reserve_check/) | Full simulation of the largest plant trips on the secured dispatch | `reserve_check` | [reserve_check.py](../gridstudy/stability/reserve_check.py) |
| [standby_options](standby_options/) | Standby layouts, combined outages and the revised campus design | `standby_options`, `campus_revised` | [standby_options.py](../gridstudy/campus_design/standby_options.py) |
| [fault_study](fault_study/) | Cause and mitigation of the severe fault beside the converters | `fault_study` | [fault_study.py](../gridstudy/stability/fault_study.py) |
| [integrated](integrated/) | Outage screen, dynamic checks and severe fault with all measures together | `integrated`, `other_blocks`, `integrated_final`, `integrated_dynamics`, `integrated_fault` | [integrated.py](../gridstudy/steady_state/integrated.py) |
| [economics](economics/) | Final costs by grid, plant and campus level | `economics` | [economics.py](../gridstudy/planning/economics.py) |
| [emt/fault_plant](emt/fault_plant/) | Severe fault as a circuit in Python, MATLAB and PSCAD | `fault_plant`, `vendor_compare` | [fault_plant.py](../gridstudy/crosscheck/fault_plant.py) |
| [pf](pf/) | PowerFactory exchange files and exported results. `final` and `campus_revised` belong to the final design | `fault_share`, `final_check`, `vendor_compare` | [pf_plan.py](../gridstudy/crosscheck/pf_plan.py) |
| [psse](psse/) | PSS/E exchange files and exported results. `final` belongs to the final design | `final_check`, `vendor_compare` | [psse_check.py](../gridstudy/crosscheck/psse_check.py) |
| [etap](etap/) | ETAP import files and exported results. `revised` belongs to the final design | `etap_raw`, `vendor_compare` | [etap_check.py](../gridstudy/crosscheck/etap_check.py) |

The `pf`, `psse`, `etap`, `emt/matlab` and `emt/pscad` folders contain exports from licensed programs. The [comparison guide](../docs/crosscheck/README.md) explains how to repeat them.
