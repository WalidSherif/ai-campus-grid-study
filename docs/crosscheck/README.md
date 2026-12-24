# Commercial cross-checks

Commercial programs were run on the first design and again on the final design. They use the input data of this study, so they check the calculation and not the data. Results of the first design are not used as evidence for the final one.

## Final design

| Program | What was run | Largest difference from Python | Evidence |
|---|---|---|---|
| PowerFactory 15.1 | Load flow of the 2,000-bus grid at four operating points with Plan F | 2.2e-5 pu | [Comparison](../../results/pf/final/comparison_loadflow_n1.csv) |
| PowerFactory 15.1 | 320 outages, 80 at each point with the 20 most severe ones of the outage screen, all solved | 0.003 points of loading | [Comparison](../../results/pf/final/comparison_loadflow_n1.csv) |
| PowerFactory 15.1 | Faults at system peak, with and without converters | 0.002 % of positive-sequence impedance, 5.1 % of line-to-ground current | [Comparison](../../results/pf/final/comparison_faults.csv) |
| PowerFactory 15.1 | Revised campus, 45 states: intact, all 28 single outages and 16 of the 378 pairs | 6.2e-6 pu, fault currents 1.0 % lower to 4.4 % higher | [Summary](../../results/pf/campus_revised/summary.json) |
| PSS/E 36.7 Xplore | 26-bus equivalent, two operating points, 28 outages | 1.2e-7 pu intact and 2.9e-5 pu after outages, 27 outages solved | [Comparison](../../results/psse/final/comparison_grid.csv) |
| ETAP 19 | Revised campus, load flow and IEC faults, 55 buses | 3.9e-7 pu, 3.4e-5 % of fault current | [Summary](../../results/etap/revised/summary.json) |
| MATLAB R2024b | Frequency model, the two largest plant losses at four operating points, 16 events | 1.7e-6 Hz | [Comparison](../../results/reserve_check/matlab/comparison.csv) |
| MATLAB R2024b and PSCAD 4.5 | Circuit of the project plant and its neighbor in the severe fault, 16 runs with Python | 0.003 pu of voltage (one-cycle mean), 0.06 pu of momentary current | [Guide](../../results/emt/fault_plant/README.md) |

Differences that needed an explanation:

- **Ground faults, 5.1 %.** PowerFactory gives every transformer that is grounded on both sides a zero-sequence magnetizing branch of 100 times its leakage impedance. The model of this study has none. With this branch the largest difference falls to 0.36 % ([test](../../results/pf/final/ground_fault_cause.csv)).
- **Outage loading, 96.6 % against 93.7 %.** This is the transformer outage at Oilton at evening peak, which loads the line from Sinton to Skidmore. The exported case lets one unit at Wadsworth balance all additional losses, which would take it above its rated output. The outage screen shares them among all plants. With one unit, Python gives the PowerFactory value.
- **PSS/E, one outage without a solution.** The line from Point Comfort to Wadsworth at high renewables has no solution on the equivalent in Python either. On the full grid it has one.
- **Campus faults, 4.4 %.** The simplified calculation leaves out the motors of the neighboring blocks at 34.5 kV. A pandapower model with these motors agrees within 1.8 %.
- **ETAP fault currents.** The import treats the whole campus load as motors, and the comparison repeats this in Python. It checks the network data and the method, not the equipment duty.

Not covered by any commercial program: the planning model and its costs, the full-grid simulations of plant losses, faults, damping and load swings, and protection, arc flash and harmonics of the revised campus. The harmonic comparison below belongs to the first campus.

### Repeating the final runs

