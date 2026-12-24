"""Sparse Newton-Raphson AC power flow with reactive limits, plus islanding detection."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from .grid import *  # column names
from .grid import Case


@dataclass
class Flow:
    converged: bool
    V: np.ndarray          # complex bus voltage, pu
    Sf: np.ndarray         # complex MVA entering each branch at its from end
    St: np.ndarray
    Pg_slack: float        # MW produced at the reference bus
    Qg: np.ndarray         # Mvar produced at each bus
    iterations: int
    status: str            # ok | islanded | diverged | limits (reactive limits did not settle, counted as not converged)
    lost_load: float = 0.0
    limits: tuple = None   # buses held at (low, high) reactive limits, reusable as a warm start

    @property
    def vm(self): return np.abs(self.V)

    def loading(self, case):
        """Percent of continuous rating; branches without a rating return 0."""
        rate = case.branch[:, RATEA]
        s = np.maximum(np.abs(self.Sf), np.abs(self.St))
        return np.divide(100 * s, rate, out=np.zeros_like(s), where=rate > 0)

    @property
    def losses(self): return float((self.Sf + self.St).real.sum())


def admittance(case: Case):
    br, n = case.branch, len(case.bus)
    on = br[:, BSTAT] > 0
    ys = on / (br[:, R] + 1j * br[:, X])
    tap = np.where(br[:, TAP] == 0, 1, br[:, TAP]) * np.exp(1j * np.deg2rad(br[:, SHIFT]))
    ytt = ys + 1j * on * br[:, B] / 2
    yff = ytt / np.abs(tap) ** 2
    yft, ytf = -ys / tap.conj(), -ys / tap
    f, t, k = br[:, F].astype(int), br[:, T].astype(int), np.arange(len(br))
    Yf = sp.csr_matrix((np.r_[yff, yft], (np.r_[k, k], np.r_[f, t])), (len(br), n))
    Yt = sp.csr_matrix((np.r_[ytf, ytt], (np.r_[k, k], np.r_[f, t])), (len(br), n))
    Cf = sp.csr_matrix((np.ones(len(br)), (k, f)), (len(br), n))
    Ct = sp.csr_matrix((np.ones(len(br)), (k, t)), (len(br), n))
    ysh = (case.bus[:, GS] + 1j * case.bus[:, BS]) / case.baseMVA
    return (Cf.T @ Yf + Ct.T @ Yt + sp.diags(ysh)).tocsc(), Yf, Yt


def components(case: Case) -> np.ndarray:
    on = case.branch[:, BSTAT] > 0
    f, t = case.branch[on, F].astype(int), case.branch[on, T].astype(int)
    n = len(case.bus)
    return connected_components(sp.coo_matrix((np.ones(len(f)), (f, t)), (n, n)), False)[1]


def newton(Y, S, V, pv, pq, tol, maxit):
    pvpq = np.r_[pv, pq]
    npv = len(pvpq)
    va, vm = np.angle(V), np.abs(V)
    for it in range(maxit + 1):
        I = Y @ V
        mis = V * I.conj() - S
        g = np.r_[mis.real[pvpq], mis.imag[pq]]
        if not np.all(np.isfinite(g)):
            return V, False, it
        if np.abs(g).max(initial=0) < tol:
            return V, True, it
        if it == maxit:
            break
        dV, dI, dE = sp.diags(V), sp.diags(I), sp.diags(V / np.abs(V))
        dSm = (dV @ (Y @ dE).conj() + dI.conj() @ dE).tocsr()
        dSa = (1j * dV @ (dI - Y @ dV).conj()).tocsr()
        a, m = dSa[pvpq], dSm[pvpq]
        a2, m2 = dSa[pq], dSm[pq]
        J = sp.bmat([[a[:, pvpq].real, m[:, pq].real], [a2[:, pvpq].imag, m2[:, pq].imag]], "csc")
        try:
            dx = splu(J).solve(-g)
        except RuntimeError:
            return V, False, it
        va[pvpq] += dx[:npv]
        vm[pq] += dx[npv:]
        V = vm * np.exp(1j * va)
        if vm.min() < 0.1 or vm.max() > 3:
            return V, False, it + 1
    return V, False, maxit


ROUNDS, RELEASE = 60, 8  # rounds of reactive limits, and buses released at once after the first seven


def solve(case: Case, V0=None, qlim=True, tol=1e-8, maxit=20, limits=None) -> Flow:
    n, base = len(case.bus), case.baseMVA
    bt = case.bus[:, BTYPE]
    ref = int(np.flatnonzero(bt == 3)[0])
    comp = components(case)
    live = (comp == comp[ref]) & (bt != 4)
    dead = ~live & (bt != 4)
    lost = float(case.bus[dead, PD].sum())
    stranded = bool(dead.any())

    on = (case.gen[:, GSTAT] > 0) & live[case.gen[:, GBUS].astype(int)]
    g = case.gen[on]
    gb = g[:, GBUS].astype(int)
    Pg = np.bincount(gb, g[:, PG], n)
    Qg0 = np.bincount(gb, g[:, QG], n)
    qmx, qmn = np.bincount(gb, g[:, QMAX], n), np.bincount(gb, g[:, QMIN], n)
    vset = np.ones(n)
    vset[gb] = g[:, VG]
    hasg = np.zeros(n, bool)
    hasg[gb] = True
    pvmask = hasg & (bt == 2) & live
    Sd = case.bus[:, PD] + 1j * case.bus[:, QD]

    V = (case.bus[:, VM] * np.exp(1j * np.deg2rad(case.bus[:, VA]))).astype(complex) if V0 is None else V0.copy()
    V[~live] = 1.0
    Qg = Qg0.copy()
    low, high = np.zeros(n, bool), np.zeros(n, bool)
    if limits is not None and qlim:
        low, high = limits[0] & pvmask, limits[1] & pvmask
        Qg[high], Qg[low] = qmx[high], qmn[low]
    reg = pvmask & ~low & ~high
    reg[ref] = True
    V[reg] = vset[reg] * V[reg] / np.abs(V[reg])
    Y, Yf, Yt = admittance(case)
    total = 0
    settled = not qlim
    for turn in range(ROUNDS if qlim else 1):
        pv = np.flatnonzero(pvmask & ~low & ~high)
        pq = np.flatnonzero(live & ~(pvmask & ~low & ~high))
        pq = pq[pq != ref]
        S = (Pg + 1j * Qg - Sd) / base
        V, ok, it = newton(Y, S, V, pv, pq, tol, maxit)
        total += it
        if not ok:
            break
        qinj = (V * (Y @ V).conj()).imag * base + Sd.imag
        Qg[pv], Qg[ref] = qinj[pv], qinj[ref]
        if not qlim:
            break
        vm = np.abs(V)
        eps = 1e-4
        hi_new = pvmask & ~low & ~high & (Qg > qmx + eps)
        lo_new = pvmask & ~low & ~high & (Qg < qmn - eps)
        # release a bus held at a limit once its voltage shows the limit no longer binds
        rel = (high & (vm > vset + 1e-5)) | (low & (vm < vset - 1e-5))
        if turn > 6 and rel.any():
            # Releasing many buses at once can cycle. Later rounds first settle the new limits and then release the worst few.
            # Without this step a bus could stay at its absorbing limit with a voltage far below its set point.
            gap = np.where(rel, np.abs(vm - vset), 0.0)
            rel = gap >= max(np.sort(gap)[-RELEASE], 1e-5) if not (hi_new.any() or lo_new.any()) else np.zeros(n, bool)
        if not (hi_new.any() or lo_new.any() or rel.any()):
            settled = True
            break
        high |= hi_new
        low |= lo_new
        high &= ~rel
        low &= ~rel
        Qg[high], Qg[low] = qmx[high], qmn[low]
        V[rel] *= vset[rel] / vm[rel]
    Sf = V[case.branch[:, F].astype(int)] * (Yf @ V).conj() * base
    St = V[case.branch[:, T].astype(int)] * (Yt @ V).conj() * base
    pslack = float((V[ref] * (Y[[ref], :] @ V).conj()[0]).real * base + Sd[ref].real)
    Vout = V.copy()
    Vout[~live] = np.nan
    return Flow(ok and settled, Vout, np.nan_to_num(Sf), np.nan_to_num(St), pslack, Qg, total,
                "diverged" if not ok else "limits" if not settled else "islanded" if stranded else "ok", lost, (low, high))
