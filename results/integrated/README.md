# All measures together

**Result.** The final configuration passes its tests in one consistent model: the secured dispatch, the uprates, the
shared voltage support, power system stabilizers, the revised converter control and no battery. Four margins are thin: the
lowest voltage after an outage (0.9001 pu, limit 0.90), the voltage after the severe fault (1.186 pu, limit 1.20), the
frequency after a fault at the campus with low load (60.018 Hz, limit 60.02) and the grid voltage when all large loads of the
area leave together (1.098 pu, limit 1.10).

## Steady state

All 24 blocks of the year, with and without the project, each with all 3,206 single-branch outages. The equipment was designed
at four of them ([security.csv](security.csv)):

| Snapshot | Highest loading with Plan F, first (%) | With rating margin (%) | Outages with violations, first and final | Voltage range after outages (pu) |
|---|---|---|---|---|
| System peak | 110.2 | 94.9 | 11, 0 | 0.900 to 1.093 |
| Evening peak | 115.7 | 93.7 | 15, 0 | 0.916 to 1.093 |
| High renewables, low load | 98.4 | 93.2 | 0, 0 | 0.908 to 1.088 |
| Lightest load | 97.1 | 93.2 | 0, 0 | 0.927 to 1.077 |

- **The 20 other blocks** ([other_blocks.csv](other_blocks.csv)). The design of the four points kept every branch within its rating, but one reached
  99.6 %. Uprates for six more branches bring the highest loading of all 153,888 cases to 95.0 %. In 143 cases (16 different
  outages) the voltage first ends outside its limits, at 0.833 to 1.127 pu. Existing capacitor banks then switch in quarter sections until it is within
  them, one bank in 143 of the 143 cases ([other_blocks_near_limit.csv](other_blocks_near_limit.csv)). The final range is 0.9001 to 1.0993 pu.
- **Rating margin.** 50 uprates hold every loading at 95 % of the MVA rating or less ([margin_uprates.csv](margin_uprates.csv)), 44 from the
  four points and 6 from the other blocks: 421 million USD, needed with or without the project. In terms of current the highest
  loading is 96.4 %.
- **Voltage support at low load.** With the secured dispatch, three outages violate the voltage limits at low load if the
  750 Mvar for the peak hours are switched off. The devices stay in service all year. The existing 70 Mvar bank at Alice then
  has to open after the loss of the line to Bishop ([low_load_voltage.csv](low_load_voltage.csv)).
- **Islands.** 3,600 of the 25,648 calculations separate a small part of the grid, mostly a plant behind its only
  transformer. Five outages at each point disconnect up to 43 MW of load on radial lines, as in the original grid.

## Dynamics

| Check | Result | File |
|---|---|---|
| Damping of the slowest-damped mode, with stabilizers on units of 200 MVA and above | 7.6 % at peak, 14.6 % with high renewables (0.8 % and 0.02 % without) | [damping.csv](damping.csv) |
| Faults at both connection points, loss of the campus, loss of all solar and wind | All runs stable, frequency at least 59.86 Hz and at most 60.04 Hz at the end | [events.csv](events.csv) |
| Campus leaves, returns or stays after a voltage dip, area loss of 1,552 to 1,558 MW of similar load | All runs finish, frequency up to 60.31 Hz | [ride_through.csv](ride_through.csv) |
| Campus load swinging by 150 MW at the worst frequency (1.1 Hz) for 40 s | Frequency moves by 17 mHz | [swing_time.csv](swing_time.csv) |
| Same runs with every converter setting on its plant rating | 17 of 18 runs finish, no limit is missed. The fault at Abilene with high renewables stops in ANDES, see the severe fault below | [converter_base.csv](converter_base.csv) |
| Largest plant trips, all 24 blocks | At least 59.32 Hz | [reserve_check](../reserve_check/README.md) |

## Severe fault

The disturbance is the original one: a three-phase fault of 0.0001 pu beside the converters, cleared after 83 ms by opening
the line. The voltage at the connection point may reach 1.20 pu. A control must pass the original, the bolted and a 160 ms
fault in the network simulation, and it must stay damped in a circuit model with the fast converter dynamics
([fault_candidates.csv](fault_candidates.csv), [fault_circuit.csv](fault_circuit.csv)).

| Control | Changes | Highest voltage of three faults (pu) | Damping on a network 1.5 times weaker, first and retuned loop (%) | Accepted |
|---|---|---|---|---|
| Original settings on the current-limited model | 0 | 1.403 | -4.5, 15.8 | no: voltage |
| Fast path, 2 ms filter | 1 | 1.220 | -25.5, 15.1 | no: voltage |
| Fast path, 1 ms filter | 1 | 1.186 | -29.0, 12.7 | yes |
| Single withdrawal, 2 ms filter | 1 | 1.192 | -4.5, 15.8 | yes |
| **Single withdrawal, 1 ms filter** | 1 | **1.186** | -4.5, **15.8** | **yes, selected** |
| Single withdrawal, 2 ms, with overvoltage response | 2 | 1.187 | -4.5, 15.8 | yes |
| Fast path, 1 ms, half the gain | 2 | 1.196 | -16.5, 15.2 | yes |

Four more settings fail. The rule takes the accepted setting with the fewest changes and then the lowest voltage. The single
withdrawal leads the permanent fast path by only 0.0002 pu. It keeps more damping at twice the network impedance, 13.5 %
against 6.6 %.

**Two plants at one connection.** The circuit model first held the project plant alone and showed 14.5 % damping. The existing
wind plant feeds the same connection. With both plants the damping falls to 4.0 %, and below zero on a network 1.5 times
weaker, with every voltage control. The current loop was therefore retuned at both plants, from 300 to 500 Hz with a voltage
feed-forward filter of 20 Hz instead of 400 Hz. This was the smallest change among 18 tunings that keeps at least 5 % damping
from 0.5 to 2 times the network impedance ([fault_circuit.csv](fault_circuit.csv)).

**Static compensators.** The 34 new devices use the same converter model with a current limit. With the generic model the
voltage reaches 1.195 pu.

Active power is back after 57 ms and the plant current stays at its limit of 1.30 pu. Nineteen checks change the hour, the
battery, the schedule, the time step or one constant ([severe_fault.csv](severe_fault.csv)). Seventeen pass:

| Check that fails | Result | Reason |
|---|---|---|
| Withdrawal after a rise of 0.1 pu instead of 0.3 pu | 1.226 pu | The current of the plant itself raises its terminal by up to 0.14 pu during the fault, so the withdrawal is used too early. The setting must stay above that. |
| Selected control at the project plant only | 1.234 pu | The wind plant next to the connection keeps pushing the voltage up. Both plants need the change. |

PSCAD and MATLAB repeat the plant model in [emt/fault_plant](../emt/fault_plant/README.md).

## Limits

- The margin to 1.20 pu is 0.014 pu, and the converter constants are assumed. A design needs the manufacturer's model.
- With the retuned loop the damping falls below 5 % at about 2.4 times the network impedance (a short-circuit ratio of both
  plants near 1.6, against 4.0).
- Other converter plants keep the generic model. They still produce short peaks of up to 1.33 pu elsewhere on the high-voltage
  grid. With the new model at every plant the highest value is 1.18 pu.
- The neighboring wind plant at bus 3092 needs the same control and current loop, and the project does not own it.
- Single outages only. The bank that switches is found with the network model, so a real grid needs an automatic control or an
  operating procedure for it. The lowest voltage of 0.9001 pu leaves no room for a model error.

Reproduce with `python -m gridstudy.run_all --only integrated,other_blocks,integrated_final,integrated_dynamics,integrated_fault`.
