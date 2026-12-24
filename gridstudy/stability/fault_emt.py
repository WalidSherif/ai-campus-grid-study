"""Averaged EMT check of the current-limited grid-following plant at bus 3088.

One converter with the control of rms_solver.Regc is connected through its transformer to the Thevenin equivalent of the
2000-bus network at bus 3088. The same reduced circuit is solved twice:

  * `rms`: the algebraic current cap and phasor network that the full-network solver uses, solved here by a separate
    bracketing method, so the result also checks the Newton solution of rms_solver;
  * `emt`: instantaneous currents and voltages in the stationary frame, an LC filter, a real current controller with
    delay and a modulation limit, and a fault that each phase interrupts at its own current zero.

Balanced circuit without a path for zero-sequence current. No switching ripple, DC link, or saturation. Per unit on the
converter MVA. The filter and current-loop values are those of converter/emt.py and are ASSUMED.
"""
from __future__ import annotations
import cmath, math
import numpy as np
from scipy.optimize import brentq
from . import rms_solver as rs
from ..converter.emt import CF, RD, RF, TD, VCMAX

W0 = 2 * math.pi * 60
WC, FF = 2 * math.pi * 300, 2 * math.pi * 400                     # current loop and voltage feed-forward bandwidth
AXES = [cmath.exp(2j * math.pi * k / 3) for k in range(3)]


def equivalent(c, r, project, campus, setpoints=None, line="L442"):
    """Thevenin voltage and impedance at the renewable POI without the project, before the fault and with `line` open.

    Machines are represented by their voltage behind x''d and loads by impedances. The other converters hold their
    pre-fault current. All values are frozen at the pre-fault state. System base."""
    g = rs.Grid(c, r, {**project, "bess_rating": 0.0}, campus, rs.original("none"), (), None, setpoints)
    poi, re = int(project["re_bus"]), int(g.lines["GSU_RE"])
    xm, _, *xs = g.split(g.pack0()); _, V, Im, Ic = g.network(xm, xs, 0.0)
    q, k = g.groups[0], g.groups[0].tag.index("RE")
    out = dict(s0=complex(g.groups[0].p0[k], g.groups[0].q0[k]), v0=complex(g.V0[q.bus[k]]), zg=complex(g.case.branch[re, 2], g.case.branch[re, 3]), sn=float(q.sn[k]), vref=float(q.vref[k]))
    Ic = Ic.copy(); Ic[k] = 0; e = np.zeros(len(g.case.bus), complex); e[poi] = 1
    for name in ("before", "after"):
        if name == "after": g.status[g.lines[line]] = 0; g.rebuild()
        out[name] = (complex(g.full(Im, Ic)[poi]), complex(g.lu.solve(e)[poi]))
    return out


def scale(eq):
    """Move the equivalent to the converter base and turn the reference to the terminal voltage."""
    k = eq["sn"] / 100; turn = cmath.exp(-1j * cmath.phase(eq["v0"]))
    return dict(s0=eq["s0"] / k, v0=eq["v0"] * turn, zg=eq["zg"] * k, vref=eq["vref"], before=(eq["before"][0] * turn, eq["before"][1] * k), after=(eq["after"][0] * turn, eq["after"][1] * k))


def _device(eq, sets):
    q = {("_gain" if n == "k" else n): v for n, v in {**rs.REGC, **sets}.items() if n != "kind"}
    return rs.Regc([dict(bus=0, tag="RE", sn=100.0, v=eq["vref"], s0=eq["s0"])], np.array([eq["v0"]]), 100.0, "machine", [q])