1. Write the exchange files: `python -m gridstudy.run_all --only final_check,frequency_check,fault_plant,campus_revised`, and `python -m gridstudy.crosscheck.campus_check` for the campus states.
2. **PowerFactory.** Run [run_plan.py](../../gridstudy/crosscheck/powerfactory/run_plan.py) and [run_faults.py](../../gridstudy/crosscheck/powerfactory/run_faults.py) with `D` set to `results/pf/final` and `PREFIX='FinalG_'`, then [run_campus.py](../../gridstudy/crosscheck/powerfactory/run_campus.py). The variables are explained in the section on PowerFactory below.
3. **PSS/E.** `python gridstudy/crosscheck/psse/run_psse.py final` with the Python version that PSS/E supports.
4. **MATLAB.** [run_frequency.m](../../gridstudy/crosscheck/matlab/run_frequency.m) and [run_fault_plant.m](../../gridstudy/crosscheck/matlab/run_fault_plant.m).
5. **PSCAD.** `python -m gridstudy.crosscheck.fault_plant pscad <folder>` writes the solver input, builds it with GFortran 4.2.1 and runs it without the PSCAD window. The case has no drawing.
6. **ETAP.** Import [campus_revised_v30.raw](../../results/etap/revised/campus_revised_v30.raw), run the load flow and the IEC maximum short circuit, and extract the tables with [etap_read.ps1](../../gridstudy/crosscheck/etap_read.ps1).
7. Compare: `python -m gridstudy.run_all --only vendor_compare`. This also works on the saved exports without any commercial program.

## Verify the saved results

From the repository root, run the following commands in the study environment. No vendor software is required.

```powershell
python -m gridstudy.run_all --only vendor_compare
python -m pytest tests/test_commercial.py tests/test_crosschecks.py tests/test_final_configuration.py tests/test_fault_study.py -q
```

The tests check bus and outage IDs, compare selected summary values with exported data, and verify the
recorded failures as well as the successful cases. A passing test means the stored evidence supports the
reported outcome. It does not establish that every simulated case passed.

The first command rebuilds every comparison table from the saved exports. The Python columns come from the current results, so
they can differ slightly from an earlier copy.

# First design

The sections below describe the runs on the published grid, the first Plan F and the first campus. They stay in the repository because
they test the solvers and the converter model. The [first Plan F](../../results/pf/plan_F/peak_branch_python.csv) in these runs predates two later rating
increases, so its loadings are not those of any current plan.

The [agreement chart data](../report/agreement.csv) separate absolute differences in voltage and loading
in percentage points (pp) from relative differences in other quantities (%). For example, an absolute
voltage difference of 0.000022 pu equals 0.0022 percentage points of nominal voltage.

## PowerFactory 15.1

| Comparison | Result | Evidence |
|---|---|---|
| Original 2,000-bus case | Maximum voltage difference of 0.000022 pu with reactive limits and 0.035 pu without them | [Base case](../../results/pf/comparison.json) |
| Plan F, four operating hours | Maximum differences of 0.000022 pu and 0.050 MVA. All 240 outage checks solved. Peak loading differed by at most 0.00061 pp. | [Load flow and N−1](../../results/pf/plan_F/comparison_loadflow_n1.csv) |
| Plan F at peak, with and without converters | Positive-sequence fault impedance differed by at most 0.002% across 2,000 buses. Line-to-ground current differed by about 0.16% at the median and 5.18% at worst across 1,551 buses. | [Fault comparison](../../results/pf/plan_F/comparison_faults.csv) |
| Original campus three-phase faults | PowerFactory currents were 0.4% to 7.3% higher than the Python values. The largest difference occurs at 34.5 kV, where the simplified model omits motor infeed. | [Archived block fault duty](../../results/pf/campus_sc_comparison.csv) |
| Campus harmonics | All six verdicts agreed. No combination meets every IEEE 519 limit. Active-front-end converters with 7% detuned capacitors meet the voltage and TDD limits, but orders 23, 25, 35 and 37 exceed their own limits. | [Harmonic comparison](../../results/pf/harmonics/comparison.csv) |

**Outage coverage.** Each of four operating points used 60 non-islanding branch outages, prioritizing the
project area and highly loaded branches. The 240 checks cover 62 distinct branches. The original sample
included a minimum of 0.8053 pu and a maximum loading of 103.84% across the four operating points.
Convergence alone therefore gives no assurance that limits are met. The
[current Python outage record](../../results/validate/outages.csv) covers all 3,206 branches per
snapshot, including outages that isolate the original angle reference.

