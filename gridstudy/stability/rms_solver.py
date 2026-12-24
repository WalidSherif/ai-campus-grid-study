"""Independent RMS simulator of the whole network, written to check and extend the ANDES results.

Same machine, exciter, governor and stabilizer data as dynamics.py. The formulation is different on purpose:

  * The network is a complex current balance Y V = I, not a power balance in polar form. V = 0 satisfies a power
    balance at any bus whose device power vanishes with voltage, so ANDES can settle on a false zero, or on a negative
    magnitude. Neither exists here, because a magnitude is always the modulus of a complex number.
  * Loads are constant impedances, as in the ANDES time simulation (PQ.config p2z = q2z = 1).
  * Machines have x''d = x''q and no armature resistance, so each one is an exact Norton source of its states.
  * Converters form a small nonlinear set that Newton iterations solve on the network reduced to device buses.

Converter models
  regca   REGCA1 + REECB1 with the ANDES 2.0.0 equations. The current is locked to the terminal voltage angle.
  regf1   REGF1 with the ANDES 2.0.0 equations. It has power limits but no current limit.
  regc    Grid-following voltage source behind an impedance with a PLL and an algebraic current cap (REGC_C type). The
          inner current loop is condensed to its closed-loop lag `te`.
  regfm   Grid-forming droop source behind a reactance with the REGFM_A1 fault current limiter (PNNL-35110, 3.3).

All parameters of regc and regfm are per unit on the converter's own MVA base. Those of regca and regf1 follow ANDES,
which converts only some of them to the system base; set bases="machine" to convert every one and to apply the active
current ramp as documented.
"""
from __future__ import annotations
import time
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu
from ..core.grid import *
from ..core.grid import Case
from ..core.acpf import admittance, components, solve
from . import dynamics as dy

W0 = 2 * np.pi * 60
RE_BUS, BESS_BUS = 90000, 90001
SEXS = dict(TA=1.0, TB=10.0, K=100.0, TE=0.05, EMIN=-4.0, EMAX=8.0)     # as in dynamics.build
GOV = dict(T1=0.4, T2=2.0)

# Generic settings of dynamics._ibr. `raw` marks the values that ANDES leaves on the system base.
REGCA = dict(Tg=0.02, Brkpt=0.9, Zerox=0.4, Lvpnt1=0.8, Lvpnt0=0.4, Volim=1.2, Tfltr=0.02, Vdip=0.85, Vup=1.15, Trv=0.02,
             db=0.02, Tiq=0.02, Imax=1.3, Iolim=-1.3, Kqv=2.0, Iqh1=1.05, Rrpwr=10.0, Lvpl1=1.22, Khv=0.7)
RAW = ("Kqv", "Iqh1", "Rrpwr", "Lvpl1", "Khv")

# Improved grid-following model. The values shared with REGCA are the study's own generic settings on the machine base.
# xf, te, the PLL and vfrz are ASSUMED (the PLL is the 10 Hz, 0.7 damping loop of converter/emt.py). te is the sum of the
# small lags of the converter/emt.py current loop: 0.53 ms (300 Hz bandwidth), 0.15 ms (delay) and 0.40 ms (feed-forward).
WN = 2 * np.pi * 10
REGC = dict(kind="regc", rf=0.005, xf=0.15, te=0.001, imax=1.3, prio="Q", k=2.0, db=0.02, iqmax=1.05, vdip=0.85, vup=1.15,
            trv=0.02, tiq=0.02, kppll=2 * 0.7 * WN, kipll=WN ** 2, wmax=W0 * 0.1, vfrz=0.15, zerox=0.4, brkpt=0.9,
            lvpl1=1.22, ramp=10.0, volim=1.2, khv=0.7, thv=0.002, quick=0.0, vrise=0.3, twin=0.010, vblock=0.0, zt=0.0, wc=300.0, ff=400.0)
# volim and khv lower the reactive current when the terminal voltage passes volim, with their own short filter thv.
# quick = 1 withdraws the voltage-dependent current with that short filter for as long as the short filter is above the slow one.
# quick = 2 withdraws it once per dip: when the short filter has risen vrise above its lowest value, or passes vdip, the slow
# filter restarts at the reference voltage and follows with the time constant thv for the time twin. After that the original
# slow voltage loop is back unchanged. vrise must exceed the voltage that the converter's own reactive current adds behind its
# transformer, at most iqmax times the reactance: 0.12 pu for the project plant and 0.26 pu for the plant at bus 3092.
# wc and ff are the bandwidths in Hz of the current loop and of its voltage feed-forward. Only the averaged circuit has them.
# Below vblock the converter gives no current. The voltage for this decision is the one behind the impedance zt.
# Improved grid-forming model: example values of PNNL-35110 Table 1, except the 2 % droop, the 4.5 % Q droop and the Q
# range, which keep the study's settings, and imax, which takes the lower end of the documented 1.5 to 3 pu.
REGFM = dict(kind="regfm", rf=0.0, xf=0.15, droop=0.02, mq=0.045, kpv=0.0, kiv=5.86, emax=1.15, emin=0.0, pmax=1 / 1.1,
             pmin=-1 / 1.1, kppmax=0.01, kipmax=0.1, qmax=1.0, qmin=-1.0, kpqmax=3.0, kiqmax=20.0, tp=0.01, tq=0.01,
             tv=0.01, imax=1.5, freeze=True)


def original(mode="gfm", bases="andes"):
    """The models and settings of dynamics.build. mode: none | gfl | gfm for the battery."""
    return dict(mode=mode, bases=bases, existing=dict(kind="regca"), re=dict(kind="regca"),
                bess=dict(kind="regf1" if mode == "gfm" else "regca"), override={})


def improved(mode="gfm", re=None, bess=None, near=(), near_set=None, existing=None):
    """Current-limited models for the project and for the plants on the buses in `near`; the others stay as they were."""
    b = {**(REGFM if mode == "gfm" else REGC), **(bess or {})}
    return dict(mode=mode, bases="andes", existing=existing or dict(kind="regca"), re={**REGC, **(re or {})}, bess=b,
                override={int(k): {**REGC, **(near_set or {})} for k in near})


