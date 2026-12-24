"""DC sensitivity factors used for screening and for the optimization."""
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu
from .grid import *
from .grid import Case


class Linear:
    def __init__(self, case: Case):
        br, n = case.branch, len(case.bus)
        self.case = case
        self.ref = int(np.flatnonzero(case.bus[:, BTYPE] == 3)[0])
        on = br[:, BSTAT] > 0
        tap = np.where(br[:, TAP] == 0, 1, br[:, TAP])
        self.b = on / (br[:, X] * tap)
        f, t, k = br[:, F].astype(int), br[:, T].astype(int), np.arange(len(br))
        self.A = sp.csr_matrix((np.r_[np.ones(len(br)), -np.ones(len(br))], (np.r_[k, k], np.r_[f, t])), (len(br), n))
        self.Bf = sp.diags(self.b) @ self.A
        B = (self.A.T @ self.Bf).tocsc()
        self.keep = np.array([i for i in range(n) if i != self.ref and case.bus[i, BTYPE] != 4])
        self.lu = splu(B[self.keep][:, self.keep])
        self.n = n

    def angles(self, inj):
        """inj: (n,) or (n, k) MW -> angle times baseMVA."""
        th = np.zeros_like(np.asarray(inj, float))
        th[self.keep] = self.lu.solve(np.asarray(inj, float)[self.keep])
        return th

    def flows(self, inj): return self.Bf @ self.angles(inj)

    def ptdf_bus(self, buses):
        """Branch MW per MW injected at each bus and withdrawn at the reference bus."""
        e = np.zeros((self.n, len(buses)))
        e[np.asarray(buses), np.arange(len(buses))] = 1
        return self.Bf @ self.angles(e)

    def lodf(self, outages):
        """Columns: share of the outaged branch's flow that lands on each branch. Radial -> nan."""
        outages = np.asarray(outages)
        h = self.Bf @ self.angles(self.A[outages].T.toarray())
        d = 1 - h[outages, np.arange(len(outages))]
        out = np.where(np.abs(d) < 1e-6, np.nan, 1) * h / np.where(np.abs(d) < 1e-6, 1, d)
        out[outages, np.arange(len(outages))] = np.where(np.abs(d) < 1e-6, np.nan, -1)
        return out
