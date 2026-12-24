"""Sparse small-signal tools on an initialized ANDES system.

The linear model is E dz/dt = J z + b u, with the states and the network equations kept together (z = [x, y], E = diag(T, 0)).
Keeping it sparse makes one mode search or one frequency point take well under a second on the 2,000-bus grid.
"""
from __future__ import annotations
import os, tempfile
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu, LinearOperator, eigs


def init(ss):
    """Power flow and initialization of the dynamic models."""
    cwd = os.getcwd(); os.chdir(tempfile.mkdtemp())
    try:
        if not ss.PFlow.run(): raise RuntimeError("power flow did not converge")
        ss.TDS.config.no_tqdm = 1
        ss.TDS.init()
    finally:
        os.chdir(cwd)
    return ss


def _csc(m):
    c = m.CCS
    return sp.csc_matrix((np.array(c[2]).ravel(), np.array(c[1]).ravel(), np.array(c[0]).ravel()), m.size)


def linear(ss):
    d = ss.dae
    ss.j_update(models=ss.exist.pflow_tds)
    J = sp.bmat([[_csc(d.fx), _csc(d.fy)], [_csc(d.gx), _csc(d.gy)]], format="csc")
    return J, sp.diags(np.r_[np.array(d.Tf), np.zeros(d.m)]).tocsc()


def modes(J, E, hz=(0.4, 0.7, 1.0, 1.4), k=14):
    """Swing modes nearest to the given frequencies: array of eigenvalues with positive frequency, and their vectors."""
    out, vec = [], []
    for f in hz:
        s = -0.2 + 2j * np.pi * f
        lu = splu((J - s * E).tocsc())
        w, v = eigs(LinearOperator(J.shape, matvec=lambda x: lu.solve(E @ x), dtype=complex), k=k, which="LM", v0=np.ones(J.shape[0], complex), tol=1e-8)
        lam = s + 1 / w
        for a, b in zip(lam, v.T):
            if a.imag > 0.3 and not any(abs(a - x) < 1e-5 for x in out): out.append(a); vec.append(b)
    i = np.argsort([x.imag for x in out])
    return np.array(out)[i], np.array(vec)[i]


def damping(lam):
    """Frequency in Hz and damping in percent."""
    return np.abs(lam.imag) / 2 / np.pi, -100 * lam.real / np.abs(lam)


def response(J, E, b, hz):
    """Response of every state and network variable to a unit sinusoidal input at each frequency (complex, one row per frequency)."""
    return np.array([splu((2j * np.pi * f * E - J).tocsc()).solve(b.astype(complex)) for f in hz])