class NoSolution(RuntimeError):
    """The algebraic equations have no solution that Newton could find with nonnegative voltage magnitudes."""

    def __init__(self, t, residual, bus):
        super().__init__(f"no network solution at t = {t:.6f} s, residual {residual:.2e} pu at bus index {bus}")
        self.t, self.residual, self.bus = t, residual, bus


def extend(c: Case, r, project=None, campus=None, mode="none", setpoints=None):
    """Add the project buses and transformers and solve the initial power flow exactly as dynamics.build and ANDES do."""
    base, live = c.baseMVA, (c.bus[:, BTYPE] != 4) & np.isfinite(r.vm)
    bus, branch, ext = c.bus.copy(), c.branch.copy(), list(c.ext)
    ref = int(np.flatnonzero(bus[:, BTYPE] == 3)[0])
    bus[~live, BTYPE] = 4
    bus[live, BTYPE] = 1
    bus[live, VM], bus[live, VA] = r.vm[live], np.rad2deg(np.angle(r.V[live]))
    if campus is not None:
        bus[int(campus[0]), PD] += campus[1]; bus[int(campus[0]), QD] += campus[2]
    on = (c.gen[:, GSTAT] > 0) & live[c.gen[:, GBUS].astype(int)]
    fuel = np.array(c.fuel)
    dev = []
    for b in np.unique(c.gen[on, GBUS].astype(int)):
        ks = np.flatnonzero(on & (c.gen[:, GBUS] == b))
        p = r.Pg_slack if b == ref else c.gen[ks, PG].sum()
        dev.append(dict(bus=int(b), tag=str(b), p=float(p), sn=float(c.gen[ks, MBASE].sum()), pmax=float(c.gen[ks, PMAX].sum()),
                        fuel=str(fuel[ks[0]]), v=float(r.vm[b]), q=float(r.Qg[b])))
    lines = {f"L{k}": k for k in range(len(branch))}
    if project:
        rb = int(project["re_bus"])
        for nm, mw, rating in (("RE", project["re_mw"], 800.0), ("BESS", project.get("bess_mw_out", 0.0), project.get("bess_rating", 0.0))):
            if rating <= 0 or (nm == "BESS" and mode == "none"): continue
            n = len(bus)
            row = np.zeros(bus.shape[1]); row[[BUS_I, BTYPE, VM, VA, BKV, VMAX, VMIN]] = n, 1, r.vm[rb], np.rad2deg(np.angle(r.V[rb])), 34.5, 1.2, 0.8
            line = np.zeros(branch.shape[1]); line[[F, T, R, X, BSTAT]] = rb, n, 0.002 * base / rating, 0.10 * base / rating, 1
            lines[f"GSU_{nm}"] = len(branch)
            bus, branch = np.vstack([bus, row]), np.vstack([branch, line])
            ext.append(RE_BUS if nm == "RE" else BESS_BUS)
            dev.append(dict(bus=n, tag=nm, p=float(mw), sn=1.1 * rating, rating=rating, pmax=rating, fuel="project", v=float(r.vm[rb]), q=0.0))
    for d in dev:
        d["v"] = float((setpoints or {}).get(d["tag"], d["v"]))
    gen = np.zeros((len(dev), c.gen.shape[1]))
    for k, d in enumerate(dev):
        gen[k, [GBUS, PG, QG, QMAX, QMIN, VG, MBASE, GSTAT, PMAX]] = d["bus"], d["p"], 0, 1e5, -1e5, d["v"], d["sn"], 1, d["pmax"]
        bus[d["bus"], BTYPE] = 2
    bus[ref, BTYPE] = 3
    e = Case(c.name, base, bus, gen, branch, np.array(ext))
    s = solve(e, qlim=False, tol=1e-10, maxit=30)
    if not s.converged: raise RuntimeError("Initial power flow did not converge")
    inj = s.V * (admittance(e)[0] @ np.nan_to_num(s.V)).conj() * base + bus[:, PD] + 1j * bus[:, QD]
    for d in dev:
        d["s0"] = complex(inj[d["bus"]]) / base
    return e, s, dev, lines


def _sat(S10, S12):
    a = np.sqrt(S10 / (S12 * 1.2))
    A = 1.2 - (1.0 - 1.2) / (a - 1)
    return A, S12 * 1.2 * (a - 1) ** 2 / 0.04


