"""Controlled reruns of the archived nine-bus fault, without altering vendor files.

Run with python -m gridstudy.stability.fault_benchmark. The nominal three-cycle event
uses 1 ms of pre-fault time in ANDES and shifts *both* event timestamps and
the end time. Clearing sweeps retain the archived absolute time axis.
"""
import json
import tempfile

import numpy as np
import pandas as pd

from ..crosscheck import rms_crosscheck as rms
from ..core.grid import RESULTS

OUT = RESULTS / "fault_benchmark"
ONSET = 0.0167
END = 3.0
STEP = 0.001
# In the unsaturated G1 model xq' = xq removes the q-axis transient source.
# Both line ends open together. A small finite reactance approximates a bolted fault.
ALIGNED = dict(salient_ratio=1.0, trip_delay=0.0, xf=1e-7)
# Transcribed from TypSym for all three machines in NineBus_ANDES_check.
# See the read-only source record in results/fault_benchmark/machine_inputs.csv.
PF_SATURATION = (0.13, 0.32)


def leakage_flux(gen):
    """Evaluate the quadratic saturation curve on the flux behind Xl."""
    # In steady state the magnetizing voltage is V + (Ra + j Xl) I.
    mag = "abs(_V + (ra + 1j*xl)*_It)"
    gen.Se0.v_str = f"Indicator({mag}>=SAT_A) * ({mag}-SAT_A)**2 * SAT_B / {mag}"
    gen.delta0.v_str = "arg(_V + (ra + 1j*(xl + (xq-xl)/(1+Se0*gqd)))*_It)"
    d0, q0 = "(psi2d0 - (xd2-xl)*Id0)", "(psi2q0 + (xq2-xl)*Iq0)"
    gen.psi2.v_str = f"u * sqrt({d0}**2 + {q0}**2)"
    gen.vf0.v_str = f"psi2d0 + (xd-xd2)*Id0 + Se0*{d0}"
    for var in (gen.e1q0, gen.e1d0, gen.e2d0, gen.e2q0):
        var.v_str = var.v_str.replace("psi2d0", d0).replace("psi2q0", q0)
    # The same choice must be applied to both axes throughout the simulation.
    d, q = "(psi2d - (xd2-xl)*Id)", "(psi2q + (xq2-xl)*Iq)"
    gen.psi2.e_str = f"{d}**2 + {q}**2 - psi2**2"
    gen.XadIfd.e_str = gen.XadIfd.e_str.replace("psi2d", d)
    gen.XaqI1q.e_str = gen.XaqI1q.e_str.replace("psi2q", q)


def rotor_axis(x, xp, xpp, xl, tp, tpp):
    """Convert two short-circuit poles to the equivalent GENROU rotor states.

    DIgSILENT ElmSym technical reference, §1.5.5, equations 34–38. The saved
    machines have zero common rotor leakage. The slow and fast winding roots
    must be distinct even though the printed equation repeats the plus sign.
    """
    m = x - xl
    v = m - m * m / x
    z = (v - m * xpp / x) / (1 - xpp / x)
    h = x / xp * tp + (1 - x / xp + x / xpp) * tpp
    j = tp + tpp
    a = (v * h - m * j) / (m - v)
    b = z / (z - v) * tp * tpp
    roots = np.roots([1, a, b])
    if not np.isrealobj(roots) or not np.all(roots > 0) or roots[0] == roots[1]:
        raise ValueError("Expected two distinct positive winding time constants")
    slow, fast = sorted(roots, reverse=True)
    field = (slow - fast) / ((h - j) / (m - v) + fast / z)
    damper = (fast - slow) / ((h - j) / (m - v) + slow / z)
    if min(field, damper) <= 0:
        raise ValueError("Invalid rotor leakage reactances")
    # Transform the equivalent circuit into GENROU state coordinates. The
    # subtransient reactance from the three parallel branches must equal xpp.
    if not np.isclose(xl + 1 / (1 / m + 1 / field + 1 / damper), xpp):
        raise ValueError("Subtransient reactance did not survive conversion")
    transient = xl + 1 / (1 / m + 1 / field)
    return transient, (m + field) * slow / field, (transient - xl + damper) * fast / damper


