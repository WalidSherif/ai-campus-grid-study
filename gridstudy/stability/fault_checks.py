"""Checks behind the severe-fault study: step size, second integration method, harder faults, sensitivity, and EMT.

Called through fault_study: python -m gridstudy.stability.fault_study checks | stress | sensitivity | emt | report
"""
from __future__ import annotations
import json
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from . import fault_emt as fe, fault_study as fs, rms_solver as rs

SHORT = ["status", "accepted", "failed", "v_poi_fault", "v_poi_peak", "v_poi_end", "v_recovery_s", "p_restore_s", "i_re_peak", "i_315_peak", "i_bess_peak", "i_gsu_re_peak",
         "i_gsu_bess_peak", "v_re_peak", "v_315_peak", "v_bess_peak", "v_ehv_max_post", "v_ehv_min_post", "f_nadir", "f_peak", "angle_max", "poi_zone", "poi_above_1.10_s", "poi_above_1.20_s", "saturated_re_s", "saturated_bess_s", "max_residual", "t_end"]
LIMIT = dict(f_nadir=fs.STEP["f_nadir"] if "f_nadir" in fs.STEP else 0.001, angle_max=0.2, v_poi_peak=0.005, v_poi_end=0.005)      # the limits of rms_recovery


def table(rows, name, label=None):
    d = pd.DataFrame(rows)
    d = d[["case"] + [k for k in ("change", "xf_pu", "clear_s", "method", "h_s", "h_event_s") if k in d] + [k for k in SHORT if k in d]]
    d.to_csv(fs.OUT / name, index=False)
    return d


def configurations():
    """The selected case, the unchanged settings, and the 1.05 pu targets of the earlier recheck."""
    P = fs.plan(); return {n: P[n] for n in dict.fromkeys((fs.chosen(), "improved", "coordinated"))}


def checks():
    """Halved steps and an implicit trapezoidal rule against the stored fourth-order Runge-Kutta results."""
    C, base = configurations(), pd.read_csv(fs.OUT / "mitigations.csv").set_index("case")
    ways = {"halved steps": dict(h=fs.H / 2, h_event=fs.H_EVENT / 2), "trapezoidal rule": dict(h=fs.H / 2, h_event=fs.H_EVENT / 2, method="trapezoid")}
    names = [(n, w) for n in C for w in ways]
    rows = fs.pool([(n, C[n][2], C[n][3], ways[w]) for n, w in names]); out = []
    for (n, w), r in zip(names, rows):
        b = base.loc[n]; d = {k: abs(r[k] - b[k]) for k in ("f_nadir", "angle_max", "v_poi_peak", "v_poi_end", "v_recovery_s", "p_restore_s", "i_re_peak", "i_bess_peak", "v_re_peak", "p_re_end")} if r["status"] == "completed" else {}
        out.append(dict(case=n, check=w, status=r["status"], accepted=r["accepted"], same_decision=bool(r["accepted"] == b["accepted"]), within_limits=bool(d) and all(d[k] <= lim for k, lim in LIMIT.items()), **{f"d_{k}": v for k, v in d.items()}))
    pd.DataFrame(out).to_csv(fs.OUT / "step_check.csv", index=False); print(pd.DataFrame(out).T.to_string())


def stress():
    """Harder faults, in addition to the original one: a bolted fault, 160 ms, 250 ms, and a bolted fault of 250 ms."""
    C = configurations()
    hard = {"bolted": dict(xf=1e-6), "160 ms": dict(clear=1.16), "250 ms": dict(clear=1.25), "bolted, 250 ms": dict(xf=1e-6, clear=1.25)}
    names = [(n, w) for n in C for w in hard]
    rows = fs.pool([(n, C[n][2], C[n][3], hard[w]) for n, w in names])
    for (n, w), r in zip(names, rows): r["change"] = w
    print(table(rows, "stress.csv").to_string())


