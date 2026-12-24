"""Averaged EMT check of the current-limited grid-following plants at bus 3088.

The project plant and the wind plant at bus 3092 connect to bus 3088, each through its own transformer. Both have the
control of rms_solver.Regc. The rest of the 2000-bus network is its Thevenin equivalent at bus 3088. A one-plant circuit
with the neighbor frozen as a constant current is kept for comparison (`alone`): it hides the interaction of the two
plants. The same reduced circuit is solved twice:

  * `rms`: the algebraic current cap and phasor network that the full-network solver uses, solved here by a separate
    method, so the result also checks the Newton solution of rms_solver;
  * `emt`: instantaneous currents and voltages in the stationary frame, an LC filter, a real current controller with
    delay and a modulation limit, and a fault that each phase interrupts at its own current zero.

Balanced circuit without a path for zero-sequence current. No switching ripple, DC link, or saturation. Per unit on the
converter MVA. The filter and current-loop values are those of converter/emt.py and are ASSUMED.
"""
from __future__ import annotations
import cmath, math
import numpy as np, pandas as pd
from scipy.optimize import brentq, root
from . import rms_solver as rs
from ..converter.emt import CF, RD, RF, TD, VCMAX

W0 = 2 * math.pi * 60
AXES = [cmath.exp(2j * math.pi * k / 3) for k in range(3)]
NS = 12                                                          # states of one plant in `emt`


def equivalent(c, r, project, campus, setpoints=None, line="L442", near=315):
    """Thevenin voltage and impedance at the renewable POI without the plants, before the fault and with `line` open.

    near: bus of the neighboring converter plant that shares the POI, None to leave it in the network as a constant
    current. Machines are represented by their voltage behind x''d and loads by impedances. The other converters hold
    their pre-fault current. All values are frozen at the pre-fault state. System base."""
    g = rs.Grid(c, r, {**project, "bess_rating": 0.0}, campus, rs.original("none"), (), None, setpoints)
    poi, re = int(project["re_bus"]), int(g.lines["GSU_RE"])
    xm, _, *xs = g.split(g.pack0()); _, V, Im, Ic = g.network(xm, xs, 0.0)
    q, k = g.groups[0], g.groups[0].tag.index("RE")
    out = dict(s0=complex(g.groups[0].p0[k], g.groups[0].q0[k]), v0=complex(g.V0[q.bus[k]]), zg=complex(g.case.branch[re, 2], g.case.branch[re, 3]), sn=float(q.sn[k]), vref=float(q.vref[k]))
    Ic = Ic.copy(); Ic[k] = 0
    if near is not None:
        b = g.case.branch; n = int(np.flatnonzero(q.bus == near)[0]); links = np.flatnonzero((b[:, :2].astype(int) == near).any(1) & (b[:, 10] > 0))
        if len(links) != 1 or set(b[links[0], :2].astype(int)) != {near, poi} or b[links[0], 8] not in (0, 1) or b[links[0], 4] or g.case.bus[near, 2:6].any(): raise ValueError("the neighbor must hang on the POI through one transformer")
        out["near"] = dict(s0=complex(q.p0[n], q.q0[n]), v0=complex(g.V0[near]), zg=complex(b[links[0], 2], b[links[0], 3]), sn=float(q.sn[n]), vref=float(q.vref[n])); Ic[n] = 0
    e = np.zeros(len(g.case.bus), complex); e[poi] = 1
    for name in ("before", "after"):
        if name == "after": g.status[g.lines[line]] = 0; g.rebuild()
        out[name] = (complex(g.full(Im, Ic)[poi]), complex(g.lu.solve(e)[poi]))
    return out


def scale(eq):
    """Move the equivalent to the converter base and turn the reference to the terminal voltage."""
    k = eq["sn"] / 100; turn = cmath.exp(-1j * cmath.phase(eq["v0"]))
    out = dict(s0=eq["s0"] / k, v0=eq["v0"] * turn, zg=eq["zg"] * k, vref=eq["vref"], share=1.0, before=(eq["before"][0] * turn, eq["before"][1] * k), after=(eq["after"][0] * turn, eq["after"][1] * k))
    out["plants"] = [out]                                                             # each plant on its own base, `share` is its rating relative to the first
    if "near" in eq:
        n = eq["near"]; m = n["sn"] / 100
        out["plants"].append(dict(s0=n["s0"] / m, v0=n["v0"] * turn, zg=n["zg"] * m, vref=n["vref"], share=n["sn"] / eq["sn"]))
    return out