def winding_parameters():
    data = pd.read_csv(OUT / "machine_inputs.csv").set_index("generator", verify_integrity=True)
    rows = []
    for name in rms.GENS:
        d = data.loc[name]
        if d.xrl != 0 or (d.sg10, d.sg12) != PF_SATURATION:
            raise ValueError(f"Unsupported rotor leakage or saturation curve for {name}")
        xd1, td1, td2 = rotor_axis(d.xd, d.xds, d.xdss, d.xl, d.tds, d.tdss)
        if d.iturbo:
            xq1, tq1, tq2 = rotor_axis(d.xq, d.xqs, d.xqss, d.xl, d.tqs, d.tqss)
        else:
            # One q-axis damper. The unused transient state stays at zero.
            xq1, tq1, tq2 = d.xq, d.tqs0, d.tqss * d.xq / d.xqss
        rows.append(dict(generator=name, xd1=xd1, xq1=xq1, Td10=td1, Tq10=tq1, Td20=td2, Tq20=tq2))
    return pd.DataFrame(rows)


def winding_model(gen):
    """Use rotor currents and an internal EMF scaled by speed for the PF replay."""
    for row in winding_parameters().itertuples(index=False):
        k = list(gen.idx.v).index(f"M{row.generator}")
        for key in ("xd1", "xq1", "Td10", "Tq10", "Td20", "Tq20"):
            getattr(gen, key).v[k] = getattr(row, key)
    leakage_flux(gen)
    # Steady state magnetizing flux and equivalent stator currents at omega=1.
    d0, q0 = "(psi2d0-(xd2-xl)*Id0)", "(psi2q0+(xq2-xl)*Iq0)"
    id0, iq0 = f"(Id0 + Se0*{d0}/(xd-xl))", f"(Iq0 - Se0*{q0}/(xd-xl))"
    gen.e1q0.v_str = f"vf0-(xd-xd1)*{id0}"
    gen.e1d0.v_str = f"(xq-xq1)*{iq0}"
    gen.e2d0.v_str, gen.e2q0.v_str = d0, q0
    gen.psi2d.v_str = f"{d0}+(xd2-xl)*{id0}"
    gen.psi2q.v_str = f"{q0}-(xq2-xl)*{iq0}"
    # ElmSym §§1.5.6–1.5.8. Evaluate saturation at the magnetizing voltage.
    # Eliminating the magnetizing branch adds the same current correction
    # to each winding on an axis. The signs follow ANDES generator convention.
    gen.psi2.e_str = "(psid+xl*Id)**2 + (-psiq-xl*Iq)**2 - psi2**2"
    sd = "(Se*(psi2d-(xd2-xl)*Id)/((xd-xl)+(xd2-xl)*Se))"
    sq = "(Se*(psi2q+(xq2-xl)*Iq)/((xd-xl)+(xq2-xl)*Se))"
    id1, iq1 = f"(Id+{sd})", f"(Iq-{sq})"
    gen.XadIfd.e_str = f"ue*(e1q + (xd-xd1)*(gd1*{id1} - gd2*e2d + gd2*e1q)) - XadIfd"
    gen.XaqI1q.e_str = f"e1d + (xq-xq1)*(gq2*e1d - gq2*e2q - gq1*{iq1}) - XaqI1q"
    gen.e2d.e_str = f"(-e2d + e1q - (xd1-xl)*{id1})"
    gen.e2q.e_str = f"(-e2q + e1d + (xq1-xl)*{iq1})"
    # Keep the subtransient drop at nominal frequency. Electrical power
    # including copper losses equals speed times electrical torque.
    gen.Id.e_str = f"psid + xd2*Id - omega*(psi2d-(xd2-xl)*{sd})"
    gen.Iq.e_str = f"psiq + xq2*Iq + omega*(psi2q-(xq2-xl)*{sq})"
    gen.te.e_str = "ue*(psid*Iq - psiq*Id) - omega*te"


