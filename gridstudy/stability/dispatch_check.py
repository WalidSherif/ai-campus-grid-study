"""Repeat the portfolio's dynamic comparisons on the newly optimized dispatch.

Keep the fixed benchmark used for the vendor and control comparisons separate.
Both runs use the same machine models. Archive all new waveforms independently.
"""

import json
from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace

import numpy as np
import pandas as pd

from . import ai_load, dynamics, stabilize
from ..steady_state import validate
from ..core.grid import BTYPE, GBUS, GSTAT, MBASE, PG, PMAX, RESULTS, load_case
from .stabilize import LIGHT, PEAK
from ..planning.stage_baseline_plan import apply

OUT = RESULTS / "dispatch_check"
CONTROL = "200 MVA and above"


def run_job(item):
    func, args = item
    # The workers have their own module state and write only this experiment.
    ai_load.OUT = stabilize.OUT = OUT
    return func(args)


def selected():
    """Rebuild the costed dispatch before any AC-only mitigation."""
    plan = json.loads((validate.OUT / "plan_F.json").read_text(encoding="utf-8"))
    tag, l, r = plan["tag"], plan["load_poi"], plan["re_poi"]
    if tag != "F" or abs(plan["bess_mw"]) > 1e-5:
        raise ValueError("This replay requires a selected Plan F without storage")
    with np.load(validate.OPT / f"plan_{tag}_{l}_{r}.npz") as z:
        if np.any(np.abs(z["discharge"]) + np.abs(z["charge"]) > 1e-5):
            raise ValueError(
                "Update the dynamic experiment for an active storage schedule"
            )
        upgrades = validate.costed_uprates(z, None)
    if upgrades != sorted(plan["optimizer_uprates"]):
        raise ValueError("AC selection and economic schedule have different ratings")
    return {
        "tag": tag,
        "load_poi": l,
        "re_poi": r,
        "final_uprates": upgrades,
        "bess_mw": 0,
    }


def governor_output(c, r, f_hz, lost):
    """Extra power the governors hold at a steady frequency: the droop response, or the free capacity where that is less."""
    on, fuel = c.gen[:, GSTAT] > 0, np.array(c.fuel)
    slack = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    total = {"thermal": 0.0, "hydro": 0.0}
    for bus in dynamics.governors(c):
        k = np.flatnonzero(on & (c.gen[:, GBUS] == bus))
        if not len(k) or c.label(bus) == lost:
            continue
        kind = fuel[k[0]]
        room = c.gen[k, PMAX].sum() - (r.Pg_slack if bus == slack else c.gen[k, PG].sum())
        droop = (60 - f_hz) / 60 / dynamics.MACH[kind]["R"] * c.gen[k, MBASE].sum()
        total["hydro" if kind == "hydro" else "thermal"] += max(0.0, min(room, droop))
    return total


def balance(cases):
    """Compare the governor output at the end of each 60 s trip with the plant that was lost. Writes balance.csv."""
    trips, rows = pd.read_csv(OUT / "trips.csv"), []
    for (project, measure), (c, r) in cases.items():
        t = trips[(trips.project == project) & (trips.measure == measure)].iloc[0]
        lost, mw = t.detail.removesuffix(" MW").rsplit(", ", 1)
        g = governor_output(c, r, t.f_end, lost)
        rows.append({"project": project, "measure": measure, "f_end": t.f_end, "lost_mw": float(mw), "thermal_mw": g["thermal"], "hydro_mw": g["hydro"]})
    pd.DataFrame(rows).to_csv(OUT / "balance.csv", index=False)


def main():
    (OUT / "waves").mkdir(parents=True, exist_ok=True)
    p = SimpleNamespace(c=apply(load_case()), prof=validate.profiles())
    f = selected()
    plan = {"tag": "F", "l": f["load_poi"], "r": f["re_poi"]}
    cases = {}
    for name in (PEAK, LIGHT):
        a, x, _, c, y, _ = validate.solved_pair(p, validate.blocks()[name], plan)
        if not (x.converged and y.converged):
            raise ValueError(f"Unsolved operating point: {name}")
        cases[name] = (c, y)
        if name == PEAK:
            reference = a, x
    (OUT / "input.json").write_text(json.dumps(f, indent=2))
    c, r = cases[PEAK]
    new, solved, reserve = stabilize.spread_reserve(c, r, raised=False)
    extra, supported, raised = stabilize.spread_reserve(c, r, raised=True)
    pd.DataFrame([reserve]).to_csv(OUT / "reserve.csv", index=False)
    # The planning model has no reserve constraint, so record what the no-project schedule leaves.
    pd.DataFrame([stabilize.spread_reserve(*reference, raised=False)[2]]).to_csv(
        OUT / "reserve_reference.csv", index=False
    )
    pd.DataFrame([raised]).to_csv(OUT / "raised.csv", index=False)
    jobs = [
        (PEAK, True, "as planned", "largest unit trip", set(), 60.0, f, c, r),
        (
            PEAK,
            True,
            "reserve spread",
            "largest unit trip",
            set(),
            60.0,
            f,
            new,
            solved,
        ),
        (PEAK, False, "as planned", "largest unit trip", set(), 60.0, f, *reference),
    ]
    controls = [("none", set()), (CONTROL, stabilize.pss_buses(c))]
    with ProcessPoolExecutor(3) as pool:

        def submit(fn, args):
            return pool.submit(run_job, (fn, args))

        scans = [
            submit(ai_load.freq_job, (PEAK, label, buses, f, c, r))
            for label, buses in controls
        ]
        trips = [submit(stabilize.trip_job, j) for j in jobs]
        extra_trip = submit(
            stabilize.trip_job,
            (
                PEAK,
                True,
                "reserve spread and raised",
                "largest unit trip",
                set(),
                60.0,
                f,
                extra,
                supported,
            ),
        )
        response = pd.concat([s.result() for s in scans], ignore_index=True)
        response.to_csv(OUT / "swing_response.csv", index=False)
        original = response[response.stabilizers == "none"]
        peak = original.loc[original.tie_mw_per_mw.idxmax()]
        print("Peak response", peak.to_dict(), flush=True)
        waves = [
            submit(
                ai_load.time_job,
                (PEAK, label, buses, float(peak.hz), "square", 40.0, f, c, r),
            )
            for label, buses in controls
        ]
        damping = [
            submit(stabilize.damping_job, (b, True, label, buses, f, *cases[b]))
            for b in cases
            for label, buses in controls
        ]
        for name, tasks in [
            ("trips", trips),
            ("swing_time", waves),
            ("damping", damping),
            ("trip_raised", [extra_trip]),
        ]:
            data = pd.DataFrame([task.result() for task in tasks])
            if "finished" in data and not data.finished.all():
                raise RuntimeError(f"An integration ended early: {name}")
            data.to_csv(OUT / f"{name}.csv", index=False)
            print(data.to_string(index=False), flush=True)
    balance({(True, "as planned"): (c, r), (True, "reserve spread"): (new, solved), (False, "as planned"): reference})


if __name__ == "__main__":
    main()