class Machines:
    """GENROU + SEXS, TGOV1 on the governed buses, IEEEST on the buses in `pss`. Per unit on each machine's own base."""
    N = 10
    P = 5

    def __init__(self, dev, V, base, gov, pss, pss_set):
        g = dy.GENROU
        self.bus = np.array([d["bus"] for d in dev]); self.tag = [d["tag"] for d in dev]
        self.sn = np.array([d["sn"] for d in dev]); self.k = self.sn / base
        m = [dy.MACH[d["fuel"]] for d in dev]
        self.M = np.array([q["M"] for q in m])
        self.gov = np.array([d["bus"] in gov for d in dev])
        self.R = np.array([q["R"] or 1.0 for q in m]); self.T3 = np.array([q["T3"] or 1.0 for q in m])
        self.A, self.B = _sat(g["S10"], g["S12"])
        self.x2 = g["xd2"]
        self.on = np.ones(len(dev), bool)
        self.gd1 = (g["xd2"] - g["xl"]) / (g["xd1"] - g["xl"]); self.gq1 = (g["xq2"] - g["xl"]) / (g["xq1"] - g["xl"])
        self.gd2 = (g["xd1"] - g["xd2"]) / (g["xd1"] - g["xl"]) ** 2; self.gq2 = (g["xq1"] - g["xq2"]) / (g["xq1"] - g["xl"]) ** 2
        self.gqd = (g["xq"] - g["xl"]) / (g["xd"] - g["xl"])
        v = V[self.bus]
        i = np.conj(np.array([d["s0"] for d in dev]) / v) / self.k
        psi = v + 1j * self.x2 * i                                  # sub-transient flux; saturation depends only on its size
        Se = self._se(np.abs(psi))
        a, b = np.abs(psi) * (1 + Se * self.gqd), np.abs(i) * (g["xq2"] - g["xq"])
        th = np.angle(psi) - np.angle(i)
        delta = np.arctan(b * np.cos(th) / (b * np.sin(th) - a)) + np.angle(psi)
        rot = np.exp(-1j * delta)
        pd, pq = (psi * rot).real, -(psi * rot).imag
        iq, id_ = (i * rot).real, -(i * rot).imag
        vf = (Se + 1) * pd + (g["xd"] - g["xd2"]) * id_
        e1q = id_ * (g["xd1"] - g["xd"]) - Se * pd + vf
        e1d = iq * (g["xq"] - g["xq1"]) - Se * self.gqd * pq
        e2d = id_ * (g["xl"] - g["xd"]) - Se * pd + vf
        e2q = -iq * (g["xl"] - g["xq"]) - Se * self.gqd * pq
        self.pm0 = (v * i.conj()).real
        self.vmax = np.maximum([d["pmax"] / d["sn"] for d in dev], self.pm0 * 1.0001)
        self.vref = np.abs(v) + vf / SEXS["K"]
        self.x0 = np.array([delta, np.zeros_like(delta), e1q, e1d, e2d, e2q, vf / SEXS["K"], vf, self.pm0, self.pm0])
        self.ip = np.flatnonzero([d["bus"] in set(pss) for d in dev])
        self.pss = {**dy.PSS, **(pss_set or {})}
        self.p0 = np.zeros((self.P, len(self.ip)))

    def _se(self, psi):
        return np.where(psi >= self.A, (psi - self.A) ** 2 * self.B / np.maximum(psi, 1e-9), 0.0)

    def norton(self, x):
        """Current behind x'', on the system base."""
        pd = self.gd1 * x[2] + (1 - self.gd1) * x[4]
        pq = self.gq1 * x[3] + (1 - self.gq1) * x[5]
        return (pd - 1j * pq) * np.exp(1j * x[0]) / (1j * self.x2) * self.k * self.on

    def deriv(self, x, p, V):
        g, on = dy.GENROU, self.on
        delta, w, e1q, e1d, e2d, e2q, xl, efd, gate, xg = x
        pd = self.gd1 * e1q + (1 - self.gd1) * e2d
        pq = self.gq1 * e1d + (1 - self.gq1) * e2q
        vdq = V * np.exp(-1j * delta)
        i = ((pd - 1j * pq) - vdq) / (1j * self.x2) * on
        iq, id_ = i.real, -i.imag
        pe = (vdq * i.conj()).real
        se = self._se(np.hypot(pd, pq))
        vs = np.zeros_like(w); dp = np.zeros_like(p)
        if len(self.ip):
            q = self.pss
            u = w[self.ip]
            dp[0] = (u - p[1] - q["A1"] * p[0]) / q["A2"]
            dp[1] = p[0]
            y1 = q["T1"] / q["T2"] * (p[1] - p[2]) + p[2]; dp[2] = (p[1] - p[2]) / q["T2"]
            y2 = q["T3"] / q["T4"] * (y1 - p[3]) + p[3]; dp[3] = (y1 - p[3]) / q["T4"]
            y3 = q["KS"] * y2; dp[4] = (y3 - p[4]) / q["T6"]
            vs[self.ip] = np.clip(q["T5"] / q["T6"] * (y3 - p[4]), q["LSMIN"], q["LSMAX"])
        s = SEXS
        err = self.vref - np.abs(V) + vs
        dxl = (err - xl) / s["TB"]
        de = (s["K"] * (s["TA"] / s["TB"] * (err - xl) + xl) - efd) / s["TE"]
        de = np.where((efd >= s["EMAX"]) & (de > 0) | (efd <= s["EMIN"]) & (de < 0), 0, de)
        dg = np.where(self.gov, (self.pm0 - w / self.R - gate) / GOV["T1"], 0)
        dg = np.where((gate >= self.vmax) & (dg > 0) | (gate <= 0) & (dg < 0) & self.gov, 0, dg)
        tm = np.where(self.gov, GOV["T2"] / self.T3 * (gate - xg) + xg, self.pm0)
        d = np.array([W0 * w, (tm - pe) / self.M,
                      (efd - (e1q + (g["xd"] - g["xd1"]) * (self.gd1 * id_ - self.gd2 * e2d + self.gd2 * e1q) + se * pd)) / g["Td10"],
                      -(e1d + (g["xq"] - g["xq1"]) * (self.gq2 * e1d - self.gq2 * e2q - self.gq1 * iq) + se * pq * self.gqd) / g["Tq10"],
                      (-e2d + e1q - (g["xd1"] - g["xl"]) * id_) / g["Td20"], (-e2q + e1d + (g["xq1"] - g["xl"]) * iq) / g["Tq20"],
                      dxl, de, dg, np.where(self.gov, (gate - xg) / self.T3, 0)]) * on
        return d, dp, tm, pe

    def clip(self, x):
        np.clip(x[7], np.minimum(SEXS["EMIN"], self.x0[7]), np.maximum(SEXS["EMAX"], self.x0[7]), out=x[7])
        x[8] = np.where(self.gov, np.clip(x[8], np.minimum(0, self.pm0), self.vmax), x[8])


def deadband(x, d):
    return np.where(x > d, x - d, np.where(x < -d, x + d, 0.0))


