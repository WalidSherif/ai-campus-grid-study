# Severe fault beside the converters

**Result.** The original fault cannot be simulated with the original generic model, and no step size, tolerance or
solver will change that: the model has no network solution at the instant of the fault. With a current-limited converter
model that sees a finite impedance, the same fault solves and the system stays synchronous. The original settings then
fail the acceptance criteria, because the voltage support continues after the voltage has returned and lifts the point
of interconnection (POI) to 1.337 pu. One change, withdrawing that support within about 2 ms, meets every criterion
(POI peak 1.186 pu). The margin is small, the change is also needed at the neighboring wind plant, and the equipment
data are assumed.

**The disturbance is unchanged** in every compared case: three-phase fault of 0.0001 pu at bus 3088 from 1.000 to
1.083 s, cleared by opening circuit L442, high renewables and low load, grid-forming battery of 200 MW.

## Why the original case has no solution

REGCA1 injects a current that is locked to the angle of its own terminal voltage. When the plant absorbs reactive
current before the fault and the low-voltage logic removes the active current, the transformer drop points against the
terminal voltage. A nonnegative terminal voltage then exists only if

    |V_POI| >= |Z_transformer| * |Iq|

| Quantity (pu, 100 MVA) | Value |
|---|---|
| Reactive current of the project plant before the fault | -0.780 (-80.4 MVAr) |
| POI voltage needed for a solution | 0.00975 |
| Largest POI voltage the whole network can give, for any converter angle | 0.00893 |
| Roots found from 60 random starts | 0 |
| ANDES result at the fault | -0.00310 at the plant terminal, residual 6e-13 |
| Closed form of the same negative root | -0.00310 |

The four possible causes, tested separately:

| Cause | Finding | Evidence |
|---|---|---|
| Numerical failure | No | ANDES converges in 4 iterations on the negative root. Steps of 1e-4, 1e-5 and 1e-6 s and a tolerance of 1e-8 give the same value. After row and column scaling the Jacobian is no worse conditioned at the fault (1.5e5) than before it (1.6e5). The root moves smoothly through zero near 0.00014 pu fault reactance. |
| Model inadequacy | **Yes** | The bound above, and a second solver with a different formulation stops at the same instant. A converter that keeps its current angle in its own reference frame has a solution at every voltage, including zero. |
| Control instability | No | The battery model (REGF1) has no unstable mode against the pre-fault or the faulted network. Its least damped mode is 54 Hz with a ratio of 0.21 during the fault. |
| Physical instability | No sign | With the improved model the rotor spread stays below 62.3 degrees and frequency above 59.98 Hz in every case. A bolted fault of 250 ms gives 62.6 degrees and 59.97 Hz. |

The existence boundary from the solver follows the formula within 4 % ([existence_boundary.csv](existence_boundary.csv)).
At the original fault, the project plant may absorb about 41 MVAr at most and the 288 MVA wind plant at bus 3092 about
3 MVAr. This is why a 1.05 pu target at the project alone still failed, at bus 3092, and why both targets at 1.05 pu solved.

Two further defects of the original setup do not cause the failure but affect the numbers:

- ANDES 2.0.0 leaves five settings on the 100 MVA base: Kqv, Iqh1, Rrpwr, Lvpl1 and Khv ([base_audit.csv](base_audit.csv)).
  The 880 MVA plant had a fault support gain of 0.23 instead of 2.0. The case with every value converted fails in the same way.
- The dynamic model holds the 34.5 kV terminal, not the POI, at the planned 1.031 pu. The POI starts at 1.041 pu and the
  plant absorbs 80 MVAr, against 263 MVAr in the plan.

REGF1 has no current limit. Its true transformer current was 4.09 pu of 200 MVA in the archived 0.005 pu retry (earlier
lower bound 3.49) and 5.49 pu with both targets at 1.05 pu. Those runs are numerically correct but not acceptable duty.

## Cases under the original fault