def simulate(model, onset, clear, step=STEP):
    """Run a complete ANDES trial and return the trace on the vendor time axis."""
    if model not in {"duration_only", "fixed_torque", "fixed_power", "speed_flux",
                     "saturation_only", "saturation_flux", "leakage_flux", "winding"}:
        raise ValueError(model)
    offset = max(0.001 - onset, 0.0)
    options = {} if model == "duration_only" else ALIGNED.copy()
    if model in {"saturation_only", "saturation_flux", "leakage_flux", "winding"}:
        options["saturation"] = PF_SATURATION
    ss = rms.build_system(onset + offset, clear + offset, **options)
    gen = ss.GENROU
    if model not in {"duration_only", "fixed_torque"}:
        # At the pre-fault equilibrium omega = 1, so Pm0 = tm0 in per unit.
        # Change only this System instance. Regenerate its Jacobian as well.
        gen.tm.e_str = "tm0 - omega*tm"
        if model in {"speed_flux", "saturation_flux", "leakage_flux"}:
            # Alternate stator equations from ANDES Flux1, for sensitivity only.
            gen.psid.e_str = "ue * (ra*Iq + vq) - omega * psid"
            gen.psiq.e_str = "ue * (ra*Id + vd) + omega * psiq"
        if model == "leakage_flux":
            leakage_flux(gen)
        if model == "winding":
            winding_model(gen)
        with tempfile.TemporaryDirectory() as tmp:
            gen.prepare(quick=True, pycode_path=tmp)
    frame, _ = rms.run_system(ss, tf=END + offset, h=step)
    frame["t"] -= offset
    if ss.TDS.test_ok is False or frame.t.iloc[-1] < END - 1e-6 or not np.isfinite(frame.to_numpy()).all():
        raise RuntimeError(f"Incomplete {model} simulation at {clear:g} s")
    frame["G2 field voltage"] = gen.vf0.v[list(gen.idx.v).index("MG2")]
    return frame

# The separate 50 ms case is never included in a clearing-time bracket.
# The 17 ms trial tests rounding to the PSS/E integration grid, not a new onset.
TRIALS = (
    ("fixed_power", 0.0, 0.05, STEP),
    ("fixed_power", ONSET, 0.08, STEP),
    ("fixed_power", ONSET, 0.09, STEP),
    ("fixed_power", ONSET, 0.10, STEP),
    ("fixed_torque", 0.0, 0.05, STEP),
    ("duration_only", 0.0, 0.05, STEP),
    ("fixed_power", 0.0, 0.05, STEP / 2),
    ("speed_flux", 0.0, 0.05, STEP),
    ("speed_flux", ONSET, 0.10, STEP),
    ("fixed_power", ONSET, 0.08, STEP / 2),
    ("fixed_power", ONSET, 0.09, STEP / 2),
    ("fixed_torque", ONSET, 0.08, STEP),
    ("fixed_power", 0.017, 0.08, STEP),
    ("fixed_power", ONSET, 0.07, STEP),
    ("fixed_power", ONSET, 0.06, STEP),
    ("saturation_flux", 0.0, 0.05, STEP),
    ("saturation_flux", ONSET, 0.10, STEP),
    ("saturation_flux", ONSET, 0.12, STEP),
    ("saturation_only", 0.0, 0.05, STEP),
    ("leakage_flux", 0.0, 0.05, STEP),
    ("leakage_flux", ONSET, 0.10, STEP),
    ("leakage_flux", ONSET, 0.12, STEP),
    ("leakage_flux", 0.0, 0.05, STEP / 2),
    ("leakage_flux", ONSET, 0.10, STEP / 2),
    ("leakage_flux", ONSET, 0.12, STEP / 2),
    ("winding", 0.0, 0.05, STEP),
    ("winding", ONSET, 0.10, STEP),
    ("winding", ONSET, 0.12, STEP),
    ("winding", 0.0, 0.05, STEP / 2),
    ("winding", ONSET, 0.10, STEP / 2),
    ("winding", ONSET, 0.12, STEP / 2),
)
CHANNELS = {
    "angle": ("Rotor angle", ("G2", "G3"), 5.0, "deg"),
    "speed": ("Speed", ("G2", "G3"), 0.05, "Hz"),
    "u": ("Voltage, Magnitude", ("Bus 5", "Bus 7", "Bus 8"), 0.02, "pu"),
}