def alone(eq):
    """The circuit with the neighbor as a constant current: its current moves into the Thevenin voltage."""
    n = eq["near"]; i = (n["s0"] / n["v0"]).conjugate()
    return {**{k: v for k, v in eq.items() if k != "near"}, **{w: (eq[w][0] + eq[w][1] * i, eq[w][1]) for w in ("before", "after")}}


def _device(eq, sets):
    q = {("_gain" if n == "k" else n): v for n, v in {**rs.REGC, **sets}.items() if n != "kind"}
    return rs.Regc([dict(bus=k, tag="RE", sn=100.0, v=p["vref"], s0=p["s0"]) for k, p in enumerate(eq["plants"])], np.array([p["v0"] for p in eq["plants"]]), 100.0, "machine", [{**q, "zt": p["zg"]} for p in eq["plants"]])


def rms(eq, sets, xf, start=1.0, clear=1.083, tend=2.5, h=1 / 4000):
    """Phasor solution. `xf` is the fault reactance in pu on the converter base."""
    eq = scale(eq); d = _device(eq, sets); x = d.x0.copy(); rows = []
    def source(t):
        e, z = eq["before"] if t < clear else eq["after"]
        if start <= t < clear: e, z = e * 1j * xf / (z + 1j * xf), z * 1j * xf / (z + 1j * xf)
        return e, z
    def volt(x, t):
        e, z = source(t); emf = d.emf(x)
        def one(k, vp):                                                               # current of plant k behind its transformer, held at the cap by a larger filter impedance
            m, zc, zk = complex(emf[k]), complex(d.z[k]), eq["plants"][k]["zg"]; cap = 0.0 if d.blocked[k] else float(d.imax[k])
            i = (m - vp) / (zc + zk)
            return i if abs(i) <= cap else 0j if cap == 0 else (m - vp) / (brentq(lambda s: abs((m - vp) / (s * zc + zk)) - cap, 1, 1e9, xtol=1e-12) * zc + zk)
        def gap(u): vp = complex(*u); r = e + z * sum(p["share"] * one(k, vp) for k, p in enumerate(eq["plants"])) - vp; return [r.real, r.imag]
        s = root(gap, volt.last, tol=1e-12)
        if abs(complex(*gap(s.x))) > 1e-8: raise FloatingPointError(f"no network solution at {t:.4f} s")
        volt.last = s.x; vp = complex(*s.x); i = [one(k, vp) for k in range(len(emf))]
        return np.array([vp + p["zg"] * a for p, a in zip(eq["plants"], i)]), i, vp
    volt.last = [eq["v0"].real, eq["v0"].imag]
    t = 0.0; f = lambda x, t: d.deriv(x, volt(x, t)[0])
    for n in range(int(round(tend / h)) + 1):
        t = n * h; v, i, vp = volt(x, t); s = v[0] * i[0].conjugate()
        rows.append((t, abs(v[0]), abs(i[0]), s.real, s.imag, abs(vp), abs(v[-1]), abs(i[-1])))
        a = f(x, t); b = f(x + h / 2 * a, t + h / 2); c = f(x + h / 2 * b, t + h / 2); k = f(x + h * c, t + h * (1 - 1e-9))
        x = x + h / 6 * (a + 2 * b + 2 * c + k); d.dt = h; d.clip(x, volt(x, t)[0])
    return dict(zip(("t", "v", "i", "p", "q", "v_poi", "v_near", "i_near"), np.array(rows).T))


def weaker(eq, z):
    """The network with its impedance times z and the same voltage at the plants for the output before the fault. System base."""
    i0 = sum((p["s0"] / p["v0"]).conjugate() for p in (eq, eq.get("near")) if p)
    return {**eq, **{w: (eq[w][0] + (1 - z) * eq[w][1] * i0, z * eq[w][1]) for w in ("before", "after")}}


