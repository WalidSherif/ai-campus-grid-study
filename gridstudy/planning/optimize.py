"""Security-constrained DC MILP: choose POIs, line uprates and battery size at least annual cost.

Reconductoring raises a rating at unchanged impedance, so the DC sensitivities stay valid and the
model is linear. N-1 limits are added only when violated (lazy constraints). HiGHS via SciPy.
The selected plans receive separate AC checks in `validate.py`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp

from ..core import assumptions as A
from ..core.grid import AREA, BKV, GBUS, GSTAT, PD, PG, PMAX, RATEA, TAP, Case, F, T, X
from ..core.linear import Linear

E = A.ECON
HOURS = np.arange(1.5, 24, 3)  # mid-points of eight 3-hour blocks
FLOW_TOL_MW = 1e-5  # feasibility tolerance, never a rating adder
OVERLOAD_PRICE = 2000.0  # USD per weighted MW-hour of worst excess per line and block


def worst_flows(f, D, limits, allowance):
    """Find every line/block whose intact or N-1 flow exceeds its priced envelope.

    Bound each line's largest possible outage shift by max_k |D[l,k]| max_t |f[k,t]|.
    Only rows provably within the envelope may skip evaluation. Islanding outages
    have zero LODF columns and are assessed separately with the AC model.
    """
    peak = np.max(np.abs(f), axis=1)
    bound = np.empty_like(peak)
    for start in range(0, len(peak), 128):
        group = slice(start, start + 128)
        bound[group] = np.max(np.abs(D[group]) * peak, axis=1)
    for t, base in enumerate(f.T):
        threshold = limits + allowance[:, t] + FLOW_TOL_MW
        rows = np.flatnonzero(np.abs(base) + bound > threshold)
        if not len(rows):
            continue
        post = D[rows] * base
        post += base[rows, None]
        post[np.arange(len(rows)), rows] = 0
        post = np.column_stack((post, base[rows]))
        col = np.abs(post).argmax(axis=1)
        worst = post[np.arange(len(rows)), col]
        for i in np.flatnonzero(np.abs(worst) > threshold[rows]):
            line, outage = int(rows[i]), int(col[i])
            yield line, (-1 if outage == len(base) else outage), t, worst[i]


def profiles():
    """Three representative days x eight blocks. Shapes are ASSUMED (no measured series used yet)."""
    sun = np.clip(np.cos((HOURS - 13) / 14 * np.pi), 0, None) ** 1.2
    days = {  # name: (days per year, load shape, PV peak, wind mean, wind swing)
        "summer peak": (
            90,
            np.interp(
                HOURS, [0, 5, 9, 16, 20, 24], [0.70, 0.62, 0.74, 1.0, 0.92, 0.72]
            ),
            0.88,
            0.28,
            0.12,
        ),
        "winter": (
            120,
            np.interp(
                HOURS, [0, 4, 7, 13, 19, 24], [0.52, 0.50, 0.66, 0.55, 0.66, 0.53]
            ),
            0.55,
            0.42,
            0.08,
        ),
        "mild, high renewables": (
            155,
            np.interp(
                HOURS, [0, 4, 8, 15, 20, 24], [0.44, 0.41, 0.48, 0.55, 0.56, 0.45]
            ),
            0.80,
            0.52,
            0.12,
        ),
    }
    rows = []
    for d, (n, ld, pv, w, sw) in days.items():
        for h, l, s in zip(HOURS, ld, sun):
            rows.append(
                {
                    "day": d,
                    "hour": h,
                    "weight": n * 3.0,
                    "load": l,
                    "pv": pv * s,
                    "wind": w + sw * np.cos((h - 2) / 12 * np.pi),
                }
            )
    return pd.DataFrame(rows)


# relative resource quality by area, ASSUMED: the west is windier and sunnier than the east
RESOURCE = {
    1: (1.10, 1.10),
    2: (1.0, 1.05),
    3: (1.03, 1.05),
    4: (0.97, 1.0),
    5: (0.92, 0.85),
    6: (0.95, 0.8),
    7: (0.9, 0.8),
    8: (0.9, 0.8),
}


def crf(n, r=None):
    r = E["rate"] if r is None else r
    return r * (1 + r) ** n / ((1 + r) ** n - 1)


def uprate_capex(c: Case, k):
    b, kv = c.branch[k], c.bus[int(c.branch[k, F]), BKV]
    if c.bus[int(b[T]), BKV] != kv or b[TAP] != 0:
        return (
            E["uprate"] * b[RATEA] * E["trafo_per_mva"] * 2
        )  # second unit of half size, with bays
    miles = b[X] * kv**2 / c.baseMVA / E["ohm_per_mile"].get(int(kv), 0.75)
    return max(miles, 0.5) * E["reconductor_per_mile"].get(int(kv), 0.6e6)


@dataclass
class Plan:
    status: str
    load_poi: int | None
    re_poi: int | None
    upgrades: dict
    bess_mw: float
    cost: dict
    dispatch: np.ndarray
    plant: pd.DataFrame
    log: list
    overload_mwh: float
    gens: np.ndarray = field(default=None)


class Planner:
    def __init__(self, c: Case, derate=0.95, *, frozen=()):
        self.c, self.L, self.prof = c, Linear(c), profiles()
        self.frozen = frozenset(frozen)
        self.D = self.L.lodf(np.arange(len(c.branch)))
        self.D[:, np.isnan(self.D).any(0)] = 0
        self.cap = derate * c.branch[:, RATEA]
        fuel, g = np.array(c.fuel), c.gen
        on = g[:, GSTAT] > 0
        self.disp = np.flatnonzero(on & np.isin(fuel, A.DISPATCHABLE))
        gb = g[:, GBUS].astype(int)
        self.gb = gb[self.disp]
        self.mc = c.gencost[self.disp, 5] + c.gencost[self.disp, 4] * g[self.disp, PMAX]
        n = len(c.bus)
        area = c.bus[:, AREA].astype(int)
        res = np.array([RESOURCE.get(a, (1, 1)) for a in area])
        P = self.prof
        loss = 1.024
        inj = -np.outer(c.bus[:, PD], P.load) * loss
        bb = lambda m, v: np.bincount(gb[m], v[m], n)
        inj += np.outer(bb(on & (fuel == "nuclear"), g[:, PG]), np.ones(len(P)))
        inj += np.outer(bb(on & (fuel == "hydro"), g[:, PMAX]), 0.45 * P.load)
        inj += np.outer(bb(on & (fuel == "wind"), g[:, PMAX]) * res[:, 0], P.wind).clip(
            0
        )
        inj += np.outer(bb(on & (fuel == "solar"), g[:, PMAX]) * res[:, 1], P.pv).clip(
            0
        )
        self.fixed, self.res = inj, res

    def solve(
        self,
        load_pois=(),
        re_pois=(),
        bess="none",
        upgrades=True,
        load_mw=None,
        re_scale=1.0,
        econ=None,
        cap_cut=None,
        max_rounds=25,
        gap=2e-3,
        verbose=False,
        force_up=(),
        plant_profiles=None,
    ):
        """bess: 'none' | 'fixed' | 'free' (50 MW / 200 MWh modules)."""
        if bess not in ("none", "fixed", "free"):
            raise ValueError("bess must be 'none', 'fixed' or 'free'")
        if max_rounds < 1:
            raise ValueError("max_rounds must be positive")
        if self.frozen.intersection(force_up):
            raise ValueError("Cannot buy a second uprate on a frozen baseline branch")
        ec = {**E, **(econ or {})}
        c, P = self.c, self.prof
        nT, nG = len(P), len(self.disp)
        load_mw = A.PROJECT["load_mw"] if load_mw is None else load_mw
        cap = self.cap * (1 if cap_cut is None else cap_cut)
        lp, rp = list(load_pois), list(re_pois)
        hL = self.L.ptdf_bus(np.unique(np.r_[self.gb, lp, rp].astype(int)))
        pos = {
            b: i for i, b in enumerate(np.unique(np.r_[self.gb, lp, rp].astype(int)))
        }
        Hg = hL[:, [pos[b] for b in self.gb]]
        f_fix = self.L.flows(self.fixed)
        wt = P.weight.values
        avail = np.array(
            [
                re_scale
                * (
                    A.PROJECT["pv_mw"] * self.res[b, 1] * P.pv
                    + A.PROJECT["wind_mw"] * self.res[b, 0] * P.wind
                )
                for b in rp
            ]
        ).reshape(len(rp), nT)
        avail = np.minimum(avail, re_scale * 800)
        if plant_profiles is not None:
            # Change only the new plant. Existing units and system loads stay fixed.
            avail = np.asarray([plant_profiles[b] for b in rp], dtype=float)
            if (
                avail.shape != (len(rp), nT)
                or not np.isfinite(avail).all()
                or (avail < 0).any()
                or (avail > re_scale * 800).any()
            ):
                raise ValueError(
                    "Expected a finite in-range MW profile per site and block"
                )
        # variable layout
        nR, nL = len(rp), len(lp)
        oP = 0
        oW = oP + nG * nT
        oC = oW + nR * nT
        oD = oC + nR * nT
        oS = oD + nR * nT
        oZL = oS + nR * nT
        oZR = oZL + nL
        oM = oZR + nR
        oY = oM + 1
        ann = crf(ec["life_bess"], ec["rate"]) + ec["bess_om_frac"]
        module = (50e3 * ec["bess_per_kw"] + 200e3 * ec["bess_per_kwh"]) * ann
        ups, cons, log = list(force_up), {}, []  # cons: (line, outage, t) -> sign set
        # One slack per line and block prices the worst overload once, independent
        # of how many distinct contingency cuts were generated during the solve.
        slack = {}
        t0 = time.time()

        def build(integer):
            nY = len(ups)
            oV = oY + nY
            keys = list(cons)
            N = oV + len(slack)
            cost, lo, hi = np.zeros(N), np.zeros(N), np.full(N, np.inf)
            integ = np.zeros(N)
            cost[oP:oW] = (self.mc[:, None] * wt).ravel()
            hi[oP:oW] = np.repeat(c.gen[self.disp, PMAX], nT)
            cost[oW:oC] = -np.tile(wt, nR) * ec["curtail_penalty"]
            # Available energy is constant only when the renewable site is fixed.
            # With multiple sites, charge the selected site for its full potential
            # and credit actual dispatch above, so only curtailed MWh incur a cost.
            if nR > 1:
                cost[oZR:oM] = (avail @ wt) * ec["curtail_penalty"]
            cost[oD:oS] = np.tile(wt, nR) * ec["bess_wear"]
            hi[oZL:oM] = 1
            integ[oZL:oM] = integer
            hi[oM] = 4 if bess != "none" and nR else 0
            lo[oM] = 4 if bess == "fixed" and nR else 0
            cost[oM] = module
            integ[oM] = integer
            for i, k in enumerate(ups):
                cost[oY + i] = (
                    uprate_capex(c, k)
                    * crf(ec["life_grid"], ec["rate"])
                    * ec.get("grid_cost_mult", 1)
                )
            hi[oY:oV] = 1 if upgrades else 0
            integ[oY:oV] = integer
            for i, k in enumerate(force_up):
                lo[oY + i] = 1
            cost[oV:] = [wt[t] * OVERLOAD_PRICE for _, t in slack]
            r, cc, v, bl, bu = [], [], [], [], []
            nr = 0

            def row(ci, va, l, u):
                nonlocal nr
                r.append(np.full(len(ci), nr))
                cc.append(np.asarray(ci))
                v.append(np.asarray(va, float))
                bl.append(l)
                bu.append(u)
                nr += 1

            T_ = np.arange(nT)
            for t in T_:  # power balance
                ci = np.r_[
                    oP + np.arange(nG) * nT + t,
                    oW + np.arange(nR) * nT + t,
                    oD + np.arange(nR) * nT + t,
                    oC + np.arange(nR) * nT + t,
                    oZL + np.arange(nL),
                ]
                va = np.r_[
                    np.ones(nG),
                    np.ones(nR),
                    np.ones(nR),
                    -np.ones(nR),
                    -np.full(nL, load_mw),
                ]
                rhs = -self.fixed[:, t].sum()
                row(ci.astype(int), va, rhs, rhs)
            if nL:
                row(oZL + np.arange(nL), np.ones(nL), 1, 1)
            if nR:
                row(oZR + np.arange(nR), np.ones(nR), 1, 1)
            eff = ec["bess_eff"]
            for j in range(nR):
                for t in T_:
                    w, ch, di, so = (o + j * nT + t for o in (oW, oC, oD, oS))
                    row([w, oZR + j], [1, -avail[j, t]], -np.inf, 0)
                    row([ch, di, oZR + j], [1, 1, -200], -np.inf, 0)
                    row([ch, di, oM], [1, 1, -50], -np.inf, 0)
                    row([so, oM], [1, -200], -np.inf, 0)
                    nxt = (
                        oS + j * nT + (t // 8) * 8 + (t + 1) % 8
                    )  # cyclic within each day
                    row([nxt, so, ch, di], [1, -1, -3 * eff, 3 / eff], 0, 0)

            def combined(matrix, line, outage):
                return matrix[line] + (
                    self.D[line, outage] * matrix[outage] if outage >= 0 else 0
                )

            for l, k, t in keys:
                q = slack[l, t]
                hg, hh, ff = (
                    combined(Hg, l, k),
                    combined(hL, l, k),
                    combined(f_fix, l, k)[t],
                )
                # Small shift factors can sum to material MW across generators.
                keep = hg != 0
                hr = np.array([hh[pos[b]] for b in rp])
                hl = np.array([hh[pos[b]] for b in lp])
                ci = np.r_[
                    oP + np.flatnonzero(keep) * nT + t,
                    oW + np.arange(nR) * nT + t,
                    oD + np.arange(nR) * nT + t,
                    oC + np.arange(nR) * nT + t,
                    oZL + np.arange(nL),
                ].astype(int)
                va = np.r_[hg[keep], hr, hr, -hr, -load_mw * hl]
                up = ec["uprate"] * cap[l]
                yi = [oY + ups.index(l)] if l in ups else []
                for sgn in cons[(l, k, t)]:
                    row(
                        np.r_[ci, yi, oV + q].astype(int),
                        np.r_[sgn * va, [-up] * len(yi), -1],
                        -np.inf,
                        cap[l] - sgn * ff,
                    )
            M = sp.csr_matrix(
                (np.concatenate(v), (np.concatenate(r), np.concatenate(cc))), (nr, N)
            )
            return cost, M, bl, bu, lo, hi, integ, oV

        def run(integer):
            cost, M, bl, bu, lo, hi, integ, oV = build(integer)
            s = milp(
                cost,
                constraints=LinearConstraint(M, bl, bu),
                bounds=Bounds(lo, hi),
                integrality=integ,
                options={"mip_rel_gap": gap, "time_limit": 600},
            )
            return s, oV

        def flows(x):
            inj_g = x[oP:oW].reshape(nG, nT)
            f = f_fix + Hg @ inj_g
            for j, b in enumerate(rp):
                net = (
                    x[oW + j * nT : oW + (j + 1) * nT]
                    + x[oD + j * nT : oD + (j + 1) * nT]
                    - x[oC + j * nT : oC + (j + 1) * nT]
                )
                f += np.outer(hL[:, pos[b]], net)
            for j, b in enumerate(lp):
                f -= np.outer(hL[:, pos[b]], np.full(nT, load_mw * x[oZL + j]))
            return f

        def separate(x, oV):
            f = flows(x)
            lim = cap.copy()
            for i, k in enumerate(ups):
                lim[k] *= 1 + ec["uprate"] * x[oY + i]
            added, worst = 0, 0.0
            allowance = np.zeros_like(f)
            for pair, i in slack.items():
                allowance[pair] = x[oV + i]
            for l, k, t, flow in worst_flows(f, self.D, lim, allowance):
                key, sign = (l, k, t), np.sign(flow)
                residual = abs(flow) - lim[l] - allowance[l, t]
                if sign in cons.get(key, ()):
                    raise RuntimeError(
                        f"Priced flow cut {key} still violated by {residual:.6g} MW"
                    )
                slack.setdefault((l, t), len(slack))
                cons.setdefault(key, set()).add(sign)
                added += 1
                worst = max(worst, residual)
                if upgrades and l not in ups and l not in self.frozen:
                    ups.append(l)
            return added, worst

        def incomplete(reason):
            return Plan(reason, None, None, {}, 0, {}, None, None, log, np.nan)

        integer = 0
        for rnd in range(max_rounds):
            s, oV = run(integer)
            if not s.success or s.x is None:
                return incomplete(f"infeasible or unsolved: {s.message}")
            added, worst = separate(s.x, oV)
            log.append(
                {
                    "round": rnd,
                    "integer": integer,
                    "objective": s.fun,
                    "new_cuts": added,
                    "worst_mw": worst,
                    "seconds": round(time.time() - t0, 1),
                }
            )
            if verbose:
                print(log[-1], flush=True)
            if added == 0:
                if integer:
                    break
                integer = 1
        else:
            # A relaxation is not an integer plan. If separation just added
            # constraints, the incumbent also lacks variables for the new cuts.
            return incomplete(
                "round limit reached before a cut-complete integer solution"
            )
        x = s.x
        log[-1]["mip_gap"] = float(s.mip_gap or 0)
        log[-1]["mip_dual_bound"] = float(s.mip_dual_bound)
        up = {k: uprate_capex(c, k) for i, k in enumerate(ups) if x[oY + i] > 0.5}
        j = int(np.argmax(x[oZR:oM])) if nR else None
        plant = P.copy()
        if nR:
            for nm, o in (
                ("re_mw", oW),
                ("charge", oC),
                ("discharge", oD),
                ("soc", oS),
            ):
                plant[nm] = x[o + j * nT : o + (j + 1) * nT]
            plant["available"] = avail[j]
        mods = x[oM]
        fuel_cost = float((x[oP:oW].reshape(nG, nT) * self.mc[:, None] @ wt).sum())
        overload = sum(x[oV + i] * wt[t] for (_, t), i in slack.items())
        cost = {
            "grid": sum(up.values())
            * crf(ec["life_grid"], ec["rate"])
            * ec.get("grid_cost_mult", 1),
            "bess": mods * module,
            "fuel": fuel_cost,
            "wear": float(x[oD:oS] @ np.tile(wt, nR) * ec["bess_wear"]) if nR else 0.0,
            "curtail": float((avail[j] - plant.re_mw) @ wt * ec["curtail_penalty"])
            if nR
            else 0.0,
            "overload": float(overload * OVERLOAD_PRICE),
            "capex_grid": sum(up.values()),
        }
        return Plan(
            "optimal (gap %.2g)" % (s.mip_gap or 0),
            lp[int(np.argmax(x[oZL:oZR]))] if nL else None,
            rp[j] if nR else None,
            up,
            50 * mods,
            cost,
            x[oP:oW].reshape(nG, nT),
            plant,
            log,
            overload,
            self.disp,
        )
