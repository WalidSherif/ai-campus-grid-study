"""RMS dynamics of the whole grid in ANDES.

The public case has no dynamic data, so every machine gets TYPICAL parameters by fuel type (assumed).
Results compare alternatives on the same footing; they are not a prediction for a real grid.
"""
from __future__ import annotations
import logging, os, tempfile
import numpy as np
from ..core.grid import *
from ..core.grid import Case
from ..core.acpf import solve

MACH = {  # M = 2H on machine base, governor droop on machine base; None = no primary response
    "ng": dict(M=9.0, R=0.05, T3=8.0), "coal": dict(M=7.0, R=0.05, T3=10.0), "nuclear": dict(M=8.0, R=None, T3=None), "hydro": dict(M=6.4, R=0.05, T3=6.0)}
GENROU = dict(xd=1.8, xq=1.7, xd1=0.30, xq1=0.55, xd2=0.20, xq2=0.20, xl=0.15, Td10=8.0, Tq10=0.5, Td20=0.03, Tq20=0.05, ra=0.0, S10=0.05, S12=0.3, D=0.0)
# Speed-input stabilizer (IEEEST): gain, washout, two lead stages that offset the lag of the exciter and field. ASSUMED, tuned in stabilize.py.
PSS = dict(MODE=1, A1=0.02, A2=1e-4, A3=0.02, A4=1e-4, A5=0.02, A6=1e-4, T1=0.30, T2=0.03, T3=0.30, T4=0.03, T5=5.0, T6=5.0, KS=15.0, LSMAX=0.10, LSMIN=-0.10)
GOV_SHARE = 0.4       # share of thermal capacity that provides primary response, ASSUMED


def machine_buses(c, live=None):
    """Buses with synchronous machines in service, and the fuel of the first unit there."""
    on = c.gen[:, GSTAT] > 0
    if live is not None: on &= live[c.gen[:, GBUS].astype(int)]
    b, first = np.unique(c.gen[on, GBUS].astype(int), return_index=True)
    fuel = np.array(c.fuel)[on][first]
    k = np.isin(fuel, list(MACH))
    return b[k], fuel[k]


def governors(c, live=None, share=GOV_SHARE, seed=7):
    """Buses whose machines respond to frequency: all hydro and a fixed random GOV_SHARE of the other governed units.

    The draw follows the list of plants in service. With units switched off, draw from the full case and pass the set to `build`."""
    rng = np.random.default_rng(seed)
    return {int(b) for b, f in zip(*machine_buses(c, live)) if MACH[f]["R"] and (rng.random() < share or f == "hydro")}


def grid_forming(rating, base, droop=0.02):
    """REGF1 settings of the battery. `droop` is the frequency change, in pu, that calls for its full MW rating.

    ANDES converts the reactances and power limits of REGF1 to the system base, but reads the droops and the voltage
    and current gains as if they were already on it. The integrator of each power-limit loop also follows the measured
    power, which multiplies the droop by 1 + Ki * Tpm. Convert the default gains here so that they act on the converter.
    """
    k, delay, ki_p, ki_q = 1.1 * rating / base, 0.025, 30.0, 1.5
    return dict(Sn=1.1 * rating, wdrp=droop * base / rating / (1 + ki_p * delay), Qdrp=0.045 / k / (1 + ki_q * delay),
                KPv=3.0 * k, KIv=10.0 * k, KPi=0.5 / k, KIi=20.0 / k, KIplim=ki_p, KIqlim=ki_q, Tpm=delay,
                Pmax=1 / 1.1, Pmin=-1 / 1.1, Qmax=1.0, Qmin=-1.0)