def least_damped(eq, sets, z=1.0, output=1.0):
    """Frequency (Hz) and damping ratio (%) of the least damped oscillation of the control and the circuit after clearing.

    Small-signal, with the voltage loop closed (no deadband). A withdrawal that acts all the time (quick = 1) is part of
    that loop, a single withdrawal (quick = 2) is not. `output` is the share of the output before the fault."""
    q = {**rs.REGC, **sets}; s = {**sets, "db": 0.0, "quick": 0.0, "trv": q["thv"] if q["quick"] == 1 else q["trv"]}
    e = weaker(eq, z); e["before"] = e["after"]; plants = [{**p, "s0": complex(p["s0"].real * output, p["s0"].imag)} for p in (e, e.get("near")) if p]; v = [p["v0"] for p in plants]
    for _ in range(400): vp = e["after"][0] + e["after"][1] * sum((p["s0"] / u).conjugate() for p, u in zip(plants, v)); v = [vp + p["zg"] * (p["s0"] / u).conjugate() for p, u in zip(plants, v)]
    plants = [{**p, "v0": u, "vref": abs(u)} for p, u in zip(plants, v)]
    lam = emt({**plants[0], **({"near": plants[1]} if len(plants) > 1 else {})}, s, 1.0, modes=True)
    m = lam[(np.abs(lam - 1j * W0) > 1) & (lam.imag > 2 * math.pi * 20) & (lam.imag < 2 * math.pi * 1500)]     # the two series branches share one current: that state only turns at 60 Hz
    m = m[np.argmin(-m.real / np.abs(m))]
    return float(m.imag / 2 / math.pi), float(-100 * m.real / abs(m))


