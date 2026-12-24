"""Supplementary three-train capacity and transfer screen for one synthetic block.

Use the exact event list from campus.redundancy(). An outage is placed on
every distinct physical component in turn, including coincident outages on
one train. Each train supplies the same fraction of each critical load group.
Only a fully connected route from one source to the loads is credited.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass, replace
from functools import lru_cache

import pandas as pd

from . import campus
from .campus_routes import CROSSFED, SECTIONS
from ..core.grid import RESULTS

OUT = RESULTS / "standby"
TRAINS = "ABC"
FEED, MAIN, PATH = "utility feed", "main transformer", "34.5 kV path"
BUS, LV = "13.8 kV bus", "LV critical transformer"
SET, SECTION = "generator", "generator switchgear section"
LOSS = "single failure during utility loss"
PAIR = "failure during maintenance"
# Each additional train connects to a third main on a separate 34.5 kV path.
THIRD = ("A2", "A1", "B2", "B1", "A2", "A1")
FEEDS = tuple((*ab, c) for ab, c in zip(CROSSFED, THIRD, strict=True))


@dataclass(frozen=True)
class Design:
    sets_per_train: int = 11
    ups_per_lv: int = 2
    isolation_s: float = 10.0
    step_interval_s: float = 10.0


def components(d, design, groups):
    """Equipment identifiers. The first character identifies the local train."""
    units = {FEED: ["F1", "F2"], MAIN: [f"M{i + 1}" for i in range(d["main_n"])]}
    for kind, n in (
        (PATH, 1),
        (BUS, 1),
        (LV, groups),
        (SET, design.sets_per_train),
        (SECTION, 1),
    ):
        units[kind] = [f"{train}{i + 1}" for train in TRAINS for i in range(n)]
    return units


def placements(units, outage):
    kinds = outage.split(" + ")
    choices = [units[kind] for kind in kinds]
    if len(kinds) == 2 and kinds[0] == kinds[1]:
        identifiers = itertools.combinations(choices[0], 2)
    else:
        identifiers = itertools.product(*choices)
    for ids in identifiers:
        yield tuple(zip(kinds, ids))


def capacities(d, design):
    """Express series limits as equivalent block MW at the declared load mix."""
    k = campus.sizing(d)[1]
    groups = k["n_lv_crit"]
    pf = d["pf"]
    lv_mw = groups * d["lv_mva"] * d["lv_max_load"] * pf
    ups_mw = groups * design.ups_per_lv * d["ups_mva"] * d["ups_load_limit"] * pf
    feeder_mw = (
        math.sqrt(3)
        * 34.5
        * d["feeder_runs"]
        * d["feeder_amp"]
        * d["feeder_derate"]
        * pf
        / 1000
    )
    train_mw = min(
        d["mid_mva"] * pf,
        lv_mw * d["block_mw"] / k["ups_in"],
        ups_mw * d["block_mw"] / k["it"],
    )
    return {
        "lv_groups_per_train": groups,
        "ups_per_train": groups * design.ups_per_lv,
        "lv_input_mw_per_train": lv_mw,
        "ups_output_mw_per_train": ups_mw,
        "feeder_mw_per_train": feeder_mw,
        "block_mw_per_train": train_mw,
        "it_mw": k["it"],
        "ups_input_mw": k["ups_in"],
        "ups_loss_mw": k["ups_in"] - k["it"],
        "cooling_input_mw": d["motor_mw"],
        "auxiliary_mw": k["aux"],
        "other_mw": k["other"],
        "autonomy_s": 60 * d["ups_autonomy_min"],
        "battery_mwh_per_train": k["ups_in"] * d["ups_autonomy_min"] / 60,
    }


@lru_cache(maxsize=None)
def utility_limit(main_mw, path_mw, grid, failed):
    """Find the worst block location for a local outage and its firm utility capacity.

    For a proposed uniform MW per block, each block can split its load over
    its live trains. Test every cut of this block-to-section flow network.
    For a subset of sections, the cut can use those mains plus any paths to
    sections outside the subset. Among any k blocks, the smallest cut uses
    the k with the fewest such paths. This accounts for the other five
    blocks and avoids crediting capacity stranded on inaccessible sections.
    """
    sections = tuple(s for s in SECTIONS if s not in failed)
    best = None
    for affected, feeds in enumerate(FEEDS):
        routes = tuple(t for t, s in zip(TRAINS, feeds) if t in grid and s in sections)
        live = [
            {s for t, s in zip(TRAINS, f) if s in sections and (i != affected or t in grid)}
            for i, f in enumerate(FEEDS)
        ]
        capacity = math.inf
        for size in range(len(sections) + 1):
            for subset in itertools.combinations(sections, size):
                outside = sorted(len(paths.difference(subset)) for paths in live)
                cut_mw = size * main_mw
                for k, count in enumerate(outside, 1):
                    cut_mw += count * path_mw
                    capacity = min(capacity, cut_mw / k)
        candidate = (capacity, len(routes), affected + 1, routes)
        if best is None or candidate < best:
            best = candidate
    capacity, _, block, routes = best
    return capacity, block, routes


def evaluate(out, blackout, d, design, limits):
    """Use utility or separate local islands, without paralleling the sources."""
    lost = Counter((kind, identifier[0]) for kind, identifier in out)
    # A lost LV transformer disqualifies the entire train. This bounds the
    # worst group without pooling unused capacity on unrelated secondaries.
    live = [t for t in TRAINS if not (lost[BUS, t] or lost[LV, t])]
    if d["main_n"] != len(SECTIONS) or d["blocks"] != len(FEEDS):
        raise ValueError("Three-train route schedule requires four sections and six blocks")
    failed = frozenset(SECTIONS[int(i[1:]) - 1] for k, i in out if k == MAIN)
    utility_mw, block, grid = utility_limit(
        d["main_mva"] * d["pf"],
        min(limits["feeder_mw_per_train"], limits["block_mw_per_train"]),
        tuple(t for t in live if not lost[PATH, t]),
        failed,
    )
    if blackout or lost[FEED, "F"] >= 2:
        utility_mw = 0

    # The 34.5 kV path is upstream of the local generator connection.
    # No set on an isolated section or dead downstream route can contribute.
    online = {
        t: design.sets_per_train - lost[SET, t] for t in live if not lost[SECTION, t]
    }
    # Equal share dispatch. Spare capacity on stronger islands cannot be
    # applied to the loads allocated to the weakest island.
    firm_sets = len(online) * min(online.values(), default=0)
    set_mw = d["gen_mw"] * d["gen_derate"]
    standby_mw = min(firm_sets * set_mw, len(online) * limits["block_mw_per_train"])
    demand = d["block_mw"]
    step_mw = firm_sets * set_mw * d["gen_step"] * 0.5
    if utility_mw >= demand:
        source, paths, capacity = "utility", grid, utility_mw
        seconds = design.isolation_s if len(grid) < len(TRAINS) else 0
    elif standby_mw >= demand and step_mw > 0:
        source, paths, capacity = "generators", online, standby_mw
        seconds = (
            design.isolation_s + math.ceil(demand / step_mw) * design.step_interval_s
        )
    else:
        source, paths, capacity, seconds = "none", [], max(utility_mw, standby_mw), None
    return {
        "supplied": seconds is not None and seconds <= limits["autonomy_s"],
        "source": source,
        "routes": "".join(paths),
        "capacity_mw": capacity,
        "utility_mw": utility_mw,
        "limiting_grid_block": str(block) if utility_mw else "",
        "standby_mw": standby_mw,
        "connected_sets": sum(online.values()),
        "firm_sets": firm_sets,
        "step_mw": step_mw,
        "transfer_s": seconds,
    }


def screen(d=campus.D, design=Design()):
    """Keep the worst actual placement per event and test additional blackouts separately."""
    limits = capacities(d, design)
    units = components(d, design, limits["lv_groups_per_train"])
    base = campus.redundancy(d).query("topology == '2N'")
    comparison, extra = [], []
    for case in base.itertuples():
        for stress in [False, True] if case.event == PAIR else [False]:
            failures = count = 0
            worst = None
            for out in placements(units, case.out):
                state = evaluate(out, stress or case.event == LOSS, d, design, limits)
                count += 1
                failures += int(not state["supplied"])
                rank = (
                    state["supplied"],
                    state["capacity_mw"],
                    -(state["transfer_s"] or 0),
                )
                if worst is None or rank < worst:
                    worst = rank
                    row = dict(
                        out=case.out, worst_ids=" + ".join(i for _, i in out), **state
                    )
            if not count:
                raise ValueError(f"No physical placement for {case.out}")
            row.update(placements=count, failed_placements=failures)
            if stress:
                extra.append(row)
            else:
                comparison.append(
                    dict(event=case.event, baseline_supplied=case.it_supplied, **row)
                )
    return pd.DataFrame(comparison), pd.DataFrame(extra)


def capacity_bound(d, design):
    """Test the generator count needed for one surviving train to carry all load."""
    derated = d["gen_mw"] * d["gen_derate"]
    count = math.ceil(d["block_mw"] / derated)
    larger = replace(design, sets_per_train=count)
    cases, extra = screen(d, larger)
    all_cases = pd.concat(
        [
            cases.drop(columns="baseline_supplied"),
            extra.assign(event="maintenance pair during utility loss"),
        ],
        ignore_index=True,
    )
    all_cases.insert(0, "sets_per_train", count)
    peak_time = all_cases.transfer_s.max()
    minimum = extra.capacity_mw.min()
    summary = {
        "scope": "One-train generation capacity bound only. Equipment feasibility and cost are unverified.",
        "sets_per_train": count,
        "sets_per_block": count * len(TRAINS),
        "one_fewer_set_mw": round((count - 1) * derated, 6),
        "events": len(cases),
        "placements": int(cases.placements.sum()),
        "failures": int((~cases.supplied).sum()),
        "extra_blackout_pairs": len(extra),
        "extra_blackout_placements": int(extra.placements.sum()),
        "extra_blackout_pair_failures": int((~extra.supplied).sum()),
        "extra_blackout_failed_placements": int(extra.failed_placements.sum()),
        "min_extra_blackout_mw": round(minimum, 6),
        "margin_mw": round(minimum - d["block_mw"], 6),
        "max_transfer_s": peak_time,
        "ups_margin_s": d["ups_autonomy_min"] * 60 - peak_time,
    }
    return summary, all_cases


def main():
    d, design = campus.D, Design()
    limits = capacities(d, design)
    cases, extra = screen(d, design)
    bound, bound_cases = capacity_bound(d, design)
    # For tied pickup times, illustrate a case that failed the original screen.
    worst = cases.sort_values(
        ["transfer_s", "baseline_supplied"], ascending=[False, True]
    ).iloc[0]
    baseline = campus.sizing(d)[1]
    derated = d["gen_mw"] * d["gen_derate"]
    schedule = []
    load = 0
    while load < d["block_mw"] and worst.source == "generators":
        step = min(worst.step_mw, d["block_mw"] - load)
        load += step
        time = design.isolation_s + (len(schedule) + 1) * design.step_interval_s
        schedule.append(
            {
                "out": worst.out,
                "t_s": time,
                "step_mw": step,
                "load_mw": load,
                "ups_margin_s": limits["autonomy_s"] - time,
            }
        )
    summary = dict(
        scope="Synthetic block capacity and pickup screen, conditional on independent load transfer.",
        trains=list(TRAINS),
        main_sections=list(SECTIONS),
        grid_connections_by_block=FEEDS,
        block_mw=d["block_mw"],
        design=asdict(design),
        **limits,
        baseline_sets_per_block=baseline["gens"],
        baseline_half_section_approximation_mw=baseline["gens"] * derated / 2,
        baseline_smaller_section_whole_sets_mw=(baseline["gens"] // 2) * derated,
        baseline_ups_per_block=2 * baseline["ups"],
        baseline_lv_critical_per_block=2 * baseline["n_lv_crit"],
        sets_per_block=len(TRAINS) * design.sets_per_train,
        ups_per_block=len(TRAINS) * limits["ups_per_train"],
        lv_critical_per_block=len(TRAINS) * limits["lv_groups_per_train"],
        derated_mw_per_set=derated,
        events=len(cases),
        placements=int(cases.placements.sum()),
        baseline_failures=int((~cases.baseline_supplied).sum()),
        failures=int((~cases.supplied).sum()),
        by_event={
            name: {
                "cases": len(group),
                "baseline_failures": int((~group.baseline_supplied).sum()),
                "failures": int((~group.supplied).sum()),
            }
            for name, group in cases.groupby("event", sort=False)
        },
        min_blackout_mw=cases.loc[cases.event == LOSS, "standby_mw"].min(),
        max_transfer_s=worst.transfer_s,
        ups_margin_s=limits["autonomy_s"] - worst.transfer_s,
        extra_blackout_pairs=len(extra),
        extra_blackout_pair_failures=int((~extra.supplied).sum()),
        extra_blackout_placements=int(extra.placements.sum()),
        extra_blackout_failed_placements=int(extra.failed_placements.sum()),
        capacity_bound=bound,
        assumptions=[
            "Each of two feeds can supply the campus. M1 to M4 correspond to A1, A2, B1 and B2.",
            "For each local outage, test every block position and reserve capacity for all six equal loads.",
            "Grid loads can split over connected paths. The utility capacity cut excludes electrical losses.",
            "Three independent 60 MVA trains per block. Local generation feeds only its own 13.8 kV bus.",
            "Each LV group has three independent UPS-backed inputs. A lost LV group removes its whole train.",
            "IT rides through on live inputs. Islanded generation shares load evenly across live trains.",
            "Isolation time applies to local train transfers and precedes the first generator pickup interval.",
            "50 MW includes UPS losses. Non-UPS auxiliaries can transfer and tolerate the pickup delay.",
            "All available sets start. Half the step allowance at derated power is used each interval.",
            "Full-load battery autonomy available on each train. Recharge deferred during pickup.",
        ],
        exclusions=[
            "Common controls, shared fuel, routing, fire separation, transfer failures and battery ageing.",
            "Motor starting, thermal ride-through, protection, transient stability and power quality.",
            "Cost, physical feasibility and facility certification require separate assessment.",
        ],
    )
    OUT.mkdir(parents=True, exist_ok=True)
    for name, table in (
        ("comparison", cases),
        ("blackout_pairs", extra),
        ("capacity_bound", bound_cases),
        ("pickup", pd.DataFrame(schedule)),
    ):
        table.to_csv(OUT / f"{name}.csv", index=False, float_format="%.6f")
    summary = {
        key: round(value, 6) if isinstance(value, float) else value
        for key, value in summary.items()
    }
    (OUT / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