def rms(eq, sets, xf, start=1.0, clear=1.083, tend=2.5, h=1 / 4000):
    """Phasor solution. `xf` is the fault reactance in pu on the converter base."""
    eq = scale(eq); d = _device(eq, sets); x = d.x0.copy(); rows = []
    def source(t):
        e, z = eq["before"] if t < clear else eq["after"]
        if start <= t < clear: e, z = e * 1j * xf / (z + 1j * xf), z * 1j * xf / (z + 1j * xf)
        return e, z
    def volt(x, t):
        e, z = source(t); z = z + eq["zg"]; emf, zc = complex(d.emf(x)[0]), complex(d.z[0])
        cap = 0.0 if d.blocked[0] else float(d.imax[0])
        i = (emf - e) / (zc + z)
        if abs(i) > cap:
            i = 0j if cap == 0 else (emf - e) / (brentq(lambda s: abs((emf - e) / (s * zc + z)) - cap, 1, 1e9, xtol=1e-12) * zc + z)
        return np.array([e + z * i]), i
    t = 0.0; f = lambda x, t: d.deriv(x, volt(x, t)[0])
    for n in range(int(round(tend / h)) + 1):
        t = n * h; v, i = volt(x, t); e, z = source(t)
        rows.append((t, abs(v[0]), abs(i), (v[0] * i.conjugate()).real, (v[0] * i.conjugate()).imag, abs(e + z * i)))
        a = f(x, t); b = f(x + h / 2 * a, t + h / 2); c = f(x + h / 2 * b, t + h / 2); k = f(x + h * c, t + h * (1 - 1e-9))
        x = x + h / 6 * (a + 2 * b + 2 * c + k); d.dt = h; d.clip(x, volt(x, t)[0])
    return dict(zip(("t", "v", "i", "p", "q", "v_poi"), np.array(rows).T))


def weaker(eq, z):
    """The network with its impedance times z and the same voltage at the plant for the output before the fault. System base."""
    i0 = (eq["s0"] / eq["v0"]).conjugate()
    return {**eq, **{w: (eq[w][0] + (1 - z) * eq[w][1] * i0, z * eq[w][1]) for w in ("before", "after")}}


def least_damped(eq, sets, z=1.0, output=1.0):
    """Frequency (Hz) and damping ratio (%) of the least damped oscillation of the control and the circuit after clearing.

    Small-signal, with the voltage loop closed (no deadband). A withdrawal that acts all the time (quick = 1) is part of
    that loop, a single withdrawal (quick = 2) is not. `output` is the share of the output before the fault."""
    q = {**rs.REGC, **sets}; s = {**sets, "db": 0.0, "quick": 0.0, "trv": q["thv"] if q["quick"] == 1 else q["trv"]}
    e = weaker(eq, z); vp, zt = e["after"][0], e["after"][1] + e["zg"]; v, s0 = e["v0"], complex(e["s0"].real * output, e["s0"].imag)
    for _ in range(200): v = vp + zt * (s0 / v).conjugate()
    lam = emt({**e, "s0": s0, "v0": v, "vref": abs(v), "before": e["after"]}, s, 1.0, modes=True)
    m = lam[(np.abs(lam - 1j * W0) > 1) & (lam.imag > 2 * math.pi * 20) & (lam.imag < 2 * math.pi * 1500)]     # the two series branches share one current: that state only turns at 60 Hz
    m = m[np.argmin(-m.real / np.abs(m))]
    return float(m.imag / 2 / math.pi), float(-100 * m.real / abs(m))


def _modes(deriv, y, t0):
    """Eigenvalues of the circuit in the frame that turns at 60 Hz, at the balance point next to y."""
    w = cmath.exp(1j * W0 * t0); vec, turning = range(7), range(5)
    pack = lambda y: np.array([p for k, a in enumerate(y) for p in ((complex(a).real, complex(a).imag) if k in vec else (a,))], float)

    def f(x):
        y = [complex(x[2 * k], x[2 * k + 1]) for k in vec] + [float(a) for a in x[14:]]
        r = list(deriv([a * w if k in turning else a for k, a in enumerate(y)], t0))
        return pack([a / w - 1j * W0 * y[k] if k in turning else a for k, a in enumerate(r)])

    x = pack([a / w if k in turning else a for k, a in enumerate(y)]); jac = lambda x: np.array([(f(x + h) - f(x - h)) / 2e-6 for h in np.eye(len(x)) * 1e-6]).T
    for _ in range(30):
        r = f(x)
        if np.abs(r).max() < 1e-7: break
        x = x - np.linalg.lstsq(jac(x), r, rcond=1e-10)[0]
    else: raise FloatingPointError("no balance point")
    return np.linalg.eigvals(jac(x))