def _modes(deriv, y, t0):
    """Eigenvalues of the circuit in the frame that turns at 60 Hz, at the balance point next to y."""
    w = cmath.exp(1j * W0 * t0); vec = [k for k in range(len(y)) if k == len(y) - 1 or k % NS < 6]; turning = [k for k in vec if k == len(y) - 1 or k % NS < 4]
    pack = lambda y: np.array([p for k, a in enumerate(y) for p in ((complex(a).real, complex(a).imag) if k in vec else (a,))], float); size = len(y)

    def f(x):
        x = iter(x.tolist()); y = [complex(next(x), next(x)) if k in vec else next(x) for k in range(size)]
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
    eq = scale(eq); plants = eq["plants"]; q = {**rs.REGC, **sets}
    lc, rc, cap = q["xf"], RF, q["imax"]
    wc, ff = 2 * math.pi * q["wc"], 2 * math.pi * q["ff"]; kp = wc * lc / W0; ki = wc * rc / W0 * 20 * W0
    comp = CF                                                                          # reactive part of the filter capacitor current, per unit of voltage
    # states of each plant: converter current, capacitor voltage, transformer current, converter voltage (stationary frame), feed-forward voltage
    #   and current-controller integral (PLL frame), PLL angle, PLL integrator, |v|, iq reference, ip, fast |v|. Last state: grid current.
    y = []
    for p in plants:
        v, i = p["v0"], (p["s0"] / p["v0"]).conjugate(); ic = i + 1j * CF * v / (1 + 1j * CF * RD); th = cmath.phase(v); r = cmath.exp(-1j * th)
        uc = v + (rc + 1j * lc) * ic                                                   # filter capacitor current is added to the command
        y += [ic, v / (1 + 1j * CF * RD), i, uc, v * r, (uc - v - 1j * lc * ic) * r, th, 0.0, abs(v), p["s0"].imag / abs(v), p["s0"].real / abs(v), abs(v)]
    y.append(sum(p["share"] * (p["s0"] / p["v0"]).conjugate() for p in plants))
    line = [(p["share"], p["zg"].real, p["zg"].imag, p["vref"], p["s0"].real, p["s0"].imag) for p in plants]
    open_, faulted, cleared, rows, prev, spike, dips = [], False, False, [], None, 0.0, [[math.inf, False, 0.0] for _ in plants]     # dips: lowest fast |v|, done, time left
    en, zn = eq["before"]
    clamp = lambda a, lo, hi: lo if a < lo else hi if a > hi else a
    offset = point / W0

    def poi(y, t):
        """Terminal voltages and the POI voltage from Kirchhoff's current law on the current derivatives."""
        i_n = y[-1]; a = (en * cmath.exp(1j * W0 * t) + zn.real * i_n) / zn.imag; g = 1 / zn.imag; vts = []
        for k, (share, rg, lg, *_) in enumerate(line):
            ic, vc, ig = y[NS * k:NS * k + 3]; vt = vc + RD * (ic - ig); vts.append(vt); a += share * (vt - rg * ig) / lg; g += share / lg
        if not faulted: return vts, a / g
        if not open_: return vts, a / (g + 1 / xf)
        n = AXES[open_[0]]; s = a / n                                                  # one phase open: no fault current along its axis
        return vts, (s.real / g + 1j * s.imag / (g + 1 / xf)) * n

    def deriv(y, t, full=False):
        w = cmath.exp(1j * W0 * t); vts, vp = poi(y, t); d, row = [], [t]
        for k, (share, rg, lg, vref, p0, q0) in enumerate(line):
            ic, vc, ig, uc, vf, xi, th, xw, vm, iqr, ipr, vh = y[NS * k:NS * k + NS]; vt = vts[k]
            rot = cmath.exp(-1j * (th + W0 * t)); vdq, idq = vt * rot, ic * rot; v = abs(vt); vq = vdq.imag
            track = v >= q["vfrz"]
            dw = clamp((q["kppll"] * vq if track else 0) + xw, -q["wmax"], q["wmax"])
            e = vref - (max(vm, vh) if q["quick"] == 1 else vm); db = q["db"]; e = e - db if e > db else e + db if e < -db else 0.0
            iq = clamp(iqr + clamp(q["k"] * e, -q["iqmax"], q["iqmax"]) - q["khv"] * max(vh - q["volim"], 0.0), -cap, cap); ip = clamp(ipr, -cap, cap)
            if q["prio"] == "Q": ip = clamp(ip, -math.sqrt(cap * cap - iq * iq), math.sqrt(cap * cap - iq * iq))
            else: m = math.sqrt(cap * cap - ip * ip); iq = clamp(iq, -m, m)
            ref = ip - 1j * iq + 1j * comp * vm                                        # capacitor current on top of the plant command
            if abs(ref) > cap: ref *= cap / abs(ref)
            if q["vblock"] and abs(vt - complex(rg, lg) * ig) < q["vblock"]: ref = 0j
            err = ref - idq; u = vf + kp * err + xi + 1j * lc * idq
            sat = abs(u) > VCMAX
            if sat: u *= VCMAX / abs(u)
            vl = max(vm, 0.01); want = clamp(p0 / vl, -cap, cap)
            if vm <= q["zerox"]: want = 0.0
            elif vm < q["brkpt"]: m = (vm - q["zerox"]) * q["lvpl1"] / (q["brkpt"] - q["zerox"]); want = clamp(want, -m, m)
            dip = v <= q["vdip"] or v >= q["vup"]
            d += [W0 / lc * (uc - vt - rc * ic), W0 / CF * (ic - ig), W0 / lg * (vt - vp - rg * ig),
                  (u / rot - uc) / TD, (vdq - vf) * ff, 0j if sat else ki * err, dw, q["kipll"] * vq if track and abs(xw) < q["wmax"] else 0.0,
                  (v - vm) / (q["thv"] if dips[k][2] > 1e-9 else q["trv"]), 0.0 if dip else (q0 / vl - iqr) / q["tiq"], min((want - ipr) / q["te"], q["ramp"]), (v - vh) / q["thv"]]
            if full: row += [v, abs(ic), (vt * ic.conjugate()).real, (vt * ig.conjugate()).imag, abs(vp), abs(ig), abs(ref)] if k == 0 else [v, abs(ic)]
        d.append(W0 / zn.imag * (vp - en * w - zn.real * y[-1]))
        return (d, row) if full else d

    # the capacitor and the grid voltage must rotate with the frame before the fault: start in the settled state
    t0 = start - 0.35 - offset
    turn = cmath.exp(1j * W0 * t0); y = [a * turn if k == len(y) - 1 or k % NS < 4 else a for k, a in enumerate(y)]
    if modes: return _modes(deriv, y, t0)
    current = lambda y: sum(p[0] * y[NS * k + 2] for k, p in enumerate(line)) - y[-1]
    n = int(round((tend - t0) / dt)); on = int(round((start - t0) / dt)); off = int(round((clear - t0) / dt))
    for k in range(n + 1):
        t = t0 + k * dt
        if k == on: faulted = True
        if k >= off and faulted:
            i_f = current(y); now = [(i_f / a).real for a in AXES]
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
            for m, s in enumerate(dips):
                vh = y[NS * m + 11]; low = vh < q["vdip"]; back = not s[1] and (vh > min(s[0], vh) + q["vrise"] if low else s[0] < math.inf)
                s[2] = q["twin"] if back else max(s[2] - dt, 0.0)
                if back: y[NS * m + 8] = max(y[NS * m + 8], line[m][3])
                s[0], s[1] = (min(s[0], vh), s[1] or back) if low else (math.inf, False)
        if not math.isfinite(abs(y[0])) or abs(y[0]) > 1e4: raise FloatingPointError(f"EMT solution diverged at {t:.5f} s")
    names = ("t", "v", "i", "p", "q", "v_poi", "i_gsu", "i_ref", "v_near", "i_near")[:len(rows[0])]
    return {**dict(zip(names, np.array(rows).T)), "i_spike": spike, "t_open": t_open if cleared else math.nan}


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