def sensitivity():
    """One uncertain parameter at a time, around the selected case."""
    n = fs.chosen(); _, _, conv, sp = fs.plan()[n]
    wn = lambda hz: 2 * np.pi * hz
    re = {"xf 0.10": dict(xf=0.10), "xf 0.25": dict(xf=0.25), "te 0.5 ms": dict(te=0.0005), "te 2 ms": dict(te=0.002), "te 10 ms": dict(te=0.01),
          "PLL 5 Hz": dict(kppll=1.4 * wn(5), kipll=wn(5) ** 2), "PLL 20 Hz": dict(kppll=1.4 * wn(20), kipll=wn(20) ** 2), "PLL freeze 0.05 pu": dict(vfrz=0.05), "PLL freeze 0.30 pu": dict(vfrz=0.30),
          "voltage filter 5 ms": dict(trv=0.005), "voltage filter 15 ms": dict(trv=0.015), "voltage filter 20 ms": dict(trv=0.02),
          "withdrawal filter 1 ms": dict(thv=0.001), "withdrawal filter 4 ms": dict(thv=0.004), "withdrawal filter 8 ms": dict(thv=0.008), "K 0": dict(k=0.0), "K 1": dict(k=1.0), "K 2": dict(k=2.0), "K 3": dict(k=3.0), "K 4": dict(k=4.0),
          "Imax 1.0": dict(imax=1.0), "Imax 1.1": dict(imax=1.1), "Imax 1.5": dict(imax=1.5), "ramp 1 pu/s": dict(ramp=1.0), "ramp 20 pu/s": dict(ramp=20.0)}
    be = {"battery xf 0.05": dict(xf=0.05), "battery xf 0.25": dict(xf=0.25), "battery Imax 1.0": dict(imax=1.0), "battery Imax 1.2": dict(imax=1.2), "battery Imax 2.0": dict(imax=2.0), "battery Imax 3.0": dict(imax=3.0),
          "battery droop 1 %": dict(droop=0.01), "battery droop 5 %": dict(droop=0.05), "battery kiv 3": dict(kiv=3.0), "battery kiv 15": dict(kiv=15.0)}
    jobs, names = [], []
    for k, s in {**re, **be}.items():
        c = dict(conv, bess={**conv["bess"], **s}) if k in be else dict(conv, re={**conv["re"], **s}, override={b: {**q, **s} for b, q in conv["override"].items()})
        jobs.append((n, c, sp, dict(tend=fs.END, **(dict(h=1 / 1200, h_event=1 / 4000) if "0.5 ms" in k else {})))); names.append(k)
    plain = dict(rs.REGC); own = {k: v for k, v in conv["re"].items()}
    jobs += [(n, dict(conv, override={b: plain for b in conv["override"]}), sp, {}), (n, dict(conv, existing=plain), sp, {}), (n, dict(conv, existing=own), sp, {})]
    names += ["project plant only, bus 3092 unchanged", "other plants on the new model, original settings", "other plants on the new model, selected settings"]
    rows = fs.pool(jobs)
    for k, r in zip(names, rows): r["change"] = k
    print(table(rows, "sensitivity.csv").to_string())


def _emt(a):
    label, eq, sets, kw = a
    row, x, y = fe.compare(eq, sets, fs.XF * eq["sn"] / 100, label, **kw)
    return row, x, y


def emt():
    """The same reduced circuit in phasor and in instantaneous form, for every accepted case and a few that failed.

    The circuit holds both plants at the faulted bus and leaves out the battery. Its current loop is tuned first, and
    the original loop is kept for the unchanged and the single-withdrawal control as a comparison."""
    f, c, r, pr, campus, _ = fs.system(); own = lambda conv: {k: v for k, v in conv["re"].items() if k != "kind"}
    P = fs.plan(); eq = {None: fe.equivalent(c, r, pr, campus), "1.05": fe.equivalent(c, r, pr, campus, {"RE": fs.rr.VSET, str(fs.NEAR): fs.rr.VSET})}
    good = [q["case"] for q in fs.candidates(pd.read_csv(fs.OUT / "mitigations.csv").to_dict("records"))]
    names = list(dict.fromkeys(["improved", "k0", "k1", "k3", "fast", "over", "block", "ramp_1", "coordinated", "k1_fast_over", "quick", "once"] + good)); one = "once" if "once" in good else good[0] if good else "improved"
    with ProcessPoolExecutor(fs.WORKERS) as ex: loop = fe.loops(ex, eq[None], fs.XF, fs.OUT / "current_loop.csv")
    J = [(m, eq["1.05" if P[m][3] else None], {**own(P[m][2]), **loop}, {}) for m in names]
    J += [(f"{m}, original current loop", eq["1.05" if P[m][3] else None], own(P[m][2]), {}) for m in dict.fromkeys(("improved", one))]
    for m in dict.fromkeys(("improved", one)):
        e, s = eq["1.05" if P[m][3] else None], {**own(P[m][2]), **loop}
        J += [(f"{m}, fault at 90 degrees", e, s, dict(point=np.pi / 2)), (f"{m}, half EMT step", e, s, dict(dt=2.5e-6)), (f"{m}, te 10 ms in the phasor model", e, {**s, "te": 0.01}, {})]
    rows = []
    with ProcessPoolExecutor(fs.WORKERS) as ex:
        for (name, *_), (row, a, b) in zip(J, ex.map(_emt, J)):
            rows.append(row)
            if name == "improved" or name in good:
                fs.WAVES.mkdir(parents=True, exist_ok=True); s = slice(None, None, 4)
                np.savez_compressed(fs.WAVES / f"emt_{name}.npz", **{f"rms_{k}": np.asarray(v[s], np.float32) for k, v in a.items()}, **{f"emt_{k}": np.asarray(v, np.float32) for k, v in b.items() if isinstance(v, np.ndarray)})
    d = pd.DataFrame(rows); d.insert(1, "current_loop_hz", [s.get("wc", rs.REGC["wc"]) for _, _, s, _ in J]); d.insert(2, "feed_forward_hz", [s.get("ff", rs.REGC["ff"]) for _, _, s, _ in J])
    d.to_csv(fs.OUT / "emt_check.csv", index=False)
    k = lambda z: [z.real, z.imag]; q = eq[None]
    (fs.OUT / "emt_equivalent.json").write_text(json.dumps({"base_mva": 100, "poi_bus": 3088, **{w: dict(e_pu=k(q[w][0]), z_pu=k(q[w][1]), fault_mva=100 / abs(q[w][1]), x_over_r=q[w][1].imag / q[w][1].real) for w in ("before", "after")}}, indent=2) + "\n")
    print(d[["case", "current_loop_hz", "feed_forward_hz", "circuit_ok", "emt_ring_50ms_pu", "mode_hz", "mode_damping_pct", "mode_damping_weaker_pct", "emt_peak_current_pu", "v_poi_peak_emt_one_cycle"]].round(3).to_string())