def emt(eq, sets, xf, start=1.0, clear=1.083, tend=2.5, dt=5e-6, every=20, point=0.0, modes=False):
    """Instantaneous solution. `point` shifts the fault inception on the voltage wave, in electrical radians."""
    eq = scale(eq); q = {**rs.REGC, **sets}
    lc, rc, cap = q["xf"], RF, q["imax"]
    kp = WC * lc / W0; ki = WC * rc / W0 * 20 * W0
    zg = eq["zg"]; lg, rg = zg.imag, zg.real
    th0 = 0.0; v0 = eq["v0"]; i0 = (eq["s0"] / v0).conjugate(); ic0 = i0 + 1j * CF * v0 / (1 + 1j * CF * RD)     # filter capacitor current is added to the command
    comp = CF                                                                          # its reactive part, per unit of voltage
    vc0 = v0 / (1 + 1j * CF * RD)
    uc0 = v0 + (rc + 1j * lc) * ic0
    # states: converter current, capacitor voltage, transformer current, grid current, converter voltage (stationary frame),
    #         feed-forward voltage and current-controller integral (PLL frame), PLL angle, PLL integrator, |v|, iq reference, ip, fast |v|
    y = [ic0, vc0, i0, i0, uc0, v0, uc0 - v0 - 1j * lc * ic0, th0, 0.0, abs(v0), eq["s0"].imag / abs(v0), eq["s0"].real / abs(v0), abs(v0)]
    open_, faulted, cleared, rows, prev, spike, lowest, done, left = [], False, False, [], None, 0.0, math.inf, False, 0.0
    en, zn = eq["before"]
    clamp = lambda a, lo, hi: lo if a < lo else hi if a > hi else a
    offset = point / W0

    def poi(y, t):
        """POI voltage from Kirchhoff's current law on the current derivatives."""
        w = cmath.exp(1j * W0 * t); vt = y[1] + RD * (y[0] - y[2])
        a = (vt - rg * y[2]) / lg + (en * w + zn.real * y[3]) / zn.imag; g = 1 / lg + 1 / zn.imag
        if not faulted: return vt, a / g
        if not open_: return vt, a / (g + 1 / xf)
        n = AXES[open_[0]]; s = a / n                                                  # one phase open: no fault current along its axis
        return vt, (s.real / g + 1j * s.imag / (g + 1 / xf)) * n

    def deriv(y, t, full=False):
        ic, vc, ig, i_n, uc, vf, xi, th, xw, vm, iqr, ipr, vh = y
        w = cmath.exp(1j * W0 * t); vt, vp = poi(y, t)
        rot = cmath.exp(-1j * (th + W0 * t)); vdq, idq = vt * rot, ic * rot; v = abs(vt); vq = vdq.imag
        track = v >= q["vfrz"]
        dw = clamp((q["kppll"] * vq if track else 0) + xw, -q["wmax"], q["wmax"])
        e = eq["vref"] - (max(vm, vh) if q["quick"] == 1 else vm); db = q["db"]; e = e - db if e > db else e + db if e < -db else 0.0
        iq = clamp(iqr + clamp(q["k"] * e, -q["iqmax"], q["iqmax"]) - q["khv"] * max(vh - q["volim"], 0.0), -cap, cap); ip = clamp(ipr, -cap, cap)
        if q["prio"] == "Q": ip = clamp(ip, -math.sqrt(cap * cap - iq * iq), math.sqrt(cap * cap - iq * iq))
        else: m = math.sqrt(cap * cap - ip * ip); iq = clamp(iq, -m, m)
        ref = ip - 1j * iq + 1j * comp * vm                                            # capacitor current on top of the plant command
        if abs(ref) > cap: ref *= cap / abs(ref)
        if q["vblock"] and abs(vt - q["zt"] * ig) < q["vblock"]: ref = 0j
        err = ref - idq; u = vf + kp * err + xi + 1j * lc * idq
        sat = abs(u) > VCMAX
        if sat: u *= VCMAX / abs(u)
        vl = max(vm, 0.01); want = clamp(eq["s0"].real / vl, -cap, cap)
        if vm <= q["zerox"]: want = 0.0
        elif vm < q["brkpt"]: m = (vm - q["zerox"]) * q["lvpl1"] / (q["brkpt"] - q["zerox"]); want = clamp(want, -m, m)
        dip = v <= q["vdip"] or v >= q["vup"]
        d = [W0 / lc * (uc - vt - rc * ic), W0 / CF * (ic - ig), W0 / lg * (vt - vp - rg * ig), W0 / zn.imag * (vp - en * w - zn.real * i_n),
             (u / rot - uc) / TD, (vdq - vf) * FF, 0j if sat else ki * err, dw, q["kipll"] * vq if track and abs(xw) < q["wmax"] else 0.0,
             (v - vm) / (q["thv"] if left > 1e-9 else q["trv"]), 0.0 if dip else (eq["s0"].imag / vl - iqr) / q["tiq"], min((want - ipr) / q["te"], q["ramp"]), (v - vh) / q["thv"]]
        return (d, (t, v, abs(ic), (vt * ic.conjugate()).real, (vt * ig.conjugate()).imag, abs(vp), abs(ig), abs(ref))) if full else d

    # the capacitor and the grid voltage must rotate with the frame before the fault: start in the settled state
    t0 = start - 0.35 - offset
    turn = cmath.exp(1j * W0 * t0); y = [a * turn for a in y[:5]] + y[5:]
    if modes: return _modes(deriv, y, t0)
    n = int(round((tend - t0) / dt)); on = int(round((start - t0) / dt)); off = int(round((clear - t0) / dt))
    for k in range(n + 1):
        t = t0 + k * dt
        if k == on: faulted = True
        if k >= off and faulted:
            i_f = y[2] - y[3]; now = [(i_f / a).real for a in AXES]
            if prev:
                if not open_:
                    z = [m for m in range(3) if prev[m] * now[m] <= 0]
                    if z: open_.append(z[0])
                elif (prev_u * (i_f / AXES[open_[0]]).imag) <= 0: faulted = False; cleared = True; en, zn = eq["after"]; t_open = t
            prev = now; prev_u = (i_f / AXES[open_[0]]).imag if open_ else 0.0
        a = deriv(y, t, k % every == 0)
        if k % every == 0: a, row = a; rows.append(row)
        if t >= start: spike = max(spike, abs(y[0]))
        b = deriv([p + dt / 2 * s for p, s in zip(y, a)], t + dt / 2); c = deriv([p + dt / 2 * s for p, s in zip(y, b)], t + dt / 2)
        e_ = deriv([p + dt * s for p, s in zip(y, c)], t + dt)
        y = [p + dt / 6 * (s1 + 2 * s2 + 2 * s3 + s4) for p, s1, s2, s3, s4 in zip(y, a, b, c, e_)]
        if q["quick"] == 2:                                                            # restart of the slow filter when the voltage returns
            low = y[12] < q["vdip"]; back = not done and (y[12] > min(lowest, y[12]) + q["vrise"] if low else lowest < math.inf)
            left = q["twin"] if back else max(left - dt, 0.0)
            if back: y[9] = max(y[9], eq["vref"])
            lowest, done = (min(lowest, y[12]), done or back) if low else (math.inf, False)
        if not math.isfinite(abs(y[0])) or abs(y[0]) > 1e4: raise FloatingPointError(f"EMT solution diverged at {t:.5f} s")
    out = dict(zip(("t", "v", "i", "p", "q", "v_poi", "i_gsu", "i_ref"), np.array(rows).T))
    return {**out, "i_spike": spike, "t_open": t_open if cleared else math.nan}


