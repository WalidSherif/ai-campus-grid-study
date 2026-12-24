"""Candidate points of interconnection: DC N-1 transfer limits, system strength, AC verification."""
from __future__ import annotations
import numpy as np, pandas as pd
import scipy.sparse as sp
from scipy.sparse.linalg import splu
from ..core.grid import *
from ..core.grid import Case
from ..core.acpf import admittance
from ..core.linear import Linear
from ..core.security import balanced, dispatchable, incremental, n1, redispatch, violations, branch_label
from ..core import assumptions as A


def add_load(c: Case, bus, mw, pf=A.PROJECT["load_pf"]):
    c.bus[bus, PD] += mw
    c.bus[bus, QD] += mw * np.tan(np.arccos(pf))


def add_plant(c: Case, bus, mw, rating, fuel, vset=None):
    """Inverter plant with voltage control inside its reactive capability."""
    q = rating * np.tan(np.arccos(A.IBR_PF))
    row = np.zeros(c.gen.shape[1])
    here = (c.gen[:, GBUS] == bus) & (c.gen[:, GSTAT] > 0)
    vs = c.gen[here, VG][0] if here.any() else (vset if vset is not None else c.bus[bus, VM])
    row[[GBUS, PG, QMAX, QMIN, VG, MBASE, GSTAT, PMAX]] = [bus, mw, q, -q, vs, rating, 1, rating]
    c.gen = np.vstack([c.gen, row])
    c.fuel.append(fuel)
    if c.gencost is not None:
        c.gencost = np.vstack([c.gencost, np.r_[2, 0, 0, 3, np.zeros(c.gencost.shape[1] - 4)]])
    if c.bus[bus, BTYPE] == 1:
        c.bus[bus, BTYPE] = 2


def participation(c: Case, up: bool):
    """Bus injection pattern of the balancing units for +1 MW (up) or -1 MW."""
    g, d = c.gen, dispatchable(c)
    room = np.where(d, g[:, PMAX] - g[:, PG] if up else g[:, PG] - g[:, PMIN], 0).clip(0)
    return np.bincount(g[:, GBUS].astype(int), room / room.sum(), len(c.bus)) * (1 if up else -1)


def transfer_limits(c: Case, flow, buses, load: bool):
    """Largest MW at each bus with all DC N-1 flows inside continuous ratings.

    Elements already overloaded, or that see less than SENS_CUT of the project, do not limit.
    """
    L = Linear(c)
    nb = len(c.branch)
    rate = c.branch[:, RATEA]
    # AC flow sign and size as the starting point, reduced to the MW that fits beside the Mvar
    f0 = (flow.Sf.real - flow.St.real) / 2
    q = np.maximum(np.abs(flow.Sf.imag), np.abs(flow.St.imag))
    cap = np.sqrt(np.maximum(rate ** 2 - q ** 2, (0.2 * rate) ** 2))
    D = L.lodf(np.arange(nb))
    radial = np.isnan(D).any(0)
    D[:, radial] = 0
    post = f0[:, None] + D * f0[None, :]
    np.fill_diagonal(post, 0)
    pre_bad = np.abs(post) > cap[:, None]
    bal = participation(c, load)
    H = L.ptdf_bus(buses) * (-1 if load else 1) + L.flows(bal)[:, None]
    rows = []
    for j, b in enumerate(buses):
        s = H[:, j]
        ps = s[:, None] + D * s[None, :]
        with np.errstate(divide="ignore", invalid="ignore"):
            lim = np.where(ps > 0, (cap[:, None] - post) / ps, (-cap[:, None] - post) / ps)
        lim[(np.abs(ps) < A.SENS_CUT) | pre_bad] = np.inf
        np.fill_diagonal(lim, np.inf)
        k = int(np.argmin(lim)); el, out = divmod(k, nb)
        n0 = np.where(np.abs(s) < A.SENS_CUT, np.inf, (np.sign(s) * cap - f0) / np.where(s == 0, 1, s))
        n0[np.abs(f0) > cap] = np.inf
        e0 = int(np.argmin(n0))
        if n0[e0] < lim[el, out]:
            rows.append((b, float(n0[e0]), e0, -1))
        else:
            rows.append((b, float(lim[el, out]), el, out))
    return pd.DataFrame(rows, columns=["bus", "limit_mw", "element", "outage"])


def fault_mva(c: Case, buses, off=()):
    """Three-phase fault level from synchronous machines only (the SCR convention), pre-fault 1 pu."""
    c = c.copy()
    c.branch[list(off), BSTAT] = 0
    Y = admittance(c)[0]
    g = (c.gen[:, GSTAT] > 0) & ~np.isin(np.array(c.fuel), A.IBR_FUELS + ("bess",))
    yg = np.bincount(c.gen[g, GBUS].astype(int), c.gen[g, MBASE] / c.baseMVA / A.XD2_SYNC, len(c.bus)) / 1j
    lu = splu((Y + sp.diags(yg + 1e-7)).tocsc())     # the tiny shunt keeps an islanded bus solvable
    e = np.zeros((len(c.bus), len(buses)), complex)
    e[np.asarray(buses), np.arange(len(buses))] = 1
    z = lu.solve(e)[np.asarray(buses), np.arange(len(buses))]
    return c.baseMVA / np.abs(z), np.abs(z.imag / z.real)


def ac_secure(c0: Case, base0, make, outages, project_mw, cache=None):
    """Apply `make(case)`, rebalance, run AC N-0 and the listed outages. Returns (ok, reason, flow, case, table)."""
    c = c0.copy()
    need = make(c)
    short = redispatch(c, need)
    if abs(short) > 1:
        return False, "no balancing capacity", None, c, None
    r = balanced(c, base0.V)
    if not r.converged:
        return False, "power flow unresolved", r, c, None
    v0 = [v for v in violations(c, r, A.VNORM) if (v[0], v[1]) not in {(a[0], a[1]) for a in violations(c0, base0, A.VNORM)}]
    if v0:
        return False, f"N-0 {v0[0][0]} {v0[0][2]:.3f} at {v0[0][1]}", r, c, None
    vi, st = n1(c, r, outages)
    if (st.status == "diverged").any():
        return False, f"outage {int(st.outage[st.status == 'diverged'].iloc[0])} unresolved", r, c, vi
    inc = incremental(vi, c0, base0, project_mw, cache=cache)
    bad = inc[inc.origin.isin(["new", "worsened"])]
    if len(bad):
        w = bad.iloc[(bad.value - 100).abs().argmax()] if (bad.type == "thermal").any() else bad.iloc[0]
        return False, f"{w.type} {w.value:.3f} on {int(w.element)} for outage {int(w.outage)}", r, c, bad
    return True, "secure", r, c, inc


def hosting(test, hi, lo=0.0, step=10.0):
    """Bracketed bisection on a monotone test(mw) -> (ok, reason, ...)."""
    ok, why = test(hi)[:2]
    if ok:
        return hi, f"search ceiling {hi:.0f} MW reached"
    why_best = why
    while hi - lo > step:
        mid = round((hi + lo) / 2 / 5) * 5
        if mid in (lo, hi):
            break
        ok, why = test(mid)[:2]
        if ok:
            lo = mid
        else:
            hi, why_best = mid, why
    return lo, why_best