Full table: [mitigations.csv](mitigations.csv), 33 cases. Converter currents are in pu of 880 and 220 MVA.

| Case | Solves | POI peak (pu) | Plant current | Battery current | P back to 95 % (s) | Accepted |
|---|---|---|---|---|---|---|
| Original models and settings | **no** | | | | | no |
| Original models, both targets 1.05 pu | yes | 1.306 | 0.59 | 4.99 | 0.08 | no: overvoltage, battery current |
| Improved models, original settings | yes | 1.337 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| Active current priority | yes | 1.337 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| K = 1 | yes | 1.273 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| Plant limit 1.1 pu | yes | 1.335 | 1.10 | 1.50 | 0.06 | no: overvoltage |
| Recovery 1 pu/s | yes | 1.338 | 1.30 | 1.50 | 0.57 | no: overvoltage |
| No current below 0.10 pu | yes | 1.339 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| 10 ms voltage filter | yes | 1.308 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| Overvoltage response, 2 ms | yes | 1.294 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| Battery limit 1.2 pu | yes | 1.338 | 1.30 | 1.20 | 0.06 | no: overvoltage |
| Improved models, both targets 1.05 pu | yes | 1.350 | 1.30 | 1.50 | 0.06 | no: overvoltage |
| **Fast withdrawal of support, K = 2** | yes | **1.186** | 1.30 | 1.50 | 0.06 | **yes** |
| Fast withdrawal, K = 1 | yes | 1.172 | 1.30 | 1.50 | 0.06 | yes |
| K = 0 (reference) | yes | 1.162 | 1.30 | 1.50 | 0.07 | yes, but no fault support |

**Choice.** Fast withdrawal with the other settings unchanged: it needs one change, keeps the full support during the
fault, and settles in the EMT circuit. Current priority has no effect here because the low-voltage logic has already
removed the active current. In the selected case the plant reaches 19.1 kA and the battery 5.5 kA at 34.5 kV, which is
1.43 and 1.65 pu of their transformers. The battery stays at its limit for the full 83 ms ([currents.csv](currents.csv)).

**What changed during the work.** The first run used an inner current-loop lag of 10 ms and accepted the original
settings with a POI peak of 1.09 pu. The EMT circuit showed that this lag hides the overvoltage. It was replaced by
1 ms, the sum of the loop lags of the EMT model, and the original settings then failed. The acceptance limits were
written before the first comparison and were not changed. The EMT settling check, the exclusion of K = 0, the fast
withdrawal and the overvoltage response were added after it.

## Checks

| Check | Result |
|---|---|
| Against ANDES, five cases that both solve | Largest errors 0.0002 Hz, 0.0003 pu at the POI, 0.002 pu at the battery, 0.001 degrees ([solver_validation.csv](solver_validation.csv)) |
| Halved steps, and an implicit trapezoidal rule | POI peak within 0.0003 pu, same decisions ([step_check.csv](step_check.csv)) |
| Averaged EMT circuit at the same Thevenin equivalent (5,690 MVA) | Fault current 0.942 against 0.952 pu. One-cycle POI peak 1.066 against 1.061 pu. Peak converter current 1.315 pu for a limit of 1.300; with the 1.05 pu targets it reached 1.45 pu and stayed above the limit for 10 ms. Same decisions with half the step and another fault point ([emt_check.csv](emt_check.csv)) |
| Harder faults: bolted, 160 ms, 250 ms, bolted 250 ms | The selected case passes all criteria. At 250 ms the ride-through duty has expired, so the plant is allowed to trip ([stress.csv](stress.csv)) |

The EMT circuit contains the project plant only. An overvoltage response without enough filtering oscillated at about
170 Hz there while the phasor model showed nothing, so fast voltage functions must be confirmed in EMT.

## Sensitivity of the selected case

38 single changes ([sensitivity.csv](sensitivity.csv)). These fail the POI limit of 1.20 pu:

