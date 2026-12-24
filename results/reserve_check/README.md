# Largest plant trips on the secured dispatch

**Result.** All 56 simulated trips on the full 2,000-bus dynamic model stay above 59.3 Hz. The lowest value is 59.33 Hz
with the project and 59.34 Hz without it. The first dispatch reached 58.1 Hz.

The two largest plants were tripped in each of the 24 blocks, plus named trips of 60 s, with and without the project
([trips.csv](trips.csv)). Waveforms are in `waves/`.

| Check | Result |
|---|---|
| ANDES against the simple frequency model of the planner | Lowest frequency within -0.024 to +0.014 Hz for 46 trips. The 10 trips of 4192 Brownsville end 0.24 to 0.28 Hz higher in ANDES, because the voltage nearby falls to 0.87 pu and the load falls with it |
| MATLAB against the same frequency model, 16 trips | Within 1.5e-6 Hz over the whole curve ([matlab/comparison.csv](matlab/comparison.csv)) |

The Brownsville trips show that the simple model is on the safe side there. Its error on the other side is at most
0.024 Hz, less than the 0.05 Hz between the design target of 59.35 Hz and the limit.

Limits: loads follow voltage as constant impedances in ANDES, governor data are typical values, and no load shedding,
secondary control or plant protection is modeled.

Reproduce with `python -m gridstudy.run_all --only reserve_check,frequency_check`. The MATLAB part is
`gridstudy/crosscheck/matlab/run_frequency.m`.