def build(c: Case, r, mode="none", project=None, events=(), campus=None, pss=(), pss_set=None, gov=None):
    """mode: none | gfl | gfm for the battery. project = dict(re_bus, re_mw, bess_mw_out, bess_rating). pss = buses whose machines get a stabilizer. gov = buses with a responding governor."""
    import andes
    logging.getLogger("andes").setLevel(logging.ERROR)
    ss = andes.System(default_config=True, no_output=True)
    live = (c.bus[:, BTYPE] != 4) & np.isfinite(r.vm)
    base = c.baseMVA
    for i in np.flatnonzero(live):
        ss.add("Bus", dict(idx=int(i), name=f"B{i}", Vn=float(c.bus[i, BKV]), v0=float(r.vm[i]), a0=float(np.angle(r.V[i])), vmax=1.2, vmin=0.8, area=1))
    ss.add("Area", dict(idx=1, name="1"))
    for k, b in enumerate(c.branch):
        f, t = int(b[F]), int(b[T])
        if b[BSTAT] > 0 and live[f] and live[t]:
            ss.add("Line", dict(idx=f"L{k}", bus1=f, bus2=t, r=b[R], x=b[X], b=b[B], tap=b[TAP] or 1.0, phi=np.deg2rad(b[SHIFT]), Sn=base, Vn1=float(c.bus[f, BKV]), Vn2=float(c.bus[t, BKV]),
                                trans=int(b[TAP] != 0)))
    for i in np.flatnonzero(live & ((c.bus[:, PD] != 0) | (c.bus[:, QD] != 0))):
        ss.add("PQ", dict(idx=f"D{i}", bus=int(i), p0=c.bus[i, PD] / base, q0=c.bus[i, QD] / base, vmax=1.3, vmin=0.7))
    if campus is not None:
        b, mw, mvar = campus
        ss.add("PQ", dict(idx="CAMPUS", bus=int(b), p0=mw / base, q0=mvar / base, vmax=1.3, vmin=0.7))
    for i in np.flatnonzero(live & ((c.bus[:, GS] != 0) | (c.bus[:, BS] != 0))):
        ss.add("Shunt", dict(idx=f"S{i}", bus=int(i), g=c.bus[i, GS] / base, b=c.bus[i, BS] / base, Vn=float(c.bus[i, BKV]), Sn=base))
    ref = int(np.flatnonzero(c.bus[:, BTYPE] == 3)[0])
    fuel = np.array(c.fuel)
    on = (c.gen[:, GSTAT] > 0) & live[c.gen[:, GBUS].astype(int)]
    gov = governors(c, live) if gov is None else gov
    info = dict(sync=[], ibr=[])
    for b in np.unique(c.gen[on, GBUS].astype(int)):
        ks = np.flatnonzero(on & (c.gen[:, GBUS] == b))
        f = fuel[ks[0]]
        p, sn = c.gen[ks, PG].sum(), c.gen[ks, MBASE].sum()
        pm = c.gen[ks, PMAX].sum()
        p = r.Pg_slack if b == ref else p
        g = f"G{b}"
        ss.add("Slack" if b == ref else "PV", dict(idx=g, bus=int(b), p0=p / base, q0=r.Qg[b] / base, v0=float(r.vm[b]), a0=float(np.angle(r.V[b])), Sn=sn, Vn=float(c.bus[b, BKV]), pmax=99, pmin=-99, qmax=99, qmin=-99))
        if f in MACH:
            m = MACH[f]
            ss.add("GENROU", dict(idx=f"M{b}", bus=int(b), gen=g, Sn=sn, Vn=float(c.bus[b, BKV]), fn=60, M=m["M"], **GENROU))
            ss.add("SEXS", dict(idx=f"X{b}", syn=f"M{b}", TATB=0.1, TB=10.0, K=100.0, TE=0.05, EMIN=-4.0, EMAX=8.0))
            if b in gov:
                ss.add("TGOV1", dict(idx=f"T{b}", syn=f"M{b}", R=m["R"], VMAX=max(pm, p * 1.0001) / sn, VMIN=0.0, T1=0.4, T2=2.0, T3=m["T3"], Dt=0.0))
            if b in pss: ss.add("IEEEST", dict(idx=f"P{b}", avr=f"X{b}", **{**PSS, **(pss_set or {})}))
            info["sync"].append((int(b), float(sn), m["M"]))
        else:
            _ibr(ss, g, int(b), 1.2 * max(np.hypot(p, r.Qg[b]), sn, 1.0), f"{b}", float(r.vm[b]))
            info["ibr"].append(int(b))
    if project:
        rb, kv = project["re_bus"], float(c.bus[project["re_bus"], BKV])
        for nm, mw, rating in (("RE", project["re_mw"], 800.0), ("BESS", project.get("bess_mw_out", 0.0), project.get("bess_rating", 0.0))):
            if rating <= 0 or (nm == "BESS" and mode == "none"): continue
            nb = 90000 + (nm == "BESS")
            ss.add("Bus", dict(idx=nb, name=nm, Vn=34.5, v0=float(r.vm[rb]), a0=float(np.angle(r.V[rb])), vmax=1.2, vmin=0.8, area=1))
            ss.add("Line", dict(idx=f"GSU_{nm}", bus1=int(rb), bus2=nb, r=0.002 * base / rating, x=0.10 * base / rating, b=0.0, tap=1.0, phi=0.0, Sn=base, Vn1=kv, Vn2=34.5, trans=1))
            g = f"G{nm}"
            ss.add("PV", dict(idx=g, bus=nb, p0=mw / base, q0=0.0, v0=float(r.vm[rb]), Sn=rating, Vn=34.5, pmax=99, pmin=-99, qmax=99, qmin=-99))
            if nm == "BESS" and mode == "gfm":
                ss.add("REGF1", dict(idx="GFM", bus=nb, gen=g, **grid_forming(rating, base)))
            else:
                _ibr(ss, g, nb, rating * 1.1, nm, float(r.vm[rb]))
    for e in events: ss.add(e[0], e[1])
    ss.setup()
    return ss, info


