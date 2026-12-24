# Repeat run from a clean copy

**Result.** Fresh clones with their own Python environment and an empty user profile repeated 30 of the 47 default stages and 43 of the 96 simulated plant losses.
344 of the 347 result files that these runs wrote are equal to the saved ones to within 1e-6. The other 3 differ only in the way listed below.

| Item | Saved results | Clean copies |
|---|---|---|
| Python | 3.14.8 | 3.14.6 |
| Packages | [requirements.txt](../../requirements.txt) | the same versions, installed from that file |
| Computer | Intel Core i5-14400F, 32 GB, Windows 11 | the same computer |

- **First design, run in order from the first stage:** base, baseline_plan, siting, optimize, flow_audit, site_check, weather, validate, existing, voltage_support, thermal_margin, campus_voltage, peak_support, peak_margin, fault_share, dispatch_check.
- **Final design:** campus, standby, standby_options, campus_revised, frequency_check, integrated, other_blocks, integrated_final, fault_plant, final_check, economics, packages, etap_raw, vendor_compare. These stages ran in separate clones of the final code. Each one read the saved
  results of the stages before it, so this confirms each stage and not one unbroken run.
- **Severe fault:** the cause of the failure, the solver checks, the control cases and the harder cases of `fault_study` were repeated. Its 30 runs
  with changed model constants were not.
- **Plant losses:** 43 of the 96 runs of `reserve_check` were repeated, and every curve is equal to the saved one.
- **Not repeated, or not completely:** dynamics, dynamics_long, rms_recovery, fault_benchmark, stability, stabilize, ai_load, emt, reserve, reserve_check, fault_study, integrated_dynamics, converter_base, integrated_fault, report, dashboard, portfolio.
- **Files:** [comparison.csv](comparison.csv) lists every result file. "Not regenerated" and "missing" mark files that no clean copy has
  written, and they are no evidence of a repeat. Files written by commercial programs are marked as vendor exports.

| File | Largest relative difference | Field | Reason |
|---|---|---|---|
| `emt/fault_plant/comparison.csv` | 8.6e-06 | `ring_50ms_pu` | rounding in the comparison of three programs |
| `emt/fault_plant/summary.json` | 0.088 | `largest_difference.p_end` | the difference between two programs, 2.0e-7 pu against 2.2e-7 pu |
| `fault_study/root_cause.json` | 2.7e-05 | `proof.smallest_residual` | rounding in the remaining error of a numerical search |

The first pass of this check found nine files of the first design that still held results from before a correction of the power flow
solver. They were replaced by the new ones. One outage with idle units offline is now counted as unsolved, and no decision depends on it.
The second pass found that the condition numbers of the fault study started from random vectors without a seed. The seed is now fixed,
and a clone of the corrected code gives the same two files byte for byte.

## Settings that fix the results

| Item | Setting |
|---|---|
| Random numbers | Governor selection with seed 7 (`stability/dynamics.py`), search for a network solution with seed 1 and condition numbers with seed 1 (`stability/fault_study.py`) |
| Planning optimization | HiGHS in SciPy. Every saved solution stops on the proven gap stated with it, not on the time limit |
| Power flow | Newton method, mismatch below 1e-8 pu |
| Time simulation | Fixed time steps, stated in the module of each study |
| Parallel runs | Each worker uses one thread. The number of workers changes the run time only |

Repeat it in a new folder:

```powershell
git clone https://github.com/WalidSherif/ai-campus-grid-study.git fresh
cd fresh
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Set-Content start.txt "start"
.\.venv\Scripts\python -m gridstudy.run_all
```

Then compare it from the first folder:

```powershell
.\.venv\Scripts\python -m gridstudy.compare_runs ..\fresh --since ..\fresh\start.txt
```
