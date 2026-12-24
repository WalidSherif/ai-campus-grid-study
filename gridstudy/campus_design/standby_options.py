"""Alternatives to the three-train standby layout of standby.py, tested on the same outages.

standby.py leaves six pairs of outages unserved when they coincide with a loss of
the utility. This stage finds the mechanism of each failure, tests alternative
layouts on the same 42 + 28 categories with every physical placement, and selects
one layout against criteria that are written down before anything is ranked.

Two rules are always reported side by side:

  conservative  the rule of standby.py. A lost LV transformer removes its whole
                train and all trains in use carry equal shares.
  detailed      every LV board, rack cord, static transfer switch and generator
                set is explicit. A lost LV transformer removes one board only.

The detailed rule explains failures. It is never used to pass a layout.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass, replace
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from . import campus, standby
from .campus_routes import SECTIONS
from .standby import BUS, FEED, LOSS, LV, MAIN, PAIR, PATH, SECTION, SET
from ..core.assumptions import ECON
from ..core.grid import RESULTS, ROOT

OUT = RESULTS / "standby_options"
FIG = ROOT / "docs" / "report" / "latex" / "figures"
LETTERS = "ABCDEF"
KINDS = (FEED, MAIN, PATH, BUS, LV, SET, SECTION)
EXTRA = "maintenance pair during utility loss"
BLOCKS = 6
TIE, RESERVE = "T", "R"
EPS = 1e-6
MAINS = (*SECTIONS, "C1")  # C1 exists only in the option with a fifth main transformer


@dataclass(frozen=True)
class Option:
    """One block layout. `sets` and `boards` are counts per train."""

    key: str
    label: str
    trains: int
    sets: int
    boards: int
    mid_mva: float
    runs: int  # 34.5 kV cable runs in each path
    set_mw: float = 3.0
    sections: int = 1  # generator switchgear sections in each train
    tie: bool = False  # normally open generator transfer bus shared by the trains
    reserve: int = 0  # sets of one campus reserve plant shared by the six blocks
    inputs: int = 3  # number of trains that reach each rack group
    mains: int = 4  # campus main transformers


@dataclass(frozen=True)
class Setting:
    """Operating assumptions. The defaults repeat campus.D and standby.Design."""

    demand: float = 50.0
    derate: float = 0.9
    step: float = 0.25  # share of derated online capacity picked up per interval
    isolation_s: float = 10.0
    interval_s: float = 10.0
    shared_s: float = 30.0  # ASSUMED extra time to isolate, close and synchronize a shared tie
    battery: float = 1.0  # remaining battery energy, pu of new
    shared_ok: bool = True  # False: the normally open tie or reserve path fails to close
    failed_starts: int = 0  # sets that fail to start in every train


BASE = Setting()
PRESENT = Option("3x11", "Three trains, 11 sets each (present)", 3, 11, 19, 60, 2)
OPTIONS = (
    PRESENT,
    Option("3x19", "Three trains, 19 sets each", 3, 19, 19, 60, 2),
    Option("3x20", "Three trains, 20 sets each", 3, 20, 19, 60, 2),
    Option("3x15L", "Three trains, 15 sets of 4 MW each", 3, 15, 19, 60, 2, set_mw=4.0),
    Option("3x11+R", "Three trains of 11 and a shared campus reserve of 9", 3, 11, 19, 60, 2, reserve=9),
    Option("3x10+T", "Three trains of 10, split switchgear and transfer bus", 3, 10, 19, 60, 2, sections=2, tie=True),
    Option("4x7+T", "Four trains of 7, split switchgear and transfer bus", 4, 7, 10, 30, 1, sections=2, tie=True),
    Option("4x10-2", "Four trains of 10, racks on two trains only", 4, 10, 10, 30, 1, inputs=2),
    Option("4x10", "Four trains, 10 sets each", 4, 10, 10, 30, 1),
    Option("4x11", "Four trains, 11 sets each", 4, 11, 10, 30, 1),
    Option("4x8L", "Four trains, 8 sets of 4 MW each", 4, 8, 10, 30, 1, set_mw=4.0),
    Option("5x7", "Five trains, 7 sets each", 5, 7, 7, 20, 1),
    Option("5x7+M", "Five trains of 7 and a fifth main transformer", 5, 7, 7, 20, 1, mains=5),
    Option("6x5", "Six trains, 5 sets each", 6, 5, 5, 15, 1),
)
OPTION = {o.key: o for o in OPTIONS}

# Selection criteria, fixed before ranking. Every option must pass all seven. The passing option with
# the lowest annual cost is chosen, so capacity above the criteria earns nothing.
CRITERIA = {
    "coverage": "No unserved load in any placement of the 70 categories under the conservative rule.",
    "sustained duty": "The worst surviving sets carry 50 MW at 85 % of nameplate, the average output the "
    "reference data sheet permits over 24 hours.",
    "bridging": "Pickup ends within the autonomy of a battery aged to 80 %, and cooling and auxiliaries "
    "are back within 60 s.",
    "ratings": "Transformers, feeders and the 13.8 kV bus stay within 100 % and 3000 A, and the fault "
    "duty with all sets of a train paralleled to the utility stays within the 40 kA class.",
    "rack supply": "Every rack group keeps a live source for each pair of lost trains, with at most two "
    "cords and one static transfer switch.",
    "independent routes": "With the four campus main transformers, one main outage removes at most one "
    "train of a block.",
    "no shared transfer": "All 70 categories also pass when a normally open tie or reserve path shared "
    "between trains or blocks fails to close.",
}
SUSTAINED = 0.85
AGED, COOLING_S = 0.80, 60.0
BUS_A, BREAKER_KA = 3000.0, 40.0

REFERENCES = {
    "mtu": "Rolls-Royce Solutions, mtu 20V4000 DS3000 diesel generator set data sheet, 3,000 kWe, 60 Hz, standby, "
    "480 to 13,800 V. https://www.globalpwr.com/wp-content/uploads/cut-sheets/gps-mtu-3000-kw-spec-sheet.pdf",
    "reopt": "National Renewable Energy Laboratory, REopt.jl, Generator default inputs (src/core/generator.jl), "
    "accessed 24 December 2026. https://github.com/NREL/REopt.jl",
    "bofa": "BofA Global Research, Who Makes the Data Center, 9 September 2024, Exhibit 3. "
    "https://d28lcup14p4e72.cloudfront.net/273862/8991641/BofA%20-%20Who%20Makes%20the%20Data%20Center.pdf",
    "irecruit": "iRecruit, Backup Generator Cost per MW for Data Centers: 2026 Pricing, 19 December 2026. "
    "https://www.irecruit.co/insights/backup-generator-cost-per-mw-data-centers-2026-pricing",
    "nrel": "J. Marqusee, S. Ericson and D. Jenket, Emergency Diesel Generator Reliability and Installation Energy "
    "Security, NREL/TP-5C00-76553, 2020, Tables 3 and 4. https://docs.nlr.gov/docs/fy20osti/76553.pdf",
    "iem": "Industrial Electric Mfg., Metal-Clad Medium Voltage Switchgear product sheet, 2025. "
    "https://www.iemfg.com/system/uploads/fae/file/asset/70/IEM-ProductSheet-MV-MetalCladSwitchgear-20250402.pdf",
    "cat": "Caterpillar, C175-20 (60 Hz) diesel generator set, 3,150 to 4,000 ekW. "
    "https://www.cat.com/en_US/products/new/power-systems/electric-power/diesel-generator-sets/1000028913.html",
}

# Unit costs in USD: low, middle, high, basis. "ASSUMED" means that no published figure was found.
UNIT = {
    "generator, USD/kW": (600, 650, 2140, "low: bofa; middle: reopt default; high: one public bid with switchgear, irecruit"),
    "UPS and battery, USD/kW of module": (400, 600, 800, "high: bofa figure applied to module rating; low: the same figure "
                                          "taken as covering two modules per MW; middle: ASSUMED midpoint"),
    "LV transformer and 480 V board, each": (0.35e6, 0.60e6, 1.00e6, "ASSUMED"),
    "static transfer switch, fixed": (0.02e6, 0.03e6, 0.05e6, "ASSUMED"),
    "static transfer switch, USD/MW": (0.05e6, 0.08e6, 0.13e6, "ASSUMED"),
    "34.5/13.8 kV transformer, USD/MVA": (14e3, 30e3, 45e3, "low: value used in the planning study; middle and high: ASSUMED"),
    "13.8 kV breaker cubicle, each": (0.08e6, 0.15e6, 0.25e6, "ASSUMED"),
    "campus main transformer, USD/MVA": (14e3, 30e3, 45e3, "low: value used in the planning study; middle and high: ASSUMED"),
    "500 kV bay for an added main, each": (3e6, 6e6, 10e6, "ASSUMED"),
    "34.5 kV breaker position, each": (0.15e6, 0.25e6, 0.40e6, "ASSUMED"),
    "34.5 kV cable, USD/km of run": (0.4e6, 0.7e6, 1.2e6, "ASSUMED"),
    "first fuel fill, USD/gal": (3.75, 3.75, 3.75, "reopt default"),
}
UPKEEP = {
    "generator, USD/kW-year": (10, 20, 35, "middle: reopt default; low and high: ASSUMED"),
    "UPS, share of capital per year": (0.02, 0.03, 0.05, "ASSUMED"),
    "other electrical, share of capital per year": (0.005, 0.01, 0.02, "ASSUMED"),
}
LIFE = 20  # years, ASSUMED
FUEL_HOURS = 24.0  # ASSUMED design duration without delivery
FUEL = ((0.50, 109.0), (0.75, 157.0), (1.00, 207.0))  # load share, gal/h for a 3 MW set (mtu)
START_KVA = 5868.0  # kVA per set for a 30 % voltage dip at 13.8 kV (mtu)
FAIL_START = {"well maintained": 0.0013, "nuclear plant": 0.0066, "poorly maintained": 0.0165}  # nrel, Table 4
AREA = {"generator set": 110.0, "34.5/13.8 kV transformer": 150.0, "LV board with UPS": 60.0}  # m2, ASSUMED
STS_MW = 3.0  # largest practical 480 V static transfer switch, ASSUMED


# --- layout ------------------------------------------------------------------------------------------


def feeds(opt):
    """Main section of every train, for each of the six blocks."""
    if opt.trains == 3:
        return standby.FEEDS
    if opt.mains == opt.trains:
        return (MAINS[: opt.trains],) * BLOCKS
    spare = opt.trains - 4
    return tuple((*SECTIONS, *(SECTIONS[(b + j) % 4] for j in range(spare))) for b in range(BLOCKS))


def components(opt):
    """Physical units by outage kind. The first character names the train, the tie or the reserve."""
    trains = LETTERS[: opt.trains]
    units = {FEED: ["F1", "F2"], MAIN: [f"M{i + 1}" for i in range(opt.mains)]}
    for kind, n in ((PATH, 1), (BUS, 1), (LV, opt.boards), (SET, opt.sets), (SECTION, opt.sections)):
        units[kind] = [f"{t}{i + 1}" for t in trains for i in range(n)]
    if opt.tie:
        units[BUS].append(TIE)
    if opt.reserve:
        units[BUS].append(TIE)
        units[SET] += [f"{RESERVE}{i + 1}" for i in range(opt.reserve)]
        units[SECTION].append(f"{RESERVE}1")
    return units


@lru_cache(maxsize=None)
def limits(opt):
    """Series limits of one train, as equivalent block MW at the declared load mix."""
    d = campus.D
    k = campus.sizing(d)[1]
    lv = opt.boards * d["lv_mva"] * d["lv_max_load"] * d["pf"]
    ups = opt.boards * 2 * d["ups_mva"] * d["ups_load_limit"] * d["pf"]
    feeder = math.sqrt(3) * 34.5 * opt.runs * d["feeder_amp"] * d["feeder_derate"] * d["pf"] / 1000
    train = min(opt.mid_mva * d["pf"], lv * d["block_mw"] / k["ups_in"], ups * d["block_mw"] / k["it"])
    return dict(lv_mw=lv, ups_mw=ups, feeder_mw=feeder, train_mw=train, it=k["it"], critical=k["ups_in"], other=k["other"],
                board_mw=lv / opt.boards, autonomy_s=60 * d["ups_autonomy_min"])


def section_of(opt, number):
    return (number - 1) // math.ceil(opt.sets / opt.sections)


@lru_cache(maxsize=None)
def _available(opt, sections_lost, sets_lost, failed_starts):
    """Sets that can run in one train."""
    left = [0] * opt.sections
    for i in range(1, opt.sets + 1):
        if section_of(opt, i) not in sections_lost and i not in sets_lost:
            left[section_of(opt, i)] += 1
    return max(0, sum(left) - failed_starts)


def condition(opt, out, blackout, setting=BASE):
    """Reduce a list of failed components to the facts that both rules need."""
    lost = {kind: [i for k, i in out if k == kind] for kind in KINDS}
    trains = LETTERS[: opt.trains]
    bus = frozenset(i[0] for i in lost[BUS] if i != TIE)
    boards = frozenset((i[0], int(i[1:]) - 1) for i in lost[LV])
    sets = {t: [] for t in trains + RESERVE}
    for i in lost[SET]:
        sets[i[0]].append(int(i[1:]))
    sections = {t: [] for t in trains + RESERVE}
    for i in lost[SECTION]:
        sections[i[0]].append(int(i[1:]) - 1)
    available = tuple(_available(opt, tuple(sections[t]), tuple(sets[t]), setting.failed_starts) for t in trains)
    shared = setting.shared_ok and TIE not in lost[BUS]
    spare = max(0, opt.reserve - len(sets[RESERVE])) if shared and not sections[RESERVE] else 0
    return dict(
        bus=bus,
        boards=boards,
        path=frozenset(i[0] for i in lost[PATH]),
        mains=frozenset(MAINS[int(i[1:]) - 1] for i in lost[MAIN]),
        utility=not blackout and len(lost[FEED]) < 2,
        available=available,
        tie=opt.tie and shared,
        spare=spare,
    )


@lru_cache(maxsize=None)
def utility_limit(opt, live, mains_lost):
    """Firm utility MW of the worst block position: the cut test of standby.py for any number of trains."""
    table = feeds(opt)
    lim = limits(opt)
    main_mw = campus.D["main_mva"] * campus.D["pf"]
    path_mw = min(lim["feeder_mw"], lim["train_mw"])
    sections = tuple(s for s in MAINS[: opt.mains] if s not in mains_lost)
    trains = LETTERS[: opt.trains]
    best = None
    for affected in range(BLOCKS):
        routes = [
            [s for t, s in zip(trains, f) if s in sections and (b != affected or t in live)] for b, f in enumerate(table)
        ]
        capacity = math.inf
        for size in range(len(sections) + 1):
            for subset in itertools.combinations(sections, size):
                outside = sorted(sum(s not in subset for s in r) for r in routes)
                cut = size * main_mw
                for n, count in enumerate(outside, 1):
                    cut += count * path_mw
                    capacity = min(capacity, cut / n)
        reached = tuple(t for t, s in zip(trains, table[affected]) if t in live and s in sections)
        if best is None or (capacity, len(reached)) < (best[0], len(best[1])):
            best = capacity, reached
    return best


def unreached(opt, used):
    """Share of the rack groups without any input on the trains in use."""
    dead = opt.trains - used
    return math.comb(dead, opt.inputs) / math.comb(opt.trains, opt.inputs)


# --- conservative rule -------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _equal_share(opt, setting, candidates, spare, pool):
    """Best equal-share generator dispatch: (served MW, trains used, sets used, shared path used)."""
    lim = limits(opt)
    set_mw = opt.set_mw * setting.derate
    best = (0.0, 0, 0, False)
    ordered = sorted((n for n in candidates if n > 0 or spare), reverse=True)
    for used in range(1, len(ordered) + 1):
        group = ordered[:used]
        for shared in (False, True) if spare else (False,):
            level = group[-1]
            if shared:
                while sum(max(0, level + 1 - n) for n in group) <= spare:
                    level += 1
            served = min(used * level * set_mw, used * lim["train_mw"], setting.demand * (1 - unreached(opt, used)))
            if served > best[0] + EPS or (served > best[0] - EPS and used * level > best[2] and not shared):
                best = (served, used, used * level, shared)
    if pool:
        used = len(candidates)
        served = min(pool * set_mw, used * lim["train_mw"], setting.demand * (1 - unreached(opt, used))) if used else 0.0
        if served > best[0] + EPS:
            best = (served, used, pool, True)
    return best


def conservative(opt, out, blackout, setting=BASE):
    """Rule of standby.py for any layout: a lost LV transformer removes its train, equal shares elsewhere."""
    c = condition(opt, out, blackout, setting)
    trains = LETTERS[: opt.trains]
    dead = c["bus"] | {t for t, _ in c["boards"]}
    live = tuple(t for t in trains if t not in dead)
    if c["utility"]:
        capacity, reached = utility_limit(opt, tuple(t for t in live if t not in c["path"]), c["mains"])
        if capacity * (1 - unreached(opt, len(reached))) >= setting.demand - EPS and reached:
            moved = len(reached) < opt.trains
            return dict(supplied=True, source="utility", served_mw=setting.demand, capacity_mw=capacity, trains=len(reached),
                        sets=0, shared=False, transfer_s=setting.isolation_s if moved else 0.0)
    count = dict(zip(trains, c["available"]))
    pool = sum(c["available"]) if c["tie"] else 0
    served, used, sets, shared = _equal_share(opt, setting, tuple(count[t] for t in live), c["spare"], pool)
    capacity = min(sets * opt.set_mw * setting.derate, used * limits(opt)["train_mw"])
    return dict(source="generators" if served >= setting.demand - EPS else "none", served_mw=served, capacity_mw=capacity,
                trains=used, sets=sets, shared=shared, **_timing(opt, setting, served, sets, shared))


def _timing(opt, setting, served, sets, shared):
    """Pickup time with the step allowance, compared with the battery autonomy."""
    step = sets * opt.set_mw * setting.derate * setting.step
    if served < setting.demand - EPS or step <= 0:
        return dict(supplied=False, transfer_s=None)
    seconds = setting.isolation_s + setting.shared_s * shared + math.ceil(setting.demand / step - 1e-9) * setting.interval_s
    return dict(supplied=seconds <= limits(opt)["autonomy_s"] * setting.battery, transfer_s=seconds)


# --- detailed rule -----------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def wiring(trains, inputs):
    """Rack groups of one cell. Cord 1 has a fixed train; cord 2 follows a static transfer switch.

    A cell is one LV board from every train. With four trains, cord 1 is matched in pairs (B, A, D, C for the
    groups that omit A, B, C, D), which keeps the two surviving boards balanced after any two losses.
    """
    groups = list(itertools.combinations(range(trains), inputs))
    if (trains, inputs) == (4, 3):
        partner = {0: 1, 1: 0, 2: 3, 3: 2}
        first = [partner[next(iter(set(range(4)) - set(g)))] for g in groups]
    else:
        first = [g[i % inputs] for i, g in enumerate(groups)]
    return tuple((f, tuple(t for t in g if t != f)) for f, g in zip(first, groups))


@lru_cache(maxsize=None)
def cell(opt, live, demand_share=1.0):
    """Every distinct way to load one cell. Returns (loads by train in MW, one row per way, served share).

    Two live cords share the load equally and each switch takes one of its live trains. Only the ways that
    respect the LV board limit are kept; when none does, the way with the least overload is returned.
    """
    groups = wiring(opt.trains, opt.inputs)
    weight = demand_share * limits(opt)["critical"] / opt.boards / len(groups)
    ways, served = np.zeros((1, opt.trains)), 0
    for first, others in groups:
        on = [t for t in others if live[t]]
        if not live[first] and not on:
            continue
        served += 1
        share = weight / 2 if live[first] and on else weight
        branch = []
        for t in on or [first]:
            step = np.zeros(opt.trains)
            step[t] += share
            if live[first] and on:
                step[first] += share
            branch.append(ways + step)
        ways = np.unique(np.round(np.vstack(branch), 9), axis=0)
    limit = limits(opt)["board_mw"]
    peak = ways.max(axis=1)
    fit = ways[peak <= limit + EPS]
    if len(fit) == 0:
        fit = ways[[np.argmin(np.maximum(0, ways - limit).sum(axis=1))]]
    # Keep the most even ways when there are many (six trains only).
    fit = fit[np.argsort(np.round(fit.max(axis=1), 9), kind="stable")][:300]
    return tuple(map(tuple, fit)), served / len(groups)


@lru_cache(maxsize=None)
def _detail_state(opt, setting, powered, cells, ceiling, pool, spare):
    """Allocate the whole block with a small integer program. Returns served MW and the loads by train.

    n[p, w]  cells of outage pattern p that use way w (integer)
    y[t]     cooling and auxiliary load moved to train t
    s[t]     reserve generation sent to train t
    u[t]     load above the capacity of train t; v, load above the shared pool. Both are minimized.
    """
    lim, k = limits(opt), opt.trains
    share = setting.demand / campus.D["block_mw"]
    served, columns, owner, clipped = 0.0, [], [], 0.0
    for i, (live, count) in enumerate(cells):
        ways, fraction = cell(opt, tuple(a and b for a, b in zip(live, powered)), share)
        served += count * fraction * share * lim["critical"] / opt.boards
        clipped += count * max(0.0, np.maximum(0, np.array(ways[0]) - lim["board_mw"]).sum())
        columns += [np.minimum(w, lim["board_mw"]) for w in ways]
        owner += [i] * len(ways)
    n, mva = len(columns), opt.mid_mva * campus.D["pf"]
    cap = np.minimum(ceiling, mva) * np.array(powered)
    eye = np.eye(k)
    zero = np.zeros
    loads = np.column_stack(columns)
    rows = [LinearConstraint(np.hstack([loads, eye, -eye, -eye, zero((k, 1))]), -np.inf, cap),
            LinearConstraint(np.hstack([np.array([[o == i for o in owner] for i in range(len(cells))], float), zero((len(cells), 3 * k + 1))]),
                             [c for _, c in cells], [c for _, c in cells]),
            LinearConstraint(np.r_[zero(n), np.ones(k), zero(2 * k + 1)], share * lim["other"], share * lim["other"]),
            LinearConstraint(np.r_[zero(n + k), np.ones(k), zero(k + 1)], 0, spare)]
    if pool is not None:
        rows.append(LinearConstraint(np.r_[loads.sum(axis=0), np.ones(k), -np.zeros(k), -np.ones(k), -1], -np.inf, pool))
    upper = np.r_[np.full(n, np.inf), np.where(powered, np.inf, 0), np.maximum(0, mva - cap) * np.array(powered), np.full(k + 1, np.inf)]
    answer = milp(np.r_[zero(n + 2 * k), np.ones(k + 1)], integrality=np.r_[np.ones(n), zero(3 * k + 1)], bounds=Bounds(0, upper),
                  constraints=rows, options=dict(mip_rel_gap=1e-6))
    if not answer.success:
        raise RuntimeError("Detailed allocation did not solve")
    x = answer.x
    return max(0.0, served + share * lim["other"] - clipped - answer.fun), tuple(loads @ np.round(x[:n]) + x[n : n + k])


def detailed(opt, out, blackout, setting=BASE):
    """Explicit boards, cords, switches and sets. Sources stay on separate buses unless a tie is closed."""
    c = condition(opt, out, blackout, setting)
    lim = limits(opt)
    trains = LETTERS[: opt.trains]
    pattern = Counter()
    marked = {b for _, b in c["boards"]}
    for b in marked:
        pattern[tuple(t not in c["bus"] and (t, b) not in c["boards"] for t in trains)] += 1
    if opt.boards > len(marked):
        pattern[tuple(t not in c["bus"] for t in trains)] += opt.boards - len(marked)
    cells = tuple(sorted(pattern.items()))
    set_mw = opt.set_mw * setting.derate
    if c["utility"]:
        live = tuple(t for t in trains if t not in c["bus"] and t not in c["path"])
        capacity, reached = utility_limit(opt, live, c["mains"])
        if capacity >= setting.demand - EPS:
            powered = tuple(t in reached for t in trains)
            served, load = _detail_state(opt, setting, powered, cells, (min(lim["feeder_mw"], opt.mid_mva),) * opt.trains, None, 0)
            if served >= setting.demand - EPS:
                return dict(supplied=True, source="utility", served_mw=served, loads=load, shared=False,
                            transfer_s=0.0 if all(powered) and not marked else setting.isolation_s)
    count = c["available"]
    healthy = [t not in c["bus"] for t in trains]
    best = None
    ranked = sorted((t for t in range(opt.trains) if healthy[t]), key=lambda t: -count[t])
    attempts = [(n, False) for n in range(len(ranked), 0, -1)]
    if c["tie"] or c["spare"]:
        attempts += [(n, True) for n in range(len(ranked), 0, -1)]
    for n, shared in attempts:
        chosen = [t for t in ranked[:n] if count[t] or shared]
        if not chosen:
            continue
        powered = tuple(t in chosen for t in range(opt.trains))
        if shared and c["tie"]:
            total = sum(count) * set_mw
            ceiling, pool, spare = (1e3,) * opt.trains, total, 0.0
        else:
            ceiling, pool, spare = tuple(x * set_mw for x in count), None, c["spare"] * set_mw if shared else 0.0
        served, load = _detail_state(opt, setting, powered, cells, ceiling, pool, spare)
        if best is None or served > best[0] + EPS:
            sets = sum(count) if shared and c["tie"] else sum(count[t] for t in chosen) + (c["spare"] if shared else 0)
            best = served, load, sets, shared
        if best[0] >= setting.demand - EPS:
            break
    if best is None:
        return dict(supplied=False, source="none", served_mw=0.0, loads=(0.0,) * opt.trains, shared=False, transfer_s=None)
    served, load, sets, shared = best
    return dict(source="generators" if served >= setting.demand - EPS else "none", served_mw=served, loads=load, shared=shared,
                **_timing(opt, setting, served, sets, shared))


def physical_bound(opt, out, setting=BASE):
    """Largest load the surviving generators and boards could carry if every cord could split freely (a linear program)."""
    c = condition(opt, out, True, setting)
    lim = limits(opt)
    k, trains = opt.trains, LETTERS[: opt.trains]
    share = setting.demand / campus.D["block_mw"]
    groups = list(itertools.combinations(range(k), opt.inputs))
    weight = share * lim["critical"] / opt.boards / len(groups)
    columns = [(b, g, t) for b in range(opt.boards) for g, members in enumerate(groups) for t in members
               if trains[t] not in c["bus"] and (trains[t], b) not in c["boards"]]
    healthy = [t for t in range(k) if trains[t] not in c["bus"]]
    n, m = len(columns), len(healthy)
    if not healthy:
        return 0.0
    group_row = np.zeros((opt.boards * len(groups), n + m))
    board_row = np.zeros((opt.boards * k, n + m))
    train_row = np.zeros((k, n + m))
    for j, (b, g, t) in enumerate(columns):
        group_row[b * len(groups) + g, j] = board_row[b * k + t, j] = train_row[t, j] = 1
    for j, t in enumerate(healthy):
        train_row[t, n + j] = 1
    other = np.r_[np.zeros(n), np.ones(m)][None]
    set_mw = opt.set_mw * setting.derate
    ceiling = np.full(k, opt.mid_mva * campus.D["pf"])
    rows, right = [group_row, board_row, other], [np.full(len(group_row), weight), np.full(len(board_row), lim["board_mw"]),
                                                 [share * lim["other"]]]
    if c["tie"]:
        rows += [train_row, np.ones((1, n + m))]
        right += [ceiling, [sum(c["available"]) * set_mw]]
    else:
        spare = c["spare"] * set_mw
        own = np.array(c["available"]) * set_mw
        rows += [train_row, np.ones((1, n + m))]
        right += [np.minimum(ceiling, own + spare), [own[healthy].sum() + spare]]
    answer = linprog(-np.ones(n + m), A_ub=np.vstack(rows), b_ub=np.concatenate(right), method="highs")
    if not answer.success:
        raise RuntimeError("Physical bound did not solve")
    return -answer.fun


# --- scenarios ---------------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def categories():
    """The 42 events of campus.redundancy and the same 28 pairs during a utility loss."""
    base = campus.redundancy().query("topology == '2N'")
    listed = [(e, o, e == LOSS) for e, o in zip(base.event, base.out)]
    return tuple(listed + [(EXTRA, o, True) for e, o, _ in listed if e == PAIR])


def screen(opt, setting=BASE, rules=("conservative", "detailed"), extra_only=False):
    """Every placement of every category. One row per category with both rules."""
    units = components(opt)
    rows = []
    rule = {"conservative": conservative, "detailed": detailed}
    for event, name, blackout in categories():
        if extra_only and event != EXTRA:
            continue
        row = dict(event=event, out=name)
        cases = list(standby.placements(units, name))
        row["placements"] = len(cases)
        for r in rules:
            worst, failed, slowest = None, 0, 0.0
            for out in cases:
                state = rule[r](opt, out, blackout, setting)
                failed += not state["supplied"]
                slowest = max(slowest, state["transfer_s"] or 0.0)
                rank = state["supplied"], state["served_mw"], state.get("capacity_mw", 0.0), -(state["transfer_s"] or 0.0)
                if worst is None or rank < worst[0]:
                    worst = rank, out, state
            state = worst[2]
            row.update({f"{r}_failed": failed, f"{r}_worst": " + ".join(i for _, i in worst[1]),
                        f"{r}_served_mw": state["served_mw"], f"{r}_source": state["source"], f"{r}_slowest_s": slowest})
            if r == "conservative":
                row.update(capacity_mw=state["capacity_mw"], trains_used=state["trains"], sets_used=state["sets"])
        rows.append(row)
    return pd.DataFrame(rows)


def diagnose(opt=PRESENT, setting=BASE):
    """Every failing placement of the 28 utility-loss pairs, with its mechanism and the detailed outcome."""
    units, rows = components(opt), []
    for event, name, _ in categories():
        if event != EXTRA:
            continue
        for out in standby.placements(units, name):
            state = conservative(opt, out, True, setting)
            if state["supplied"]:
                continue
            fine = detailed(opt, out, True, setting)
            lost = {i[0]: k for k, i in out}
            causes = {BUS: "bus dead, sets stranded", SECTION: "all sets lost, bus dead", LV: "one of 19 LV boards lost"}
            rows.append(dict(
                out=name, ids=" + ".join(i for _, i in out), trains_removed="".join(sorted(lost)),
                surviving="".join(t for t in LETTERS[: opt.trains] if t not in lost),
                mechanism="; ".join(f"train {i[0]}: {causes[k]}" for k, i in out),
                conservative_mw=state["served_mw"], shortfall_mw=setting.demand - state["served_mw"],
                detailed_mw=fine["served_mw"], detailed_supplied=fine["supplied"],
                kind="rule of the screen" if fine["supplied"] else "physical shortage",
            ))
    return pd.DataFrame(rows)


def fewest_sets(opt, setting=BASE):
    """Smallest number of sets per train without a conservative failure in the 28 utility-loss pairs."""
    for sets in range(1, 25):
        table = screen(replace(opt, sets=sets), setting, ("conservative",), extra_only=True)
        if not table.conservative_failed.sum():
            return sets
    return None


# --- constraints -------------------------------------------------------------------------------------


def set_fault_ka(opt, sets):
    """Subtransient contribution of paralleled sets at 13.8 kV, voltage factor 1.1."""
    mva = sets * opt.set_mw / 0.8 / campus.D["gen_xd2"]
    return 1.1 * mva / (math.sqrt(3) * 13.8)


def duty(opt):
    """13.8 kV fault duty of one bus: utility and motors from campus.faults, plus all sets in parallel."""
    source = json.loads((RESULTS / "campus" / "summary.json").read_text())
    d = {**campus.D, "mid_mva": opt.mid_mva, "feeder_runs": opt.runs, "motor_mw": campus.D["motor_mw"] / max(1, opt.trains - 2)}
    table = campus.faults(source["sk_max"], source["sk_min"], source["xr"], d)
    utility = float(table[(table.case == "maximum") & (table.bus == "13.8 kV block bus")].ik3_ka.iloc[0])
    shared = opt.sets * opt.trains if opt.tie else opt.sets + opt.reserve
    own = set_fault_ka(opt, shared)
    worst = max(own + utility, set_fault_ka(opt, opt.sets) + utility)
    return dict(utility_ka=utility, sets_ka=own, closed_transition_ka=worst,
                breaker_class_ka=next((c for c in (40, 50, 63) if c >= worst), None))


def pickup(opt, out=(), setting=BASE):
    """Generator steps after a utility loss. Cooling and auxiliaries go first, the UPS load follows."""
    state = conservative(opt, out, True, setting)
    lim = limits(opt)
    share = setting.demand / campus.D["block_mw"]
    step = state["sets"] * opt.set_mw * setting.derate * setting.step
    start = setting.isolation_s + setting.shared_s * state["shared"]
    rows = [dict(t_s=0.0, event="utility lost, UPS on battery", step_mw=0.0, load_mw=0.0, cooling_mw=0.0, ups_mw=0.0),
            dict(t_s=start, event="failed parts isolated, sets at rated voltage and paralleled by train", step_mw=0.0, load_mw=0.0,
                 cooling_mw=0.0, ups_mw=0.0)]
    load, t = 0.0, start
    while state["source"] == "generators" and load < setting.demand - EPS:
        t += setting.interval_s
        added = min(step, setting.demand - load)
        load += added
        cooling = min(load, share * lim["other"])
        rows.append(dict(t_s=t, event="load step", step_mw=added, load_mw=load, cooling_mw=cooling, ups_mw=load - cooling))
    table = pd.DataFrame(rows)
    capacity = state["sets"] * opt.set_mw * setting.derate
    table["loading_pct"] = 100 * table.load_mw / capacity if capacity else np.nan
    battery = share * lim["critical"] - table.ups_mw
    table["battery_mw"] = battery
    table["battery_used_mwh"] = np.r_[0, np.cumsum(battery.values[:-1] * np.diff(table.t_s))] / 3600
    done = table[table.cooling_mw >= share * lim["other"] - EPS]
    return table, dict(complete_s=float(table.t_s.iloc[-1]), cooling_s=float(done.t_s.iloc[0]) if len(done) else None,
                       sets=state["sets"], trains=state["trains"], step_mw=step, supplied=state["supplied"])


def fuel_rate(load_share, set_mw=3.0):
    """gal/h of one set: linear between and beyond the data sheet points, scaled by rating."""
    x, y = zip(*FUEL)
    if load_share < x[0]:
        value = y[0] - (y[1] - y[0]) / (x[1] - x[0]) * (x[0] - load_share)
    else:
        value = float(np.interp(load_share, x, y))
    return value * set_mw / 3.0


def fuel(opt, setting=BASE):
    """Each train stores its own fuel, for the largest share it may carry after two losses."""
    survivors = max(1, opt.trains - 2)
    share = setting.demand / survivors / (opt.sets * opt.set_mw)
    if share > 1:  # the present layout cannot carry the full share; size for rated output
        share = 1.0
    per_train = opt.sets * fuel_rate(share, opt.set_mw) * FUEL_HOURS
    return dict(gal_per_train=per_train, gal_per_block=per_train * opt.trains, load_share=share)


def quantities(opt):
    """Equipment of one block. A shared reserve is divided over the six blocks."""
    groups = opt.boards * math.comb(opt.trains, opt.inputs)
    breakers = opt.trains * (opt.sets + 1 + opt.boards + 2 + (opt.sections - 1))
    if opt.tie:
        breakers += opt.trains * opt.sections + 1
    if opt.reserve:
        breakers += opt.trains + (opt.reserve + BLOCKS) / BLOCKS
    lim = limits(opt)
    sets = opt.trains * opt.sets + opt.reserve / BLOCKS
    return {
        "generator sets": sets,
        "generator nameplate, MW": sets * opt.set_mw,
        "UPS modules of 1.5 MVA": 2 * opt.trains * opt.boards,
        "UPS module rating, MW": 2 * opt.trains * opt.boards * campus.D["ups_mva"] * campus.D["pf"],
        "LV critical transformers of 3 MVA": opt.trains * opt.boards,
        "rack groups with a static transfer switch": groups if opt.inputs == 3 else 0,
        "IT load per rack group, MW": lim["it"] / groups,
        "34.5/13.8 kV transformers": opt.trains,
        "34.5/13.8 kV transformer rating, MVA": opt.mid_mva,
        "13.8 kV breakers": breakers,
        "34.5 kV breaker positions": 2 * opt.trains,
        "34.5 kV cable, km of run": opt.trains * opt.runs * campus.D["feeder_km"],
        "fuel stored, gal": fuel(opt)["gal_per_block"],
        "equipment area, m2": sets * AREA["generator set"] + opt.trains * AREA["34.5/13.8 kV transformer"]
        + opt.trains * opt.boards * AREA["LV board with UPS"],
    }


def cost(opt):
    """Capital by item and annual upkeep of one block, USD, for the low, middle and high unit costs."""
    q = quantities(opt)
    amount = {
        "generator, USD/kW": 1000 * q["generator nameplate, MW"],
        "UPS and battery, USD/kW of module": 1000 * q["UPS module rating, MW"],
        "LV transformer and 480 V board, each": q["LV critical transformers of 3 MVA"],
        "static transfer switch, fixed": q["rack groups with a static transfer switch"],
        "static transfer switch, USD/MW": q["rack groups with a static transfer switch"] * q["IT load per rack group, MW"],
        "34.5/13.8 kV transformer, USD/MVA": opt.trains * opt.mid_mva,
        "13.8 kV breaker cubicle, each": q["13.8 kV breakers"],
        "campus main transformer, USD/MVA": (opt.mains - 4) * campus.D["main_mva"] / BLOCKS,  # added units only
        "500 kV bay for an added main, each": (opt.mains - 4) / BLOCKS,
        "34.5 kV breaker position, each": q["34.5 kV breaker positions"],
        "34.5 kV cable, USD/km of run": q["34.5 kV cable, km of run"],
        "first fuel fill, USD/gal": q["fuel stored, gal"],
    }
    rows = [dict(option=opt.key, item=item, amount=n, basis=UNIT[item][3],
                 **{c: n * UNIT[item][i] for i, c in enumerate(("low", "middle", "high"))}) for item, n in amount.items()]
    table = pd.DataFrame(rows)
    total = table[["low", "middle", "high"]].sum()
    ups = table[table["item"].str.startswith("UPS")][["low", "middle", "high"]].sum()
    gens = table[table["item"].str.startswith("generator")][["low", "middle", "high"]].sum()
    fill = table[table["item"].str.startswith("first fuel")][["low", "middle", "high"]].sum()
    other = total - ups - gens - fill
    rate = ECON["rate"]
    crf = rate * (1 + rate) ** LIFE / ((1 + rate) ** LIFE - 1)
    upkeep, annual = {}, {}
    for i, c in enumerate(("low", "middle", "high")):
        upkeep[c] = (UPKEEP["generator, USD/kW-year"][i] * 1000 * q["generator nameplate, MW"]
                     + UPKEEP["UPS, share of capital per year"][i] * ups[c]
                     + UPKEEP["other electrical, share of capital per year"][i] * other[c])
        annual[c] = crf * total[c] + upkeep[c]
    return table, total.to_dict(), upkeep, annual


def judge(opt, table):
    """Apply the criteria. Returns a pass or fail and the governing number for each."""
    lim, d = limits(opt), campus.D
    result = {}
    failed = int((table.conservative_failed > 0).sum())
    result["coverage"] = failed == 0, f"{70 - failed} of 70"
    hot = screen(opt, replace(BASE, derate=SUSTAINED), ("conservative",), extra_only=True)
    worst = hot.capacity_mw.min()
    result["sustained duty"] = not hot.conservative_failed.sum(), f"{worst:.2f} MW"
    slowest = table.conservative_slowest_s.max()
    # The worst surviving pair sets the first step that brings cooling back.
    pairs = table[(table.event == EXTRA) & (table.conservative_failed == 0)]
    first = (pairs.sets_used.min() * opt.set_mw * BASE.derate * BASE.step) if len(pairs) else 0
    steps = math.ceil(lim["other"] / first) if first else None
    cooling = BASE.isolation_s + (BASE.shared_s if opt.tie or opt.reserve else 0) + steps * BASE.interval_s if steps else math.inf
    result["bridging"] = (failed == 0 and slowest <= AGED * lim["autonomy_s"] and cooling <= COOLING_S,
                          f"{slowest:.0f} s, cooling {cooling:.0f} s")
    survivors = max(1, opt.trains - 2)
    share = d["block_mw"] / survivors
    amps = 1000 * share / d["pf"] / (math.sqrt(3) * 13.8)
    mid, feeder = 100 * share / d["pf"] / opt.mid_mva, 100 * share / lim["feeder_mw"]
    ka = duty(opt)["closed_transition_ka"]
    result["ratings"] = (max(mid, feeder) <= 100 + EPS and amps <= BUS_A and ka <= BREAKER_KA,
                         f"{mid:.1f} % transformer, {amps:.0f} A, {ka:.1f} kA")
    boards = [cell(opt, tuple(t not in pair for t in range(opt.trains))) for pair in itertools.combinations(range(opt.trains), 2)]
    peak = max(max(ways[0]) for ways, _ in boards) / lim["board_mw"]
    size = lim["it"] / (opt.boards * math.comb(opt.trains, opt.inputs))
    result["rack supply"] = (min(s for _, s in boards) >= 1 - EPS and peak <= 1 + EPS and size <= STS_MW,
                             f"{100 * min(s for _, s in boards):.1f} % reached, board {100 * peak:.1f} %")
    most = max(max(Counter(f).values()) for f in feeds(opt))
    result["independent routes"] = (most == 1 and opt.mains == 4,
                                    f"{most} per main" + (", needs a fifth main" if opt.mains > 4 else ""))
    if opt.tie or opt.reserve:
        open_ = screen(opt, replace(BASE, shared_ok=False), ("conservative",))
        bad = int((open_.conservative_failed > 0).sum())
        result["no shared transfer"] = bad == 0, f"{70 - bad} of 70 without the tie"
    else:
        result["no shared transfer"] = True, "none used"
    return result


def compare(options=OPTIONS):
    """Coverage, constraints and cost of every option, then the choice by the written rule."""
    rows, tables, gates = [], {}, []
    for opt in options:
        table = screen(opt)
        tables[opt.key] = table
        marks = judge(opt, table)
        gates += [dict(option=opt.key, criterion=c, passed=ok, value=v) for c, (ok, v) in marks.items()]
        q, (_, capital, upkeep, annual) = quantities(opt), cost(opt)
        extra = table[table.event == EXTRA]
        blackout = table[table.event.isin([LOSS, EXTRA])]
        rows.append(dict(
            option=opt.key, label=opt.label, sets_per_block=q["generator sets"], sets_campus=q["generator sets"] * BLOCKS,
            nameplate_mw_per_block=q["generator nameplate, MW"], placements=int(table.placements.sum()),
            conservative_categories=int((table.conservative_failed == 0).sum()),
            detailed_categories=int((table.detailed_failed == 0).sum()),
            conservative_failed_placements=int(table.conservative_failed.sum()),
            detailed_failed_placements=int(table.detailed_failed.sum()),
            worst_capacity_mw=extra.capacity_mw.min(), margin_mw=extra.capacity_mw.min() - BASE.demand,
            worst_served_mw=extra.conservative_served_mw.min(), slowest_pickup_s=blackout.conservative_slowest_s.max(),
            closed_transition_ka=duty(opt)["closed_transition_ka"], fuel_gal_per_block=q["fuel stored, gal"],
            area_m2=q["equipment area, m2"], ups_per_block=q["UPS modules of 1.5 MVA"],
            lv_per_block=q["LV critical transformers of 3 MVA"],
            **{f"capital_{c}_musd": capital[c] / 1e6 for c in capital}, **{f"upkeep_{c}_musd": upkeep[c] / 1e6 for c in upkeep},
            **{f"annual_{c}_musd": annual[c] / 1e6 for c in annual},
            criteria_passed=sum(ok for ok, _ in marks.values()), eligible=all(ok for ok, _ in marks.values()),
        ))
    table = pd.DataFrame(rows)
    fit = table[table.eligible]
    choice = {c: fit.loc[fit[f"annual_{c}_musd"].idxmin(), "option"] for c in ("low", "middle", "high")}
    return table, tables, pd.DataFrame(gates), choice


# --- stress beyond the criteria ----------------------------------------------------------------------


def triples(opt, setting=BASE):
    """Every combination of three failed components during a utility loss, conservative and detailed."""
    units = [(k, i) for k, ids in components(opt).items() for i in ids]
    count = Counter()
    for out in itertools.combinations(units, 3):
        kinds = " + ".join(k for k, _ in out)
        count[kinds, "all"] += 1
        if not conservative(opt, out, True, setting)["supplied"]:
            count[kinds, "conservative"] += 1
            count[kinds, "detailed"] += not detailed(opt, out, True, setting)["supplied"]
    kinds = dict.fromkeys(k for k, _ in count)
    return pd.DataFrame([dict(out=k, placements=count[k, "all"], conservative_failed=count[k, "conservative"],
                              detailed_failed=count[k, "detailed"]) for k in kinds])


def _worst(opt, setting):
    table = screen(opt, setting, extra_only=True)
    autonomy = limits(opt)["autonomy_s"] * setting.battery
    short, late = table.conservative_served_mw.min() < setting.demand - EPS, table.conservative_slowest_s.max() > autonomy
    return dict(conservative_failed_pairs=int((table.conservative_failed > 0).sum()),
                detailed_failed_pairs=int((table.detailed_failed > 0).sum()),
                cause=" and ".join(n for n, bad in (("capacity", short), ("pickup time", late)) if bad),
                worst_capacity_mw=table.capacity_mw.min(), slowest_pickup_s=table.conservative_slowest_s.max(), battery_s=autonomy,
                conservative_unserved_mw=setting.demand - table.conservative_served_mw.min(),
                detailed_unserved_mw=max(0.0, setting.demand - table.detailed_served_mw.min()),
                placements=int(table.placements.sum()))


def stress(options):
    """One assumption at a time beyond the criteria, on the 28 pairs during a utility loss."""
    cases = [("design basis", "", BASE)]
    cases += [("sets that fail to start in every train", n, replace(BASE, failed_starts=n)) for n in (1, 2)]
    cases += [("derating", x, replace(BASE, derate=x)) for x in (0.85, 0.83, 0.80, 0.75)]
    cases += [("isolation time, s", x, replace(BASE, isolation_s=x)) for x in (60.0, 180.0, 200.0, 260.0, 270.0)]
    cases += [("remaining battery energy", x, replace(BASE, battery=x)) for x in (0.8, 0.5, 0.2, 0.15)]
    cases += [("isolation 120 s with an aged battery", x, replace(BASE, isolation_s=120.0, battery=x)) for x in (0.8, 0.5)]
    cases += [("block load, MW", x, replace(BASE, demand=x)) for x in (52.0, 54.0, 55.0)]
    return pd.DataFrame([dict(option=o.key, stress=name, value=value, **_worst(o, s)) for o in options for name, value, s in cases])


def start_risk(options, setting=BASE):
    """Probability that sets fail to start and leave load unserved, given a utility loss and a stated outage."""
    rows = []
    for opt in options:
        for outage, removed in (("no other outage", 0), ("one train lost", 1), ("two trains lost", 2)):
            running = opt.trains - removed
            need = math.ceil(setting.demand / (opt.set_mw * setting.derate) - 1e-9)
            for quality, p in FAIL_START.items():
                pmf = [math.comb(opt.sets, f) * p**f * (1 - p) ** (opt.sets - f) for f in range(opt.sets + 1)]
                ok_equal = ok_total = 0.0
                for failed in itertools.product(range(min(opt.sets, 8) + 1), repeat=running):
                    chance = math.prod(pmf[f] for f in failed)
                    left = sorted((opt.sets - f for f in failed), reverse=True)
                    ok_equal += chance * (max((i + 1) * n for i, n in enumerate(left)) >= need)
                    ok_total += chance * (sum(left) >= need)
                rows.append(dict(option=opt.key, outage=outage, maintenance=quality, failure_to_start=p, sets_running=running * opt.sets,
                                 sets_needed=need, unserved_equal_share=abs(round(1 - ok_equal, 10)), unserved_any_split=abs(round(1 - ok_total, 10))))
    return pd.DataFrame(rows)


def bound_check(opt, setting=BASE):
    """Compare the detailed rule with the linear program for every distinct state of the 28 utility-loss pairs."""
    units, seen = components(opt), {}
    for event, name, _ in categories():
        if event != EXTRA:
            continue
        for out in standby.placements(units, name):
            c = condition(opt, out, True, setting)
            boards = tuple(sorted(Counter(b for _, b in c["boards"]).values())), tuple(sorted(t for t, _ in c["boards"]))
            key = c["bus"], boards, c["available"], c["tie"], c["spare"]
            if key not in seen:
                fine, bound = detailed(opt, out, True, setting), physical_bound(opt, out, setting)
                seen[key] = dict(option=opt.key, example=" + ".join(f"{k} {i}" for k, i in out), detailed_mw=fine["served_mw"],
                                 bound_mw=bound, conservative_mw=conservative(opt, out, True, setting)["served_mw"], placements=0)
            seen[key]["placements"] += 1
    return pd.DataFrame(seen.values())


def margins(opt):
    """Largest single change of each assumption that the worst pair of outages still tolerates."""
    lim, d = limits(opt), campus.D
    trains = opt.trains - 2
    sets = trains * opt.sets
    done = BASE.isolation_s + math.ceil(BASE.demand / (sets * opt.set_mw * BASE.derate * BASE.step)) * BASE.interval_s
    pickup_s = done - BASE.isolation_s
    rows = [
        ("Generation after two lost trains, MW", sets * opt.set_mw * BASE.derate, BASE.demand),
        ("Generation at 85 % of nameplate, MW", sets * opt.set_mw * SUSTAINED, BASE.demand),
        ("Lowest derating with full supply", BASE.derate, BASE.demand / (sets * opt.set_mw)),
        ("LV boards after two lost trains, MW of block load", trains * limits(opt)["train_mw"], BASE.demand),
        ("34.5/13.8 kV transformers after two lost trains, MW", trains * opt.mid_mva * d["pf"], BASE.demand),
        ("34.5 kV feeders after two lost trains, MW", trains * lim["feeder_mw"], BASE.demand),
        ("Battery autonomy, s", lim["autonomy_s"], done),
        ("Battery autonomy at 80 % of new, s", AGED * lim["autonomy_s"], done),
        ("Longest isolation time with a new battery, s", lim["autonomy_s"] - pickup_s, BASE.isolation_s),
        ("Longest isolation time with an 80 % battery, s", AGED * lim["autonomy_s"] - pickup_s, BASE.isolation_s),
    ]
    return pd.DataFrame(rows, columns=["quantity", "available", "required"]).assign(margin=lambda t: t.available - t.required)


def battery_help(opt=PRESENT, setting=BASE):
    """What a larger battery would need to cover the shortage of the present layout, against sustained generation."""
    short = setting.demand - conservative(opt, ((BUS, "A1"), (BUS, "B1")), True, setting)["served_mw"]
    ups = limits(opt)["critical"] * campus.D["ups_autonomy_min"] / 60
    rows = [dict(hours=ups / short, mwh_per_train=ups, mwh_per_block=3 * ups, capital_musd_per_block=np.nan,
                 note="existing UPS battery of the surviving train, spent on the shortage only")]
    for hours in (1, 4, 12, 24):
        energy = short * hours
        price = 3 * (energy * 1000 * ECON["bess_per_kwh"] + short * 1000 * ECON["bess_per_kw"]) / 1e6
        rows.append(dict(hours=hours, mwh_per_train=energy, mwh_per_block=3 * energy, capital_musd_per_block=price,
                         note="added battery on every train, because any train may be the survivor"))
    return pd.DataFrame(rows).assign(shortage_mw=short)


# --- figures -----------------------------------------------------------------------------------------

NAVY, INK, GREY, LIGHT = "#1f3a5f", "#1a1a1a", "#7a7f87", "#d9dce1"
STYLE = {"font.family": "serif", "font.serif": ["STIXGeneral"], "mathtext.fontset": "stix", "font.size": 9, "axes.labelsize": 9,
         "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5, "legend.frameon": False, "axes.edgecolor": GREY,
         "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK, "axes.linewidth": 0.7,
         "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "figure.dpi": 200}


def save(fig, name):
    import matplotlib.pyplot as plt

    fig.savefig(FIG / f"{name}.pdf")
    fig.savefig(FIG / f"{name}.png")
    plt.close(fig)


def draw_matrix(before, after, names):
    """Worst available capacity for every pair of outages during a utility loss."""
    import matplotlib.pyplot as plt

    short = {FEED: "Feed", MAIN: "Main transf.", PATH: "34.5 kV path", BUS: "13.8 kV bus", LV: "LV transf.", SET: "Generator",
             SECTION: "Gen. section"}
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 3.6), layout="constrained", sharey=True)
    for ax, table, name in zip(axes, (before, after), names):
        rows = table[table.event == EXTRA].set_index("out")
        for i, a in enumerate(KINDS):
            for j, b in enumerate(KINDS[: i + 1]):
                r = rows.loc[f"{b} + {a}"]
                bad = r.conservative_failed > 0
                ax.add_patch(plt.Rectangle((j - 0.48, i - 0.48), 0.96, 0.96, facecolor=NAVY if bad else LIGHT, edgecolor="white"))
                ax.text(j, i, f"{r.capacity_mw:.0f}", ha="center", va="center", fontsize=8.5, color="white" if bad else INK,
                        fontweight="bold" if bad else "normal")
        ax.set_xlim(-0.6, 6.65)
        ax.set_ylim(6.6, -0.6)
        ax.set_xticks(range(7), [short[k] for k in KINDS], rotation=55, ha="right", rotation_mode="anchor")
        ax.set_yticks(range(7), [short[k] for k in KINDS])
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_aspect("equal")
        ax.text(2.6, -0.35, name, fontsize=9, va="top", ha="left")
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, facecolor=LIGHT, label="50 MW or more, load supplied"),
                        plt.Rectangle((0, 0), 1, 1, facecolor=NAVY, label="below 50 MW, load unserved")],
               loc="outside lower center", ncol=2, columnspacing=1.6)
    save(fig, "outage_matrix")


def draw_pickup(opt, before, after, info):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6.3, 2.75), layout="constrained")
    end = 75.0
    t = np.r_[after.t_s, end]
    grow = lambda x: np.r_[x, x.iloc[-1]]
    ax.fill_between(t, 0, grow(after.cooling_mw), step="post", color=LIGHT, linewidth=0, label="cooling and auxiliaries")
    ax.fill_between(t, grow(after.cooling_mw), grow(after.load_mw), step="post", color=NAVY, alpha=0.30, linewidth=0,
                    label="UPS input on generators")
    ax.step(t, grow(after.load_mw), where="post", color=NAVY, lw=1.6, label="revised design, two trains lost")
    ax.step(np.r_[before.t_s, end], grow(before.load_mw), where="post", color=INK, lw=1.2, ls=(0, (5, 2)),
            label="first design, one train lost")
    ax.step(t, grow(after.battery_mw), where="post", color=GREY, lw=1.2, ls=(0, (1.2, 1.4)), label="UPS load on battery, revised")
    ax.axhline(50, color=GREY, lw=0.7)
    ax.text(74.5, 51, "block load 50 MW", ha="right", va="bottom", fontsize=8.5)
    ax.set_xlim(0, end)
    ax.set_ylim(0, 58)
    ax.set_xlabel("time after the loss of the utility (s)")
    ax.set_ylabel("load of one block (MW)")
    fig.legend(*ax.get_legend_handles_labels(), loc="outside lower center", ncol=2, columnspacing=1.6)
    save(fig, "pickup_revised")


def draw_options(table, chosen):
    import matplotlib.pyplot as plt

    t = table.sort_values(["eligible", "capital_middle_musd"], ascending=[False, True]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(6.3, 4.1))
    fig.subplots_adjust(left=0.43, right=0.83, bottom=0.12, top=0.90)
    fit = t.eligible.to_numpy()
    y = np.arange(len(t))[::-1].astype(float) + 0.7 * fit
    side = ax.get_yaxis_transform()
    for pos, r in zip(y, t.itertuples()):
        ax.plot([r.capital_low_musd, r.capital_high_musd], [pos, pos], color=GREY, lw=1.1, zorder=1)
        full = r.conservative_categories == 70
        ax.scatter(r.capital_middle_musd, pos, s=34, marker="o" if full else "s", facecolor=NAVY if full else "white",
                   edgecolor=NAVY if full else INK, zorder=3)
        for x, text in ((1.10, f"{r.conservative_categories}"), (1.30, f"{r.criteria_passed} of 7")):
            ax.text(x, pos, text, transform=side, ha="center", va="center", fontsize=8.5)
    top = y.max() + 0.8
    for x, text in ((1.10, "cases\nof 70"), (1.30, "criteria\npassed")):
        ax.text(x, top, text, transform=side, ha="center", va="bottom", fontsize=8.5)
    ax.set_yticks(y, t.label)
    for tick, key in zip(ax.get_yticklabels(), t.option):
        tick.set_fontweight("bold" if key == chosen else "normal")
    ax.axhline((y[fit].min() + y[~fit].max()) / 2, color=GREY, lw=0.6, ls=(0, (2, 2)))
    ax.set_xlim(0, 660)
    ax.set_ylim(-0.7, top)
    ax.set_xticks(range(0, 700, 200))
    ax.set_xlabel("capital cost per block (million USD)")
    save(fig, "standby_options")


# --- run ---------------------------------------------------------------------------------------------


def row_of(table, key):
    return table[table.option == key].iloc[0]


def tidy(value):
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [tidy(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return round(float(value), 6)
    return int(value) if isinstance(value, np.integer) else value


def main():
    import matplotlib

    matplotlib.use("Agg")
    OUT.mkdir(parents=True, exist_ok=True)
    write = lambda table, name: table.to_csv(OUT / f"{name}.csv", index=False, float_format="%.6g", lineterminator="\n")
    failed = diagnose()
    write(failed, "present_failed_placements")
    cause = failed.groupby(["out", "kind"], sort=False).agg(placements=("ids", "size"), surviving_mw=("conservative_mw", "min"),
                                                            detailed_mw=("detailed_mw", "min")).reset_index()
    write(cause, "present_failure_causes")
    table, tables, gates, choice = compare()
    chosen = OPTION[choice["middle"]]
    write(table, "comparison")
    write(gates, "criteria")
    coverage = tables[PRESENT.key][["event", "out"]].copy()
    for key, t in tables.items():
        coverage[f"{key} conservative"], coverage[f"{key} detailed"] = t.conservative_failed, t.detailed_failed
    write(coverage, "failed_placements_by_category")
    write(tables[PRESENT.key], "scenarios_present")
    write(tables[chosen.key], "scenarios_revised")
    placed = []
    for o in OPTIONS:
        counts = tables[o.key].groupby("event", sort=False)[["placements", "conservative_failed", "detailed_failed"]].sum()
        placed += [dict(option=o.key, event=e, **r) for e, r in counts.to_dict("index").items()]
    write(pd.DataFrame(placed), "placements")
    write(pd.concat([cost(o)[0] for o in OPTIONS]), "cost_items")
    schedule = pd.DataFrame({o.key: quantities(o) for o in (PRESENT, OPTION["3x19"], chosen)})
    schedule.columns = [f"{c} per block" for c in schedule.columns]
    for c in list(schedule.columns):
        schedule[c.replace("block", "campus")] = [v * (1 if n in ("IT load per rack group, MW", "34.5/13.8 kV transformer rating, MVA") else BLOCKS)
                                                  for n, v in schedule[c].items()]
    write(schedule.rename_axis("item").reset_index(), "equipment_schedule")
    fewest = {k: fewest_sets(OPTION[k]) for k in ("3x11", "4x10", "5x7", "6x5")}
    outage = ((BUS, "A1"), (BUS, "B1"))
    steps, info = pickup(chosen, outage)
    before, before_info = pickup(PRESENT, outage[:1])
    write(pd.concat([before.assign(layout=PRESENT.key, outage="one train lost"), steps.assign(layout=chosen.key, outage="two trains lost")]), "pickup")
    write(margins(chosen), "margins")
    watch = [OPTION[k] for k in ("3x11", "3x19", "4x10", "4x11", "5x7")]
    hard = stress(watch)
    write(hard, "stress")
    third = {o.key: triples(o) for o in watch if o.key != "5x7"}
    write(pd.concat([t.assign(option=k) for k, t in third.items()]), "triple_outages")
    risk = start_risk([OPTION[k] for k in ("3x19", "4x10", "4x11")])
    write(risk, "failure_to_start")
    write(battery_help(), "battery_assist")
    proof = pd.concat([bound_check(PRESENT), bound_check(chosen)])
    write(proof, "detailed_rule_check")
    write(pd.DataFrame([dict(kind=k, item=i, low=v[0], middle=v[1], high=v[2], basis=v[3]) for k, g in (("capital", UNIT), ("upkeep", UPKEEP))
                        for i, v in g.items()]), "unit_costs")
    motor = campus.D["motor_mw"] / campus.D["motor_pf"]
    row = table.set_index("option")
    best = row_of(table, chosen.key)
    cheaper = [dict(option=r.option, capital_saving_musd_per_block=best.capital_middle_musd - r.capital_middle_musd,
                    annual_saving_musd_per_block=best.annual_middle_musd - r.annual_middle_musd,
                    fails=gates[(gates.option == r.option) & ~gates.passed.astype(bool)].criterion.tolist())
               for r in table.itertuples() if r.annual_middle_musd < best.annual_middle_musd]
    summary = dict(
        scope="Synthetic screen of one 50 MW block. Conceptual sizing, not a certified design.",
        categories=70, criteria=CRITERIA, chosen=chosen.key, chosen_design=asdict(chosen), choice_by_cost_case=choice, cheaper_but_excluded=cheaper,
        present=dict(failed_pairs=int(failed.out.nunique()), failed_placements=len(failed),
                     failed_by_rule_only=int((failed.kind == "rule of the screen").sum()),
                     failed_physically=int((failed.kind == "physical shortage").sum()), surviving_mw=float(failed.conservative_mw.min())),
        chosen_result={k: row.loc[chosen.key, k] for k in row.columns if k != "label"},
        limits_per_train=limits(chosen), fewest_sets_per_train=fewest, fuel=fuel(chosen), fuel_hours=FUEL_HOURS,
        pickup=info, present_pickup=before_info, fault_duty_13kv=duty(chosen), present_fault_duty_13kv=duty(PRESENT),
        motor_start=dict(all_cooling_locked_rotor_mva=6 * motor, capability_mva=chosen.sets * (chosen.trains - 2) * START_KVA / 1000,
                         note="locked rotor current six times rated, ASSUMED; capability at a 30 % dip from the data sheet"),
        placements_tested=dict(categories=int(table.placements.sum()), chosen=int(row.loc[chosen.key, "placements"]),
                               triples={k: int(t.placements.sum()) for k, t in third.items()}, stress=int(hard.placements.sum())),
        triple_outages={k: {c: int(t[c].sum()) for c in ("placements", "conservative_failed", "detailed_failed")} for k, t in third.items()},
        detailed_rule_check=dict(states=len(proof), largest_excess_over_bound_mw=float((proof.detailed_mw - proof.bound_mw).max()),
                                 largest_gap_below_bound_mw=float((proof.bound_mw - proof.detailed_mw).max())),
        references=REFERENCES,
    )
    (OUT / "summary.json").write_text(json.dumps(tidy(summary), indent=1) + "\n", encoding="utf-8", newline="\n")
    import matplotlib.pyplot as plt

    with plt.rc_context(STYLE):
        draw_matrix(tables[PRESENT.key], tables[chosen.key], ("First design, 3 x 11 sets", f"Revised design, {chosen.trains} x {chosen.sets} sets"))
        draw_pickup(chosen, before, steps, info)
        draw_options(table, chosen.key)
    return table, gates, choice, cause, hard, risk, summary


if __name__ == "__main__":
    import time

    start = time.time()
    pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 200, "display.max_colwidth", 60)
    for part in main()[:-1]:
        print(part if isinstance(part, dict) else part.round(3).to_string())
        print()
    print(f"{time.time() - start:.0f} s")
