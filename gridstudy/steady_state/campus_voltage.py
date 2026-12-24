"""Test evening-only STATCOMs at Sonora (F/C) and Mabank (A)."""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core import assumptions as A
from ..core import security
from . import validate as v
from ..core.grid import BKV, BSTAT, GBUS, GSTAT, RESULTS, VG, load_case
from ..planning.optimize import Planner, crf
from ..planning.stage_baseline_plan import apply

OUT = RESULTS / "campus_voltage"
EVENING = "evening peak"
# Internal index, external bus number. These are deliberately site-specific
# sensitivities, evaluated separately for each economic dispatch.
SITES = {"F": (232, 3009), "C": (232, 3009), "A": (625, 5061)}
MVAR = 5.0


def location(tag):
    return OUT if tag == "A" else OUT / f"plan_{tag}"


def design(tag):
    """Use the costed uprates and dispatch for the Wadsworth site."""
    re = None if tag == "A" else 311
    with np.load(v.OPT / f"plan_{tag}_1502_{re}.npz") as z:
        upgrades = v.costed_uprates(z, None)
    return {
        "tag": tag,
        "l": 1502,
        "r": re,
        "upgrades": upgrades,
        "bess": 200.0 if tag == "C" else None,
    }


def selected_blocks(tag):
    """Require the same network and plant as the selected four-snapshot screen."""
    plan = json.loads((v.OUT / f"plan_{tag}.json").read_text())
    candidate = design(tag)
    if (
        plan["load_poi"] != candidate["l"]
        or sorted(plan["final_uprates"]) != candidate["upgrades"]
        or plan["statcom"]
        or plan["re_poi"] != candidate["r"]
        or plan["bess_mw"] != (candidate["bess"] or 0)
    ):
        raise ValueError(f"Reassess evening support for the changed Plan {tag}")
    saved = pd.read_csv(v.OUT / "summary.csv")
    blocks = saved.loc[saved.tag.eq(tag) & saved.chosen].copy()
    if sorted(blocks.block) != sorted(v.blocks()):
        raise RuntimeError("Expected the original four selected snapshots")
    return blocks


def run_check(p, tag):
    """Use the costed reference and attribution rules, including unresolved outages."""
    details = {}
    candidate = {**design(tag), "statcom": {SITES[tag][0]: MVAR}}
    previous = security._POOL
    with ProcessPoolExecutor(max_workers=3) as workers:
        security._POOL = workers
        try:
            row, _, case, result = v.check(
                p, EVENING, v.blocks()[EVENING], candidate, diagnostics=details
            )
        finally:
            security._POOL = previous
    if not row["converged"] or not row["converged_ref"]:
        raise RuntimeError("Unsolved evening case or reference")
    outages = details["outage_status"].copy()
    active = np.flatnonzero(case.branch[:, BSTAT] > 0)
    if not np.array_equal(np.sort(outages.outage.to_numpy()), active):
        raise RuntimeError("Incomplete or duplicate outage coverage")
    outages["also_diverged_in_reference"] = outages.outage.isin(
        details["reference_diverged"]
    )
    return row, result, outages, details["attributed"]


def intact_screen(p, tag):
    """Compare independently solved ratings with the same evening reference."""
    bus, external = SITES[tag]
    if (
        p.c.ext[bus] != external
        or ((p.c.gen[:, GBUS] == bus) & (p.c.gen[:, GSTAT] > 0)).any()
    ):
        raise ValueError("Confirm the location and reactive injection of the candidate")
    candidate = design(tag)
    rows = []
    for rating in (0, 1, 2.5, MVAR, 10):
        plan = {**candidate, "statcom": {bus: rating} if rating else {}}
        base, ref, _, case, result, _ = v.solved_pair(p, v.blocks()[EVENING], plan)
        if not (result.converged and ref.converged):
            raise RuntimeError(f"Unresolved intact sensitivity at {rating} Mvar")
        before = {(ty, el) for ty, el, _ in security.violations(base, ref, A.VNORM)}
        after = {(ty, el) for ty, el, _ in security.violations(case, result, A.VNORM)}
        rows.append(
            {
                "statcom_mvar": rating,
                "reference_pu": ref.vm[bus],
                "voltage_pu": result.vm[bus],
                "target_pu": case.gen[-1, VG] if rating else np.nan,
                "injection_mvar": result.Qg[bus],
                "n0_new": len(after - before),
                "n0_preexisting": len(after & before),
                "selected": rating == MVAR,
            }
        )
    return pd.DataFrame(rows)