**Fault quantities.** The balanced comparison uses the magnitude of positive-sequence impedance from the
three-phase fault calculation. The unbalanced comparisons use buses at 60 kV and above. PowerFactory
currents are normalized to a 1 pu prefault voltage. Both models share assumed grounding and zero-sequence data.
The [archived connection-point table](../../results/pf/plan_F/poi_faults.csv) includes both programs'
currents. In that directory, the [source contribution table](../../results/pf/plan_F/poi_project_share.csv)
is a separate Python calculation for the revised dispatch. All three rows per bus keep campus demand,
network topology and switched shunts fixed. Only converter fault contributions change.

**Harmonic model.** The agreement chart compares total demand distortion (TDD) with constant resistance in
both programs. The maximum relative difference is 0.0077%. With frequency-dependent resistance in the main
Python model, the largest difference is 0.69 percentage points. The option that meets this limit gives 2.235% in Python
and 2.245% in the archived PowerFactory case, against the
study threshold of 2.5%. The [order-by-order export](../../results/pf/harmonics/orders.csv) preserves the input
for this comparison. Assumed spectra and aggregate distortion checks do not establish full IEEE 519 compliance.

### Repeating a PowerFactory run of the first design

1. To repeat the archived comparison, use the supplied RAW files and matching Python tables in a working
   copy. For a fresh comparison of the revised economic dispatch, `python -m gridstudy.crosscheck.pf_plan export`
   replaces these inputs under `results/pf/plan_F/`. The exporter omits the separate evening and shared
   corrective packages. PowerFactory 15.1 imported v32 successfully in this study. A v33 trial produced an empty project.
2. Use a separate PowerFactory workspace. [run_plan.py](../../gridstudy/crosscheck/powerfactory/run_plan.py) expects a live
   `app`, a `flat` helper that unwraps returned object lists, the absolute export directory `D` and a `SLUG`
   of `peak`, `evening`, `highre` or `light`. It reuses a matching PlanF project if present. For a new
   dispatch, start with no matching project in that workspace so the new RAW file is imported.
3. For the peak case, [run_faults.py](../../gridstudy/crosscheck/powerfactory/run_faults.py) also needs `SETUP` and
   `CASES`. Use `SETUP=True` to set the exported machine and sequence parameters. Pair each of `k3`, `k1`
   and `k2e` with each of `sync` and `ibr` in `CASES`. Then refresh the comparison tables.
4. [run_harmonics.py](../../gridstudy/crosscheck/powerfactory/run_harmonics.py) needs a separately configured
   `Campus_Harmonics` project, `app`, `flat`, the minimum study fault level `SK_MVA` and the `OUT` CSV path.
   Its balanced current-source spectrum uses fixed harmonic-order rows. The script changes project objects.
   The native project and the original scripting session are not included.

## PSS/E 36.7 Xplore

The 50-bus edition limit led to a 28-bus equivalent around the connection points. The two solvers
use the same equivalent. Its external injections are fixed at the archived operating point.

| Comparison | Result | Evidence |
|---|---|---|
| Two operating points, 15 outages each | Maximum intact voltage difference of 1.33 × 10⁻⁷ pu. Both solvers converged for 29 of 30 checks. Branch 23 failed at high renewables in both. | [Grid comparison](../../results/psse/comparison_grid.csv) |
| Original campus faults | Within 0.92% of PowerFactory for the maximum case and 1.09–2.36% lower for the minimum case | [Archived campus comparison](../../results/psse/comparison_campus.csv) |

The PSS/E block input uses the archived motor equivalent of 57.30 MVA short-circuit strength. The
[updated Python block](../../results/campus/faults.csv) uses 8 MW of electrical motor input at 0.88 power
factor, or 54.44 MVA of short-circuit strength at 0.167 pu reactance. Its transformer impedances also
preserve the specified X/R ratios. Running the comparison command again refreshes the Python column from
the current block. The PSS/E versus PowerFactory percentages use only the two archived vendor columns.