def powerfactory_trace(path):
    """Convert PowerFactory's wrapped degrees to continuous G2/G3 angles vs G1."""
    raw = rms.read_pf(path)
    t = raw.iloc[:, 0].to_numpy()
    frame = pd.DataFrame({"t": t})
    for quantity, (label, devices, _, _) in CHANNELS.items():
        for device in devices:
            key = next(c for c in raw if c.startswith(f"{device}|{label}"))
            frame[f"{device} {quantity}"] = raw[key]
    # Check the sample interval against the independent speed channels before
    # unwrapping. A >=180 degree advance per sample would alias the angle.
    for g in ("G2", "G3"):
        hz = 60 * (frame[f"{g} speed"] - raw["G1|Speed in p.u."]).to_numpy()
        increment = 360 * np.diff(t) * (hz[1:] + hz[:-1]) / 2
        if np.abs(increment).max() >= 180:
            raise ValueError(f"{path.name} undersamples {g} rotor motion")
        frame[f"{g} angle"] = np.unwrap(frame[f"{g} angle"], period=360)
    return frame


def waveform_errors(reference, replay):
    """Use the original seven tolerances, restricted to common recorded time."""
    if reference.t.iloc[-1] < END - 0.01 or replay.t.iloc[-1] < END - 1e-6:
        raise ValueError("Missing the end of the three-second record")
    # PSS/E records both sides of an event at the same timestamp. Rotor
    # position and speed are continuous. Voltages are only scored after 120 ms.
    if not reference.t.is_monotonic_increasing or not replay.t.is_monotonic_increasing:
        raise ValueError("Sample times must be nondecreasing")
    track = replay[replay.t.between(max(0.0, reference.t.iloc[0]), reference.t.iloc[-1])]
    rows = []
    for quantity, (_, devices, target, unit) in CHANNELS.items():
        use = track[track.t > 0.12] if quantity == "u" else track
        for device in devices:
            c = f"{device} {quantity}"
            ref = np.interp(use.t, reference.t, reference[c])
            trial = use[c].to_numpy()
            if quantity == "angle":
                ref = ref - reference[c].iloc[0]
                trial = trial - replay[c].iloc[0]
            error = np.abs(trial - ref) * (60 if quantity == "speed" else 1)
            if not np.isfinite(error).all():
                raise ValueError(f"Non-finite {c} samples")
            rows.append(dict(channel=c, unit=unit, target=target, max_abs_diff=error.max(),
                             t_at_max_s=use.t.iloc[error.argmax()], passed=error.max() <= target))
    return rows


def peak(frame):
    """Largest unwrapped change from the initial relative angle in degrees."""
    a = frame[["G2 angle", "G3 angle"]].to_numpy()
    return float(np.max(np.abs(a - a[0])))


def powerfactory_sweep():
    base = RESULTS / "pf"
    files = {0.10: base / "ninebus_rms_powerfactory.csv"}
    files.update({float(f.stem.split("_")[-1]): f for f in (base / "cct").glob("pf_tc_*.csv")})
    rows = []
    for clear, path in sorted(files.items()):
        frame = powerfactory_trace(path)
        if frame.t.iloc[-1] < END - 0.01:
            raise ValueError(f"Truncated PowerFactory record in {path.name}")
        swing = peak(frame)
        rows.append(dict(t_clear_s=clear, t_end_s=frame.t.iloc[-1], file=path.name,
                         wrapped_peak_deg=rms.pf_swing(path), peak_deg=swing,
                         in_step=swing < rms.SWING_LIMIT_DEG))
    return pd.DataFrame(rows)


