"""300 MW campus and one 50 MW block: sizing, load flow, faults, coordination, arc flash, harmonics, redundancy.

Conceptual values only. Short circuit follows the IEC 60909 voltage-factor method. Arc flash uses the
IEEE 1584-2002 empirical equations inside their range (0.208-15 kV, 0.7-106 kA); a final study needs the
2018 edition, which ETAP implements. Equipment data are typical figures, marked ASSUMED.
"""
from __future__ import annotations
import itertools, json
import numpy as np, pandas as pd
from ..core.grid import RESULTS
from . import campus_routes as routes

OUT = RESULTS / "campus"
S3 = np.sqrt(3)

D = dict(  # ASSUMED unless the proposal fixes it
    campus_mw=300.0, blocks=6, block_mw=50.0, pf=0.95, pue=1.25,                     # proposal 6.3
    main_mva=120.0, main_n=4, main_z=0.12, main_xr=40,                               # HV/34.5 kV, four in service
    section_v_pu=1.02, main_tap_range=0.10, downstream_tap=1.025,
    mid_mva=60.0, mid_n=2, mid_z=0.08, mid_xr=25,                                    # 34.5/13.8 kV per block, 2N
    lv_mva=3.0, lv_z=0.0575, lv_xr=8, lv_kv=0.48, lv_max_load=0.80,
    feeder_km=1.2, feeder_r=0.0525, feeder_x=0.115, feeder_c_uf=0.30, feeder_amp=690, feeder_runs=2, feeder_derate=0.80,
    mv_km=0.35, mv_r=0.105, mv_x=0.13, mv_amp=430, mv_derate=0.80, cable_mm2_35=500, cable_mm2_15=240,
    ups_mva=1.5, ups_eff=0.96, ups_load_limit=0.90, ups_autonomy_min=5.0, gen_mw=3.0, gen_xd2=0.15, gen_derate=0.9, gen_step=0.5,
    motor_mw=8.0, motor_xd2=0.167, motor_eff=0.95, motor_pf=0.88)                     # electrical input MW


def sizing(d=D):
    if not 0 < d["ups_eff"] <= 1 or not 0 < d["motor_eff"] <= 1:
        raise ValueError("UPS and motor efficiencies must be between zero (exclusive) and one")
    it = d["block_mw"] / d["pue"]
    ups_in = it / d["ups_eff"]
    other = d["block_mw"] - ups_in
    aux = other - d["motor_mw"]
    if aux < -1e-9:
        raise ValueError("Block MW must cover UPS input, motor input and auxiliaries")
    aux = max(0, aux)
    s_campus = d["campus_mw"] / d["pf"]
    s_block = d["block_mw"] / d["pf"]
    n_lv_crit = int(np.ceil(ups_in / d["pf"] / (d["lv_mva"] * d["lv_max_load"])))
    # distributed redundant 4-to-make-3: each group of four carries the load of three
    n_lv_dr = int(np.ceil(n_lv_crit / 3)) * 4
    lv_mech = int(np.ceil(aux / d["pf"] / (d["lv_mva"] * d["lv_max_load"]))) + 1
    ups = int(np.ceil(it / d["pf"] / (d["ups_mva"] * d["ups_load_limit"])))
    gens = int(np.ceil(d["block_mw"] / (d["gen_mw"] * d["gen_derate"])))
    i35 = s_block / (S3 * 34.5) * 1e3
    cap35 = d["feeder_runs"] * d["feeder_amp"] * d["feeder_derate"]
    rows = [
        ("Campus apparent power, MVA", s_campus, None), ("Main transformers, all in service, % load", 100 * s_campus / (d["main_n"] * d["main_mva"]), 100),
        ("Main transformers, paired, one out, % before losses", routes.main_pct(d, routes.PAIRED), 100),
        ("Main transformers, cross-fed coordinated, one out, % before losses", routes.main_pct(d), 100),
        ("Block apparent power, MVA", s_block, None), ("34.5/13.8 kV transformer, both in, % load", 50 * s_block / d["mid_mva"], 100),
        ("34.5/13.8 kV transformer, one out, % load", 100 * s_block / d["mid_mva"], 100),
        ("34.5 kV feeder, one path out, % of derated ampacity", 100 * i35 / cap35, 100),
        ("IT load per block, MW", it, None), ("UPS losses per block, MW", ups_in - it, None),
        ("UPS input per block, MW", ups_in, None), ("Cooling and auxiliaries per block, MW", other, None),
        ("Cooling motor electrical input per block, MW", d["motor_mw"], None),
        ("Cooling motor shaft output per block, MW", d["motor_mw"] * d["motor_eff"], None),
        ("Remaining auxiliaries per block, MW", aux, None),
        ("LV critical transformers per block, N", n_lv_crit, None), ("LV critical transformers, 4-to-make-3", n_lv_dr, None), ("LV critical transformers, 2N", 2 * n_lv_crit, None),
        ("LV mechanical transformers, N+1", lv_mech, None), ("UPS modules per block, N", ups, None), ("UPS modules per block, 2N", 2 * ups, None),
        ("UPS battery energy per block, MWh", ups_in * d["ups_autonomy_min"] / 60, None), ("Standby generators per block, N", gens, None), ("Standby generators per block, N+2", gens + 2, None)]
    t = pd.DataFrame(rows, columns=["item", "value", "limit"])
    t["status"] = np.where(t.limit.isna(), "", np.where(t.value <= t.limit.fillna(0), "pass", "FAIL"))
    return t, dict(it=it, other=other, aux=aux, ups_in=ups_in, n_lv_crit=n_lv_crit, n_lv_dr=n_lv_dr, gens=gens + 2, ups=ups)


