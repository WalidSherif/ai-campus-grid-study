# Repeat run from a clean copy

**Result.** A fresh clone with its own Python environment and an empty user profile repeated 16 of 47 default stages.
108 of the 108 result files that these stages wrote are equal to the saved ones to within 1e-6.

| Item | Saved results | Clean copy |
|---|---|---|
| Python | 3.14.8 | 3.14.6 |
| Packages | [requirements.txt](../../requirements.txt) | the same versions, installed from that file |
| Computer | Intel Core i5-14400F, 32 GB, Windows 11 | the same computer |

- **Repeated:** base, baseline_plan, siting, optimize, flow_audit, site_check, weather, validate, existing, voltage_support, thermal_margin, campus_voltage, peak_support, peak_margin, fault_share, dispatch_check.
- **Not repeated from the clean copy:** dynamics, dynamics_long, rms_recovery, fault_benchmark, stability, stabilize, ai_load, emt, campus, standby, standby_options, campus_revised, reserve, reserve_check, frequency_check, fault_study, integrated, other_blocks, integrated_final, integrated_dynamics, converter_base, integrated_fault, fault_plant, final_check, economics, packages, etap_raw, vendor_compare, report, dashboard, portfolio.
- **Files:** [comparison.csv](comparison.csv) lists every result file. "Not regenerated" and "missing" mark files that the clean copy has not written, and
  they are no evidence of a repeat. Files written by commercial programs are marked as vendor exports.

The first pass of this check found nine files of the first design that still held results from before a correction of the power flow
solver. They were replaced by the new ones. One outage with idle units offline is now counted as unsolved, and no decision depends on it.

## Settings that fix the results

| Item | Setting |
|---|---|
| Random numbers | Governor selection with seed 7 (`stability/dynamics.py`), search for a network solution with seed 1 (`stability/fault_study.py`) |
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
