# All measures together

**Result.** The final configuration passes every study in one consistent model: the secured dispatch, the uprates, the
shared voltage support, power system stabilizers, the revised converter control and no battery. One criterion is missed:
after a fault at the campus with low load, frequency settles 0.025 Hz high, outside the 0.02 Hz band, because no secondary
control is modeled.

## Steady state

Four snapshots, with and without the project, each with all 3,206 single-branch outages ([security.csv](security.csv)).

| Snapshot | Highest loading after an outage, first (%) | With rating margin (%) | Violations | Voltage range after outages (pu) |
|---|---|---|---|---|
| System peak | 99.5 | 95.0 | 0 | 0.906 to 1.093 |
| Evening peak | 100.3 (one violation) | 95.0 | 0 | 0.920 to 1.094 |
| High renewables, low load | 94.7 | 94.7 | 0 | 0.906 to 1.091 |
| Lightest load | 93.2 | 93.2 | 0 | 0.930 to 1.099 |

The earlier design loaded one branch to 99.994 % after an outage. That passes the rule and leaves no room for error, so 32
branches were uprated to hold every loading below 95 % ([margin_uprates.csv](margin_uprates.csv)): 242 million USD, needed
with or without the project. Five outages disconnect up to 43 MW of load on radial lines, as in the original grid.

## Dynamics

| Check | Result | File |
|---|---|---|
| Damping of the slowest-damped mode, with stabilizers on units of 200 MVA and above | 7.6 % at peak, 5.1 % with high renewables (0.8 % and 0.02 % without) | [damping.csv](damping.csv) |
| Faults at both connection points, loss of the campus, loss of all solar and wind | All runs stable, frequency between 59.86 and 60.05 Hz | [events.csv](events.csv) |
| Campus leaves, returns or stays after a voltage dip, area loss of 1,552 to 1,558 MW of similar load | All runs finish, frequency up to 60.43 Hz | [ride_through.csv](ride_through.csv) |
| Campus load swinging by 150 MW at the worst frequency (1.1 Hz) for 40 s | Frequency moves by 17 mHz | [swing_time.csv](swing_time.csv) |
| Largest plant trips, all 24 blocks | At least 59.33 Hz | [reserve_check](../reserve_check/README.md) |

## Severe fault

The disturbance is the original one: a three-phase fault of 0.0001 pu beside the converters, cleared after 83 ms by opening
the line. The voltage at the connection point may reach 1.20 pu. A control must pass the original, the bolted and a 160 ms
fault in the network simulation, and it must stay damped in a circuit model with the fast converter dynamics
([fault_candidates.csv](fault_candidates.csv), [fault_circuit.csv](fault_circuit.csv)).

| Control | Highest voltage, original fault (pu) | 160 ms fault (pu) | Damping of the fast mode, on this and on a 1.5 times weaker network (%) | Accepted |
|---|---|---|---|---|
| Original settings on the current-limited model | 1.384 | 1.386 | 14.9, 5.8 | no: voltage |
| Fast withdrawal, 2 ms filter | 1.212 | 1.213 | -4.6, -14.6 | no: voltage, damping |
| Fast withdrawal, 1 ms filter | 1.181 | 1.182 | -9.7, -18.9 | no: damping |
| Fast withdrawal, half the gain, 1 ms filter | 1.186 | 1.188 | 2.1, -6.7 | no: damping |
| **Single withdrawal** | **1.184** | **1.185** | **14.9, 5.8** | **yes** |

**Correction made on the way.** The 1 ms filter was selected first, because it passed every criterion in the network
simulation. The circuit model then showed a lasting oscillation at 156 Hz with 0.17 pu of current, which the first version
of the settling check had accepted. The check was made stricter: at least 5 % damping, also on a weaker network, and at most
0.02 pu left after 50 ms. The single withdrawal is the only control that passes both parts. It lowers the voltage support
once, when the voltage returns, and then leaves the original slow loop as it was. The same rule selects it on the first
schedule as well ([fault_study](../fault_study/README.md)).

Active power is back after 57 ms and the plant current stays at its limit of 1.30 pu. Seventeen checks change the hour, the
battery, the schedule, the time step or one constant ([severe_fault.csv](severe_fault.csv)). Fourteen pass:

| Check that fails | Result | Reason |
|---|---|---|
| Withdrawal after a rise of 0.1 pu instead of 0.2 pu | 1.223 pu | The current of the plant itself raises its terminal by about 0.14 pu during the fault, so the withdrawal is used too early. The setting must stay above that. |
| Selected control at the project plant only | 1.222 pu | The wind plant next to the connection keeps pushing the voltage up. Both plants need the change. |
| Fault at the campus, low load | 60.025 Hz at the end | The band is 0.02 Hz. No secondary frequency control is modeled. |

PSCAD and MATLAB repeat the plant model in [emt/fault_plant](../emt/fault_plant/README.md).

## Limits

- The margin to 1.20 pu is 0.015 pu, and the converter constants are assumed. A design needs the manufacturer's model.
- The plant loses damping at about 1.9 times the network impedance (a short-circuit ratio near 2.9), with the original and
  with the new control.
- Other converter plants keep the generic model. They still produce short peaks of up to 1.33 pu elsewhere on the high-voltage
  grid. With the new model at every plant the highest value is 1.17 pu.
- The neighboring wind plant at bus 3092 needs the same control, and the project does not own it.
- Four snapshots for the outage study, single outages only.

Reproduce with `python -m gridstudy.run_all --only integrated,integrated_dynamics,integrated_fault`.
