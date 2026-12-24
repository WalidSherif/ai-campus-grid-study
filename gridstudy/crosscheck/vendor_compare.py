"""Compare every saved export of a commercial program with the Python result again. No commercial program is started.

First design: PowerFactory, PSS/E, ETAP and the harmonics. Final design: PowerFactory and PSS/E on the grid, PowerFactory and
ETAP on the campus, MATLAB on the frequency events, and MATLAB and PSCAD on the severe fault. The Python side of the exchange
files must exist (stages final_check, frequency_check, fault_plant and campus_revised). A missing export stops the run.
Run: python -m gridstudy.crosscheck.vendor_compare
"""
import subprocess, sys

RUNS = [
    ("first design, PowerFactory grid", "pf_plan compare"),
    ("first design, PSS/E", "psse_check compare"),
    ("campus, ETAP, first and final design", "etap_check"),
    ("first design, PowerFactory harmonics", "harm_check"),
    ("final design, PowerFactory and PSS/E grid", "final_check compare"),
    ("final design, cause of the ground-fault difference", "final_check ground"),
    ("final design, PowerFactory campus", "campus_check compare"),
    ("final design, MATLAB frequency", "frequency_check compare"),
    ("final design, MATLAB and PSCAD severe fault", "fault_plant compare"),
]


def main():
    failed = []
    for what, call in RUNS:
        print(f"\n--- {what}: {call}", flush=True)
        if subprocess.run([sys.executable, "-W", "ignore", "-m", *f"gridstudy.crosscheck.{call}".split()]).returncode:
            failed.append(call)
    if failed:
        sys.exit("comparison failed: " + ", ".join(failed))
    print(f"\n{len(RUNS)} comparisons done")


if __name__ == "__main__":
    main()