def screen(p, tag):
    out = location(tag)
    bus, external = SITES[tag]
    print(f"Rechecking Plan {tag} evening outages at {p.c.label(bus)}", flush=True)
    intact = intact_screen(p, tag)
    row, result, outages, attributed = run_check(p, tag)
    print(row, flush=True)
    original = intact.loc[intact.statcom_mvar == 0].iloc[0]
    selected = intact.loc[intact.selected].iloc[0]
    if not np.isclose(result.vm[bus], selected.voltage_pu, atol=1e-8, rtol=0):
        raise RuntimeError(
            "Rating sensitivity and outage study use different intact states"
        )
    existing = original.reference_pu < A.VNORM[0] - 1e-6
    if original.voltage_pu >= A.VNORM[0] - 1e-6:
        raise ValueError(f"Reassess the need for support at {p.c.label(bus)}")
    econ = A.ECON
    capital = MVAR * econ["statcom_per_mvar"]
    summary = {
        **row,
        "tag": tag,
        "bus": bus,
        "external_bus": external,
        "label": p.c.label(bus),
        "kv": p.c.bus[bus, BKV],
        "uprates": design(tag)["upgrades"],
        "original_low_voltage": "pre-existing" if existing else "new",
        "original_n0_new": int(original.n0_new),
        "statcom_mvar": MVAR,
        "target_pu": selected.target_pu,
        "reference_pu": original.reference_pu,
        "original_pu": original.voltage_pu,
        "corrected_pu": result.vm[bus],
        "injection_mvar": result.Qg[bus],
        "outages": len(outages),
        "n0_preexisting": int(selected.n0_preexisting),
        "usd_per_mvar": econ["statcom_per_mvar"],
        "rate": econ["rate"],
        "life_years": econ["life_statcom"],
        "capital_usd": capital,
        "annual_usd": capital * crf(econ["life_statcom"], econ["rate"]),
        "scope": (
            f"Optional evening sensitivity for Plan {tag} at an existing voltage violation."
            if existing else f"Incremental Plan {tag} screen with evening-only support."
        ),
        "limitations": [
            "Idle generators remain connected. The reference includes its costed uprates.",
            "Branch outages only. Loss of the device restores the unsupported operating point.",
            "The 5 Mvar candidate is illustrative. Only this rating receives a full outage screen.",
            "Reactive injection is idealized and capped. Controls and transients are outside scope.",
            "Cost is incremental annualized capital only. Site works, losses and O&M are excluded.",
        ],
    }
    out.mkdir(parents=True, exist_ok=True)
    outages.to_csv(out / "outages.csv", index=False)
    attributed.to_csv(out / "attribution.csv", index=False)
    intact.to_csv(out / "intact.csv", index=False)
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False, default=float) + "\n"
    )


def combine_snapshots(tag):
    """Apply the evening result only to the matching snapshot."""
    out = location(tag)
    summary = json.loads((out / "summary.json").read_text())
    blocks = selected_blocks(tag)
    evening = blocks.block == EVENING
    if (
        summary["tag"] != tag
        or summary["uprates"] != design(tag)["upgrades"]
        or summary["original_n0_new"] != blocks.loc[evening, "n0_new"].item()
    ):
        raise ValueError(f"Evening study and validation inputs differ for Plan {tag}")
    for field in blocks.columns.intersection(summary):
        blocks.loc[evening, field] = summary[field]
    blocks["evidence"] = np.where(
        evening, "evening AC rerun", f"original Plan {tag}, device off"
    )
    blocks.to_csv(out / "blocks.csv", index=False)


def main():
    p = Planner(apply(load_case()))
    for tag in SITES:
        selected_blocks(tag)
        screen(p, tag)
        combine_snapshots(tag)


if __name__ == "__main__":
    main()
