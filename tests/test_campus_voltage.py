"""Replay Sonora and Mabank voltage support against each selected AC case."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from gridstudy.core import assumptions as A
from gridstudy.steady_state import campus_voltage as cv
from gridstudy.steady_state import validate as v
from gridstudy.core.grid import BSTAT, load_case
from gridstudy.planning.optimize import profiles
from gridstudy.planning.stage_baseline_plan import apply


@pytest.fixture(scope="module", params=cv.SITES)
def summary(request):
    result = json.loads((cv.location(request.param) / "summary.json").read_text())
    assert result["tag"] == request.param
    return result


def test_intact_replay_and_cost(summary):
    # Rebuild the actual AC states. No DC sensitivities or optimization are needed.
    tag = summary["tag"]
    assert (summary["bus"], summary["external_bus"]) == cv.SITES[tag]
    assert summary["uprates"] == cv.design(tag)["upgrades"]
    p = SimpleNamespace(c=apply(load_case()), prof=profiles())
    intact = cv.intact_screen(p, tag)
    pd.testing.assert_frame_equal(intact, pd.read_csv(cv.location(tag) / "intact.csv"))
    before = intact.loc[intact.statcom_mvar == 0].iloc[0]
    after = intact.loc[intact.selected].iloc[0]
    original = pd.read_csv(v.OUT / "violations.csv").query(
        "tag == @tag and outage == -1"
    )
    if tag == "A":
        assert original.empty and before.n0_new == 0
        assert before.reference_pu < A.VNORM[0]
        assert summary["original_low_voltage"] == "pre-existing"
    else:
        assert len(original) == 1 and original.element.iloc[0] == summary["bus"]
        assert original.block.iloc[0] == cv.EVENING
        assert before.n0_new == 1 and before.reference_pu > A.VNORM[0]
        assert summary["original_low_voltage"] == "new"
        assert summary["original_pu"] == pytest.approx(original.value.iloc[0])
        assert summary["reference_pu"] == pytest.approx(original.value_before.iloc[0])
    assert summary["original_pu"] == pytest.approx(before.voltage_pu)
    assert summary["reference_pu"] == pytest.approx(before.reference_pu)
    assert after.n0_new == 0
    assert before.voltage_pu < A.VNORM[0] < after.voltage_pu < A.VNORM[1]
    assert summary["corrected_pu"] == pytest.approx(after.voltage_pu)
    assert after.injection_mvar == pytest.approx(summary["statcom_mvar"])
    assert summary["capital_usd"] == 5 * 90_000
    assert summary["annual_usd"] == pytest.approx(450_000 * 0.08 / (1 - 1.08**-30))


def test_evening_outage_coverage_and_attribution(summary):
    out = cv.location(summary["tag"])
    outages = pd.read_csv(out / "outages.csv").set_index("outage").sort_index()
    detail = pd.read_csv(out / "attribution.csv")
    expected = np.flatnonzero(load_case().branch[:, BSTAT] > 0)
    np.testing.assert_array_equal(outages.index, expected)
    assert len(outages) == summary["outages"] == 3206
    assert outages.at[2448, "lost_load_mw"] == 0
    assert outages.at[2448, "lost_gen_mw"] == pytest.approx(1236.1)
    assert (outages.lost_load_mw > 0).sum() == 5
    counts = detail.groupby("outage").size().reindex(outages.index, fill_value=0)
    np.testing.assert_array_equal(outages.n_viol, counts)
    assert len(detail) == summary["n1_violations"]
    assert detail.origin.eq("pre-existing").sum() == summary["n1_preexisting"]
    assert detail.origin.eq("marginal").sum() == summary["n1_marginal"]
    assert detail.origin.isin(["new", "worsened"]).sum() == summary["n1_project"]
    assert outages.status.eq("islanded").sum() == summary["n1_islanding"]
    diverged = outages.status.eq("diverged")
    assert diverged.sum() == summary["n1_unresolved"]
    assert (
        outages.also_diverged_in_reference.sum() == summary["n1_unresolved_preexisting"]
    )
    assert (diverged & ~outages.also_diverged_in_reference).sum() == summary[
        "n1_unresolved_project"
    ]
    assert (
        summary["n0_new"]
        == summary["n1_project"]
        == summary["n1_unresolved_project"]
        == 0
    )
    assert summary["status"] == "pass"


def test_other_snapshots_are_exactly_the_saved_plan(summary):
    tag = summary["tag"]
    cases = pd.read_csv(cv.location(tag) / "blocks.csv").set_index("block")
    saved = cv.selected_blocks(tag).set_index("block")
    pd.testing.assert_frame_equal(
        cases.drop(cv.EVENING)[saved.columns], saved.drop(cv.EVENING), check_dtype=False
    )
    assert cases.loc[cv.EVENING, "statcom_mvar"] == cv.MVAR
    assert cases.loc[cv.EVENING, "status"] == summary["status"]
    assert saved.loc[cv.EVENING, "status"] == ("pass" if tag == "A" else "FAIL")
