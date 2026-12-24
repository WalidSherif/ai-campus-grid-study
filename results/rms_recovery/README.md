# Renewable interconnection fault in the high-renewables block

Run `python -m gridstudy.stability.rms_recovery` from the project root after preparing Plan F. The module writes only to this directory. The [Stage 6 archive](../dynamics/events.csv) holds the same event at the coarser time step of 8.33 ms, with the fault reactance of 0.005 pu.

All cases use the same full network, 200 MW grid-forming battery at zero initial MW, renewable dispatch, three-phase fault at 1.000 s and circuit L442 opening at clearance at 1.083 s.

Two cases completed the full 15 seconds with positive voltages and passed the stability and step-size checks. The table uses each pair's finer run. The original severe fault at the original control settings remains inconclusive.

| Case | Frequency nadir (Hz) | POI minimum during fault (pu) | POI peak after clearance (pu) | Battery terminal peak (pu) | Battery peak current lower bound (pu) |
|---|---:|---:|---:|---:|---:|
| Impedance retry | 59.99399 | 0.23166 | 1.280 | 1.475 | 3.49 |
| Coordinated controls | 59.99052 | 0.00587 | 1.306 | 1.440 | 5.46 |

**The high voltage and current duty requires equipment-specific review.** Stability in this model does not establish a safe operating setting.

## Cases and interpretation

| Case | Fault reactance (pu) | Project target (pu) | Generator at bus 3092 | Purpose |
|---|---:|---:|---|---|
| `original` | 0.0001 | 1.03056 | Original target | Diagnose the first fault-on step, ending at 1.0001 s |
| `retry` | 0.005 | 1.03056 | Original target | Recompute the archived impedance retry over 15 s |
| `setpoint` | 0.0001 | 1.05000 | Original target | Change the project generator target and REECB1 reference together |
| `setpoint_refined` | 0.0001 | 1.05000 | Original target | Resolve the battery terminal angle change around 16 ms after inception |
| `coordinated` | 0.0001 | 1.05000 | 1.05000 pu | Change both generators' targets and matching REECB1 references |

The two generator transformers share the faulted interconnection at bus 3088. Raising the project's target reduces its pre-fault reactive absorption but changes the reactive dispatch of the nearby generator at bus 3092. The latter then reaches a negative terminal voltage magnitude in the first milliseconds of the fault. Its REGCA1 and REECB1 models respond to that magnitude, so changing the sign in saved data would be physically invalid. Both project-only variants are excluded from stability conclusions.

Each 15 s case has an independently solved `_fine` counterpart. For `setpoint_refined` and `coordinated`, steps are additionally limited to 50 and 25 µs from 12 to 20 ms after inception. This resolves the rapid change in battery terminal angle without changing the controls. None of these sensitivities establishes a 15 s response to the 0.0001 pu fault with the original targets. Coordinated operation would require agreement with the other plant.

## Operating assumptions and limitations

The [pre-fault power flows](prefault.csv) use the Stage 6 PV initialization limits of ±99 pu. The project and existing generator reactive outputs were also checked against their planning ranges independently. Coordinated operation changes the project's reactive output from −80.36 to +15.72 MVAr and bus 3092 from −0.93 to +1.83 MVAr. These outputs fall within the planning ranges of ±262.95 and −28.8 to +42.6 MVAr respectively. The battery remains at zero MW but changes from −21.67 to −37.63 MVAr. Its voltage target stays at 1.03056 pu. The two-site setting has only been studied for this initial dispatch and disturbance.

The generic REGF1 control uses ±220 MVAr reactive settings and does not enforce a converter hardware current cap. For the battery transformer, the peak current is **at least** the maximum absolute difference of terminal voltage magnitudes divided by the magnitude of its series impedance, 0.002 + j0.10 pu on 200 MVA. This bound follows from the reverse triangle inequality with unity tap and no shunt. It does not require voltage angles. The `bess_current_lower_bound_pu` column reports this bound for admissible completed waveforms. A real controller may limit current, changing the simulated response.

## How to read the evidence

- [events.csv](events.csv) gives the settings, solver outcome, terminal voltages and screening metrics per run. [summary.json](summary.json) compares independently solved pairs. Each `.npz` contains all accepted output times in seconds. The arrays `f`, `vl`, `vr` and `angle` give centre-of-inertia frequency (Hz), campus and renewable interconnection voltages (pu), and maximum absolute rotor deviation from the centre of inertia (degrees). Terminal voltages are measured **behind** their respective transformers.
- Each `*_initialization.csv` contains Newton solutions for the fault-on algebraic variables at frozen differential states. These rows are initial guesses at one instant. The shunt changes only within that calculation. The actual time integration always uses the case's stated fault impedance. At clearance the pre-fault bus angles serve as initial guesses alongside the algebraic estimates already used by ANDES.
- The original RE converter initially absorbs reactive current. Its low-voltage active current drops to zero. Ignoring transformer resistance gives the necessary lower bound `V_POI ≥ X_GSU × |Iq|` for a nonnegative terminal magnitude. The original frozen-state solution is below this bound. A small Newton residual alone cannot make a negative voltage magnitude admissible.
- The trapezoidal integration uses a Newton tolerance of 0.00001 and up to 35 iterations. It disables the chattering shortcut. Nominal step caps are 8.333 and 4.167 ms, reduced to 0.500 and 0.250 ms from just before the fault through 150 ms after clearance. ANDES can reduce steps further. Samples at exactly 1.083 s precede clearance.
- A completed trajectory requires initialization, both switches, circuit opening, successful integration to 15 s, finite output, increasing times and positive bus magnitudes above 0.000001 pu. The Stage 6 screen checks rotor separation from the centre of inertia and settling or decay of the campus voltage swing. The step comparison separately checks frequency extrema and endpoint within 0.001 Hz, peak rotor deviation within 0.2°, and selected voltage extrema and endpoints within 0.005 pu. These study tolerances quantify numerical repeatability.

Generic converter controls, assumed parameters and the absence of equipment-specific protection curves limit interpretation. Check transient overvoltage and current capability against validated equipment models before selecting a control setting. A passing stability screen does not establish equipment ride-through.