def smooth(t, x, width=1 / 60):
    """One-cycle moving mean, which removes the 60 Hz ripple that a DC offset causes in the rotating quantities."""
    n = max(1, int(round(width / (t[1] - t[0]))))
    return np.convolve(np.pad(x, (n - 1, 0), mode="edge"), np.ones(n) / n, "valid")


def ringing(t, v, clear):
    """Frequency, damping ratio and size of the fast voltage oscillation after clearing. Uses the instantaneous magnitude, because a one-cycle mean hides it."""
    dt = t[1] - t[0]; n = int(round(1 / 60 / dt)); x = v - np.convolve(np.pad(v, (n // 2, n - 1 - n // 2), mode="edge"), np.ones(n) / n, "valid")
    k = (t > clear + 0.012) & (t < clear + 0.1); f = np.fft.rfftfreq(16384, dt)[np.abs(np.fft.rfft((x[k]) * np.hanning(k.sum()), 16384)).argmax()]
    early, late = (np.abs(x[(t > clear + a) & (t < clear + b)]).max() for a, b in ((0.020, 0.035), (0.050, 0.065))); d = math.log(early / late) / 0.030
    return dict(emt_ring_hz=float(f), emt_ring_damping_pct=100 * d / math.hypot(d, 2 * math.pi * f), emt_ring_50ms_pu=float(late))


STEADY = dict(damping_pct=5.0, weaker=1.5, ring_pu=0.02)


def steady(row):
    """Accept a control in the circuit: it settles, no oscillation above 0.02 pu is left 50 ms after clearing, and every
    oscillation of the closed voltage loop has 5 % damping, also with 1.5 times the network impedance. The 5 % is the
    damping target of the study for generators. The other two values are ASSUMED."""
    return bool(row["emt_settled"] and row["emt_ring_50ms_pu"] <= STEADY["ring_pu"] and min(row["mode_damping_pct"], row["mode_damping_weaker_pct"]) >= STEADY["damping_pct"])


def compare(eq, sets, xf, label, tend=2.5, point=0.0, dt=5e-6, clear=1.083):
    a, b = rms(eq, sets, xf, clear=clear, tend=tend), emt(eq, sets, xf, clear=clear, tend=tend, dt=dt, point=point)
    cap = {**rs.REGC, **sets}["imax"]; t = b["t"]; row = dict(case=label, fault_point_rad=point, dt_s=dt, cap_pu=cap, emt_peak_current_pu=b["i_spike"], emt_time_above_cap_ms=1e3 * float(((b["i"] > cap * 1.02) & (t >= 1)).sum() * (t[1] - t[0])),
                                                              emt_fault_open_s=b["t_open"])
    k = (t > 1.04) & (t < 1.08); late = (t > clear + 0.05)
    for n in ("i", "v", "p", "q"):
        s = smooth(t, b[n]); r = np.interp(t, a["t"], a[n])
        row[f"{n}_fault_rms"], row[f"{n}_fault_emt"] = float(r[k].mean()), float(s[k].mean())
        row[f"{n}_largest_difference_after_50ms"] = float(np.abs(s - r)[late].max()); row[f"{n}_end_rms"], row[f"{n}_end_emt"] = float(r[-1]), float(s[-1])
    for n, w in (("rms", a), ("emt", dict(b, p=smooth(t, b["p"])))):
        low = np.flatnonzero((w["t"] > clear) & (w["p"] < 0.95 * w["p"][0])); row[f"p95_s_{n}"] = float(w["t"][min(low[-1] + 1, len(w["t"]) - 1)] - clear) if len(low) else 0.0
        row[f"v_peak_{n}"] = float(w["v"][w["t"] > clear].max())
    s = smooth(t, b["v"]); row["v_peak_emt_one_cycle"] = float(s[t > clear].max())
    row["v_poi_peak_rms"], row["v_poi_peak_emt_one_cycle"] = float(a["v_poi"][a["t"] > clear].max()), float(smooth(t, b["v_poi"])[t > clear].max())
    end = t > t[-1] - 0.3; p = smooth(t, b["p"])[end]; p0 = a["p"][0]
    row["emt_settled"] = bool(np.ptp(p) < 0.01 * p0 and abs(p.mean() / p0 - 1) < 0.01)                        # steady within 1 % in the last 0.3 s
    row.update(ringing(t, b["v"], clear))
    for name, z in (("", 1.0), ("_weaker", STEADY["weaker"])):
        row[f"mode_hz{name}"], row[f"mode_damping{name}_pct"] = min((least_damped(eq, sets, z, p) for p in (1.0, 0.05)), key=lambda m: m[1])
    row["circuit_ok"] = steady(row)
    return row, a, b
