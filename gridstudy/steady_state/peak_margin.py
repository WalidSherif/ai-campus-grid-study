"""Optional thermal headroom at the two peaks, using fixed impedances.

Re-solve every event above 95% and identify all branches exceeding 99%.
As in the economic model, changing a rating alone cannot change dispatch,
voltages, MVA flows or losses. Reapply the new limits to both ends of every
branch in each selected solution. Other cases remain bounded by 95%.
"""

import json

import numpy as np
import pandas as pd

from . import peak_support as peak
from . import thermal_margin
from . import voltage_support as light
from ..core.assumptions import ECON
from ..core.grid import RATEA

OUT = peak.OUT
SCREEN = 95.0
TRIGGER = 99.0


def power_flow(c, f, k, peak_hour=True, switch=light.SWITCH):
    """Mirror the published support actions, retaining the full branch flows."""
    case = peak.controlled_case(c, k)[0] if peak_hour else c
    g, result, _ = light.outage_flow(case, f.V, k, f.limits, main_island=True)
    if k in switch and result.converged:
        b, fraction = switch[k]
        if result.vm[b] > light.A.VPOST[1] and g.bus[b, light.BS] > 0:
            g.bus[b, light.BS] *= 1 - fraction
            result = light.solve(g, result.V, limits=result.limits)
    if result.converged and light.slack_excess(g, result)[0] > 1e-3:
        result = light.balanced(g, result.V, rounds=6)
    if not result.converged or max(light.slack_excess(g, result)) > 1e-3:
        raise ValueError("Peak margin replay failed the AC or slack limits")
    return result


def candidates(loadings):
    """All affected elements, including secondary overloads in the same outage."""
    return np.flatnonzero(np.any(loadings > TRIGGER, axis=0)).tolist()


def assess():
    data = pd.read_csv(OUT / "outages.csv")
    keys = ["block", "case", "outage"]
    expected = pd.MultiIndex.from_product([peak.PEAKS, ("reference", "F"), range(3206)])
    if (
        len(data) != len(expected)
        or data.duplicated(keys).any()
        or len(expected.difference(data.set_index(keys).index))
        or not data.status.isin(["ok", "islanded"]).all()
        or not np.isfinite(data.max_loading_pct).all()
        or data.max_loading_pct.gt(100).any()
    ):
        raise ValueError("The margin test requires a solved, complete peak screen")
    selected = data[data.max_loading_pct > SCREEN]
    p = light.Planner(light.apply(light.load_case()))
    records, rates = [], []
    for name in peak.PEAKS:
        reference = None
        for plan in (peak.REFERENCE, light.design()):
            c, f, _ = peak.build(p, name, plan, reference)
            if reference is None:
                reference = c
            rates.append(c.branch[:, RATEA].copy())
            group = selected[(selected.block == name) & (selected.case == plan["tag"])]
            for event in group.itertuples():
                r = power_flow(c, f, event.outage)
                ld = r.loading(c)
                if r.status != event.status or not np.isclose(
                    ld.max(), event.max_loading_pct, atol=1e-5, rtol=0
                ):
                    raise ValueError("The stored peak case and the replay differ")
                records.append((name, plan["tag"], event.outage, ld))
    if len(records) != len(selected) or not records:
        raise ValueError("Check the selection of stressed outages")
    loading = np.array([row[3] for row in records])
    lines = candidates(loading)
    if set(lines) & set(light.frozen_branches()) or any(
        not np.array_equal(rate[lines], p.c.branch[lines, RATEA]) for rate in rates
    ):
        raise ValueError("A margin candidate already has a higher base rating")
    multiplier = 1 + ECON["uprate"]
    revised = loading.copy()
    revised[:, lines] /= multiplier
    rows = []
    for (name, tag, k, ld), after in zip(records, revised, strict=True):
        rows.append(
            {
                "block": name,
                "case": tag,
                "outage": k,
                "outage_label": light.branch_label(p.c, k),
                "branch_before": ld.argmax(),
                "before_pct": ld.max(),
                "branch_after": after.argmax(),
                "after_pct": after.max(),
            }
        )
    investment = [
        {
            "branch": k,
            "label": light.branch_label(p.c, k),
            "original_mva": p.c.branch[k, RATEA],
            "revised_mva": p.c.branch[k, RATEA] * multiplier,
            "peak_pct": loading[:, k].max(),
            "capital_usd": light.uprate_capex(p.c, k),
            "in_light_option": k == thermal_margin.LINE,
        }
        for k in lines
    ]
    cost = sum(x["capital_usd"] for x in investment)
    extra = sum(x["capital_usd"] for x in investment if not x["in_light_option"])
    combined = extra + light.uprate_capex(p.c, thermal_margin.LINE)
    factor = light.crf(ECON["life_grid"])
    summary = {
        "events": len(data),
        "rechecked": len(records),
        "threshold_pct": SCREEN,
        "candidate_threshold_pct": TRIGGER,
        "cases_over_trigger": int((loading.max(axis=1) > TRIGGER).sum()),
        "upgrades": investment,
        "initial_peak_pct": loading.max(),
        "revised_upper_bound_pct": max(SCREEN, revised.max()),
        "capital_usd": cost,
        "annual_usd": cost * factor,
        "extra_to_light_option_usd": extra,
        "combined_margin_capital_usd": combined,
        "combined_margin_annual_usd": combined * factor,
        "added_to_support_package": False,
    }
    return pd.DataFrame(rows), summary


def main():
    replay, summary = assess()
    replay.to_csv(OUT / "rating_sensitivity.csv", index=False)
    (OUT / "rating_sensitivity.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    print(summary, flush=True)


if __name__ == "__main__":
    main()
