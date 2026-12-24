"""Averaged-converter EMT model of the battery plant, grid-following versus grid-forming.

Balanced three-phase instantaneous quantities are carried as complex space vectors in a
frame rotating at nominal frequency, with full filter and network L/C dynamics. That is
equivalent to an averaged (non-switching) EMT model for balanced events. It does NOT show
switching ripple, unbalanced faults or DC-link/OEM protection behaviour; PSCAD covers those.

Generic textbook control; gains are assumed, not vendor data. All values per unit on the
converter rating.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

WB = 2 * np.pi * 60
LF, RF, CF, RD = 0.15, 0.005, 0.05, 0.15     # LC filter with series damping resistor
TD = 150e-6                                   # modulation and sampling delay
IMAX = 1.2
VCMAX = 1.3


@dataclass
class Setup:
    mode: np.ndarray            # 0 grid-following, 1 grid-forming
    scr: np.ndarray
    xr: np.ndarray
    p0: float = 1.0
    pll_hz: float = 10.0        # PLL natural frequency
    droop: float = 0.01         # grid-forming P-f droop, pu
    prio_q: bool = True         # current limit gives reactive current priority

    def __post_init__(self):
        self.mode, self.scr, self.xr = np.broadcast_arrays(*(np.atleast_1d(np.asarray(a, float)) for a in (self.mode, self.scr, self.xr)))
        z = 1 / self.scr
        self.Rg = z / np.sqrt(1 + self.xr ** 2)
        self.Lg = self.Rg * self.xr


RV, LV = 0.1, 0.3                             # grid-forming virtual impedance
FPQ_GFM, FPQ_GFL = 5.0, 30.0                  # power / voltage measurement filters, Hz

# xw, xp hold the PLL and P integrators when grid-following, and the virtual-admittance
# current when grid-forming. qf holds filtered Q (grid-forming) or filtered |v| (grid-following).
# state rows: complex parts stored separately so RK4 stays simple
NAMES = ["icr", "ici", "vcr", "vci", "igr", "igi", "ucr", "uci", "theta", "xw", "xir", "xii", "xp", "xv", "pf", "qf", "vfr", "vfi"]


def _sat(i, imax, prio_q):
    """Limit |i| in the controller frame with d (active) or q (reactive) priority."""
    if prio_q:
        q = np.clip(i.imag, -imax, imax)
        dmax = np.sqrt(np.maximum(imax ** 2 - q ** 2, 0))
        return np.clip(i.real, -dmax, dmax) + 1j * q
    d = np.clip(i.real, -imax, imax)
    qmax = np.sqrt(np.maximum(imax ** 2 - d ** 2, 0))
    return d + 1j * np.clip(i.imag, -qmax, qmax)


def deriv(s, x, e, vref, pref, sl=0.0, full=False):
    ic, vcap, ig, uc = x[0] + 1j * x[1], x[2] + 1j * x[3], x[4] + 1j * x[5], x[6] + 1j * x[7]
    th, xw, xi, xp, xv, pf, qf, vf = x[8], x[9], x[10] + 1j * x[11], x[12], x[13], x[14], x[15], x[16] + 1j * x[17]
    gfm = s.mode > 0.5
    # PCC load modelled as constant-impedance-free constant current in phase with the voltage
    vp = vcap + RD * (ic - ig)
    il = np.conj(sl) * vp / np.maximum(np.abs(vp), 0.2) if np.any(sl) else 0.0
    v = vcap + RD * (ic - ig - il)
    S = v * np.conj(ic)
    rot = np.exp(-1j * th)
    vd, idq = v * rot, ic * rot
    vm = np.abs(v)

    # grid-following: PLL, outer P PI, voltage droop with integral
    wn = 2 * np.pi * s.pll_hz
    kp_pll, ki_pll = 2 * 0.7 * wn / WB, wn ** 2 / WB
    dw_pll = kp_pll * vd.imag + xw
    ep, ev = pref - pf, vref - np.where(gfm, vm, qf)
    i_gfl = (0.3 * ep + xp) - 1j * (2.0 * ev + xv)
    # grid-forming: P-f droop and a virtual admittance behind an internal voltage
    dw_gfm = s.droop * (pref - pf)
    E = vref + 0.05 * (0.0 - qf) + xv
    i_gfm = xw + 1j * xp

    i_un = np.where(gfm, i_gfm, i_gfl)
    iref = np.where(gfm, i_un * np.minimum(1, IMAX / np.maximum(np.abs(i_un), 1e-9)), _sat(i_un, IMAX, s.prio_q))
    lim = np.abs(i_un - iref) > 1e-9
    # inner current loop, about 300 Hz, with decoupling and filtered voltage feed-forward
    wc = 2 * np.pi * 300
    kpc, kic = wc * LF / WB, wc * RF / WB * 20
    err = iref - idq
    u = vf + kpc * err + xi + 1j * LF * idq
    u *= np.minimum(1, VCMAX / np.maximum(np.abs(u), 1e-9))
    uabc = u * np.exp(1j * th)

    d = np.empty_like(x)
    dic = WB / LF * (uc - v - (RF + 1j * LF) * ic)
    dvc = WB / CF * (ic - ig - il) - 1j * WB * vcap
    dig = WB / s.Lg * (v - e - (s.Rg + 1j * s.Lg) * ig)
    duc = (uabc - uc) / TD
    for k, z in ((0, dic), (2, dvc), (4, dig), (6, duc)):
        d[k], d[k + 1] = z.real, z.imag
    d[8] = WB * np.where(gfm, dw_gfm, np.clip(dw_pll, -0.1, 0.1))
    div = WB / LV * (E - vd - (RV + 1j * LV) * i_gfm)
    d[9] = np.where(gfm, div.real, ki_pll * vd.imag)
    d[10], d[11] = kic * WB * err.real, kic * WB * err.imag
    hold = lim | (vm < 0.85)                     # freeze outer integrators during dips
    d[12] = np.where(gfm, div.imag, np.where(hold, 0, 15 * ep))
    d[13] = np.where(hold, 0, np.where(gfm, 2.0, 15) * ev)
    fb = 2 * np.pi * np.where(gfm, FPQ_GFM, FPQ_GFL)
    d[14], d[15] = (S.real - pf) * fb, (np.where(gfm, S.imag, vm) - qf) * fb
    dvf = (vd - vf) * 2 * np.pi * 400
    d[16], d[17] = dvf.real, dvf.imag
    if full:
        return d, dict(v=vm, i=np.abs(ic), p=S.real, q=S.imag, w=60 * (1 + np.where(gfm, dw_gfm, dw_pll)), iq=-(ic * np.exp(-1j * np.angle(v))).imag, lim=lim, theta=th)
    return d


def simulate(s: Setup, source, t_end, dt=25e-6, vref=1.0, pref=None, load=None, x0=None, every=8):
    """source(t) -> complex source voltage; pref(t), load(t) optional. Returns (t, dict of arrays)."""
    n = len(s.scr)
    pref = pref or (lambda t: s.p0)
    load = load or (lambda t: 0.0)
    x = np.zeros((len(NAMES), n)) if x0 is None else x0.copy()
    if x0 is None:
        x[2] = x[4 - 4] * 0 + 1; x[6] = 1; x[16] = 1
    out, ts = [], []
    for k in range(int(round(t_end / dt)) + 1):
        t = k * dt
        if k % every == 0:
            out.append(deriv(s, x, source(t), vref, pref(t), load(t), True)[1]); ts.append(t)
        a = deriv(s, x, source(t), vref, pref(t), load(t))
        b = deriv(s, x + dt / 2 * a, source(t + dt / 2), vref, pref(t + dt / 2), load(t + dt / 2))
        c = deriv(s, x + dt / 2 * b, source(t + dt / 2), vref, pref(t + dt / 2), load(t + dt / 2))
        d = deriv(s, x + dt * c, source(t + dt), vref, pref(t + dt), load(t + dt))
        x = x + dt / 6 * (a + 2 * b + 2 * c + d)
        x = np.where(np.abs(x) < 1e4, x, np.nan)
    return np.array(ts), {k: np.array([o[k] for o in out]) for k in out[0]}, x


def steady(s: Setup, load=0.0):
    """Solve the operating point (|v| = 1, P = p0) directly; returns state and success flags."""
    from scipy.optimize import root
    n = len(s.scr)
    X, ok = np.zeros((len(NAMES), n)), np.zeros(n, bool)
    for k in range(n):
        one = Setup(s.mode[k], s.scr[k], s.xr[k], s.p0, s.pll_hz, s.droop, s.prio_q)
        zg, zv = complex(s.Rg[k], s.Lg[k]), RV + 1j * LV
        # the PCC voltage angle that delivers p0 into the source through zg
        ph = np.linspace(0, np.pi / 2, 4001)
        pg = (np.exp(1j * ph) * np.conj((np.exp(1j * ph) - 1) / zg)).real
        hit = np.flatnonzero(pg >= s.p0 - np.real(load))
        if len(hit) == 0:
            X[:, k] = np.nan; continue
        v = np.exp(1j * ph[hit[0]])
        ig = (v - 1) / zg
        ic = ig + np.conj(load) * v + 1j * CF * v
        uc = v + (RF + 1j * LF) * ic
        q = (v * np.conj(ic)).imag
        x = np.zeros(len(NAMES))
        if s.mode[k] > 0.5:
            E = v + zv * ic
            th, xv = np.angle(E), abs(E) - 1 + 0.05 * q
            iv = ic * np.exp(-1j * th)
            xw, xp, x15 = iv.real, iv.imag, q
        else:
            th, xv, xw, xp, x15 = np.angle(v), q, 0.0, s.p0, 1.0
        r = np.exp(-1j * th)
        xi = uc * r - v * r - 1j * LF * ic * r
        for j, z in ((0, ic), (2, v), (4, ig), (6, uc), (10, xi), (16, v * r)):
            x[j], x[j + 1] = z.real, z.imag
        x[8], x[9], x[12], x[13], x[14], x[15] = th, xw, xp, xv, s.p0, x15
        scale = np.array([LF, LF, CF, CF, one.Lg[0], one.Lg[0], TD * WB, TD * WB, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]) / WB
        def res(z):
            return deriv(one, z[:, None], 1 + 0j, 1.0, s.p0, load)[:, 0] * scale
        sol = root(res, x, tol=1e-12)
        X[:, k] = sol.x
        ok[k] = np.abs(res(sol.x)).max() < 1e-9
    return X, ok


def eigen(s: Setup, x, h=1e-6, load=0.0):
    """Eigenvalues of each case by central differences around the settled state."""
    n, m = len(NAMES), x.shape[1]
    J = np.empty((m, n, n))
    for j in range(n):
        dx = np.zeros_like(x); dx[j] = h
        J[:, :, j] = ((deriv(s, x + dx, 1 + 0j, 1.0, s.p0, load) - deriv(s, x - dx, 1 + 0j, 1.0, s.p0, load)) / (2 * h)).T
    res = []
    for k in range(m):
        if not np.isfinite(J[k]).all():
            res.append(dict(max_real=np.nan, freq=np.nan, zeta=np.nan)); continue
        ev = np.linalg.eigvals(J[k])
        ev = ev[np.abs(ev) > 1e-3]
        osc = ev[np.abs(ev.imag) > 2 * np.pi * 0.1]
        z = -osc.real / np.abs(osc)
        w = int(np.argmin(z))
        res.append(dict(max_real=float(ev.real.max()), freq=float(abs(osc[w].imag) / 2 / np.pi), zeta=float(z[w])))
    return res


def metrics(t, y, t_on, t_off, p0):
    """Ride-through metrics for each case."""
    rows = []
    pre, dur, post = t < t_on, (t >= t_on + 0.02) & (t < t_off), t >= t_off
    for k in range(y["v"].shape[1]):
        v, p, i, w = (y[c][:, k] for c in ("v", "p", "i", "w"))
        good = np.isfinite(v).all() and np.isfinite(p).all()
        row = dict(stable=False, i_peak=np.nan, iq_fault=np.nan, v_fault=np.nan, t_v90=np.nan, t_p95=np.nan, v_peak_post=np.nan)
        if good:
            last = t > t[-1] - 0.2
            settled = np.ptp(v[last]) < 0.01 and abs(p[last].mean() - p0) < 0.03
            tp = t[post]
            def after(mask):     # time from clearing until the condition holds for good
                bad = np.flatnonzero(~mask)
                return 0.0 if len(bad) == 0 else (np.nan if bad[-1] + 1 >= len(tp) else float(tp[bad[-1] + 1] - t_off))
            row = dict(stable=bool(settled), i_peak=float(i.max()), iq_fault=float(y["iq"][dur, k].mean()),
                       v_fault=float(v[dur].mean()), t_v90=after(v[post] > 0.9),
                       t_p95=after(np.abs(p[post] - p0) < 0.05), v_peak_post=float(v[post].max()))
        rows.append(row)
    return rows