class Regca:
    """REGCA1 + REECB1 (PFFLAG 0, VFLAG 1, QFLAG 0, Q priority) in the per-unit system of ANDES: system base."""
    N = 5            # iq, ip, filtered v (REGCA1), filtered v (REECB1), reactive current reference

    def __init__(self, dev, V, base, bases, sets):
        self.bus = np.array([d["bus"] for d in dev], int); self.tag = [d["tag"] for d in dev]
        self.sn = np.array([d["sn"] for d in dev]); k = self.sn / base
        self.on, self.y = np.ones(len(dev), bool), np.zeros(len(dev), complex)
        for n, v in REGCA.items():
            v = np.array([q.get(n, v) for q in sets])
            if n in ("Imax", "Iolim") or (n in RAW and bases == "machine"): v = v * k
            setattr(self, n, v)
        # RateLimiter.check_eq of ANDES limits T dx/dt, not dx/dt, so its ramp is faster than the setting by 1 / Tg
        self.rate = self.Rrpwr if bases == "machine" else self.Rrpwr / self.Tg
        v = np.abs(V[self.bus]); s = np.array([d["s0"] for d in dev])
        self.p0, self.q0, self.vref = s.real, s.imag, np.array([d["v"] for d in dev])
        self.x0 = np.array([s.imag / v, s.real / v, v, v, s.imag / v])

    def inject(self, x, V):
        v = np.abs(V)
        ip = x[1] * np.clip((v - self.Lvpnt0) / (self.Lvpnt1 - self.Lvpnt0), 0, 1)
        iq = np.maximum(x[0] - self.Khv * np.maximum(v - self.Volim, 0), self.Iolim)
        return (ip - 1j * iq) * V / np.maximum(v, 1e-12) * self.on

    current = inject

    def deriv(self, x, V):
        v = np.abs(V); vp = np.maximum(v, 0.01)
        dip = (v <= self.Vdip) | (v >= self.Vup)
        iqc = np.clip(x[4] + np.clip(self.Kqv * deadband(self.vref - x[3], self.db), -self.Iqh1, self.Iqh1), -self.Imax, self.Imax)
        ipc = np.clip(self.p0 / vp, 0, np.sqrt(np.maximum(self.Imax ** 2 - iqc ** 2, 0)))
        dip_ = np.minimum((ipc - x[1]) / self.Tg, self.rate)
        dip_ = np.where((x[1] >= self.cap(x)) & (dip_ > 0), 0, dip_)
        return np.array([(iqc - x[0]) / self.Tg, dip_, (v - x[2]) / self.Tfltr, (v - x[3]) / self.Trv,
                         np.where(dip, 0, (self.q0 / vp - x[4]) / self.Tiq)]) * self.on

    def cap(self, x):
        return np.where(x[2] <= self.Zerox, 0, np.where(x[2] >= self.Brkpt, 1e4, (x[2] - self.Zerox) * self.Lvpl1 / (self.Brkpt - self.Zerox)))

    def clip(self, x, V):
        """The low-voltage power logic pulls the state down to its limit while the command asks for more."""
        want = np.clip(self.p0 / np.maximum(np.abs(V), 0.01), 0, self.Imax)
        x[1] = np.where(want >= x[1], np.minimum(x[1], self.cap(x)), x[1])

    def limited(self, x, V):
        return np.zeros(len(self.bus), bool)


class Regf1:
    """REGF1 on the system base, one device. The network sees ud + j uq behind xf; there is no current limit."""
    N = 13           # Pf, Qf, Psig, Qsig, xP, xQ, delta, xvd, xvq, xid, xiq, ud, uq

    def __init__(self, dev, V, base, bases, sets):
        self.bus = np.array([d["bus"] for d in dev], int); self.tag = [d["tag"] for d in dev]; self.on = np.ones(len(dev), bool)
        self.sn = np.array([d["sn"] for d in dev])
        g = [dy.grid_forming(d["rating"], base) for d in dev]
        k = self.sn / base
        self.g = {n: np.array([q[n] for q in g]) for n in g[0]}
        for n in ("Pmax", "Pmin", "Qmax", "Qmin"): self.g[n] = self.g[n] * k
        self.xf = 0.2 / k
        self.y = 1 / (1j * self.xf)
        v = V[self.bus]; s = np.array([d["s0"] for d in dev]); i = np.conj(s / v)
        th = np.angle(v); self.vref = np.array([d["v"] for d in dev]); self.vset = np.abs(v)
        idq = i * np.exp(-1j * th); u = np.abs(v) + 1j * self.xf * idq
        z = np.zeros(len(dev))
        self.x0 = np.array([s.real, s.imag, s.real, s.imag, s.real, s.imag, th, idq.real, idq.imag, z, z, u.real, u.imag])

    def inject(self, x, V):
        return (x[11] + 1j * x[12]) * np.exp(1j * x[6]) * self.y * self.on

    def current(self, x, V):
        return self.inject(x, V) - self.y * V * self.on

    def deriv(self, x, V):
        g, Te, Tr = self.g, 0.005, 0.005
        rot = np.exp(-1j * x[6]); vdq = V * rot; i = self.current(x, V) * rot
        S = vdq * i.conj()
        eP, eQ = x[2] - x[0], x[3] - x[1]
        piP, piQ = 5.0 * eP + x[4], 0.1 * eQ + x[5]
        vr = (piQ - x[1]) * g["Qdrp"] + self.vset
        ed, eq = vr - vdq.real, -vdq.imag
        idr, iqr = g["KPv"] * ed + x[7], g["KPv"] * eq + x[8]
        lag = lambda u, y, lo, hi: np.where((y >= hi) & (u > y) | (y <= lo) & (u < y), 0, (u - y) / g["Tpm"])
        return np.array([(S.real - x[0]) / Tr, (S.imag - x[1]) / Tr, lag(x[0], x[2], g["Pmin"], g["Pmax"]), lag(x[1], x[3], g["Qmin"], g["Qmax"]),
                         g["KIplim"] * eP, g["KIqlim"] * eQ, np.clip(W0 * g["wdrp"] * (piP - x[0]), -75, 75), g["KIv"] * ed, g["KIv"] * eq,
                         g["KIi"] * (idr - i.real), g["KIi"] * (iqr - i.imag),
                         (g["KPi"] * (idr - i.real) + x[9]) / Te, (g["KPi"] * (iqr - i.imag) + x[10]) / Te]) * self.on

    def clip(self, x, V):
        np.clip(x[2], self.g["Pmin"], self.g["Pmax"], out=x[2]); np.clip(x[3], self.g["Qmin"], self.g["Qmax"], out=x[3])

    def limited(self, x, V):
        return np.zeros(len(self.bus), bool)