MACHINE_BASE = False  # ANDES 2.0.0 leaves the five settings below on 100 MVA. True converts them to the rating of the plant


def _ibr(ss, g, bus, sn, tag, vref):
    k = sn / 100 if MACHINE_BASE else 1.0
    ss.add("REGCA1", dict(idx=f"R{tag}", bus=bus, gen=g, Sn=sn, Tg=0.02, Rrpwr=10.0 * k, Brkpt=0.9, Zerox=0.4, Lvplsw=1.0, Lvpl1=1.22 * k, Volim=1.2, Lvpnt1=0.8, Lvpnt0=0.4, Iolim=-1.3, Tfltr=0.02, Khv=0.7 * k, Iqrmax=99, Iqrmin=-99, Accel=0.7))
    ss.add("REECB1", dict(idx=f"E{tag}", reg=f"R{tag}", PFFLAG=0, VFLAG=1, QFLAG=0, PQFLAG=0, Vdip=0.85, Vup=1.15, Vref0=vref, Trv=0.02, dbd1=-0.02, dbd2=0.02, Kqv=2.0 * k, Iqh1=1.05 * k, Iql1=-1.05 * k, Tp=0.05, QMax=0.6, QMin=-0.6, VMAX=1.15, VMIN=0.85,
                          Kqp=0.0, Kqi=0.0, Kvp=0.0, Kvi=0.0, Tiq=0.02, dPmax=1.0, dPmin=-1.0, PMAX=1.0, PMIN=-1.0, Imax=1.3, Tpord=0.05))


def run(ss, tf, h=1 / 120, hook=None, every=1):
    """hook(t, ss) is called at every step, before the step is solved. every: store one step in this many, to save memory."""
    cwd = os.getcwd()
    os.chdir(tempfile.mkdtemp())
    try:
        ok = ss.PFlow.run()
        if not ok: return False
        ss.TDS.config.tf, ss.TDS.config.tstep, ss.TDS.config.fixt, ss.TDS.config.shrinkt = tf, h, 1, 1
        ss.TDS.config.no_tqdm = 1
        ss.TDS.config.save_every = every
        ss.TDS.config.criteria = 0            # keep integrating; stability is judged from the result
        if hook:
            ss.TDS.init(); ss.TDS.callpert = hook
        return bool(ss.TDS.run())
    finally:
        os.chdir(cwd)
