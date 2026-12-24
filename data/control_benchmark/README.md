# Fixed inputs for the control comparisons

These two schedules preserve the original Wadsworth–Abilene operating points used in the battery, stabilizer and AI load experiments. The 36-event matrix and grid-forming fault diagnostics hold the initial dispatch fixed so changes in controls and time step can be interpreted. The files contain active power in MW, generator indices and each case's additional line ratings. The common ratings are in [network.json](network.json). The reference includes the Seguin rating. A thermal rating changes loading percentages without changing the network admittance.

The optimization and AC screens use the [updated costed schedules](../../results/optimize/). The separate [dispatch replay](../../results/dispatch_check/) rebuilds the revised cases for the peak trip, damping and load swings. Use that replay for claims about the revised schedule. The commercial exports and the fixed control cases describe their respective benchmark inputs only.

Run `python -m gridstudy.run_all --only dispatch_check` to repeat the revised comparison. Run `python -m gridstudy.run_all --only dynamics,dynamics_long,stabilize,ai_load,rms_recovery` for the original control experiment.
