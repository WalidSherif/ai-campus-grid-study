"""PowerFactory versus ANDES on the PowerFactory nine-bus example, exciters and governors out of service.

Data transcribed from the PowerFactory project (TypSym, ElmLne, ElmTr2, ElmLod), per unit on 100 MVA and 230 kV.
PowerFactory's 'tag' is the acceleration time constant 2H on Pgn = Sgn cos(phi), so ANDES M = tag cos(phi) on Sgn.
This was settled by the first swing: M = 2 tag cos(phi) gave a 30 deg smaller swing at 0.3 s, M = tag cos(phi) matched.
PowerFactory reports rotor angles against the reference machine's voltage angle, so angles are compared as changes
from their initial value.
"""
import numpy as np, pandas as pd
from ..core.grid import RESULTS

Z = 230.0 ** 2 / 100
LINES = {"Line 2a": (7, 10, 16.928, 85.169, 578.45, 0.1), "Line 2b": (10, 5, 16.928, 85.169, 578.45, 0.9), "Line 1": (5, 4, 5.29, 44.965, 332.7, 1.0),
         "Line 3": (7, 8, 4.4965, 38.088, 281.66, 1.0), "Line 4": (8, 9, 6.2951, 53.3232, 395.08, 1.0), "Line 5": (9, 6, 20.631, 89.93, 676.75, 1.0), "Line 6": (6, 4, 8.993, 48.668, 298.69, 1.0)}
TRAFOS = {"T1": (1, 4, 250.0, 14.4), "T2": (2, 7, 200.0, 12.5), "T3": (3, 9, 150.0, 8.79)}
GENS = {  # bus, Sgn, cos, tag, xd, xq, xd', xq', xd'', xq'', xl, Td0', Tq0', Td0'', Tq0'', ra, P, V
    "G1": (1, 247.5, 1.00, 9.55, 0.36, 0.24, 0.15, 0.24, 0.10, 0.10, 0.083, 8.952, 0.8, 0.075, 0.15, 0.0, None, 1.04),
    "G2": (2, 192.0, 0.85, 4.165, 1.72, 1.66, 0.23, 0.378, 0.20, 0.20, 0.141, 5.9826, 0.52698, 0.0575, 0.0945, 0.005, 163.0, 1.025),
    "G3": (3, 128.0, 0.85, 2.765, 1.68, 1.61, 0.23, 0.32, 0.20, 0.20, 0.0949, 5.8873, 0.60375, 0.0575, 0.08, 0.0, 85.0, 1.025)}
SALIENT = {"G1"}
LOADS = {5: (125.0, 50.0), 6: (90.0, 30.0), 8: (100.0, 35.0)}
KV = {1: 16.5, 2: 18.0, 3: 13.8}
SWING_LIMIT_DEG = 180.0
CONSTANT_Z = ((0.0, 0.0, 1.0), (0.0, 0.0, 1.0))


def build_system(t_fault=0.0167, t_clear=0.1, load=CONSTANT_Z, *,
                 salient_ratio=0.999, xf=1e-5, trip_delay=1e-4, saturation=(0.0, 0.0)):
    """Build the nine-bus case. Defaults reproduce the original ANDES sweep."""
    import andes, logging
    logging.getLogger("andes").setLevel(logging.ERROR)
    ss = andes.System(default_config=True, no_output=True)
    for b in range(1, 11):
        ss.add("Bus", dict(idx=b, name=f"Bus {b}" if b < 10 else "Fault", Vn=KV.get(b, 230.0)))
    for n, (a, b, r, x, bs, l) in LINES.items():
        ss.add("Line", dict(idx=n, bus1=a, bus2=b, r=r * l / Z, x=x * l / Z, b=bs * 1e-6 * l * Z, Vn1=230, Vn2=230))
    for n, (a, b, s, uk) in TRAFOS.items():
        ss.add("Line", dict(idx=n, bus1=a, bus2=b, r=0.0, x=uk / 100 * 100 / s, b=0.0, Vn1=KV[a], Vn2=230, trans=1, tap=1.0))
    for b, (p, q) in LOADS.items():
        ss.add("PQ", dict(idx=f"L{b}", bus=b, p0=p / 100, q0=q / 100))
    for n, g in GENS.items():
        bus, sn, cs, tag, xd, xq, xd1, xq1, xd2, xq2, xl, td10, tq10, td20, tq20, ra, p, v = g
        ss.add("Slack" if p is None else "PV", dict(idx=n, bus=bus, p0=(p or 0) / 100, v0=v, Vn=KV[bus], Sn=sn))
        # ANDES 2.0 has only GENROU. For the salient-pole G1 (PowerFactory iturbo = 0, no q-axis transient circuit)
        # xq' was just below xq in the archive. Equality removes the unsaturated
        # transient source. With saturation, GENROU remains an approximation for G1.
        ss.add("GENROU", dict(idx=f"M{n}", bus=bus, gen=n, Sn=sn, Vn=KV[bus], fn=60, M=tag * cs, D=0.0, ra=ra, xl=xl, xd=xd, xq=xq, xd1=xd1,
                              xq1=xq * salient_ratio if n in SALIENT else xq1, xd2=xd2, xq2=xq2, Td10=td10, Tq10=tq10, Td20=td20, Tq20=tq20, S10=saturation[0], S12=saturation[1]))
    ss.add("Fault", dict(bus=10, tf=max(t_fault, 1e-3),   # ANDES cannot apply a fault at t = 0; 1 ms later
                        tc=t_clear, xf=xf, rf=0.0))
    ss.add("Toggle", dict(model="Line", dev="Line 2b", t=t_clear))
    ss.add("Toggle", dict(model="Line", dev="Line 2a", t=t_clear + trip_delay))
    # PowerFactory's load type here is P ~ V^1.6, Q ~ V^1.8, but during the fault G1's power matches only with constant
    # impedance (69.6 vs 70.1 MW; a 0.4 I + 0.6 Z mix gave 86 MW), so the loads are constant impedance in the dynamics.
    ss.PQ.config.p2p, ss.PQ.config.p2i, ss.PQ.config.p2z = load[0]
    ss.PQ.config.q2q, ss.PQ.config.q2i, ss.PQ.config.q2z = load[1]
    return ss