class Capped:
    """Voltage source behind rf + j xf with a circular cap on the output current, enforced in the network solution.

    The cap scales the current and keeps its angle, which equals raising the source impedance by a real factor >= 1. In
    series with an inductive grid the size of the current then falls monotonically with that factor, from above the cap
    to zero, so exactly one solution exists at every grid voltage, including zero.
    """

    def _base(self, dev, V, base, sets):
        self.bus = np.array([d["bus"] for d in dev], int); self.tag = [d["tag"] for d in dev]
        self.sn = np.array([d["sn"] for d in dev]); self.k = self.sn / base
        self.on, self.blocked = np.ones(len(dev), bool), np.zeros(len(dev), bool)
        for n in sets[0]:
            setattr(self, n, np.array([q[n] for q in sets]))
        self.z = self.rf + 1j * self.xf
        self.y = self.k / self.z
        v = V[self.bus]
        return v, np.array([d["s0"] for d in dev]) / self.k

    def demand(self, x, V):
        return (self.emf(x) - V) / self.z

    def current(self, x, V):
        i = self.demand(x, V)
        lim = np.where(self.blocked, 0.0, self.imax)
        return i * np.minimum(1, lim / np.maximum(np.abs(i), 1e-12)) * self.k * self.on

    def inject(self, x, V):
        return self.current(x, V) + self.y * V * self.on

    def limited(self, x, V):
        return (np.abs(self.demand(x, V)) > self.imax * (1 + 1e-9)) & self.on


class Regc(Capped):
    N = 8            # PLL angle, PLL integrator, Ed, Eq, filtered |V|, reactive reference, active current, |V| for overvoltage

    def __init__(self, dev, V, base, bases, sets):
        v, s = self._base(dev, V, base, sets)
        self.p0, self.q0, self.vref = s.real, s.imag, np.array([d["v"] for d in dev])
        th, vm = np.angle(v), np.abs(v)
        i = np.conj(s / v) * np.exp(-1j * th)
        e = vm + self.z * i
        z = np.zeros(len(dev))
        self.x0 = np.array([th, z, e.real, e.imag, vm, s.imag / vm, s.real / vm, vm])
        self.q_first = np.array([q["prio"] == "Q" for q in sets])
        self.lowest, self.done = np.full(len(dev), np.inf), np.zeros(len(dev), bool)   # of the dip in progress
        self.left, self.dt = np.zeros(len(dev)), 0.0                                   # remaining time of the short filter, last step

    def emf(self, x):
        return (x[2] + 1j * x[3]) * np.exp(1j * x[0])

    def command(self, x):
        """Active and reactive current commands inside the circular limit, with the chosen priority."""
        seen = np.where(self.quick == 1, np.maximum(x[4], x[7]), x[4])
        inj = np.clip(self.k_ * deadband(self.vref - seen, self.db), -self.iqmax, self.iqmax)
        iq = np.clip(x[5] + inj - self.khv * np.maximum(x[7] - self.volim, 0), -self.imax, self.imax)
        ip = np.clip(x[6], -self.imax, self.imax)
        room = lambda a: np.sqrt(np.maximum(self.imax ** 2 - a ** 2, 0))
        return np.where(self.q_first, np.clip(ip, -room(iq), room(iq)), ip), np.where(self.q_first, iq, np.clip(iq, -room(ip), room(ip)))

    def deriv(self, x, V):
        v = np.abs(V); vdq = V * np.exp(-1j * x[0]); vq = vdq.imag
        track = v >= self.vfrz
        w = np.clip(np.where(track, self.kppll * vq, 0) + x[1], -self.wmax, self.wmax)
        dip = (v <= self.vdip) | (v >= self.vup)
        ip, iq = self.command(x)
        e = vdq + self.z * (ip - 1j * iq)
        vf = np.maximum(x[4], 0.01)
        want = np.clip(self.p0 / vf, -self.imax, self.imax)
        lv = np.where(x[4] <= self.zerox, 0, np.where(x[4] >= self.brkpt, 1e4, (x[4] - self.zerox) * self.lvpl1 / (self.brkpt - self.zerox)))
        want = np.clip(want, -lv, lv)
        # up at the recovery ramp, down with the closed-loop lag. The state is the ramped value, so it cannot wind up.
        dip_ = np.clip((want - x[6]) / self.te, np.where(want < 0, -self.ramp, -1e4), np.where(want > 0, self.ramp, 1e4))
        return np.array([w, np.where(track & (np.abs(x[1]) < self.wmax), self.kipll * vq, 0), (e.real - x[2]) / self.te, (e.imag - x[3]) / self.te,
                         (v - x[4]) / np.where(self.left > 1e-9, self.thv, self.trv), np.where(dip, 0, (self.q0 / vf - x[5]) / self.tiq), dip_, (v - x[7]) / self.thv]) * self.on

    def clip(self, x, V):
        v = np.abs(V - self.zt * self.current(x, V) / self.k)
        self.blocked = np.where(self.blocked, v < self.vblock + 0.05, v < self.vblock)
        low = x[7] < self.vdip
        back = ~self.done & np.where(low, x[7] > np.minimum(self.lowest, x[7]) + self.vrise, np.isfinite(self.lowest))
        x[4] = np.where((self.quick == 2) & back, np.maximum(x[4], self.vref), x[4])
        self.left = np.where((self.quick == 2) & back, self.twin, np.maximum(self.left - self.dt, 0))
        self.lowest, self.done = np.where(low, np.minimum(self.lowest, x[7]), np.inf), (self.done | back) & low

    @property
    def k_(self): return self._gain


