# Largest plant trips on the secured dispatch

**Result.** All 96 simulated trips on the full 2,000-bus dynamic model stay above 59.3 Hz. The lowest value is 59.321 Hz
with the project and 59.317 Hz without it, so the smallest margin is 0.017 Hz. The first dispatch reached 58.1 Hz.

The two largest plants were tripped in each of the 24 blocks, with and without the project ([trips.csv](trips.csv)). The
runs last 60 s at the four main operating points and 30 s in the others, and the lowest value lies inside every run. Two
plants are needed: the simple model ranks Brownsville as the worst loss in some blocks, and in ANDES another plant is worse. Waveforms are in `waves/`.

| Check | Result |
|---|---|
| ANDES against the simple frequency model of the planner | The simple model is 0.017 Hz too low to 0.038 Hz too high for 82 trips. In the 14 trips of 4192 Brownsville the frequency stays 0.19 to 0.31 Hz higher in ANDES, because the voltage nearby falls and the load falls with it |
| MATLAB against the same frequency model, 16 trips | Within 1.7e-6 Hz over the whole curve ([matlab/comparison.csv](matlab/comparison.csv)) |

The Brownsville trips show that the simple model is on the safe side there. Its error on the other side is at most
0.038 Hz, less than the 0.05 Hz between the design target of 59.35 Hz and the limit.

**Voltage after the loss of Brownsville.** The weakest bus ends the run at 0.89 to 0.92 pu, below 0.90 pu in eight of the 14
trips, with and without the project. The loss of a whole plant is an extreme event, for which the study secures the
frequency and not every local voltage. The bank switching of the outage study is not modeled in these runs.

Limits: loads follow voltage as constant impedances in ANDES, governor data are typical values, and no load shedding,
secondary control or plant protection is modeled.

Reproduce with `python -m gridstudy.run_all --only reserve_check,frequency_check`. The MATLAB part is
`gridstudy/crosscheck/matlab/run_frequency.m`.