def powerfactory_balance():
    """Compare speed increments to three torque laws on the machine power base.

    For G1 and G3 the transcribed stator resistance is zero. Their terminal
    and air-gap powers therefore agree. The G2 loss term requires current
    records that the archived traces do not contain. Sample after 120 ms to
    avoid differencing across discontinuities. These are diagnostic residuals,
    not additional fitted parameters or a claim of model equivalence.
    """
    rows = []
    for name, clear in (("ninebus_rms_powerfactory_3cycle.csv", 0.05),
                        ("ninebus_rms_powerfactory.csv", 0.10)):
        pf = rms.read_pf(RESULTS / "pf" / name)
        t = pf.iloc[:, 0].to_numpy()
        post = t[:-1] > 0.12
        for g in ("G1", "G3"):
            w = pf[f"{g}|Speed in p.u."].to_numpy()
            p = pf[f"{g}|Electrical Power in p.u."].to_numpy()
            # Electrical power uses Pgn here, so use tag directly on that base.
            observed = rms.GENS[g][3] * np.diff(w) / np.diff(t)
            row = {"t_clear_s": clear, "generator": g}
            for law, torque in {
                "fixed_torque": p[0] - p,
                "fixed_power": p[0] / w - p,
                "speed_flux": (p[0] - p) / w,
            }.items():
                error = observed - 0.5 * (torque[:-1] + torque[1:])
                row[f"{law}_rmse_pu"] = np.sqrt(np.mean(error[post] ** 2))
            rows.append(row)
    return pd.DataFrame(rows)


def load_response():
    """Check load laws by predicting withheld G1 MW from post-trip snapshots.

    With both Line 2 segments out, eliminate the six passive buses using
    each candidate load admittance. G2 and G3 complex injections follow
    from the observed MW and the voltages on both sides of each lossless
    step-up transformer. Set the G1 terminal phase to zero and solve the two
    remaining generator phasors. No modeled rotor states enter this check.
    """
    y = np.zeros((9, 9), complex)

    def link(a, b, impedance, charging=0):
        i, j = a - 1, b - 1
        y[i, i] += 1 / impedance + 0.5j * charging
        y[j, j] += 1 / impedance + 0.5j * charging
        y[i, j] -= 1 / impedance
        y[j, i] -= 1 / impedance

    for a, b, r, x, bs, length in rms.LINES.values():
        if 10 not in (a, b):
            link(a, b, (r + 1j*x) * length / rms.Z, bs * 1e-6 * length * rms.Z)
    for a, b, sn, uk in rms.TRAFOS.values():
        link(a, b, 1j * uk / sn)
    tx = np.array([uk/sn for _, _, sn, uk in rms.TRAFOS.values()])[1:]
    rows = []
    for suffix, clear in (("_3cycle", 0.05), ("", 0.10)):
        pf = rms.read_pf(RESULTS / f"pf/ninebus_rms_powerfactory{suffix}.csv")
        v = pf[[f"Bus {i}|Voltage, Magnitude in p.u." for i in range(1, 10)]].to_numpy()
        p = pf[[f"{g}|Electrical Power in p.u." for g in rms.GENS]].to_numpy()
        p *= np.array([d[1] * d[2] / 100 for d in rms.GENS.values()])
        post = pf.iloc[:, 0].to_numpy() > clear
        v0, v, p = v[0], v[post], p[post]
        vm = v[:, 1:3]
        q = vm**2/tx - np.sqrt((vm * v[:, [6, 8]] / tx)**2 - p[:, 1:]**2)
        injection = (p[:, 1:] - 1j*q) / vm**2
        for law, kp, kq in (("impedance", 2, 2), ("voltage_exponents", 1.6, 1.8),
                            ("constant_power", 0, 0)):
            net = np.tile(y, (len(v), 1, 1))
            for bus, (pl, ql) in rms.LOADS.items():
                k = bus - 1
                u = v[:, k] / v0[k]
                net[:, k, k] += (pl * u**(kp-2) - 1j*ql * u**(kq-2)) / (100 * v0[k]**2)
            h = -np.linalg.solve(net[:, 3:, 3:], net[:, 3:, :3])
            reduced = net[:, :3, :3] + net[:, :3, 3:] @ h
            block = reduced[:, 1:, 1:].copy()
            block[:, [0, 1], [0, 1]] -= injection
            rhs = -reduced[:, 1:, :1] * v[:, :1, None]
            vg = np.column_stack((v[:, 0], np.linalg.solve(block, rhs)[:, :, 0]))
            pg1 = v[:, 0] * np.sum(reduced[:, 0] * vg, axis=1).real
            err = (pg1 - p[:, 0]) * 100
            rows.append(dict(t_clear_s=clear, load_law=law, samples=len(err),
                             g1_max_error_mw=np.abs(err).max(), g1_rmse_mw=np.sqrt(np.mean(err**2))))
    return pd.DataFrame(rows)