# --- Tuning of the current loop ----------------------------------------------------------------------------------------
# Bandwidths in Hz. 500 Hz is the fastest current loop with 60 degrees of phase margin at the 150 us delay (90 - 360 * 500 * 150e-6 = 63).
LOOPS = [(wc, ff) for wc in (300.0, 400.0, 500.0) for ff in (400.0, 200.0, 100.0, 50.0, 20.0, 10.0)]
LOOP_IMPEDANCE = (0.5, 1.0, 1.5, 2.0)


def worst_mode(eq, sets, z):
    return min((least_damped(eq, sets, z, p) for p in (1.0, 0.05)), key=lambda m: m[1])


def loop_row(a):
    """Damping of every plant with one tuning of the current loop, and the current peak of the fault. Voltage control unchanged."""
    global TD
    eq, wc, ff, xf = a; q = dict(wc=wc, ff=ff); row = dict(current_loop_hz=wc, feed_forward_hz=ff)
    for z in LOOP_IMPEDANCE: row[f"mode_hz_{z:g}"], row[f"damping_pct_{z:g}"] = worst_mode(eq, q, z)
    keep, TD = TD, 250e-6
    try: row["damping_pct_1_delay_250us"] = worst_mode(eq, q, 1.0)[1]
    finally: TD = keep
    r = emt(eq, q, xf * eq["sn"] / 100, tend=1.2)
    return dict(row, peak_current_pu=r["i_spike"], near_peak_current_pu=float(r["i_near"][r["t"] >= 1].max()))


def choose_loop(d):
    """5 % damping or more at every impedance up to twice the value of the study, then the smallest change of the feed-forward, then of the loop."""
    ok = d[(d[[f"damping_pct_{z:g}" for z in LOOP_IMPEDANCE]] >= STEADY["damping_pct"]).all(axis=1)]
    if ok.empty: raise RuntimeError("no current loop keeps both plants damped")
    b = ok.sort_values(["feed_forward_hz", "current_loop_hz"], ascending=[False, True]).iloc[0]
    return dict(wc=float(b.current_loop_hz), ff=float(b.feed_forward_hz))


def loops(ex, eq, xf, path):
    """Every tuning in `LOOPS` on one network. `xf` is the fault reactance on the system base. Writes the table and returns the choice."""
    d = pd.DataFrame(list(ex.map(loop_row, [(eq, *k, xf) for k in LOOPS]))); q = choose_loop(d)
    d["selected"] = (d.current_loop_hz == q["wc"]) & (d.feed_forward_hz == q["ff"])
    d.to_csv(path, index=False); print(d.round(3).to_string(), flush=True)
    return q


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
    if "v_near" in b: row["v_near_peak_rms"], row["v_near_peak_emt_one_cycle"], row["near_peak_current_pu"] = float(a["v_near"][a["t"] > clear].max()), float(smooth(t, b["v_near"])[t > clear].max()), float(b["i_near"][t >= 1].max())
    row["v_poi_peak_rms"], row["v_poi_peak_emt_one_cycle"] = float(a["v_poi"][a["t"] > clear].max()), float(smooth(t, b["v_poi"])[t > clear].max())
    end = t > t[-1] - 0.3; p = smooth(t, b["p"])[end]; p0 = a["p"][0]
    row["emt_settled"] = bool(np.ptp(p) < 0.01 * p0 and abs(p.mean() / p0 - 1) < 0.01)                        # steady within 1 % in the last 0.3 s
    row.update(max((ringing(t, b[n], clear) for n in ("v", "v_near") if n in b), key=lambda m: m["emt_ring_50ms_pu"]))      # the plant that oscillates most
    for name, z in (("", 1.0), ("_weaker", STEADY["weaker"])):
        row[f"mode_hz{name}"], row[f"mode_damping{name}_pct"] = min((least_damped(eq, sets, z, p) for p in (1.0, 0.05)), key=lambda m: m[1])
    row["circuit_ok"] = steady(row)
    return row, a, b