def report():
    """One table of actual currents on stated bases, and summary.json."""
    d = pd.read_csv(fs.OUT / "mitigations.csv"); v = pd.read_csv(fs.OUT / "solver_validation.csv")
    kA = lambda mva: mva / (np.sqrt(3) * 34.5)
    rows = []
    for _, r in d[d.status == "completed"].iterrows():
        for u, sn, gsu in (("re", 880.0, 800.0), ("bess", 220.0, 200.0)):
            rows.append(dict(case=r["case"], unit=fs.UNITS[u], converter_mva=sn, converter_peak_pu=r[f"i_{u}_peak"], converter_peak_ka=r[f"i_{u}_peak"] * kA(sn), transformer_mva=gsu, transformer_peak_pu=r[f"i_gsu_{u}_peak"],
                             transformer_peak_ka=r[f"i_gsu_{u}_peak"] * kA(gsu), lower_bound_from_magnitudes_pu=r[f"i_gsu_{u}_bound"]))
    pd.DataFrame(rows).to_csv(fs.OUT / "currents.csv", index=False)
    s = json.loads((fs.OUT / "selection.json").read_text()); best = d.set_index("case").loc[fs.chosen()]
    root = json.loads((fs.OUT / "root_cause.json").read_text()); step, e = pd.read_csv(fs.OUT / "step_check.csv"), pd.read_csv(fs.OUT / "emt_check.csv")
    hard, sens = pd.read_csv(fs.OUT / "stress.csv"), pd.read_csv(fs.OUT / "sensitivity.csv")
    out = dict(benchmark=dict(bus=3088, xf_pu=fs.XF, start_s=fs.START, clear_s=fs.CLEAR, trip="L442", block=fs.rr.BLOCK), original_model_converges=bool((d.set_index("case").loc["original"].status == "completed")),
               poi_voltage_upper_bound=root["proof"]["poi_voltage_upper_bound"], poi_voltage_needed=root["proof"]["poi_voltage_needed"], selected=fs.chosen(), selected_label=best["label"], selected_accepted=bool(best["accepted"]), current_loop=s["current_loop"],
               selected_results={k: (None if pd.isna(best[k]) else best[k].item() if hasattr(best[k], "item") else best[k]) for k in d.columns if k.startswith(("v_", "f_", "i_", "p_", "q_", "angle", "poi_", "saturated", "at_cap", "ok_"))},
               accepted=s["accepted"], failed=s["failed"], validation_largest_error=dict(frequency_hz=float(v.hz_largest_error.max()), poi_voltage_pu=float(v.v_poi_largest_error.max()), battery_voltage_pu=float(v.v_bess_largest_error.max()), angle_deg=float(v.angle_largest_error.max())),
               step_check_passed=bool(step.within_limits.all() and step.same_decision.all()), stress={f"{r['case']}, {r['change']}": "pass" if r["accepted"] else r["failed"] for _, r in hard.iterrows()},
               sensitivity_failures={r["change"]: r["failed"] for _, r in sens.iterrows() if not r["accepted"]}, emt_peak_current_pu=float(e.set_index("case").emt_peak_current_pu[fs.chosen()]), emt_peak_current_any_case_pu=float(e.emt_peak_current_pu.max()), emt_cap_pu=float(e.cap_pu[0]))
    (fs.OUT / "summary.json").write_text(json.dumps(out, indent=2) + "\n"); print(json.dumps(out, indent=1))