For a fresh run in a working copy, `python -m gridstudy.crosscheck.psse_check` prepares a new reduced grid from
the economic dispatch. Its campus export still uses the [original block RAW](../../results/pf/campus_v32.raw)
and 57.30 MVA motor equivalent. A comparison of the redesigned campus requires a new block model with
the revised motor and impedance assumptions. Check that the installation
path in [run_psse.py](../../gridstudy/crosscheck/psse/run_psse.py) matches the local PSS/E installation. With its supported
Python interpreter, run `python gridstudy/crosscheck/psse/run_psse.py grid campus ninebus`. Return to the study
environment and run `python -m gridstudy.crosscheck.psse_check compare`.

## Nine-bus fault benchmark

The [clearing sweep](../../results/pf/cct_comparison.csv) and [PSS/E sweep](../../results/psse/ninebus_cct_psse.csv)
use a 180° rotor-swing criterion. The reported bounds are the last tested clearing time in step and the first
tested out of step. The [summary JSON](../../results/psse/ninebus_cct.json) stores simulation timestamps.
Subtract the 16.7 ms fault onset to obtain the elapsed duration.

| Program | Clearing timestamp | Fault duration |
|---|---:|---:|
| PowerFactory | 100–120 ms | 83.3–103.3 ms |
| PSS/E | 80–90 ms | 63.3–73.3 ms |
| ANDES, original | 70–80 ms | 53.3–63.3 ms |
| ANDES, fixed mechanical power | 80–90 ms | 63.3–73.3 ms |
| ANDES, matched saturated winding model | 100–120 ms | 83.3–103.3 ms |

At a clearing timestamp of 100 ms, PowerFactory stays in step with a maximum swing of 103.4°. ANDES and
PSS/E lose synchronism. The separate nominal three-cycle comparison clears at 50 ms, with the fault starting
at zero in PowerFactory and PSS/E and at 1 ms in ANDES. The 50 ms PSS/E row belongs to this separate run.

The [three-program comparison](../../results/psse/comparison_ninebus.csv) shows rotor angle changes within
1.7° of PowerFactory over the first 0.2 s. Over the full three-second trace, the original short-fault
PowerFactory–ANDES comparison missed all seven [waveform targets](../../results/pf/rms_comparison.csv).

### Controlled replays

Run `python -m gridstudy.stability.fault_benchmark` to reproduce the [31 trials](../../results/fault_benchmark/trials.csv) against saved vendor exports. The new runs start both clocks together, clear both ends simultaneously and compare equal fault durations. The original 49 ms trace remains in the archive. The follow-up unwraps rotor angles before classifying stability.

| Replay and vendor record | Criteria met | Max angle error | Max speed error | Max voltage error |
|---|---:|---:|---:|---:|
| Fixed mechanical power, PSS/E, three cycles | 7/7 | 0.016° | 0.0020 Hz | 0.000041 pu |
| Fixed mechanical power, PowerFactory, three cycles | 0/7 | 29.92° | 1.3454 Hz | 0.13354 pu |
| Leakage-flux approximation, PowerFactory, three cycles | 7/7 | 1.751° | 0.0387 Hz | 0.01083 pu |
| Leakage-flux approximation, PowerFactory, five cycles | 0/7 | 27.35° | 0.4365 Hz | 0.09850 pu |
| Matched windings, PowerFactory, three cycles | 7/7 | 0.116° | 0.0153 Hz | 0.00033 pu |
| Matched windings, PowerFactory, five cycles | 7/7 | 0.845° | 0.0132 Hz | 0.00300 pu |

The [PowerFactory machine records](../../results/fault_benchmark/machine_inputs.csv) specify saturation coefficients of 0.13 and 0.32. The PSS/E case omits saturation. Accounting for saturation behind leakage reactance reproduces the initial G2 field voltage of 1.913719 pu versus 1.791694 pu for the unsaturated replay, but the longer waveform drifts. The final PowerFactory replay uses the corresponding rotor winding constants, internal voltage equation and magnetizing-current saturation model. The PSS/E replay uses fixed mechanical power with torque inversely proportional to speed. The ANDES library installation is unchanged.