def bracket_ms(times, start=0.0):
    left, right = rms.cct(times[np.isfinite(times)].items())
    if left is None or right is None:
        raise ValueError("A complete bracket requires both outcomes")
    return [round(1000 * (bound - start), 3) for bound in (left, right)]


def metrics(waveforms, model, reference, clear):
    mask = ((waveforms.model == model) & (waveforms.step_s == STEP)
            & (waveforms.t_clear_s == clear) & (waveforms.reference == reference))
    subset = waveforms[mask]
    if len(subset) != 7:
        raise ValueError(f"Expected seven monitored channels for {reference}")
    errors = {"passed": int(subset.passed.sum())}
    for key, unit in (("angle_deg", "deg"), ("speed_hz", "Hz"), ("voltage_pu", "pu")):
        errors[f"max_{key}"] = float(subset[subset.unit == unit].max_abs_diff.max())
    return errors


def summarize(trials, waveforms, pf_sweep, references):
    pss = pd.read_csv(RESULTS / "psse/ninebus_cct_psse.csv")
    if (pss.t_end < END - 1e-6).any():
        raise ValueError("Incomplete PSS/E clearing sweep")
    archive = pd.read_csv(RESULTS / "pf/cct_comparison.csv")
    matched = ("fixed_power", "leakage_flux", "winding")
    nominal = trials[(trials.step_s == STEP) & trials.model.isin(matched)]
    sweep = nominal[nominal.t_fault_s == ONSET]
    series = {
        "andes_original": archive.set_index("t_clear").andes_max_swing,
        **{f"andes_{m}": sweep[sweep.model == m].set_index("t_clear_s").peak_deg for m in matched},
        "psse": pss[pss.t_clear > 0.05].set_index("t_clear").max_swing_deg,
        "powerfactory": pf_sweep.set_index("t_clear_s").peak_deg,
    }
    short = nominal[nominal.t_fault_s == 0].set_index("model", verify_integrity=True)
    pf = rms.read_pf(RESULTS / "pf/ninebus_rms_powerfactory_3cycle.csv")
    original = pd.read_csv(RESULTS / "pf/ninebus_rms_andes_3cycle.csv")
    return {
        "fault_onset_ms": 1000 * ONSET,
        "swing_limit_deg": rms.SWING_LIMIT_DEG,
        "cct_timestamp_ms": {k: bracket_ms(v) for k, v in series.items()},
        "cct_duration_ms": {k: bracket_ms(v, ONSET) for k, v in series.items()},
        "three_cycle": {
            "psse": metrics(waveforms, "fixed_power", "psse", 0.05),
            "powerfactory": metrics(waveforms, "fixed_power", "powerfactory", 0.05),
            "powerfactory_leakage_flux": metrics(waveforms, "leakage_flux", "powerfactory", 0.05),
            "powerfactory_matched": metrics(waveforms, "winding", "powerfactory", 0.05),
        },
        "five_cycle": {
            "powerfactory_leakage_flux": metrics(waveforms, "leakage_flux", "powerfactory", 0.10),
            "powerfactory_matched": metrics(waveforms, "winding", "powerfactory", 0.10),
        },
        "three_cycle_peak_deg": {
            "andes_original": peak(original),
            **{f"andes_{m}": float(short.loc[m, "peak_deg"]) for m in matched},
            **{k: peak(v) for k, v in references.items()},
        },
        "swing_at_100ms_deg": {k: float(v.loc[0.1]) for k, v in series.items()},
        "initial_g2_field_voltage_pu": {
            **{f"andes_{m}": float(short.loc[m, "field_g2_pu"]) for m in matched},
            "powerfactory": float(pf["G2|Excitation Voltage in p.u."].iloc[0]),
        },
        "notes": [
            "Original ANDES short fault lasts 49 ms. Replays include the full 50 ms.",
            "duration_only retains the archive settings. fixed_torque and all other replays trip both line ends together, use xf=1e-7 pu and set G1 xq'=xq.",
            "The fixed-power replay changes the ANDES GENROU mechanical equation locally to omega * tm = tm0. Its electrical torque is unchanged.",
            "speed_flux also includes speed in both stator voltage equations. saturation_only adds the saved saturation coefficients to fixed_power. saturation_flux combines both changes.",
            "leakage_flux applies the quadratic curve behind stator leakage reactance. It reproduces the initial field and angle readings but misses the five-cycle trajectory.",
            "winding uses PowerFactory short-circuit time constants, magnetizing currents and a speed-scaled internal EMF. It is the PowerFactory comparison labelled powerfactory_matched.",
            "The 17 ms onset is a timing sensitivity only. The vendor sweeps request 16.7 ms.",
            "PowerFactory angles are unwrapped. All brackets use maximum absolute angle change vs G1 over the available three-second record.",
            "The tests compare angles and speeds from onset and voltages after 120 ms, over common recorded times.",
            "The two commercial runs have different machine assumptions. Reproducing their respective brackets does not establish a unique critical duration.",
        ],
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    references = {
        "psse": pd.read_csv(RESULTS / "psse/ninebus_rms_psse.csv"),
        "powerfactory": powerfactory_trace(RESULTS / "pf/ninebus_rms_powerfactory_3cycle.csv"),
    }
    long_fault = powerfactory_trace(RESULTS / "pf/ninebus_rms_powerfactory.csv")
    rows, errors = [], []
    for model, onset, clear, step in TRIALS:
        frame = simulate(model, onset, clear, step)
        swing = peak(frame)
        rows.append(dict(model=model, step_s=step, t_fault_s=onset, t_clear_s=clear,
                         duration_ms=round((clear - onset) * 1000, 3), t_end_s=frame.t.iloc[-1],
                         peak_deg=swing, in_step=swing < rms.SWING_LIMIT_DEG,
                         field_g2_pu=frame["G2 field voltage"].iloc[0]))
        compare = {}
        if onset == 0:
            compare = references
        elif model in {"leakage_flux", "winding"} and clear == 0.10:
            compare = {"powerfactory": long_fault}
        for name, ref in compare.items():
            for metric in waveform_errors(ref, frame):
                errors.append(dict(model=model, step_s=step, t_clear_s=clear, reference=name, **metric))
        if compare and model in {"fixed_power", "leakage_flux", "winding"} and step == STEP:
            cycles = 3 if onset == 0 else 5
            frame.to_csv(OUT / f"andes_{model}_{cycles}cycle.csv", index=False)
    trials = pd.DataFrame(rows)
    waveforms = pd.DataFrame(errors)
    sweep = powerfactory_sweep()
    summary = summarize(trials, waveforms, sweep, references)
    trials.to_csv(OUT / "trials.csv", index=False)
    waveforms.to_csv(OUT / "waveforms.csv", index=False)
    sweep.to_csv(OUT / "powerfactory_sweep.csv", index=False)
    powerfactory_balance().to_csv(OUT / "powerfactory_balance.csv", index=False)
    load_response().to_csv(OUT / "load_response.csv", index=False)
    winding_parameters().to_csv(OUT / "winding_parameters.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(trials.to_string(index=False))


if __name__ == "__main__":
    main()