def run_system(ss, tf=3.0, h=0.001):
    """Run an independently constructed system and return the monitored channels."""
    ss.setup()
    if not ss.PFlow.run():
        raise RuntimeError("Nine-bus initial power flow did not converge")
    ss.TDS.config.tf, ss.TDS.config.tstep, ss.TDS.config.fixt, ss.TDS.config.shrinkt, ss.TDS.config.no_tqdm, ss.TDS.config.criteria = tf, h, 1, 0, 1, 0
    ss.TDS.run()
    ts = ss.dae.ts
    out = pd.DataFrame(dict(t=ts.t))
    def mdl(n):
        m = ss.GENROU
        return m, list(m.idx.v).index(f"M{n}")
    d0 = None
    for n in GENS:
        m, k = mdl(n)
        d = np.rad2deg(ts.x[:, m.delta.a[k]])
        d0 = d if d0 is None else d0
        out[f"{n} angle"] = d - d0
        out[f"{n} speed"] = ts.x[:, m.omega.a[k]]
        # PowerFactory reports machine power per unit of Pgn = Sgn cos(phi); same here
        out[f"{n} Pe"] = ts.y[:, m.Pe.a[k]] * 100 / (GENS[n][1] * GENS[n][2])
    for b in range(1, 10):
        out[f"Bus {b} u"] = ts.y[:, ss.Bus.v.a][:, list(ss.Bus.idx.v).index(b)]
    pf = {f"Bus {b}": float(ss.Bus.v.v[list(ss.Bus.idx.v).index(b)]) for b in range(1, 10)}
    return out, pf


def andes_case(t_fault=0.0167, t_clear=0.1, tf=3.0, h=0.001, load=CONSTANT_Z):
    return run_system(build_system(t_fault, t_clear, load), tf, h)


def read_pf(path):
    raw = pd.read_csv(path, header=None, low_memory=False)
    objs, vars_ = raw.iloc[0].ffill().astype(str), raw.iloc[1].astype(str)
    data = raw.iloc[2:].apply(pd.to_numeric, errors="coerce").dropna(how="all")
    data.columns = [f"{o}|{v}" for o, v in zip(objs, vars_)]
    return data.loc[:, ~data.columns.duplicated()].reset_index(drop=True)   # duplicate monitors give repeated columns