Both replays reproduce their respective brackets at 1 and 0.5 ms step sizes. The 100 ms clearing trial reaches a maximum 103.46° in the matched ANDES model versus 103.39° in PowerFactory. Both stay in step and pass the longer comparison. The [machine conversion](../../results/fault_benchmark/README.md) documents the winding equations and checks the load model independently at 650 samples. The [channel tests](../../results/fault_benchmark/waveforms.csv) cover common recorded times, using angles and speeds from onset and voltages after 120 ms. The [summary](../../results/fault_benchmark/summary.json) distinguishes stability from waveform agreement. Neither bracket is a recommended protection setting.

## ETAP 19

The [archived v30 RAW model](../../results/etap/campus_v30.raw) represents four energized main transformers,
six dual-fed blocks and one detailed 480 V board. The 31-bus [Python replay](../../gridstudy/crosscheck/etap_check.py)
reads the saved ETAP bus, branch, transformer and motor inputs, including the original section pairings,
rounded impedances and study-specific motor reactances. These comparisons cover that network at nominal taps.

| Comparison | Maximum absolute difference or outcome | Evidence |
|---|---|---|
| Nominal-tap load flow | Under 0.000008 pp across 31 buses. The lowest voltage was 95.0114% of nominal. | [Load flow](../../results/etap/comparison_loadflow.csv) |
| Campus faults | 0.049% for IEC and 0.047% for ANSI, rounded up | [IEC](../../results/etap/comparison_SC_IEC_Max.csv) and [ANSI](../../results/etap/comparison_SC_ANSI.csv) |
| IEEE 1584-2002 incident energy | 0.032% at the same fault currents and clearing times | [Arc energy](../../results/etap/comparison_arc_flash.csv) |
| IEEE 1584-2018 incident energy | ETAP only. About 7–14% below the 2002 values for these two cases. | [ETAP export](../../results/etap/AF_2018/BusArcFlash.csv) |

### Cross-fed campus of the first design

The [controlled load-flow screen](../../results/campus/transformer_outages.csv) holds the 34.5 kV
sections at 1.02 pu using a continuous main tap within ±10%. The mid- and low-voltage stages each use
a fixed 2.5% boost. The solver represents one 480 V board on each active path and lumps the remaining
load at 13.8 kV. It includes modeled feeder and transformer losses. All four main outages were tested
with the 34.5 kV ties open.

| Arrangement after losing a main | Largest assigned demand on one main | Peak high-side loading on 120 MVA | Result |
|---|---:|---:|---|
| Original section pairs | 150 MW | 145.14% | Overload |
| Cross the B feeds of blocks 5 and 6, transfer only affected blocks | 125 MW | 119.02% | Overload |
| Cross those feeds and shift one healthy half-block | 100 MW | 94.42% | Within rating in all four cases |

The [transfer schedule](../../results/campus/transfers.csv) gives each path's MW assignment. For an A1
outage, blocks 1 and 3 transfer to B1, block 5 transfers to B2 and block 6 moves its B1 half to A2.
The [12 individual path outages](../../results/campus/path_outages.csv) reach 93.60% at most on any main.
These are steady-state results conditional on successful transfers. Controls, switching times, protection
and the physical feasibility of the new cable routes remain to be verified.

Each [50 MW block](../../results/campus/sizing.csv) includes 40 MW of IT load, 1.667 MW of UPS losses,
8 MW of electrical cooling input and 0.333 MW of auxiliaries. Modeled distribution losses increase the
campus draw at the grid connection to 301.42 MW normally and 302.03 MW after a coordinated main transfer.
The external planning model uses 300 MW. The [original pickup](../../results/campus/generator_steps.csv)
assumes all 21 sets and reaches full load in 40 s. The [three-train sensitivity](../../results/standby/summary.json)
uses 11 sets per train, tests the available grid connections and reaches 50 s in the worst original event.
The final design replaces it with four trains of ten sets ([layouts](../../results/standby_options/README.md)).