class Regfm(Capped):
    N = 9            # angle, E integrator, Pf, Qf, Vf, x of the Pmax, Pmin, Qmax and Qmin controllers

    def __init__(self, dev, V, base, bases, sets):
        v, s = self._base(dev, V, base, sets)
        self.p0, self.q0 = s.real, s.imag
        e = v + self.z * np.conj(s / v)
        self.mp = self.droop * self.sn / np.array([d["rating"] for d in dev])
        self.vset = np.abs(v); z = np.zeros(len(dev))
        self.x0 = np.array([np.angle(e), np.abs(e), s.real, s.imag, np.abs(v), z, z, z, z])

    def emf(self, x):
        return np.clip(self.kpv * (self._vcmd(x) - x[4]) + x[1], self.emin, self.emax) * np.exp(1j * x[0])

    def _vcmd(self, x):
        hi = np.minimum(self.kpqmax * (self.qmax - x[3]) + x[7], 0); lo = np.maximum(self.kpqmax * (self.qmin - x[3]) + x[8], 0)
        return self.vset + self.mq * (self.q0 - x[3]) + hi + lo

    def deriv(self, x, V):
        S = V * np.conj(self.current(x, V)) / self.k
        hi = np.minimum(self.kppmax * (self.pmax - x[2]) + x[5], 0); lo = np.maximum(self.kppmax * (self.pmin - x[2]) + x[6], 0)
        dw = self.mp * (self.p0 - x[2]) + hi + lo
        hold = self.limited(x, V) & self.freeze.astype(bool)
        one = lambda g, e, y, up: np.where((y >= 0) & (g * e > 0) if up else (y <= 0) & (g * e < 0), 0, g * e)
        de = self.kiv * (self._vcmd(x) - x[4])
        de = np.where((x[1] >= self.emax) & (de > 0) | (x[1] <= self.emin) & (de < 0) | hold, 0, de)
        return np.array([W0 * dw, de, (S.real - x[2]) / self.tp, (S.imag - x[3]) / self.tq, (np.abs(V) - x[4]) / self.tv,
                         one(self.kipmax, self.pmax - x[2], x[5], True), one(self.kipmax, self.pmin - x[2], x[6], False),
                         np.where(hold, 0, one(self.kiqmax, self.qmax - x[3], x[7], True)), np.where(hold, 0, one(self.kiqmax, self.qmin - x[3], x[8], False))]) * self.on

    def clip(self, x, V):
        np.clip(x[1], self.emin, self.emax, out=x[1])
        np.minimum(x[5], 0, out=x[5]); np.maximum(x[6], 0, out=x[6]); np.minimum(x[7], 0, out=x[7]); np.maximum(x[8], 0, out=x[8])


KIND = dict(regca=Regca, regf1=Regf1, regc=Regc, regfm=Regfm)


class Grid:
    """State of one simulation: devices, topology, and the network reduced to the device buses."""

    def __init__(self, c, r, project, campus, conv, pss, pss_set, setpoints, gov=None):
        self.conv = conv
        self.case, self.flow, dev, self.lines = extend(c, r, project, campus, conv["mode"] if project else "none", setpoints)
        e, base = self.case, self.case.baseMVA
        self.V0 = np.nan_to_num(self.flow.V)
        live = (c.bus[:, BTYPE] != 4) & np.isfinite(r.vm)
        sync = [d for d in dev if d["fuel"] in dy.MACH]
        self.m = Machines(sync, self.V0, base, dy.governors(c, live) if gov is None else gov, pss, pss_set)
        groups = {}
        for d in dev:
            if d["fuel"] in dy.MACH: continue
            q = conv["re"] if d["tag"] == "RE" else conv["bess"] if d["tag"] == "BESS" else conv["override"].get(d["bus"], conv["existing"])
            if d["fuel"] != "project": d["sn"] = 1.2 * max(np.hypot(d["p"], d["q"]), d["sn"], 1.0)
            groups.setdefault(q["kind"], []).append((d, q))
        self.groups = []
        for kind, items in groups.items():
            sets = [q for _, q in items]
            if kind in ("regc", "regfm"): sets = [{("_gain" if n == "k" else n): v for n, v in q.items() if n != "kind"} for q in sets]
            self.groups.append(KIND[kind]([d for d, _ in items], self.V0, base, conv["bases"], sets))
        self.status = e.branch[:, BSTAT].copy()
        S = (e.bus[:, PD] + 1j * e.bus[:, QD]) / base
        self.yload = np.where(e.bus[:, BTYPE] != 4, np.conj(S) / np.maximum(np.abs(self.V0), 1e-9) ** 2, 0)
        self.campus = (int(campus[0]), np.conj((campus[1] + 1j * campus[2]) / base) / abs(self.V0[int(campus[0])]) ** 2) if campus else None
        self.campus_on, self.fault = True, {}
        self.cb = np.concatenate([g.bus for g in self.groups]) if self.groups else np.zeros(0, int)
        self.active = np.unique(np.r_[self.m.bus, self.cb])
        look = {b: i for i, b in enumerate(self.active)}
        self.im, self.ic = np.array([look[b] for b in self.m.bus]), np.array([look[b] for b in self.cb], int)
        self.gs = np.cumsum([0] + [len(g.bus) for g in self.groups])
        self.jac = None
        self.residual, self.newton = 0.0, 0
        self.rebuild()
        self.Vc = self.V0[self.cb].copy()

    def rebuild(self):
        """Factor the admittance matrix for the present topology and reduce it to the device buses."""
        e = self.case; e.branch[:, BSTAT] = self.status
        comp = components(e); ref = int(np.flatnonzero(e.bus[:, BTYPE] == 3)[0])
        main = (comp == comp[ref]) & (e.bus[:, BTYPE] != 4)
        self.m.on &= main[self.m.bus]
        for g in self.groups: g.on &= main[g.bus]
        d = self.yload.copy()
        if self.campus and not self.campus_on: d[self.campus[0]] -= self.campus[1]
        np.add.at(d, self.m.bus, self.m.k * self.m.on / (1j * self.m.x2))
        for g in self.groups: np.add.at(d, g.bus, g.y * g.on)
        for b, z in self.fault.items(): d[b] += 1 / z
        Y = admittance(e)[0] + sp.diags(d)
        keep = sp.diags(main.astype(float))
        self.Y = (keep @ Y @ keep + sp.diags((~main).astype(float))).tocsc()
        self.lu = splu(self.Y); self.main = main
        rhs = np.zeros((len(d), len(self.active)), complex); rhs[self.active, np.arange(len(self.active))] = main[self.active]
        self.Z = self.lu.solve(rhs)[self.active]
        self.Zcc, self.Zcm = self.Z[np.ix_(self.ic, self.ic)], self.Z[np.ix_(self.ic, self.im)]
        self.Zmc, self.Zmm = self.Z[np.ix_(self.im, self.ic)], self.Z[np.ix_(self.im, self.im)]
        self.jac = None

    def _inj(self, xs, V):
        return np.concatenate([g.inject(x, V[a:b]) for g, x, a, b in zip(self.groups, xs, self.gs, self.gs[1:])])

    def _jacobian(self, xs, V):
        h, I0 = 1e-7, self._inj(xs, V)
        dr, di = (self._inj(xs, V + h) - I0) / h, (self._inj(xs, V + 1j * h) - I0) / h
        n = len(V); A, B = np.eye(n) - self.Zcc * dr, 1j * np.eye(n) - self.Zcc * di
        return np.block([[A.real, B.real], [A.imag, B.imag]])

    def network(self, xm, xs, t, tol=1e-10):
        """Voltages at machine and converter buses. Chord iterations first, full Newton with damping when they stall."""
        Im = self.m.norton(xm)
        if not len(self.cb): return self.Zmm @ Im, np.zeros(0, complex), Im, np.zeros(0, complex)
        oc, V, n = self.Zcm @ Im, self.Vc, len(self.cb)
        res = lambda V: V - oc - self.Zcc @ self._inj(xs, V)
        f = res(V); size = np.abs(f).max(); k = 0
        while size > tol and k < 60:
            fresh = self.jac is None or k >= 8
            if fresh: self.jac = np.linalg.inv(self._jacobian(xs, V))
            step = self.jac @ np.r_[f.real, f.imag]; dV = step[:n] + 1j * step[n:]
            a = 1.0
            while True:
                W = V - a * dV; g = res(W); s = np.abs(g).max()
                if s < size or a < 1e-3: break
                a /= 2
            if s >= size and not fresh: self.jac = None; k = max(k, 8); continue
            if s >= size: break
            if s > 0.3 * size and not fresh: self.jac = None
            V, f, size = W, g, s; k += 1
        self.newton = max(self.newton, k)
        if size > 1e-7: raise NoSolution(t, float(size), int(self.cb[np.abs(f).argmax()]))
        self.residual = max(self.residual, float(size)); self.Vc = V
        Ic = self._inj(xs, V)
        return self.Zmm @ Im + self.Zmc @ Ic, V, Im, Ic

    def full(self, Im, Ic):
        b = np.zeros(len(self.case.bus), complex)
        np.add.at(b, self.m.bus, Im * self.main[self.m.bus]); np.add.at(b, self.cb, Ic * self.main[self.cb])
        return self.lu.solve(b)

    # flat state vector -------------------------------------------------------------------------------------------
    def pack0(self):
        self.shape = [self.m.x0.shape, self.m.p0.shape] + [g.x0.shape for g in self.groups]
        self.cut = np.cumsum([0] + [int(np.prod(s)) for s in self.shape])
        return np.concatenate([a.ravel() for a in (self.m.x0, self.m.p0, *(g.x0 for g in self.groups))])

    def split(self, y):
        return [y[a:b].reshape(s) for a, b, s in zip(self.cut, self.cut[1:], self.shape)]

    def deriv(self, y, t):
        xm, p, *xs = self.split(y)
        Vm, Vc, _, _ = self.network(xm, xs, t)
        dm, dp, _, _ = self.m.deriv(xm, p, Vm)
        return np.concatenate([dm.ravel(), dp.ravel()] + [g.deriv(x, Vc[a:b]).ravel() for g, x, a, b in zip(self.groups, xs, self.gs, self.gs[1:])])

    def limit(self, y, dt=0.0):
        xm, _, *xs = self.split(y)
        self.m.clip(xm)
        for g, x, a, b in zip(self.groups, xs, self.gs, self.gs[1:]):
            g.dt = dt
            g.clip(x, self.Vc[a:b])

    def switch(self, ev):
        """Apply one event of the ANDES type. Returns a short description."""
        kind, d = ev
        if kind == "fault on": self.fault[int(d["bus"])] = complex(d.get("rf", 0.0), d["xf"]); return f"fault at bus index {d['bus']}"
        if kind == "fault off": self.fault.pop(int(d["bus"])); return f"fault cleared at bus index {d['bus']}"
        model, name = d["model"], str(d["dev"])
        if model == "Line": k = self.lines[name]; self.status[k] = 0 if self.status[k] else 1
        elif model == "GENROU": self.m.on[self.m.tag.index(name[1:])] ^= True
        elif model == "PQ" and name == "CAMPUS": self.campus_on = not self.campus_on
        elif model == "PQ": self.yload[int(name[1:])] = 0
        else:                                                      # a converter: REGCA1 R{tag}, REGF1 GFM, or its tag
            tag = "BESS" if name == "GFM" else name[1:] if name[1:] in sum((g.tag for g in self.groups), []) else name
            g = next(g for g in self.groups if tag in g.tag); g.on[g.tag.index(tag)] ^= True
        return f"{model} {name} switched"


