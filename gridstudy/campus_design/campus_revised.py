"""Electrical design of the campus with the standby layout chosen in standby_options.py.

Every block has four independent trains. Train 1 to 4 hang on the campus sections A1, A2, B1 and B2 through one
34.5 kV cable, one 30 MVA transformer and one 13.8 kV bus each. The stage repeats the calculations of campus.py and
campus_routes.py for this layout, puts them beside the saved baseline, and checks them with pandapower and PSS/E.

    python -m gridstudy.campus_design.campus_revised          (needs results of standby_options)
    python -m gridstudy.campus_design.campus_revised psse     (also runs PSS/E 36.7 again and saves its answers)

The normal run starts no commercial program. It reads the saved PSS/E answers in check_psse.csv.
"""

from __future__ import annotations

import csv
import itertools
import json
import math
import subprocess
import sys
from functools import lru_cache
from types import MappingProxyType

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

from . import campus, campus_routes, standby_options as so
from .campus_routes import CROSSFED, SECTIONS
from ..core.grid import RESULTS

OUT = so.OUT
S3 = math.sqrt(3)
OPT = so.OPTION["4x10"]
SITE = json.loads((RESULTS / "campus" / "summary.json").read_text())
SK_MAX, SK_MIN, XR = SITE["sk_max"], SITE["sk_min"], SITE["xr"]
MOTOR = campus.D["motor_mw"] / (OPT.trains - 2)  # all cooling motors of a block on the two last trains
R = MappingProxyType({**campus.D, "mid_mva": OPT.mid_mva, "mid_n": OPT.trains, "feeder_runs": OPT.runs, "motor_mw": MOTOR})
TRAINS = range(OPT.trains)
FEEDS = so.feeds(OPT)
CABLE_KM = so.BLOCKS * OPT.trains * R["feeder_km"]
BANK, DETUNE = 15.0, 0.07  # Mvar per section and reactor share, the passing option of the baseline


# --- load flow ---------------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def path(p_mw, revised=True, board=None):
    """Radial solution of one path from campus_routes, for any demand, with one 480 V board.

    `board` is the loading of that board in pu. The default is the 80 % design limit used by the baseline.
    """
    d = dict(R if revised else campus.D)
    if board is not None:
        d["lv_max_load"] = board
    return campus_routes._path(d, campus.impedances(SK_MIN, XR, d), p_mw / (d["block_mw"] / 2))


def campus_flow(loads, revised=True, board=None, bank_mvar=0.0):
    """Loads are (section, MW) per path. Mains hold 1.02 pu on their section; the weak grid source feeds the campus."""
    d = R if revised else campus.D
    z = campus.impedances(SK_MIN, XR, d)
    target = d["section_v_pu"]
    power = dict.fromkeys(SECTIONS, 0j)
    volts, mid, feeder = [], 0.0, 0.0
    for section, mw in loads:
        if mw < 1e-9:
            continue
        solved = path(round(mw, 9), revised, board)
        power[section] += solved["section_pu"]
        volts += solved["volts"].values()
        mid, feeder = max(mid, solved["mid_pct"]), max(feeder, solved["feeder_pct"])
    high, tap_v = {}, {}
    for section, s in power.items():
        if s and bank_mvar:
            s -= 1j * bank_mvar / 100 * target**2 / (1 - DETUNE)
        i = np.conj(s / target)
        tap_v[section] = abs(target + z["main"] * i)
        high[section] = s + z["main"] * abs(i) ** 2
    total, poi = sum(high.values()), 1.02 + 0j
    for _ in range(200):
        new = 1.02 - z["source"] * np.conj(total / poi)
        if abs(new - poi) < 1e-12:
            break
        poi = new
    else:
        raise RuntimeError("Campus source did not converge")
    taps = {s: tap_v[s] / abs(poi) for s in SECTIONS if power[s]}
    return dict(poi_mw=100 * total.real, poi_mvar=100 * total.imag, main_pct=100 * max(abs(s) for s in high.values()) * 100 / d["main_mva"],
                mid_pct=mid, feeder_pct=feeder, poi_pu=abs(poi), min_pu=min(volts + [abs(poi)]), max_pu=max(volts + [abs(poi)]),
                min_tap=min(taps.values()), max_tap=max(taps.values()), taps=taps, section_mva={s: 100 * abs(p) for s, p in high.items()})


def baseline_paths():
    return [(s, campus.D["block_mw"] / 2) for pair in CROSSFED for s in pair]


# --- outages -----------------------------------------------------------------------------------------

EVEN = R["block_mw"] / OPT.trains


PATH_MW = 27.5  # largest train load that keeps the 30 MVA transformer below 100 % with its reactive losses


def allocate(live, blocks):
    """Coordinated transfer: every block may move load between its live trains.

    The unknowns are the static transfer switch pattern of each cell (integers) and the split of the cooling load.
    The peak section load is minimized first, then the peak path load, then the number of changes.
    """
    free = blocks
    lim = so.limits(OPT)
    ways = {b: np.array(so.cell(OPT, live[b])[0]) for b in free}
    start, size = {}, 2  # x[0] peak section, x[1] peak path
    for b in free:
        start[b] = size
        size += len(ways[b]) + 2 * OPT.trains  # switch patterns, cooling, cooling moved away from even
    cost = np.zeros(size)
    cost[:2] = 1, 3  # one MW adds about 0.9 % to a main transformer and 3.6 % to a 30 MVA transformer
    upper = np.full(size, np.inf)
    upper[1] = PATH_MW
    integer = np.zeros(size)
    rows, low, high = [], [], []

    def add(row, lo, hi):
        rows.append(row)
        low.append(lo)
        high.append(hi)

    section = {s: np.zeros(size) for s in SECTIONS}
    for b in blocks:
        a, n = start[b], len(ways[b])
        integer[a : a + n] = 1
        even = ways[b].max(axis=1) <= ways[b].max(axis=1).min() + 1e-6
        cost[a : a + n] = np.where(even, 0, 5e-3)
        count, cooling = np.zeros(size), np.zeros(size)
        count[a : a + n] = 1
        cooling[a + n : a + n + OPT.trains] = 1
        add(count, OPT.boards, OPT.boards)
        add(cooling, lim["other"], lim["other"])
        share = lim["other"] / sum(live[b])
        for t in TRAINS:
            row = np.zeros(size)
            row[a : a + n], row[a + n + t] = ways[b][:, t], 1
            section[FEEDS[b][t]] += row
            top = row.copy()
            top[1] = -1
            add(top, -np.inf, 0)
            if not live[b][t]:
                add(row, 0, 0)
                continue
            away = np.zeros(size)
            away[a + n + t], away[a + n + OPT.trains + t] = 1, -1
            add(away, -np.inf, share)
            cost[a + n + OPT.trains + t] = 5e-3
    for s in SECTIONS:
        section[s][0] = -1
        add(section[s], -np.inf, 0)
    solved = milp(cost, integrality=integer, bounds=Bounds(0, upper), constraints=LinearConstraint(np.array(rows), low, high),
                  options=dict(mip_rel_gap=1e-4, time_limit=10))
    if solved.x is None:
        return None
    result = {}
    for b in blocks:
        a, n = start[b], len(ways[b])
        result[b] = np.maximum(0, np.round(solved.x[a : a + n]) @ ways[b] + solved.x[a + n : a + n + OPT.trains])
    return result