Run `python -m gridstudy.run_all --only campus,standby,packages,etap_raw,vendor_compare` to
rebuild the Python studies, [input table](etap_inputs.csv) and two exchange files. The
[cross-fed v30 RAW](../../results/etap/campus_crossfed_v30.raw) represents the revised intact topology
at nominal taps with one detailed board. The [harmonic section](../../results/etap/campus_harmonic_v30.raw)
uses one quarter of the minimum grid strength. The archived RAW is preserved. The experimental Excel
Open Format import created no elements and is outside the main workflow. After importing RAW, configure motor shares and
fault-study settings in ETAP. On this version, toggling the High/Medium short-circuit factor after changing
a lumped load's motor share refreshed a stale ANSI reactance.

[etap_read.ps1](../../gridstudy/crosscheck/etap_read.ps1) extracts saved study tables from a copy of each SQL Server
Compact result file. Set `-File` to the vendor result and `-Out` to the matching subfolder under `results/etap/`.
The study folders are `LF_Normal`, `SC_IEC_Max`, `SC_ANSI`, `AF_2002` and `AF_2018`. The native ETAP project
is not bundled. Fast-clearing arc energy and harmonics were not run in ETAP. These calculations are
screening examples only and do not approve protection settings or protective equipment.

## MATLAB R2024b and PSCAD 4.5

The three-phase MATLAB and PSCAD models use the same control method and a 100 µs sample period with one
sample of delay. Comparing the two checks network solution and time stepping. The controller gains still
need independent validation.

| Comparison | Result | Evidence |
|---|---|---|
| Grid-following control | Lowest stable SCR ranged from 2.50–2.95 in Python, 2.65–3.15 in MATLAB and 2.70–3.20 in PSCAD. | [All three programs](../../results/emt/matlab/comparison_min_scr.csv) |
| PSCAD grid strength sweep | 79 runs near the MATLAB thresholds. All 12 thresholds agreed within 0.05 SCR. Some grid-forming cases reached the search floor of 1.1. | [Sweep](../../results/emt/pscad/scr_runs.csv) and [limits](../../results/emt/pscad/min_scr.csv) |
| Deep dip and single-phase fault | All 32 cases met the final recovery criterion in both programs. Maximum difference in mean voltage during the fault was 0.00243 pu or less. | [Recovery metrics](../../results/emt/pscad/comparison_dips.csv) |
| Strong-grid limitation | Grid-forming control slips a pole before recovery at SCR 20 in the deep dip. Holding the angle improves this case but leaves problems in some single-phase faults. | [Limiter trial](../../results/emt/matlab/freeze.csv) and [other faults](../../results/emt/matlab/freeze_other_faults.csv) |

### Repeating the converter runs

1. From `gridstudy/crosscheck/matlab/` run `clear functions`, `clear part`, `run_emt` and `run_freeze` in MATLAB.
   [emt_abc.m](../../gridstudy/crosscheck/matlab/emt_abc.m) contains the model. Keep the MATLAB threshold table
   available for PSCAD case selection. The limiter script regenerates `freeze.csv` for the balanced dip.
   The additional `freeze_other_faults.csv` trial is archived without a separate run script.
2. Use PSCAD 4.5 with a compatible compiler. This study used GFortran 4.2.1.
   [bess_weakgrid.pscx](../../gridstudy/crosscheck/pscad/bess_weakgrid.pscx) and [bess_ctrl.f](../../gridstudy/crosscheck/pscad/bess_ctrl.f)
   contain the case and its control block.
3. From the repository root, run `python -m gridstudy.crosscheck.pscad_run prepare <folder>` in a fresh working folder.
   This prepares seven projects in three groups, `scr` and `dip` at 10 µs and `pwm` at 2 µs. Splitting the
   runs avoided the Windows handle limit encountered in longer batches.
4. Open each generated `.pscx` in PSCAD and press Run. Run projects sequentially because they share a port.
5. Run `python -m gridstudy.crosscheck.pscad_run collect <folder>`. The collector checks for missing files, grid mismatches,
   unequal trace lengths within a batch and missing values. The archive includes summaries and selected
   voltage traces. A fresh collection needs the individual PSCAD run files from step 4.