def timeline(events):
    out = []
    for kind, d in events:
        if kind == "Fault": out += [(float(d["tf"]), ("fault on", d)), (float(d["tc"]), ("fault off", d))]
        elif kind == "Toggle": out.append((float(d["t"]), ("toggle", d)))
        else: raise ValueError(f"Event {kind} is not supported")
    return sorted(out, key=lambda e: e[0])


def simulate(c: Case, r, project=None, campus=None, events=(), tend=15.0, h=1 / 480, pss=(), converters=None, pss_set=None,
             setpoints=None, h_event=None, window=0.25, method="rk4", watch=(), out=1 / 120, verbose=False, gov=None):
    """Simulate the full network. Arguments and event tuples as in dynamics.build and stage_dynamics.events.

    converters: original() (default), improved(), or a dictionary of the same form. project may give any battery rating.
    setpoints: {tag: pu} replaces the initial terminal voltage target of a unit, for example {"RE": 1.05, "315": 1.05}.
    gov: buses with a responding governor, as in dynamics.build. A schedule with units off needs the set of the full case.
    h_event is used from each switching instant for `window` seconds. method: rk4 or trapezoid (implicit, iterated).
    Returns arrays in time and `meta`. Currents are complex-phasor magnitudes: converter currents in pu of the converter
    MVA base, transformer currents in pu of the transformer MVA base, i_pu * sn / (sqrt(3) * 34.5) in kA.
    """
    t0 = time.time()
    conv = converters or original("gfm" if project and project.get("bess_rating") else "none")
    g = Grid(c, r, project, campus, conv, pss, pss_set, setpoints, gov)
    e, base = g.case, g.case.baseMVA
    n0 = len(c.bus)
    ehv = np.flatnonzero((e.bus[:n0, BKV] > 60) & (e.bus[:n0, BTYPE] != 4))
    names = {"RE": "re", "BESS": "bess"}
    seen = [(grp, k, names.get(tag, tag)) for grp in g.groups for k, tag in enumerate(grp.tag) if tag in names or int(tag) in conv["override"] or int(tag) in watch]
    gsu = {nm: (g.lines[f"GSU_{t}"], rating) for t, nm in names.items() if f"GSU_{t}" in g.lines for rating in [800.0 if t == "RE" else project["bess_rating"]]}
    tl = timeline(events)
    gone = {str(ev[1]["dev"])[1:] for _, ev in tl if ev[1].get("model") == "GENROU"}
    alive = np.array([t not in gone for t in g.m.tag]); H = (g.m.M * g.m.sn)[alive] / (g.m.M * g.m.sn)[alive].sum()
    rec, y, t = {}, g.pack0(), 0.0
    meta = dict(solver="gridstudy.stability.rms_solver", method=method, h=h, h_event=h_event or h, buses=int((e.bus[:, BTYPE] != 4).sum()), machines=len(g.m.bus),
                converters={type(q).__name__.lower(): len(q.bus) for q in g.groups}, log=[], status="completed", message="",
                sn={nm: float(q.sn[k]) for q, k, nm in seen}, p0={nm: float(q.p0[k] * (q.k[k] if hasattr(q, "k") else 1) * base) if hasattr(q, "p0") else float(q.x0[0, k] * base) for q, k, nm in seen})

    def record(t):
        xm, p, *xs = g.split(y)
        Vm, Vc, Im, Ic = g.network(xm, xs, t)
        V = g.full(Im, Ic); vm = np.abs(V)
        _, _, tm, pe = g.m.deriv(xm, p, Vm)
        d = xm[0][alive]
        ev = ehv[g.main[ehv]]
        row = dict(t=t, f=60 * (1 + H @ xm[1][alive]), angle=np.rad2deg(np.abs(d - H @ d).max()), v_ehv_min=vm[ev].min(), v_ehv_max=vm[ev].max(),
                   v_max=vm[g.main].max(), v_min=vm[g.main].min(), p_mech=float((tm * g.m.k * g.m.on).sum() * base), p_elec=float((pe * g.m.k * g.m.on).sum() * base))
        if campus: row["v_campus"] = vm[int(campus[0])]
        if project: row["v_poi"], row["a_poi"] = vm[int(project["re_bus"])], np.angle(V[int(project["re_bus"])])
        for b in watch: row[f"v_{b}"] = vm[b]
        for q, k, nm in seen:
            j = g.groups.index(q); a, b = g.gs[j], g.gs[j + 1]; x, v = xs[j], Vc[a:b]
            i = q.current(x, v); S = v * i.conj()
            row.update({f"v_{nm}": abs(v[k]), f"p_{nm}": S[k].real * base, f"q_{nm}": S[k].imag * base, f"i_{nm}": abs(i[k]) * base / q.sn[k], f"lim_{nm}": bool(q.limited(x, v)[k])})
            if isinstance(q, Capped): row[f"demand_{nm}"], row[f"emf_{nm}"], row[f"blocked_{nm}"] = abs(q.demand(x, v)[k]), abs(q.emf(x)[k]), bool(q.blocked[k])
        for nm, (k, rating) in gsu.items():
            f_, t_ = int(e.branch[k, F]), int(e.branch[k, T])
            row[f"igsu_{nm}"] = abs((V[t_] - V[f_]) / complex(e.branch[k, R], e.branch[k, X])) * base / rating * g.status[k]
        for q, w in row.items(): rec.setdefault(q, []).append(w)

    def step(y, t, dt):
        if method == "rk4":
            a = g.deriv(y, t); b = g.deriv(y + dt / 2 * a, t + dt / 2); d = g.deriv(y + dt / 2 * b, t + dt / 2); k = g.deriv(y + dt * d, t + dt)
            return y + dt / 6 * (a + 2 * b + 2 * d + k)
        f0 = g.deriv(y, t); z = y + dt * f0
        for _ in range(60):
            w = y + dt / 2 * (f0 + g.deriv(z, t + dt)); err = np.abs(w - z).max(); z = w
            if err < 1e-11: break
        meta["trapezoid_change"] = max(meta.get("trapezoid_change", 0.0), float(err))
        return z

    try:
        d0 = g.deriv(y, 0.0); meta["initial_rate"] = float(np.abs(d0).max())
        record(0.0); last, marks = 0.0, [ev[0] for ev in tl]
        while t < tend - 1e-9:
            near = [m for m in marks if m <= t + 1e-9 and t < m + window - 1e-9]
            dt = (h_event or h) if near else h
            stop = min([m for m in marks if m > t + 1e-9] + ([near[-1] + window] if near else []) + [tend])
            dt = (stop - t) / max(1, int(np.ceil((stop - t) / dt - 1e-9)))
            y = step(y, t, dt); t = stop if abs(t + dt - stop) < 1e-9 else t + dt
            g.split(y); xm, p, *xs = g.split(y); g.network(xm, xs, t); g.limit(y, dt)
            if not np.isfinite(y).all(): raise FloatingPointError(f"state overflow at t = {t:.4f} s")
            due = [ev for ev in tl if abs(ev[0] - t) < 1e-9]
            if near or due or t - last >= out - 1e-9 or t >= tend - 1e-9: record(t); last = t
            if due:
                for _, ev in due: meta["log"].append((t, g.switch(ev)))
                tl = [ev for ev in tl if abs(ev[0] - t) >= 1e-9]
                g.rebuild(); record(t + 1e-7)
            if verbose and int(t) != int(t - dt): print(f"t = {t:.2f} s, f = {rec['f'][-1]:.4f} Hz", flush=True)
    except (NoSolution, FloatingPointError) as err:
        meta["status"], meta["message"] = ("no solution" if isinstance(err, NoSolution) else "overflow"), str(err)
        if isinstance(err, NoSolution): meta["fail_bus"], meta["fail_t"], meta["fail_residual"] = int(e.ext[err.bus]), err.t, err.residual
    meta.update(t_end=float(t), wall_s=time.time() - t0, max_residual=g.residual, max_newton=g.newton)
    return {**{k: np.array(v) for k, v in rec.items()}, "meta": meta}