| Change | POI peak (pu) |
|---|---|
| Withdrawal filter 4 ms, 8 ms | 1.237, 1.291 |
| Inner current-loop lag 0.5 ms | 1.239 |
| Filter reactance 0.25 pu | 1.216 |
| K = 4 | 1.208 |
| Withdrawal at the project only, bus 3092 unchanged | 1.209, and 1.388 at the bus 3092 terminal |

Larger current limits (1.5 pu plant, 2 and 3 pu battery) exceed the adopted current limits and hardly change the voltage.
The PLL, its freeze level, the ramp and the battery settings do not change the decision.

## Acceptance criteria

Defined in `CRITERIA` in `gridstudy/stability/fault_study.py`.

| Criterion | Limit | Basis |
|---|---|---|
| POI voltage after clearing | at most 1.20 pu, and at most 1.0 s at or above 1.10 pu | PRC-029-2, Table 1 [1] |
| Active power restored | 95 % within 1.0 s of the voltage return | PRC-029-2, R2.5 [1]; the 5 % tolerance is ASSUMED |
| Battery current | 1.50 pu | Lower end of the documented range, 1.5 to 3 [2] |
| Plant current | 1.30 pu | The study's own setting |
| Terminal voltage | at most 1.40 pu, and at most 15 ms above 1.20 pu | ASSUMED, similar to published summaries of IEEE 2800-2022; the standard itself was not read |
| Voltage back to 0.90 to 1.10 pu | within 1.0 s | ASSUMED |
| Frequency | at least 59.3 Hz | ASSUMED first load-shedding step |
| Synchronism, damping, final state, residual | see code | Study limits |

## Limits

- Filter reactance, current loop, PLL, measurement filters and the withdrawal function are ASSUMED, not vendor data.
  EPRI states that generic models of this kind are not adequate for designing ride-through systems [3]. A design needs the
  manufacturer's validated EMT model.
- The peaks are phasor magnitudes. The EMT circuit shows a peak of 1.35 pu at the plant terminal for less than a
  cycle while the breaker poles open. Transformer saturation and arresters are not modeled.
- The change must also be made at the wind plant at bus 3092, which the project does not own.
- **The region is not cleared.** The other 96 converter plants keep the original generic model. After clearing, 107 other
  transmission buses exceed 1.20 pu for up to about 20 ms (highest 1.32 pu) in the selected case, and 1.30 pu even with
  K = 0. With those plants on the new model as well, the highest is 1.17 pu and the POI peak is 1.13 pu.
- The battery limiter was checked in the full network, not in EMT. Unbalanced faults were not studied.

## Reproduce

    python -m gridstudy.stability.fault_study all
    python -m pytest tests/test_fault_study.py

The stages are root, validate, cases, emt, select, checks, stress, sensitivity and report. All of them take about 32
minutes with five processes. Waveforms of every solved case are in `waves/` (voltages, P, Q, currents, limiter flags).

## References

1. North American Electric Reliability Corporation, *PRC-029-2: Frequency and Voltage Ride-through Requirements for
   Inverter-Based Resources*, 2026. https://www.nerc.com/globalassets/standards/reliability-standards/prc/prc-029-2.pdf
2. W. Du et al., *Model Specification of Droop-Controlled, Grid-Forming Inverters (REGFM_A1)*, PNNL-35110, Pacific Northwest National
   Laboratory, 2023. https://www.pnnl.gov/main/publications/external/technical_reports/PNNL-35110.pdf
3. Electric Power Research Institute, *Model User Guide for Generic Renewable Energy System Models*, 3002006525, June 2015,
   section 2.9. https://transmission.bpa.gov/business/operations/GridModeling/Model%20User%20Guide%20for%20Generic%20Renewable%20Energy%20System%20Models.pdf
4. PowerWorld Corporation, *Machine Model: REGC_C*, web help.
   https://www.powerworld.com/WebHelp/Content/TransientModels_HTML/Machine%20Model%20REGC_C.htm