def outage_state(mains=(), trains=()):
    """Campus with main transformers and block trains out of utility service.

    A lost cable, transformer, 13.8 kV bus or, by the conservative rule, LV transformer all remove one train.
    First every block shares its load equally between its live trains, which its own switches do without any
    campus control. If a rating is exceeded, the campus coordinates the transfer. If that is not enough, blocks go
    to their generators one by one, the most affected first.
    """
    live = {b: tuple(FEEDS[b][t] not in mains and (b, t) not in trains for t in TRAINS) for b in range(so.BLOCKS)}
    order = sorted(live, key=lambda b: (sum(live[b]), b))
    for sent in range(so.BLOCKS + 1):
        blocks = [b for b in live if b not in order[:sent]]
        if any(not any(live[b]) for b in blocks):
            continue
        for mode in ("equal share", "coordinated"):
            share = ({b: np.array(live[b]) * R["block_mw"] / sum(live[b]) for b in blocks} if mode == "equal share" else allocate(live, blocks))
            if share is None:
                continue
            loads = [(FEEDS[b][t], float(p)) for b in blocks for t, p in enumerate(share[b])]
            flow = campus_flow(loads)
            if max(flow["main_pct"], flow["mid_pct"], flow["feeder_pct"]) <= 100:
                return dict(transfer=mode, blocks_on_generators=sent, **flow), loads
    raise RuntimeError("No feasible state")


def outages():
    """All single and double outages of mains and block trains."""
    units = [("main", s) for s in SECTIONS] + [("train", (b, t)) for b in range(so.BLOCKS) for t in TRAINS]
    rows = []
    for out in itertools.chain([()], itertools.combinations(units, 1), itertools.combinations(units, 2)):
        mains = tuple(u for k, u in out if k == "main")
        trains = tuple(u for k, u in out if k == "train")
        kind = " + ".join(k for k, _ in out) or "none"
        if len(trains) == 2:
            kind += ", same block" if trains[0][0] == trains[1][0] else ", two blocks"
        state, loads = outage_state(mains, trains)
        name = " + ".join([*mains, *(f"BLK{b + 1}-T{t + 1}" for b, t in trains)]) or "none"
        ok = (max(state["main_pct"], state["mid_pct"], state["feeder_pct"]) <= 100 and state["min_pu"] >= 0.95 and state["max_pu"] <= 1.05
              and max(abs(state["min_tap"] - 1), abs(state["max_tap"] - 1)) <= R["main_tap_range"])
        rows.append(dict(kind=kind, out=name, **{k: v for k, v in state.items() if k not in ("taps", "section_mva")},
                         largest_path_mw=max(p for _, p in loads), status="pass" if ok else "FAIL"))
    return pd.DataFrame(rows)


# --- faults, protection, harmonics -------------------------------------------------------------------


def set_ka(sets, c=1.0):
    return c * sets * OPT.set_mw / 0.8 / R["gen_xd2"] / (S3 * 13.8)


