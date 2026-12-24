# Severe fault on the renewable plant in PSCAD and MATLAB

**Result.** PSCAD's solver and a separate MATLAB model repeat the averaged circuit of the severe fault. With the selected
control, the single withdrawal, the one-cycle voltage peak at the plant terminal is 1.064 pu in all three programs, and the
current settles. The control that was selected before it oscillates at 156 Hz in all three.

The circuit is the 880 MVA plant with its filter and transformer behind the Thevenin equivalent of the final
configuration (high renewables, low load), a three-phase fault at the connection point and the faulted line that opens
afterwards. Python uses a continuous control in a rotating frame. PSCAD and MATLAB solve the three phases separately
with a sampled control: 100 us sampling and one sample of delay.

| Case | Voltage peak, one cycle (pu): Python, MATLAB, PSCAD | Highest current (pu) | Oscillation left after 50 ms (pu) |
|---|---|---|---|
| Original settings | 1.202, 1.205, 1.205 | 1.371, 1.387, 1.387 | 0.005, 0.004, 0.004 |
| Withdrawal with 1 ms filter (earlier choice) | 1.092, 1.090, 1.090 | 1.309, 1.365, 1.369 | 0.173, 0.166, 0.167 |
| **Single withdrawal (selected)** | 1.064, 1.064, 1.064 | 1.309, 1.365, 1.369 | 0.006, 0.006, 0.006 |
| Single withdrawal, 160 ms fault | 1.063, 1.066, 1.066 | 1.309, 1.365, 1.369 | 0.006, 0.006, 0.006 |
| Single withdrawal, network 1.5 times weaker | 1.071, 1.061, 1.062 | 1.310, 1.366, 1.371 | 0.030, 0.012, 0.012 |

All values are in [comparison.csv](comparison.csv). Halving the PSCAD time step changes the peak by 0.0001 pu. The programs
agree on the voltage peak within 0.003 pu, and within 0.010 pu on the weaker network.

What the comparison shows about duty:

- The limiter holds the current reference at 1.30 pu. The real current passes it by up to 7 % for a moment (1.39 pu), in the
  sampled models more than in the continuous one. The bridge must carry that.
- The instantaneous terminal voltage reaches 1.39 pu for less than a cycle while the breaker poles open.

## Limits

- One plant and a fixed network equivalent. The equivalent holds the other plants at their state before the fault, so the
  voltage peaks are lower than in the full-network simulation (1.18 pu at the connection point), which decides.
- Averaged bridge, no switching, no transformer saturation, no surge arresters, balanced fault.
- The network files that the PSCAD canvas generates were written by a script and built with PSCAD's compiler and solver.
  The build was checked by repeating an earlier PSCAD case, with identical printed results. The case was not drawn or
  opened on the canvas.

Reproduce with the commands at the top of `gridstudy/crosscheck/fault_plant.py`.
