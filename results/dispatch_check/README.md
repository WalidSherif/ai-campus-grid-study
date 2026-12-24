# Dynamic checks on the revised dispatch

The [selected schedule](input.json) uses Wadsworth and Abilene with two additional rating increases and no storage. The reference includes its own Seguin rating. Both AC operating points use the capacitor settings from the [original AC comparison](../validate/summary.csv). The economic schedule allows idle machines to regulate voltage. The peak and light-load support packages have different operating points.

## What to compare

- [Alvin plant trip](trips.csv) covers 60 seconds without the project, with the project, and with the available responsive thermal headroom [redistributed](reserve.csv). The 60-second minima for the two project runs are 58.11 and 58.22 Hz. Their final samples are 58.12 and 58.23 Hz. The [power balance](balance.csv) compares static governor droop estimates at the final frequency with the power lost. It does not measure actual governor output or establish equilibrium. The simulation omits load shedding.
- [Headroom without the project](reserve_reference.csv) is 1,536 MW against 836 MW with it. The planning model has no reserve constraint, so this difference is a side effect of the schedule. Compare the two unmodified trips with that in mind.
- [Additional thermal headroom](raised.csv) raises other machines' output to free the units with governor response. The [fourth trip](trip_raised.csv) uses this schedule. Hydro keeps its scheduled output. The reported fuel changes apply to the peak hour only. This check does not establish reserve availability under all network outages.
- [Damping](damping.csv) uses selected modes around five frequency shifts. The [full spectrum](../stability/eigenvalues.csv) counts complex-conjugate modes separately. Their least damping agrees for Plan F before stabilizers.
- [Sinusoidal response](swing_response.csv) measures changes in aggregate tie-line flow per MW of campus demand. The largest response without stabilizers sets the frequency for both nonlinear [square-wave runs](swing_time.csv).
- [Saved traces](waves/) keep every fourth integration sample. For comparison with the [fixed benchmark](../../data/control_benchmark/README.md), the report uses half the peak-to-peak tie flow over the same two cycles immediately before 40 seconds. The full simulation can capture additional peaks between saved samples.

Reproduce with `python -m gridstudy.run_all --only dispatch_check,stability,report,portfolio` after rebuilding the economic and AC cases. These tests use generic controls and synthetic machine data.