def fault_table():
    """campus.faults for the revised data. Its standby rows assume the baseline sets, so they are replaced."""
    table = campus.faults(SK_MAX, SK_MIN, XR, R)
    table = table[table.case.isin(["maximum", "minimum"])].copy()
    utility = float(table.query("case == 'maximum' and bus == '13.8 kV block bus'").ik3_ka.iloc[0])
    rows = [("standby, all sets", set_ka(OPT.sets)), ("standby, half the sets", set_ka(OPT.sets // 2)),
            ("closed transition, all sets with the utility", utility + set_ka(OPT.sets, 1.1))]
    extra = [dict(case=c, bus="13.8 kV block bus", kv=13.8, ik3_ka=i, ik2_ka=i * S3 / 2, breaker_ka=40.0, duty_pct=100 * i / 40,
                  status="pass" if i <= 40 else "FAIL") for c, i in rows]
    return pd.concat([table, pd.DataFrame(extra)], ignore_index=True)


def harmonic_table():
    rows = []
    for name, cap, detune in (("no capacitors", 0, 0), ("15 Mvar plain capacitor per section", 15, 0), ("15 Mvar detuned 7 % per section", 15, 0.07)):
        table = campus.harmonics(SK_MIN, XR, R, cap_mvar=cap, detune=detune, cable_km_total=CABLE_KM)[0]
        rows.append(table.assign(option=name, supply="utility"))
    return pd.concat(rows, ignore_index=True)


def block_harmonics():
    """Total voltage distortion at one 13.8 kV bus, inductive path without damping. IEEE 519 limit at 13.8 kV: 5 %."""
    rows = []
    for layout, d, sets, normal, worst in (("present", campus.D, 11, 25.0, 50.0), ("revised", R, OPT.sets, 12.5, 25.0)):
        z = campus.impedances(SK_MIN, XR, d)
        utility = (z["source"] * d["main_n"] + z["main"] + z["feeder"] + z["mid"]).imag
        island = d["gen_xd2"] * 100 / (sets * d["gen_mw"] / 0.8)
        cases = (("utility, normal", utility, normal), ("utility, worst allowed outage", utility, worst),
                 ("generators, worst supplied outage", island, 25.0))
        for (case, x, mw), (drive, spectrum) in itertools.product(cases, campus.SPECTRA.items()):
            thd = math.sqrt(sum((h * x * mw / d["pf"] / 100 * p) ** 2 for h, p in spectrum.items()))
            rows.append(dict(layout=layout, supply=case, drives=drive, train_mw=mw, x_pu_100mva=x, thd_13kv_pct=thd, limit_pct=5.0,
                             status="pass" if thd <= 5 else "FAIL"))
    return pd.DataFrame(rows)


def electrical_losses(revised):
    """Copper losses of every critical LV transformer, which the path model replaces with one board."""
    d = campus.D
    boards = OPT.trains * OPT.boards if revised else 2 * campus.sizing(d)[1]["n_lv_crit"]
    r = d["lv_z"] / math.hypot(1, d["lv_xr"])
    x = r * d["lv_xr"]
    mva = campus.sizing(d)[1]["ups_in"] / d["pf"] / boards
    paths = OPT.trains if revised else 2  # one board per path is already in the load flow
    return dict(boards=boards, loading_pct=100 * mva / d["lv_mva"], all_boards_mw=so.BLOCKS * boards * r * mva**2 / d["lv_mva"],
                mw=so.BLOCKS * (boards - paths) * r * mva**2 / d["lv_mva"], mvar=so.BLOCKS * (boards - paths) * x * mva**2 / d["lv_mva"])


def intake():
    """Campus P and Q at the connection point, before and after, by the baseline method and with every LV transformer."""
    after = [(s, EVEN) for f in FEEDS for s in f]
    charging = 2 * math.pi * 60 * R["feeder_c_uf"] * 1e-6 * 34.5**2 * R["section_v_pu"] ** 2
    rows = []
    for name, loads, revised in (("before", baseline_paths(), False), ("after", after, True)):
        lv = electrical_losses(revised)
        actual = lv["loading_pct"] / 100
        for method, board, bank in (("baseline method, one 480 V board per path at 80 %", None, 0), ("all LV transformers at actual load, no capacitors", actual, 0),
                                    ("all LV transformers at actual load, four detuned banks", actual, BANK)):
            f = campus_flow(loads, revised, board, bank)
            full = 0 if board is None else 1
            p, q = f["poi_mw"] + full * lv["mw"], f["poi_mvar"] + full * lv["mvar"]
            rows.append(dict(layout=name, method=method, p_mw=p, q_mvar=q, pf=p / math.hypot(p, q), losses_mw=p - 300, poi_pu=f["poi_pu"], main_pct=f["main_pct"],
                             mid_pct=f["mid_pct"], feeder_pct=f["feeder_pct"], min_pu=f["min_pu"], max_pu=f["max_pu"], tap=f["max_tap"]))
    cable = dict(before=charging * len(baseline_paths()) * campus.D["feeder_runs"] * campus.D["feeder_km"],
                 after=charging * len(after) * R["feeder_runs"] * R["feeder_km"])
    return pd.DataFrame(rows), cable


# --- independent checks ------------------------------------------------------------------------------


def pandapower_net(short_circuit=False, sets_on=None):
    """The whole revised campus as a pandapower network with explicit transformers, cables and one board per path."""
    import pandapower as pp

    state, _ = outage_state()
    net = pp.create_empty_network(sn_mva=100.0, f_hz=60)
    kv = SITE["poi_kv"]
    poi = pp.create_bus(net, kv, name="POI")
    sk = SK_MAX if short_circuit else SK_MIN
    if short_circuit:
        pp.create_ext_grid(net, poi, s_sc_max_mva=SK_MAX, rx_max=1 / XR, s_sc_min_mva=SK_MIN, rx_min=1 / XR)
    else:
        source = pp.create_bus(net, kv, name="SOURCE")
        pp.create_ext_grid(net, source, vm_pu=1.02)
        z = 100 / sk / math.hypot(1, XR)
        pp.create_impedance(net, source, poi, rft_pu=z, xft_pu=z * XR, sn_mva=100.0)

    def trafo(hv, lv, kv_hv, kv_lv, mva, z, xr, ratio, name):
        pp.create_transformer_from_parameters(net, hv, lv, sn_mva=mva, vn_hv_kv=kv_hv / ratio, vn_lv_kv=kv_lv, vk_percent=100 * z,
                                              vkr_percent=100 * z / math.hypot(1, xr), pfe_kw=0, i0_percent=0, shift_degree=0, name=name,
                                              vector_group="Dyn", vk0_percent=100 * z, vkr0_percent=100 * z / math.hypot(1, xr))

    tap = 1.0 if short_circuit else R["downstream_tap"]
    bus = {}
    for s in SECTIONS:
        bus[s] = pp.create_bus(net, 34.5, name=f"MV35-{s}")
        trafo(poi, bus[s], kv, 34.5, R["main_mva"], R["main_z"], R["main_xr"], 1.0 if short_circuit else state["taps"][s], f"MAIN-{s}")
    tan = math.tan(math.acos(R["pf"]))
    lv = R["lv_max_load"] * R["lv_mva"] * R["pf"]
    for b in range(so.BLOCKS):
        for t in TRAINS:
            tag = f"BLK{b + 1}T{t + 1}"
            sw, mv, cab, sb = (pp.create_bus(net, v, name=f"{tag}-{n}") for v, n in ((34.5, "35"), (13.8, "13"), (13.8, "LV13"), (0.48, "480V")))
            bus[tag] = mv
            line = dict(c_nf_per_km=0, max_i_ka=1, endtemp_degree=20)
            pp.create_line_from_parameters(net, bus[FEEDS[b][t]], sw, R["feeder_km"], R["feeder_r"], R["feeder_x"], parallel=R["feeder_runs"], **line)
            trafo(sw, mv, 34.5, 13.8, R["mid_mva"], R["mid_z"], R["mid_xr"], tap, f"{tag}-MID")
            pp.create_line_from_parameters(net, mv, cab, R["mv_km"], R["mv_r"], R["mv_x"], **line)
            trafo(cab, sb, 13.8, 0.48, R["lv_mva"], R["lv_z"], R["lv_xr"], tap, f"{tag}-LV")
            if short_circuit:
                if sets_on != "minimum":
                    pp.create_motor(net, mv, pn_mech_mw=R["motor_mw"] * R["motor_eff"] if tag == "BLK1T1" else 1e-6, cos_phi=R["motor_pf"], cos_phi_n=R["motor_pf"],
                                    efficiency_n_percent=100 * R["motor_eff"], lrc_pu=1 / R["motor_xd2"], rx=1e-4, vn_kv=13.8)
            else:
                pp.create_load(net, mv, EVEN - lv, (EVEN - lv) * tan)
                pp.create_load(net, sb, lv, lv * tan)
    if sets_on not in (None, "minimum"):
        pp.create_gen(net, bus["BLK1T1"], p_mw=0, vn_kv=13.8, sn_mva=sets_on * OPT.set_mw / 0.8, xdss_pu=R["gen_xd2"], rdss_ohm=1e-6, cos_phi=0.8, pg_percent=0)
    return net


def check_pandapower():
    import pandapower as pp
    import pandapower.shortcircuit as sc

    state, _ = outage_state()
    net = pandapower_net()
    pp.runpp(net, algorithm="nr", tolerance_mva=1e-8, init="flat")
    name = net.bus.name.to_dict()
    vm = {name[i]: v for i, v in net.res_bus.vm_pu.items()}
    first = path(EVEN)["volts"]
    poi_p = net.res_trafo.loc[net.trafo.name.str.startswith("MAIN"), ["p_hv_mw", "q_hv_mvar"]].sum()
    rows = [("POI active power, MW", state["poi_mw"], poi_p.p_hv_mw), ("POI reactive power, Mvar", state["poi_mvar"], poi_p.q_hv_mvar),
            ("POI voltage, pu", state["poi_pu"], vm["POI"]), ("34.5 kV section A1, pu", R["section_v_pu"], vm["MV35-A1"]),
            ("34.5 kV switchgear, pu", first["34.5 kV switchgear"], vm["BLK1T1-35"]), ("13.8 kV bus, pu", first["13.8 kV"], vm["BLK1T1-13"]),
            ("480 V board, pu", first["480 V"], vm["BLK1T1-480V"])]
    flow = pd.DataFrame(rows, columns=["quantity", "python", "check"]).assign(tool="pandapower", difference_pct=lambda t: 100 * (t.check / t.python - 1))
    table, found = fault_table(), []
    get = lambda case, bus: float(table[(table.case == case) & (table.bus == bus)].ik3_ka.iloc[0])
    at = {"34.5 kV campus bus": "MV35-A1", "34.5 kV block switchgear": "BLK1T1-35", "13.8 kV block bus": "BLK1T1-13", "480 V switchboard": "BLK1T1-480V"}
    for case, label, sets in (("max", "maximum", None), ("min", "minimum", "minimum"), ("max", "closed transition, all sets with the utility", OPT.sets)):
        net = pandapower_net(True, sets)
        sc.calc_sc(net, case=case, ip=False, ith=False, lv_tol_percent=6 if case == "min" else 6)
        for bus, n in at.items():
            if sets == OPT.sets and bus != "13.8 kV block bus":
                continue
            i = net.bus.index[net.bus.name == n][0]
            found.append(dict(case=label, bus=bus, python_ka=get(label, bus), pandapower_ka=float(net.res_bus_sc.ikss_ka.at[i])))
    return flow, pd.DataFrame(found)


# --- RAW export and PSS/E ----------------------------------------------------------------------------


def write_raw(file, title, bus, load, gen, line, tr, own_base=False):
    """PSS/E version 30 RAW. Impedances in pu on 100 MVA, tap on winding 1.

    `own_base` writes the transformer rating as its base power. PSS/E derives the IEC 60909 correction factor from
    it. The full campus file keeps 100 MVA there, the form that ETAP has already imported in this project.
    """
    from ..crosscheck.etap_raw import main_tail

    num = {b[0]: i for i, b in enumerate(bus, 1)}
    text = ["0,   100.00          / PSS/E-30.1", title, "SYNTHETIC CONCEPTUAL MODEL"]
    text += [f"{num[n]:6d},'{n:<12}',{kv:9.4f},{k},     0.000,     0.000,   1,   1,{v:.5f},   0.0000,   1" for n, kv, k, v in bus]
    text.append("0 / END OF BUS DATA, BEGIN LOAD DATA")
    text += [f"{num[n]:6d},'1 ',1,   1,   1,{p:11.5f},{q:11.5f},     0.000,     0.000,     0.000,     0.000,   1" for n, p, q in load]
    text.append("0 / END OF LOAD DATA, BEGIN GENERATOR DATA")
    text += [f"{num[n]:6d},'1 ',   {p:.3f},     0.000,  9999.000, -9999.000,{v:.6f},     0,{mva:11.4f},   {r:.7f},   {x:.7f},   0.00000,   0.00000,1.00000,1,"
             "  100.0,  9999.000, -9999.000,   1,1.0000" for n, p, v, mva, r, x in gen]
    text.append("0 / END OF GENERATOR DATA, BEGIN BRANCH DATA")
    text += [f"{num[a]:6d},{num[b]:7d},'1 ',{z.real:11.7f},{z.imag:11.7f},   0.00000,{m:8.2f},{m:8.2f},{m:8.2f},  0.00000,  0.00000,  0.00000,  0.00000,1,   0.00,   1,1.0000"
             for a, b, z, m in line]
    text.append("0 / END OF BRANCH DATA, BEGIN TRANSFORMER DATA")
    for a, b, z, m, ratio in tr:
        text += [f"{num[a]:6d},{num[b]:6d},     0,'1 ',1,1,1,   0.00000,   0.00000,2,'            ',1,   1,1.0000", f"   {z.real:.7f},   {z.imag:.7f},   {m if own_base else 100:.2f}",
                 f"{1 / ratio:.7f},   0.000,   0.000,{m:9.2f},{m:9.2f},{m:9.2f}, 0,      0, 1.10000, 0.90000, 1.10000, 0.90000,  33, 0, 0.00000, 0.00000", "1.00000,   0.000"]
    file.write_text("\r\n".join(text + main_tail()) + "\r\n", newline="")
    return len(bus)


def export_campus(file, lumped=0, sk=SK_MIN):
    """Intact campus. The last `lumped` blocks become equal loads on the four sections (for the 50 bus limit of PSS/E Xplore)."""
    state, _ = outage_state()
    z = campus.impedances(sk, XR, R)
    rate = S3 * 34.5e-3 * R["feeder_runs"] * R["feeder_amp"] * R["feeder_derate"]
    v = state["poi_pu"]
    bus, load, line, tr = [("POI-500", SITE["poi_kv"], 3, v)], [], [], []
    tan = math.tan(math.acos(R["pf"]))
    for s in SECTIONS:
        bus.append((f"MV35-{s}", 34.5, 1, 1.0))
        tr.append(("POI-500", f"MV35-{s}", z["main"], R["main_mva"], state["taps"][s]))
        if lumped:
            power = 100 * lumped * path(EVEN, board=1e-9)["section_pu"]
            load.append((f"MV35-{s}", power.real, power.imag))
    lv = R["lv_max_load"] * R["lv_mva"] * R["pf"]
    for b in range(so.BLOCKS - lumped):
        for t in TRAINS:
            n = f"BLK{b + 1}T{t + 1}"
            bus += [(f"{n}-35", 34.5, 1, 1.0), (f"{n}-13", 13.8, 1, 1.0)]
            line.append((f"MV35-{FEEDS[b][t]}", f"{n}-35", z["feeder"], rate))
            tr.append((f"{n}-35", f"{n}-13", z["mid"], R["mid_mva"], R["downstream_tap"]))
            p = EVEN - (lv if (b, t) == (0, 0) else 0)
            load.append((f"{n}-13", p, p * tan))
    bus += [("BLK1T1-LV13", 13.8, 1, 1.0), ("BLK1T1-480V", 0.48, 1, 1.0)]
    line.append(("BLK1T1-13", "BLK1T1-LV13", z["mv"], S3 * 13.8e-3 * R["mv_amp"] * R["mv_derate"]))
    tr.append(("BLK1T1-LV13", "BLK1T1-480V", z["lv"], R["lv_mva"], R["downstream_tap"]))
    load.append(("BLK1T1-480V", lv, lv * tan))
    x = 1 / math.hypot(1, 1 / XR)
    return write_raw(file, "AI CAMPUS 300 MW, FOUR TRAINS PER BLOCK", bus, load, [("POI-500", state["poi_mw"], v, sk, x / XR, x)], line, tr)


def expected_reduced():
    """Python result for the same reduced file: one detailed board, the rest without boards."""
    loads = [(s, EVEN) for f in FEEDS for s in f]
    z = campus.impedances(SK_MIN, XR, R)
    s = dict.fromkeys(SECTIONS, 0j)
    for i, (section, mw) in enumerate(loads):
        s[section] += path(mw, board=None if i == 0 else 1e-9)["section_pu"]
    # The file fixes the taps and the connection voltage of the intact campus, so solve each main again.
    state, total, volts = outage_state()[0], 0j, {}
    for section, power in s.items():
        e, v = state["taps"][section] * state["poi_pu"], 1.02 + 0j
        for _ in range(200):
            v = e - z["main"] * np.conj(power / v)
        volts[section] = abs(v)
        total += power + z["main"] * abs(power / v) ** 2
    return dict(p=100 * total.real, q=100 * total.imag, volts=volts)


def export_fault(file, sk, motors, sets=0):
    """One path from the grid to a 480 V board at nominal taps, machines as in results/psse/campus_max.raw."""
    z = campus.impedances(sk, XR, R)
    machines = [("POI-500", 0.0, 1.0, sk, XR)]
    combined = 0.0
    if motors:
        combined += R["motor_mw"] / R["motor_pf"] / R["motor_xd2"]
    if sets:
        combined += sets * OPT.set_mw / 0.8 / R["gen_xd2"]
    if combined:
        machines.append(("BLK13", 0.0, 1.0, combined, 1e4))
    gen = [(n, p, v, mva, 1 / math.hypot(1, xr), xr / math.hypot(1, xr)) for n, p, v, mva, xr in machines]
    bus = [("POI-500", SITE["poi_kv"], 3, 1.0), ("CAMP35", 34.5, 1, 1.0), ("BLK35", 34.5, 1, 1.0), ("BLK13", 13.8, 2 if combined else 1, 1.0),
           ("LV13", 13.8, 1, 1.0), ("SWBD048", 0.48, 1, 1.0)]
    tr = [("POI-500", "CAMP35", z["main"], R["main_mva"], 1), ("BLK35", "BLK13", z["mid"], R["mid_mva"], 1), ("LV13", "SWBD048", z["lv"], R["lv_mva"], 1)]
    write_raw(file, "ONE TRAIN SHORT-CIRCUIT CHECK", bus, [], gen, [("CAMP35", "BLK35", z["feeder"], 30.0), ("BLK13", "LV13", z["mv"], 8.0)], tr, own_base=True)


PSSE = r'''
import csv, os, sys
from pathlib import Path
HOME = Path(r"C:\Program Files\PTI\PSSE36\36.7")
sys.path[:0] = [str(HOME / "PSSPY314"), str(HOME / "PSSBIN")]
os.environ["PATH"] = f"{HOME / 'PSSBIN'};{HOME / 'PSSPY314'};" + os.environ["PATH"]
for p in ("PSSBIN", "PSSPY314"): os.add_dll_directory(str(HOME / p))
import psspy, arrbox.iecs
out = Path(sys.argv[1]); os.chdir(sys.argv[2]); log = "psse.log"
assert psspy.psseinit(50) == 0
for f in (psspy.progress_output, psspy.report_output, psspy.alert_output, psspy.prompt_output): f(2, log, [0, 0])
rows = []
e = psspy.readrawversion(0, "30", str(out / "campus_revised_psse_v30.raw")); assert e == 0, e
psspy.fnsl([0, 0, 0, 0, 0, 1, 0, 0]); assert psspy.solved() == 0, psspy.sysmsm()
e, (n,) = psspy.abusint(-1, 2, ["NUMBER"]); e, (v,) = psspy.abusreal(-1, 2, ["PU"]); e, (names,) = psspy.abuschar(-1, 2, ["NAME"])
rows += [("load flow", names[i].strip(), v[i]) for i in range(len(n))]
e, s = psspy.gendat(1); rows += [("load flow", "POI MW", s.real), ("load flow", "POI MVAR", s.imag)]
for case, factor, machines in (("maximum", 0, 2), ("minimum", 1, 1), ("closed transition, all sets with the utility", 0, 2)):
    e = psspy.readrawversion(0, "30", f"fault_{case[:3]}.raw"); assert e == 0, e
    psspy.fnsl([0, 0, 0, 0, 0, 1, 0, 0]); psspy.short_circuit_units(1); psspy.short_circuit_coordinates(1)
    Path("case.iec").write_text("1 '1' 2\n" + ("4 '1' 2\n" if machines == 2 else "") + "0 /\n0 /\n0 /\n")
    r = arrbox.iecs.iecs_currents(0, 1, flt3ph=1, rptop=-1, rptlvl=0, cfactor=factor, iecfile="case.iec")
    rows += [(case, str(b), abs(r.flt3ph[i]["ia1"]) / 1000) for i, b in enumerate(r.fltbus)]
with open("psse_out.csv", "w", newline="") as f: csv.writer(f).writerows(rows)
'''


LUMPED = 3  # PSS/E Xplore holds 50 buses and 20 two-winding transformers


def run_psse(work):
    """PSS/E 36.7 load flow of three detailed blocks and IEC 60909 faults of one train. Saves the answers to check_psse.csv."""
    work.mkdir(parents=True, exist_ok=True)
    export_fault(work / "fault_max.raw", SK_MAX, True)
    export_fault(work / "fault_min.raw", SK_MIN, False)
    export_fault(work / "fault_clo.raw", SK_MAX, True, OPT.sets)
    script = work / "run_psse_revised.py"
    script.write_text(PSSE, encoding="utf-8")
    done = subprocess.run(["py", "-3.14", str(script), str(OUT), str(work)], capture_output=True, text=True, timeout=240)
    if done.returncode:
        raise RuntimeError("PSS/E check failed: " + done.stdout[-1500:] + done.stderr[-1500:])
    with open(work / "psse_out.csv", newline="") as f:
        rows = [(a, b, float(c)) for a, b, c in csv.reader(f)]
    pd.DataFrame(rows, columns=["case", "quantity", "value"]).to_csv(OUT / "check_psse.csv", index=False, lineterminator="\n")


def check_psse():
    """Saved PSS/E answers next to the present Python results. `campus_revised psse` renews them on a computer with PSS/E."""
    d = pd.read_csv(OUT / "check_psse.csv", dtype={"quantity": str})
    found = {(a, b): c for a, b, c in d.itertuples(index=False)}
    want, first = expected_reduced(), path(EVEN)["volts"]
    ratio = want["volts"]["A1"] / R["section_v_pu"]
    rows = [("POI active power, MW", want["p"], found["load flow", "POI MW"]), ("POI reactive power, Mvar", want["q"], found["load flow", "POI MVAR"]),
            ("34.5 kV section A1, pu", want["volts"]["A1"], found["load flow", "MV35-A1"]),
            ("13.8 kV bus, pu", first["13.8 kV"] * ratio, found["load flow", "BLK1T1-13"]), ("480 V board, pu", first["480 V"] * ratio, found["load flow", "BLK1T1-480V"])]
    flow = pd.DataFrame(rows, columns=["quantity", "python", "check"]).assign(tool="PSS/E, three blocks lumped", difference_pct=lambda t: 100 * (t.check / t.python - 1))
    bus = {"34.5 kV campus bus": "2", "34.5 kV block switchgear": "3", "13.8 kV block bus": "4", "480 V switchboard": "6"}
    return flow, {(case, b): found[case, n] for case in ("maximum", "minimum", "closed transition, all sets with the utility") for b, n in bus.items()}


# --- before and after --------------------------------------------------------------------------------


def before_after(flows, table, faults, coord, ext, arc, harmonic):
    base = RESULTS / "campus"
    old = {n: pd.read_csv(base / f"{n}.csv") for n in ("transformer_outages", "path_outages", "faults", "coordination", "arc_flash", "harmonics")}
    mains = old["transformer_outages"].query("layout == 'cross-fed, coordinated'")
    normal, one = mains[mains.main_out == "none"].iloc[0], mains[mains.main_out != "none"]
    row = lambda method, layout: flows[(flows.layout == layout) & flows.method.str.startswith(method)].iloc[0]
    now, main, train = table[table.kind == "none"].iloc[0], table[table.kind == "main"], table[table.kind == "train"]
    fault = lambda t, case, bus: float(t[(t.case == case) & (t.bus == bus)].ik3_ka.iloc[0])
    rows = [("Campus intake at the connection point, MW", normal.poi_mw, now.poi_mw), ("Campus reactive intake, Mvar", row("baseline", "before").q_mvar, now.poi_mvar),
            ("Connection point voltage, pu", normal.poi_pu, now.poi_pu), ("Main transformer, normal, %", normal.main_pct, now.main_pct),
            ("Main transformer, one main out, %", one.main_pct.max(), main.main_pct.max()),
            ("34.5/13.8 kV transformer, normal, %", normal.mid_pct, now.mid_pct), ("34.5/13.8 kV transformer, one path out, %", old["path_outages"].mid_pct.max(), train.mid_pct.max()),
            ("34.5 kV cable, normal, %", normal.feeder_pct, now.feeder_pct), ("34.5 kV cable, one path out, %", old["path_outages"].feeder_pct.max(), train.feeder_pct.max()),
            ("Lowest voltage, one outage, pu", min(one.min_pu.min(), old["path_outages"].min_pu.min()), min(main.min_pu.min(), train.min_pu.min())),
            ("Highest voltage, one outage, pu", max(one.max_pu.max(), old["path_outages"].max_pu.max()), max(main.max_pu.max(), train.max_pu.max()))]
    for case in ("maximum", "minimum"):
        for bus in ("34.5 kV campus bus", "34.5 kV block switchgear", "13.8 kV block bus", "480 V switchboard"):
            rows.append((f"Three-phase fault, {case}, {bus}, kA", fault(old["faults"], case, bus), fault(faults, case, bus)))
    present, revised = so.duty(so.PRESENT), so.duty(OPT)
    rows += [("13.8 kV fault, all sets of a train with the utility, kA", present["closed_transition_ka"], revised["closed_transition_ka"]),
             ("13.8 kV main relay pickup, A", old["coordination"].pickup_a[2], coord.pickup_a[2]), ("34.5 kV feeder relay pickup, A", old["coordination"].pickup_a[3], coord.pickup_a[3]),
             ("Smallest grading margin, s", old["coordination"].margin_s.min(), coord.margin_s.min()),
             ("Minimum fault over pickup, utility", SITE["protection"]["min_fault_multiple_utility"], ext["min_fault_multiple_utility"]),
             ("Minimum fault over pickup, half the sets", SITE["protection"]["min_fault_multiple_standby"], ext["min_fault_multiple_standby"]),
             ("34.5 kV cable short-circuit use, %", SITE["protection"]["cable_35kv_withstand_pct"], ext["cable_35kv_withstand_pct"]),
             ("15 kV cable short-circuit use, %", SITE["protection"]["cable_15kv_withstand_pct"], ext["cable_15kv_withstand_pct"])]
    for bus, how in (("480 V switchboard", "main short-time trip"), ("480 V switchboard", "zone interlock or arc-flash relay"),
                     ("13.8 kV block bus", "main 51 trip"), ("13.8 kV block bus", "bus differential or arc-flash relay")):
        pick = lambda t: t[(t.bus == bus) & (t.clearing == how)].e_cal.max()
        rows.append((f"Incident energy, {bus}, {how}, cal/cm2", pick(old["arc_flash"]), pick(arc)))
    pick = lambda t, c: t[t.option.str.startswith("15 Mvar detuned") & (t.spectrum == "active front end")][c].iloc[0]
    rows += [("THD at 34.5 kV, detuned banks, active front end, %", pick(old["harmonics"], "thd_34kv_pct"), pick(harmonic, "thd_34kv_pct")),
             ("TDD at the connection point, same case, %", pick(old["harmonics"], "tdd_hv_pct"), pick(harmonic, "tdd_hv_pct"))]
    return pd.DataFrame(rows, columns=["quantity", "before", "after"]).assign(change=lambda t: t.after - t.before)


# --- single-line diagram -----------------------------------------------------------------------------


def draw_sld():
    import matplotlib.pyplot as plt

    navy, ink, grey = so.NAVY, so.INK, so.GREY
    with plt.rc_context({**so.STYLE, "font.size": 8.5}):
        fig, ax = plt.subplots(figsize=(6.3, 7.3))
        fig.subplots_adjust(0, 0, 1, 1)
        ax.set_xlim(0, 126)
        ax.set_ylim(0, 146)
        ax.axis("off")
        wire = lambda x, y, c=ink, lw=0.9, ls="-": ax.plot(x, y, color=c, lw=lw, ls=ls, solid_capstyle="butt", zorder=2)
        text = lambda x, y, s, ha="left", va="center", **k: ax.text(x, y, s, ha=ha, va=va, **{"fontsize": 8.5, **k})

        def breaker(x, y):
            ax.add_patch(plt.Rectangle((x - 1, y - 1), 2, 2, facecolor="white", edgecolor=ink, lw=0.8, zorder=4))

        def trafo(x, y, r=1.9):
            for dy in (0.62 * r, -0.62 * r):
                ax.add_patch(plt.Circle((x, y + dy), r, facecolor="none", edgecolor=ink, lw=0.9, zorder=4))

        xs = (30, 55, 80, 105)
        wire((22, 113), (138, 138), ink, 2.6)
        text(3, 138, "500 kV")
        for x, n in ((48, 1), (88, 2)):
            wire((x, x), (138, 144))
            breaker(x, 141)
            text(x + 2.5, 143, f"feed {n}")
        for x, s in zip(xs, SECTIONS):
            wire((x, x), (138, 129.6))
            breaker(x, 134.6)
            trafo(x, 126.5)
            wire((x, x), (123.4, 117))
            breaker(x, 120)
            wire((x - 9, x + 9), (117, 117), navy, 2.6)
            text(x + 3, 127, "120 MVA")
            text(x - 9, 119.2, s, ha="left", fontweight="bold")
            for k in range(5):  # feeders to the other blocks
                xx = x + 1.8 + 1.7 * k
                wire((xx, xx), (117, 113.4), grey, 0.7)
            wire((x - 5, x - 5), (117, 108), ink)
            breaker(x - 5, 113.6)
        text(3, 117, "34.5 kV")
        text(3, 113, "four sections,\nties open", va="top", fontsize=8)
        text(102.5, 110.9, "to blocks 2 to 6", fontsize=8)
        # block 1
        ax.add_patch(plt.Rectangle((19, 1.5), 105.5, 106.5, facecolor="none", edgecolor=grey, lw=0.8, ls=(0, (4, 2))))
        text(122.5, 105.6, "block 1 of 6", ha="right", fontweight="bold")
        for i, x in enumerate(xs):
            c = x - 5
            wire((c, c), (108, 98.1))
            text(c + 1.8, 101.4, "1.2 km", fontsize=8)
            trafo(c, 95)
            text(c + 3, 95, "30 MVA")
            wire((c, c), (91.9, 82))
            breaker(c, 86.5)
            wire((c - 4, c + 17), (82, 82), navy, 2.6)
            text(c + 2.2, 88.6, f"train {i + 1}", fontweight="bold")
            wire((c + 6, c + 6), (82, 75.5))
            breaker(c + 6, 78.4)
            ax.add_patch(plt.Polygon([(c + 5.2, 75.5), (c + 6.8, 75.5), (c + 6, 73.6)], color=ink, zorder=4))
            text(c + 1.2, 71.6, "cooling", fontsize=8)
            g = c + 14
            wire((g, g), (82, 72.7))
            breaker(g, 78.4)
            ax.add_patch(plt.Circle((g, 70), 2.7, facecolor="white", edgecolor=ink, lw=0.9, zorder=4))
            text(g, 69.9, "G", ha="center", fontsize=8.5, zorder=5)
            text(g, 64.8, "10 x 3 MW", ha="center", fontsize=8)
            wire((c, c), (82, 60.1))
            breaker(c, 78.4)
            trafo(c, 57)
            text(c + 2.7, 57, "10 x\n3 MVA", fontsize=8)
            wire((c, c), (53.9, 47))
            breaker(c, 50.5)
            wire((c - 4, c + 17), (47, 47), navy, 2.0)
            # UPS below the board
            wire((c, c), (47, 41.6))
            ax.add_patch(plt.Rectangle((c - 3.4, 37.4), 6.8, 4.2, facecolor="white", edgecolor=ink, lw=0.8, zorder=4))
            text(c, 39.4, "UPS", ha="center", fontsize=8, zorder=5)
        text(3, 82, "13.8 kV")
        text(3, 47, "480 V")
        text(3, 39.5, "UPS, two\nper board", fontsize=8)
        # rack cell
        rails = {t: 34.5 - 2.6 * t for t in range(4)}
        for t, x in enumerate(xs):
            wire((x - 5, x - 5), (37.4, rails[t]))
            wire((x - 5, 121), (rails[t], rails[t]), ink, 0.8) if t == 0 else wire((23, 121), (rails[t], rails[t]), ink, 0.8)
            ax.plot(x - 5, rails[t], "o", ms=3, color=ink, zorder=5)
            text(122, rails[t], str(t + 1), fontsize=8)
        for g, (x, (first, others)) in enumerate(zip(xs, so.wiring(OPT.trains, OPT.inputs))):
            c = x + 1
            a, b1, b2 = c - 5, c + 1, c + 5
            for xx, t in ((a, first), (b1, others[0]), (b2, others[1])):
                bottom = 12.5 if xx == a else 20.6
                wire((xx, xx), (rails[t], bottom), grey, 0.8)
                ax.plot(xx, rails[t], "o", ms=2.6, color=navy, zorder=5)
            ax.add_patch(plt.Rectangle((c - 0.6, 16.6), 7.2, 4.0, facecolor="white", edgecolor=ink, lw=0.8, zorder=4))
            text(c + 3, 18.5, "STS", ha="center", fontsize=8, zorder=5)
            wire((c + 3, c + 3), (16.6, 12.5))
            ax.add_patch(plt.Rectangle((c - 7, 6.9), 14, 5.6, facecolor=so.LIGHT, edgecolor=ink, lw=0.8, zorder=4))
            text(c, 9.6, "1.0 MW IT", ha="center", fontsize=8, zorder=5)
        text(3, 30.6, "one cell\nof ten", fontsize=8)
        text(3, 18.5, "transfer\nswitch", fontsize=8)
        text(3, 9.6, "racks,\ntwo cords", fontsize=8)
        text(71.5, 4.2, "each rack group reaches three of the four trains", ha="center", fontsize=8)
        so.save(fig, "sld_revised")


# --- run ---------------------------------------------------------------------------------------------


def main(psse=False):
    import tempfile
    from pathlib import Path

    import matplotlib

    matplotlib.use("Agg")
    chosen = json.loads((OUT / "summary.json").read_text())["chosen"]
    if chosen != OPT.key:
        raise RuntimeError(f"standby_options chose {chosen}, this stage describes {OPT.key}")
    write = lambda t, n: t.to_csv(OUT / f"{n}.csv", index=False, float_format="%.6g", lineterminator="\n")
    table = outages()
    flows, charging = intake()
    faults = fault_table()
    coord, ext = campus.coordination(faults, R)
    arc = campus.arc_table(faults, coord, ext)
    harmonic, local = harmonic_table(), block_harmonics()
    compare = before_after(flows, table, faults, coord, ext, arc, harmonic)
    buses = export_campus(OUT / "campus_revised_v30.raw")
    flow_check, fault_check = check_pandapower()
    export_campus(OUT / "campus_revised_psse_v30.raw", LUMPED)
    if psse:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            run_psse(Path(work))
    flow, ka = check_psse()
    flow_check = pd.concat([flow_check, flow], ignore_index=True)
    fault_check["psse_ka"] = [ka.get((c, b)) for c, b in zip(fault_check.case, fault_check.bus)]
    for name, t in (("revised_outages", table), ("revised_intake", flows), ("revised_faults", faults), ("revised_coordination", coord), ("revised_arc_flash", arc),
                    ("revised_harmonics", harmonic), ("revised_block_harmonics", local), ("before_after", compare), ("check_load_flow", flow_check), ("check_faults", fault_check)):
        write(t, name)
    worst = table.groupby("kind", sort=False).agg(cases=("out", "size"), main_pct=("main_pct", "max"), mid_pct=("mid_pct", "max"), feeder_pct=("feeder_pct", "max"),
                                                  min_pu=("min_pu", "min"), max_pu=("max_pu", "max"), coordinated=("transfer", lambda x: int((x == "coordinated").sum())),
                                                  blocks_on_generators=("blocks_on_generators", "max"), failed=("status", lambda x: int((x != "pass").sum()))).reset_index()
    write(worst, "revised_outage_summary")
    summary = dict(layout=OPT.key, design=dict(R), routing={f"block {b + 1}": list(f) for b, f in enumerate(FEEDS)}, sk_max=SK_MAX, sk_min=SK_MIN, xr=XR,
                   intake=flows.to_dict("records"), cable_charging_mvar_not_in_load_flow=charging, lv_transformer_losses=dict(before=electrical_losses(False), after=electrical_losses(True)),
                   states=len(table), protection=ext, raw_buses=buses,
                   largest_load_flow_difference_pct=float(flow_check.difference_pct.abs().max()))
    (OUT / "summary_electrical.json").write_text(json.dumps(so.tidy(summary), indent=1) + "\n", encoding="utf-8", newline="\n")
    draw_sld()
    return dict(compare=compare, worst=worst, intake=flows, flow_check=flow_check, fault_check=fault_check, faults=faults, coordination=coord, arc=arc, harmonics=harmonic, block=local, charging=charging)


if __name__ == "__main__":
    import time

    begin = time.time()
    pd.set_option("display.width", 230, "display.max_columns", 40, "display.max_rows", 100)
    for key, value in main("psse" in sys.argv).items():
        print("\n##", key)
        print(value.round(4).to_string() if hasattr(value, "to_string") else value)
    print(f"{time.time() - begin:.0f} s")