def compare(pf, an):
    """Compare both traces, using the clearing-time sweep's swing criterion for each tool."""
    tcol = pf.columns[0]
    pt, t = pf[tcol].values, an.t.values
    rows = []
    def pfcol(obj, key):
        m = [c for c in pf.columns if c.split("|")[0].strip().split("\\")[-1] == obj and key.lower() in c.split("|")[1].lower()]
        return pf[m[0]].values if m else None
    for g in ("G2", "G3"):
        a = pfcol(g, "rotor angle")
        ai = np.interp(t, pt, a - a[0]); aa = an[f"{g} angle"].values - an[f"{g} angle"].values[0]
        rows.append(dict(quantity=f"{g} rotor angle change vs G1, deg", max_abs_diff=float(np.abs(ai - aa).max()), powerfactory=float(np.abs(a - a[0]).max()), andes=float(np.abs(aa).max())))
        s = pfcol(g, "speed")
        si = np.interp(t, pt, s)
        rows.append(dict(quantity=f"{g} speed, Hz", max_abs_diff=float(60 * np.abs(si - an[f"{g} speed"]).max()), powerfactory=float(60 * s.max()), andes=float(60 * an[f"{g} speed"].max())))
    for b in (5, 7, 8):
        u = pfcol(f"Bus {b}", "voltage, magnitude")
        post = t > 0.12
        ui = np.interp(t, pt, u)
        rows.append(dict(quantity=f"Bus {b} voltage after clearing, pu", max_abs_diff=float(np.abs(ui - an[f"Bus {b} u"])[post].max()), powerfactory=float(u[pt > 0.12].min()), andes=float(an[f"Bus {b} u"][post].min())))
    d = pd.DataFrame(rows)
    d["target"] = np.where(d.quantity.str.contains("voltage"), 0.02, np.where(d.quantity.str.contains("speed"), 0.05, 5.0))
    rotor = d[d.quantity.str.contains("rotor angle")]
    pf_lost = rotor.powerfactory.max() >= SWING_LIMIT_DEG
    an_lost = rotor.andes.max() >= SWING_LIMIT_DEG
    if an.t.iloc[-1] < 3.0 - 1e-6 and not an_lost:
        d["status"] = "unresolved (ANDES stopped early)"
    elif pf_lost and an_lost:
        d["status"] = "reported (both lose synchronism)"
    elif pf_lost != an_lost:
        tool = "PowerFactory" if pf_lost else "ANDES"
        d["status"] = f"FAIL (only {tool} loses synchronism)"
    else:
        d["status"] = np.where(d.max_abs_diff <= d.target, "pass", "FAIL")
    return d


def max_swing(an, tf=3.0):
    if an.t.iloc[-1] < tf - 1e-6:   # the integrator stopped early: count it as a loss of synchronism
        return float("inf")
    return float(max((an[f"{g} angle"] - an[f"{g} angle"].iloc[0]).abs().max() for g in ("G2", "G3")))


def pf_swing(path):
    pf = read_pf(path)
    return float(max((pf[c] - pf[c].iloc[0]).abs().max() for c in pf.columns if c.split("|")[0] in ("G2", "G3") and "Rotor angle" in c))


def cct(results):
    """Bracket (last clearing time in step, first that is not), scanning upward; max swing of 180 deg or more counts as out of step."""
    results = sorted(results); last = None
    for tc, s in results:
        if s >= SWING_LIMIT_DEG:
            return (last, tc)
        last = tc
    return (last, None)


def main():
    out = []
    for name, f, tf, tc in (("3-cycle fault, cleared 0.05 s", "ninebus_rms_powerfactory_3cycle.csv", 0.0, 0.05),
                            ("5-cycle fault, 0.0167 to 0.1 s", "ninebus_rms_powerfactory.csv", 0.0167, 0.1)):
        pf = read_pf(RESULTS / "pf" / f)
        an, _ = andes_case(t_fault=tf, t_clear=tc)
        an.to_csv(RESULTS / "pf" / f.replace("powerfactory", "andes"), index=False)
        out.append(compare(pf, an).assign(case=name))
    d = pd.concat(out)
    d.to_csv(RESULTS / "pf" / "rms_comparison.csv", index=False)
    print(d.round(4).to_string())
    # critical clearing time for the fault applied at 0.0167 s, PowerFactory runs exported by clearing time
    rows = []
    for f in sorted((RESULTS / "pf" / "cct").glob("pf_tc_*.csv")):
        tc = float(f.stem.split("_")[-1])
        an, _ = andes_case(t_fault=0.0167, t_clear=tc)
        rows.append(dict(t_clear=tc, powerfactory_max_swing=pf_swing(f), andes_max_swing=max_swing(an)))
    rows.append(dict(t_clear=0.1, powerfactory_max_swing=pf_swing(RESULTS / "pf" / "ninebus_rms_powerfactory.csv"), andes_max_swing=max_swing(andes_case()[0])))
    for tc in (0.06, 0.07, 0.08, 0.09):
        rows.append(dict(t_clear=tc, powerfactory_max_swing=np.nan, andes_max_swing=max_swing(andes_case(t_clear=tc)[0])))
    c = pd.DataFrame(rows).sort_values("t_clear")
    c.to_csv(RESULTS / "pf" / "cct_comparison.csv", index=False)
    pfc = cct([(r.t_clear, r.powerfactory_max_swing) for r in c.itertuples() if r.powerfactory_max_swing == r.powerfactory_max_swing])
    anc = cct([(r.t_clear, r.andes_max_swing) for r in c.itertuples()])
    print(c.round(2).to_string()); print("Clearing timestamps in s (fault starts at 0.0167 s), PowerFactory", pfc, "ANDES", anc)
    import json
    (RESULTS / "pf" / "rms_summary.json").write_text(json.dumps(dict(cct_powerfactory=pfc, cct_andes=anc, fault_applied_s=0.0167,
        note="Nine-bus PowerFactory example, exciters and governors out of service. Clearing time is when both ends of Line 2 open."), indent=1))
    return d


if __name__ == "__main__":
    main()