def zt(z, mva, xr, base=100.0):
    """Convert nameplate |Z| to the system base, preserving the specified X/R."""
    return z * base / mva * complex(1, xr) / np.hypot(1, xr)


def impedances(sk_mva, sk_xr, d=D, base=100.0, mains=1):
    zs = base / sk_mva; zs = zs * complex(1, sk_xr) / np.hypot(1, sk_xr)
    zc35 = complex(d["feeder_r"], d["feeder_x"]) * d["feeder_km"] / d["feeder_runs"] / (34.5 ** 2 / base)
    zc15 = complex(d["mv_r"], d["mv_x"]) * d["mv_km"] / (13.8 ** 2 / base)
    return dict(source=zs, main=zt(d["main_z"], d["main_mva"], d["main_xr"]) / mains, feeder=zc35, mid=zt(d["mid_z"], d["mid_mva"], d["mid_xr"]),
                mv=zc15, lv=zt(d["lv_z"], d["lv_mva"], d["lv_xr"]))


def faults(sk_max, sk_min, xr, d=D, base=100.0):
    """Three-phase faults. Utility path in series; motors and standby sets added where they are connected."""
    rows = []
    mot = base / (d["motor_mw"] / d["motor_pf"]) * d["motor_xd2"] * 1j
    for name, sk, c_mv, c_lv in (("maximum", sk_max, 1.10, 1.05), ("minimum", sk_min, 1.00, 0.95)):
        z = impedances(sk, xr, d)
        z35 = z["source"] + z["main"]
        z35r = z35 + z["feeder"]
        z15 = z35r + z["mid"]
        motors = name == "maximum"
        z15m = 1 / (1 / z15 + 1 / mot) if motors else z15
        z48 = z15m + z["mv"] + z["lv"]
        for bus, kv, zz, c, rating in (("34.5 kV campus bus", 34.5, z35, c_mv, 31.5), ("34.5 kV block switchgear", 34.5, z35r, c_mv, 31.5),
                                       ("13.8 kV block bus", 13.8, z15m, c_mv, 40.0), ("480 V switchboard", 0.48, z48, c_lv, 85.0)):
            ik = c * base / (S3 * kv * abs(zz))
            k = 1.02 + 0.98 * np.exp(-3 * zz.real / zz.imag)
            rows.append(dict(case=name, bus=bus, kv=kv, ik3_ka=ik, ik2_ka=ik * S3 / 2, xr=zz.imag / zz.real, peak_ka=k * np.sqrt(2) * ik, breaker_ka=rating,
                             duty_pct=100 * ik / rating, status="pass" if ik <= rating else "FAIL"))
    # standby operation, utility open
    n = sizing(d)[1]["gens"]
    zg = 1j * d["gen_xd2"] * base / (n * d["gen_mw"] / 0.8)
    for label, nn in (("standby, all sets", n), ("standby, half the sets", n // 2)):
        zz = zg * n / nn
        ik = 1.0 * base / (S3 * 13.8 * abs(zz))
        rows.append(dict(case=label, bus="13.8 kV block bus", kv=13.8, ik3_ka=ik, ik2_ka=ik * S3 / 2, xr=np.nan, peak_ka=np.nan, breaker_ka=40.0, duty_pct=100 * ik / 40, status="pass" if ik <= 40 else "FAIL"))
    return pd.DataFrame(rows)


def loadflow(d=D, sk=15000.0, xr=18):
    """Voltages by main outage and loading on each energized block path."""
    return routes.check_routes(d, impedances(sk, xr, d))[2]


# --- protection -------------------------------------------------------------------------------------
CURVES = {"VI": (19.61, 0.491, 2.0), "EI": (28.2, 0.1217, 2.0), "MI": (0.0515, 0.114, 0.02)}     # IEEE C37.112


def relay_time(i, pickup, td, curve="VI"):
    a, b, p = CURVES[curve]
    m = np.asarray(i, float) / pickup
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(m > 1.0, td * (a / (m ** p - 1) + b), np.inf)


def coordination(flt, d=D, margin=0.30):
    """Grade 480 V main -> 13.8 kV transformer feeder -> 13.8 kV main -> 34.5 kV feeder."""
    g = lambda case, bus: float(flt[(flt.case == case) & (flt.bus == bus)].ik3_ka.iloc[0]) * 1e3
    i48, i15, i35 = g("maximum", "480 V switchboard"), g("maximum", "13.8 kV block bus"), g("maximum", "34.5 kV block switchgear")
    # Resolve the utility branch from the fault equivalent using complex currents.
    xr = float(flt.loc[(flt.case == "maximum") & (flt.bus == "13.8 kV block bus"), "xr"].iloc[0])
    mot = 1.1 * (d["motor_mw"] / d["motor_pf"]) / (S3 * 13.8 * d["motor_xd2"]) * 1e3
    thru15 = abs(i15 * complex(1, -xr) / np.hypot(1, xr) + 1j * mot)
    fla_lv = d["lv_mva"] * 1e3 / (S3 * 13.8)
    fla15 = d["mid_mva"] * 1e3 / (S3 * 13.8)
    fla35 = d["mid_mva"] * 1e3 / (S3 * 34.5)
    r48 = 0.48 / 13.8
    lv_clear = 0.30                                  # 480 V main short-time band plus opening
    stages = [dict(device="480 V main breaker (short-time)", kv=0.48, pickup_a=1.2 * d["lv_mva"] * 1e3 / (S3 * 0.48), td=np.nan, inst_a=np.nan, t_at_fault=lv_clear, fault="480 V", margin_s=np.nan)]
    # 13.8 kV transformer feeder: must wait for the LV main; instantaneous set above the LV fault seen on 13.8 kV
    p1 = 2.0 * fla_lv; i1 = i48 * r48
    td1 = (lv_clear + margin) / float(relay_time(i1, p1, 1.0, "EI"))
    inst1 = 1.6 * i1
    stages.append(dict(device="13.8 kV transformer feeder 51/50", kv=13.8, pickup_a=p1, td=td1, inst_a=inst1, t_at_fault=float(relay_time(i1, p1, td1, "EI")), fault="480 V", margin_s=float(relay_time(i1, p1, td1, "EI")) - lv_clear))
    t_feeder_bolted = 0.05 + 0.083                   # instantaneous element plus a five-cycle breaker
    p2 = 1.25 * fla15
    td2 = (t_feeder_bolted + margin) / float(relay_time(thru15, p2, 1.0, "VI"))
    t2 = float(relay_time(thru15, p2, td2, "VI"))
    stages.append(dict(device="13.8 kV main 51", kv=13.8, pickup_a=p2, td=td2, inst_a=np.nan, t_at_fault=t2, fault="13.8 kV", margin_s=t2 - t_feeder_bolted))
    p3 = 1.5 * fla35; i3 = thru15 * 13.8 / 34.5
    td3 = (t2 + margin) / float(relay_time(i3, p3, 1.0, "VI"))
    t3 = float(relay_time(i3, p3, td3, "VI"))
    stages.append(dict(device="34.5 kV feeder 51 (87T primary)", kv=34.5, pickup_a=p3, td=td3, inst_a=1.6 * i3, t_at_fault=t3, fault="13.8 kV", margin_s=t3 - t2))
    s = pd.DataFrame(stages)
    s["status"] = np.where(s.margin_s.isna(), "", np.where(s.margin_s >= margin - 1e-6, "pass", "FAIL"))
    # minimum-fault sensitivity of the 13.8 kV main
    sens = g("minimum", "13.8 kV block bus") * S3 / 2 / p2
    stand = float(flt[flt.case == "standby, half the sets"].ik3_ka.iloc[0]) * 1e3 * S3 / 2 / p2
    inst_ok = bool(inst1 < thru15 * 0.8)
    wd = lambda i, mm2, t: 100 * i / (143 * mm2 / np.sqrt(t))      # copper XLPE, adiabatic 90 to 250 C
    extra = dict(min_fault_multiple_utility=sens, min_fault_multiple_standby=stand, feeder_instantaneous_sees_mv_fault=inst_ok,
                 cable_15kv_withstand_pct=wd(i15, d["cable_mm2_15"], t_feeder_bolted), cable_35kv_withstand_pct=wd(i35, d["cable_mm2_35"] * d["feeder_runs"], t3), t_mv_main=t2, t_feeder=t3)
    return s, extra


def arc_flash(ibf_ka, kv, t, gap, dist, x, box=True, grounded=True):
    """IEEE 1584-2002 incident energy (cal/cm2) and arc-flash boundary (mm)."""
    if not 0.208 <= kv <= 15 or not 0.7 <= ibf_ka <= 106:
        return dict(iarc_ka=np.nan, e_cal=np.nan, boundary_mm=np.nan, status="outside IEEE 1584 scope: not assessed")
    lg = np.log10
    if kv < 1:
        la = (-0.097 if box else -0.153) + 0.662 * lg(ibf_ka) + 0.0966 * kv + 0.000526 * gap + 0.5588 * kv * lg(ibf_ka) - 0.00304 * gap * lg(ibf_ka)
    else:
        la = 0.00402 + 0.983 * lg(ibf_ka)
    def energy(ia):
        en = 10 ** ((-0.555 if box else -0.792) + (-0.113 if grounded else 0) + 1.081 * lg(ia) + 0.0011 * gap)
        cf = 1.5 if kv < 1 else 1.0
        return 4.184 * cf * en * (t / 0.2) * 610 ** x / dist ** x, cf, en
    ia = 10 ** la
    e, cf, en = energy(ia)
    bd = (4.184 * cf * en * (t / 0.2) * 610 ** x / 5.0) ** (1 / x)
    return dict(iarc_ka=ia, e_cal=e / 4.184, boundary_mm=bd, status="screening")


def arc_table(flt, coord, ext):
    rows = []
    g = lambda case, bus: float(flt[(flt.case == case) & (flt.bus == bus)].ik3_ka.iloc[0])
    for bus, kv, gap, dist, x, cases in (
            ("480 V switchboard", 0.48, 32, 610, 1.473, (("main short-time trip", 0.30), ("zone interlock or arc-flash relay", 0.08))),
            ("13.8 kV block bus", 13.8, 153, 910, 0.973, (("main 51 trip", ext["t_mv_main"] + 0.083), ("bus differential or arc-flash relay", 0.10))),
            ("34.5 kV block switchgear", 34.5, 0, 910, 2.0, (("feeder 51 trip", ext["t_feeder"] + 0.083),))):
        for case in ("maximum", "minimum"):
            for how, t in cases:
                rows.append(dict(bus=bus, fault=case, clearing=how, t_s=t, ibf_ka=g(case, bus), **arc_flash(g(case, bus), kv, t, gap, dist, x)))
    return pd.DataFrame(rows)


# --- harmonics --------------------------------------------------------------------------------------
SPECTRA = {  # percent of fundamental, ASSUMED sensitivity spectra
    "active front end": {5: 2.0, 7: 1.5, 11: 1.0, 13: 0.8, 17: 0.5, 19: 0.4, 23: 0.3, 25: 0.3, 35: 0.3, 37: 0.3},
    "12-pulse rectifier": {5: 1.5, 7: 1.0, 11: 6.0, 13: 4.5, 17: 0.3, 19: 0.3, 23: 2.0, 25: 1.5, 35: 1.0, 37: 0.9}}


# Largest single harmonic current at the connection point in percent of the demand current, above 161 kV: IEEE 519 Table 4,
# odd orders, by the ratio of short-circuit to load current. Values of the 2014 edition. The project had no copy of the
# 2022 text to confirm them.
ORDER_LIMIT = ((25, (1.0, 0.5, 0.38, 0.15, 0.10)), (50, (2.0, 1.0, 0.75, 0.30, 0.15)), (np.inf, (3.0, 1.5, 1.15, 0.45, 0.22)))
ORDER_FROM = (3, 11, 17, 23, 35)


def order_limit(h, isc_over_il):
    row = next(v for top, v in ORDER_LIMIT if isc_over_il < top)
    return row[int(np.searchsorted(ORDER_FROM, h, "right")) - 1]


def order_check(currents, isc_over_il):
    """Every order against its own limit. currents: order -> percent of the demand current."""
    use = {h: i / order_limit(h, isc_over_il) for h, i in currents.items()}
    worst = max(use, key=use.get)
    return dict(orders_over=" ".join(str(h) for h in sorted(use) if use[h] > 1), worst_order=worst, worst_order_pct=currents[worst], worst_order_limit=order_limit(worst, isc_over_il))


def harmonics(sk_mva, xr, d=D, cap_mvar=0.0, detune=0.0, cable_km_total=14.4, skin_effect=True):
    """Network: source and four split main transformers seen from one 34.5 kV section, with cable C and capacitor bank."""
    base = 100.0
    z = impedances(sk_mva, xr, d)
    sect_mw = d["campus_mw"] / d["main_n"]
    i1 = sect_mw / d["pf"] / base
    bc = 2 * np.pi * 60 * d["feeder_c_uf"] * 1e-6 * cable_km_total * d["feeder_runs"] / d["main_n"] * 34.5 ** 2 / base
    def zbus(h):
        zh = lambda zz, skin: zz.real * (h ** skin if skin_effect else 1) + 1j * h * zz.imag
        y = 1 / (zh(z["source"] * d["main_n"], 0.5) + zh(z["main"], 1.0)) + 1j * h * bc + (i1 * 0.15)     # 15 % of load as damping
        if cap_mvar:
            xc = base / cap_mvar
            y += 1 / (1j * h * xc * detune - 1j * xc / h) if detune else 1j * h / xc
        return 1 / y
    hs = np.arange(1, 50.01, 0.05)
    scan = np.array([abs(zbus(h)) for h in hs])
    rows = []
    isc_il = None
    for name, sp_ in SPECTRA.items():
        v34, vhv, ihv = [], [], []
        for h, pc in sp_.items():
            vh = zbus(h) * i1 * pc / 100
            ih = vh / (h * (z["source"] * d["main_n"] + z["main"]).imag * 1j + (z["source"] * d["main_n"] + z["main"]).real)
            v34.append(abs(vh)); ihv.append(abs(ih)); vhv.append(abs(ih) * h * abs(z["source"] * d["main_n"]))
        isc_il = sk_mva / (d["campus_mw"] / d["pf"])
        tdd = 100 * np.hypot.reduce(ihv) / i1
        lim = 1.5 if isc_il < 25 else 2.5 if isc_il < 50 else 3.75           # IEEE 519-2022, above 161 kV
        rows.append(dict(spectrum=name, cap_mvar=cap_mvar, detune=detune, thd_34kv_pct=100 * np.hypot.reduce(v34), limit_34kv=5.0, thd_hv_pct=100 * np.hypot.reduce(vhv), limit_hv=1.5,
                         tdd_hv_pct=tdd, tdd_limit=lim, isc_over_il=isc_il, resonance_h=float(hs[20:][np.argmax(scan[20:])]),
                         **order_check({h: 100 * i / i1 for h, i in zip(sp_, ihv)}, isc_il)))
    t = pd.DataFrame(rows)
    totals = (t.thd_34kv_pct <= 5) & (t.thd_hv_pct <= 1.5) & (t.tdd_hv_pct <= t.tdd_limit)
    t["totals"] = np.where(totals, "pass", "FAIL")                      # voltage distortion and total demand distortion only
    t["status"] = np.where(totals & (t.orders_over == ""), "pass", "FAIL")
    return t, hs, scan


# --- redundancy -------------------------------------------------------------------------------------
def redundancy(d=D, *, sk=15000.0, xr=18.0):
    """Enumerate failures and check that IT load stays supplied. UPS batteries bridge until generators pick up."""
    s, k = sizing(d)
    need = d["block_mw"]
    z = impedances(sk, xr, d)
    mains = routes.check_routes(d, z)[0]
    paths_ok = routes.check_routes(d, z, path_events=True)[0].status.eq("pass").all()
    main_ok = mains[mains.layout == "cross-fed, coordinated"].status.eq("pass").all()
    rows = []
    for topo in ("4-to-make-3", "2N"):
        unit = ["utility feed", "main transformer", "34.5 kV path", "13.8 kV bus", "LV critical transformer", "generator", "generator switchgear section"]
        def state(out, utility=True):
            """Worst case: coincident outages hit the same redundancy group where that is possible."""
            o = {u: out.count(u) for u in unit}
            buses = 2 - o["13.8 kV bus"]
            paths = 2 - o["34.5 kV path"]
            if o["34.5 kV path"] and o["13.8 kV bus"]:
                paths = 0                                  # surviving bus is the one whose path is out
            # Credit one main loss only under the coordinated cross-feed schedule.
            # With two main losses some blocks have no route to a live main.
            local_loss = o["34.5 kV path"] + o["13.8 kV bus"] + o["LV critical transformer"]
            main_live = (o["main transformer"] == 0 or (o["main transformer"] == 1 and main_ok and not local_loss))
            util = utility and o["utility feed"] < 2 and main_live and buses >= 1 and \
                paths >= 1 and (not local_loss or paths_ok) and d["mid_mva"] >= need / d["pf"]
            sections_out = o["generator switchgear section"]
            available = (k["gens"], k["gens"] // 2, 0)[sections_out]
            sets = max(0, available - o["generator"])
            gen = sets * d["gen_mw"] * d["gen_derate"] >= need
            # each redundancy group: 2 units for 1 load, or 4 units (two per 13.8 kV bus) for 3 loads
            units, loads = (4, 3) if topo == "4-to-make-3" else (2, 1)
            left = units * buses / 2 - min(o["LV critical transformer"], units * buses / 2)
            ok_lv = left >= loads
            return bool((util or gen) and ok_lv), "utility" if util and ok_lv else "generators" if gen and ok_lv else "none"
        singles = [(u,) for u in unit]
        pairs = [p for p in itertools.combinations_with_replacement(unit, 2)]
        for kind, combos, util in (("single failure", singles, True), ("single failure during utility loss", singles, False), ("failure during maintenance", pairs, True)):
            for out in combos:
                ok, src = state(list(out), util)
                rows.append(dict(topology=topo, event=kind, out=" + ".join(out), it_supplied=ok, source=src))
    return pd.DataFrame(rows)


def generator_steps(d=D):
    """All baseline sets available. First pickup at 10 s, then 10 s per step."""
    k = sizing(d)[1]
    n, cap = k["gens"], d["gen_mw"] * d["gen_derate"]
    load, t, rows = 0.0, 10.0, []
    online = n
    while load < d["block_mw"] - 1e-9:
        step = min(d["gen_step"] * online * cap * 0.5, d["block_mw"] - load)      # half the derated step capability kept in hand
        load += step
        rows.append(dict(t_s=t, step_mw=step, load_mw=load, loading_pct=100 * load / (online * cap), step_pct=100 * step / (online * cap)))
        t += 10
    return pd.DataFrame(rows), dict(transfer_complete_s=t - 10, ups_autonomy_s=60 * d["ups_autonomy_min"], margin_s=60 * d["ups_autonomy_min"] - t + 10)


def main(sk_max=None, sk_min=None, xr=18.0, poi_kv=500.0):
    OUT.mkdir(parents=True, exist_ok=True)
    if sk_max is None:
        s = pd.read_csv(RESULTS / "siting" / "candidates_load.csv").iloc[0]
        sk_max, sk_min, poi_kv = float(s.fault_mva), float(s.fault_mva_n1) * 0.7, float(s.kv)       # 0.7: light-load commitment, ASSUMED
    s, k = sizing(); s.to_csv(OUT / "sizing.csv", index=False)
    f = faults(sk_max, sk_min, xr); f.to_csv(OUT / "faults.csv", index=False)
    mains, transfers, lf = routes.check_routes(D, impedances(sk_min, xr))
    paths = routes.check_routes(D, impedances(sk_min, xr), path_events=True)[0]
    paths.to_csv(OUT / "path_outages.csv", index=False)
    mains.to_csv(OUT / "transformer_outages.csv", index=False)
    transfers.to_csv(OUT / "transfers.csv", index=False)
    lf.to_csv(OUT / "loadflow.csv", index=False)
    c, ext = coordination(f); c.to_csv(OUT / "coordination.csv", index=False)
    af = arc_table(f, c, ext); af.to_csv(OUT / "arc_flash.csv", index=False)
    hh, scans = [], {}
    for label, cap, det in (("no capacitors", 0, 0), ("15 Mvar plain capacitor per section", 15, 0), ("15 Mvar detuned 7 % per section", 15, 0.07)):
        t, hs, z = harmonics(sk_min, xr, cap_mvar=cap, detune=det); t.insert(0, "option", label); hh.append(t); scans[label] = z
    h = pd.concat(hh); h.to_csv(OUT / "harmonics.csv", index=False)
    pd.DataFrame({"h": hs, **scans}).to_csv(OUT / "scan.csv", index=False)
    r = redundancy(sk=sk_min, xr=xr); r.to_csv(OUT / "redundancy.csv", index=False)
    g, gi = generator_steps(); g.to_csv(OUT / "generator_steps.csv", index=False)
    (OUT / "summary.json").write_text(json.dumps(dict(sk_max=sk_max, sk_min=sk_min, poi_kv=poi_kv, xr=xr, design=D, protection=ext, generators=gi), indent=1, default=float))
    return dict(sizing=s, faults=f, mains=mains, loadflow=lf, coordination=c, ext=ext, arc=af, harmonics=h, redundancy=r, gen=gi)


if __name__ == "__main__":
    import sys
    pd.set_option("display.width", 220, "display.max_columns", 30)
    for n, v in main().items(): print("\n##", n); print(v.round(3).to_string() if hasattr(v, "to_string") else v)
