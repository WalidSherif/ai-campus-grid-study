# Severe fault on the renewable plants in PSCAD and MATLAB

**Result.** PSCAD's solver and a separate MATLAB model repeat the averaged circuit of the severe fault. With the selected
control and the retuned current loop, the highest one-cycle voltage at the terminal of the project plant is 1.070 pu in all
three programs, and no oscillation is left. With the first current loop, all three show a lasting oscillation on a weaker network.

The circuit holds the 880 MVA project plant and the existing 288 MVA wind plant, each with its filter and transformer, at the
same connection. The rest of the final configuration (high renewables, low load) is a Thevenin equivalent. The fault is
three-phase at the connection, and the faulted line opens afterwards. Python uses a continuous control in a rotating frame.
PSCAD and MATLAB solve the three phases separately with a sampled control: 100 us sampling and one sample of delay.

| Case | Voltage peak, one cycle (pu): Python, MATLAB, PSCAD | Highest current (pu) | Oscillation left after 50 ms (pu) |
|---|---|---|---|
| Original settings, first loop | 1.206, 1.209, 1.209 | 1.351, 1.365, 1.369 | 0.062, 0.015, 0.014 |
| **Selected control, retuned loop** | 1.070, 1.070, 1.070 | 1.390, 1.394, 1.398 | 0.005, 0.005, 0.005 |
| Selected, 160 ms fault | 1.067, 1.067, 1.066 | 1.390, 1.394, 1.398 | 0.005, 0.005, 0.005 |
| Selected, network 1.5 times weaker | 1.056, 1.058, 1.058 | 1.392, 1.395, 1.399 | 0.006, 0.006, 0.006 |
| Selected control, first loop, network 1.5 times weaker | 1.101, 1.098, 1.099 | 1.310, 1.366, 1.371 | 0.117, 0.069, 0.074 |

All values are in [comparison.csv](comparison.csv). Halving the PSCAD time step changes the peak by 0.0004 pu. The programs
agree on the voltage peak within 0.003 pu and on the highest current within 0.06 pu.

What the comparison shows about duty:

- The limiter holds the current reference at 1.30 pu. The real current passes it by up to 8 % for a moment (1.40 pu). The
  bridge must carry that.
- The momentary terminal voltage reaches 1.26 pu for less than a cycle while the breaker poles open, and 1.39 pu with the
  original settings.

## Limits

- Two plants and a fixed network equivalent. The equivalent holds all other plants at their state before the fault, so the
  voltage peaks are lower than in the full-network simulation (1.18 pu at the connection point), which decides.
- Averaged bridge, no switching, no transformer saturation, no surge arresters, balanced fault.
- The network files that the PSCAD canvas generates were written by a script and built with PSCAD's compiler and solver.
  The build was checked by repeating an earlier PSCAD case, with identical printed results. The case was not drawn or
  opened on the canvas.

Reproduce with the commands at the top of `gridstudy/crosscheck/fault_plant.py`.
