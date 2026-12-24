"""Reconcile the published snapshot with the evidence behind the headline numbers."""

import json
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from gridstudy.crosscheck import etap_check, pscad_collect
from gridstudy.reporting import portfolio, report
from gridstudy import run_all
from gridstudy.planning import stage_optimize
from gridstudy.core.grid import RESULTS, ROOT, load_case


def test_benchmark_identity_and_all_branch_outcomes():
    base = json.loads((RESULTS / "base/summary.json").read_text())
    case = load_case()
    assert case.checksum == base["sha256"], (
        "The selected case differs from the saved study"
    )
    assert len(case.bus) == base["buses"] == 2000
    outcomes = pd.read_csv(RESULTS / "base/n1_status.csv")
    assert sorted(outcomes.outage) == list(range(len(case.branch)))
    assert outcomes.status.value_counts().to_dict() == base["n1_status"]
    assert outcomes.n_viol.sum() == base["n1_violations"]


def test_validation_totals_are_disjoint_and_marginal_evidence_is_complete():
    summary = pd.read_csv(RESULTS / "validate/summary.csv")
    chosen = summary[summary.chosen].set_index(["tag", "block"])
    detail = pd.read_csv(RESULTS / "validate/marginal.csv")
    assert len(chosen) == 12 and chosen.index.is_unique
    assert not detail.duplicated(["tag", "block", "outage", "type", "element"]).any()
    counts = detail.groupby(["tag", "block"]).size()
    assert counts.to_dict() == chosen.n1_marginal[chosen.n1_marginal > 0].to_dict()
    assert (
        chosen.n1_violations
        == chosen.n1_preexisting + chosen.n1_project + chosen.n1_marginal
    ).all()
    assert (
        chosen.n1_unresolved
        == chosen.n1_unresolved_preexisting + chosen.n1_unresolved_project
    ).all()
    for tag, group in chosen.groupby(level="tag"):
        plan = json.loads((RESULTS / f"validate/plan_{tag}.json").read_text())
        assert (group.iteration == plan["chosen_iteration"]).all()
        assert plan["passed"] == group.status.eq("pass").all()
        assert (
            plan["project_issues"]
            == group[["n0_new", "n1_project", "n1_unresolved_project"]].sum().sum()
        )


def test_cost_basis_in_report_matches_raw_annual_charges():
    for path in ("alternatives", "sensitivity"):
        raw = pd.read_csv(RESULTS / f"optimize/{path}.csv")
        recomputed = stage_optimize.total(raw.copy())
        np.testing.assert_allclose(recomputed.net_cost, raw.net_cost, atol=1e-8)
    alt = pd.read_csv(RESULTS / "optimize/alternatives.csv")
    plant = json.loads((RESULTS / "optimize/plant_cost.json").read_text())
    assert stage_optimize.plant_cost(alt) == pytest.approx(plant)
    numbers = portfolio.planning_numbers()
    assert numbers["PlanDirect"] == "1.40"
    assert numbers["PlanObjective"] == "1.40"
    assert numbers["PlanPenalty"] == "0.000"
    assert numbers["MarginalCount"] == "2,740"
    assert numbers["SharedUnsolved"] == "3"


def test_fixed_benchmark_and_updated_cover_use_matching_windows():
    before, after = portfolio.matched_swings()
    assert (round(before), round(after)) == (544, 57)
    before, after = portfolio.matched_swings("dispatch_check")
    assert (round(before), round(after)) == (508, 57)


def test_latex_error_preserves_the_published_pdf_and_diagnostic(tmp_path, monkeypatch):
    published = tmp_path / "published.pdf"
    published.write_bytes(b"previous version")
    monkeypatch.setattr(portfolio, "TEX", tmp_path)
    monkeypatch.setattr(portfolio, "engine", lambda: ["tectonic"])
    failure = subprocess.CompletedProcess(
        [], 1, stdout="", stderr="Unable to find standard directories"
    )
    with (
        patch.object(portfolio.subprocess, "run", return_value=failure),
        pytest.raises(SystemExit, match="Unable to find standard directories"),
    ):
        portfolio.compile_pdf("report.tex", published)
    assert published.read_bytes() == b"previous version"


def test_generated_evidence_has_unique_cases_and_resolvable_paths(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(report, "DOC", tmp_path)
    matrix = report.traceability()
    assert matrix.case_id.is_unique
    assert matrix[matrix.region == "UAE"].status.eq("not assessed").all()
    for evidence in matrix.evidence:
        for path in evidence.split(", "):
            assert (ROOT / path).exists(), path
    statuses = matrix.set_index("case_id").status
    assert statuses["VAL-A-N0"] == "pass"
    assert statuses["VAL-F-N0"] == statuses["VAL-C-N0"] == statuses["VAL-F-OFF"] == "fail"
    assert statuses["VAL-F-EVE"] == statuses["VAL-C-EVE"] == "pass"
    assert statuses["CAMP-PAIR"] == statuses["CAMP-LOCAL"] == "fail"
    assert statuses["CAMP-MAIN"] == statuses["CAMP-PATH"] == "pass"
    assert statuses["OPT-FLOWS"] == "pass"
    assert statuses["VAL-F-N1"] == "pass"
    assert statuses["CAMP-RED-2N"] == "pass"
    assert statuses["CAMP-BACKUP"] == statuses["CAMP-MAINT"] == "fail"
    assert statuses["VAL-F-FIX"] == statuses["VAL-A-FIX"] == "pass"
    assert statuses["CAMP-3PATH"] == "pass" and statuses["CAMP-3OUT"] == "fail"
    assert statuses["BENCH-PSSE"] == statuses["MATCH-PF"] == statuses["LONG-PF"] == "pass"
    assert statuses["BENCH-PF"] == "fail"  # Deliberately unmatched saturation settings.
    assert statuses["SITE-ERA5"] == "reported"
    assert statuses["SITE-SAME"] == statuses["MARGIN-PK"] == "reported"
    assert statuses["TRIP-NEW"] == "fail" and statuses["TRIP-PLUS"] == "pass"
    assert statuses["VAL-PEAK"] == "pass"
    assert statuses["GFM-RETRY"] == statuses["GFM-BOTH"] == "pass"
    assert statuses["GFM-INIT"] == statuses["GFM-STEP"] == "inconclusive"
    assert statuses["GFM-DUTY"] == "screen only"
    saved = pd.read_csv(ROOT / "docs/report/traceability.csv").fillna("")
    pd.testing.assert_frame_equal(matrix, saved)


def test_reader_links_resolve():
    for doc in [
        ROOT / "README.md",
        ROOT / "CHANGELOG.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "THIRD_PARTY.md",
        ROOT / "results/README.md",
        ROOT / "results/peak_support/README.md",
        ROOT / "data/control_benchmark/README.md",
        ROOT / "docs/review.md",
        ROOT / "docs/report/brief.md",
        ROOT / "docs/crosscheck/README.md",
        ROOT / "data/weather/README.md",
        ROOT / "results/fault_benchmark/README.md",
        ROOT / "results/rms_recovery/README.md",
        *(ROOT / "results" / f / "README.md" for f in ("reserve", "reserve_check", "standby_options", "fault_study", "integrated", "economics", "emt/fault_plant")),
    ]:
        for target in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if not target.startswith(("https://", "http://", "#")):
                assert (doc.parent / target.split("#")[0]).exists(), (doc.name, target)


@pytest.mark.parametrize(
    "args",
    [
        ["--only", "base,bogus"],
        ["--only", "base,"],
        ["--from", "missing"],
        ["--from", "base", "--only", "campus"],
    ],
)
def test_invalid_cli_never_starts_a_partial_run(args):
    with (
        patch.object(run_all.subprocess, "run") as runner,
        pytest.raises(SystemExit) as error,
    ):
        run_all.main(args)
    assert error.value.code == 2
    runner.assert_not_called()


def test_stage_inventory_does_not_execute_jobs(capsys):
    with patch.object(run_all.subprocess, "run") as runner:
        run_all.main(["--list"])
    runner.assert_not_called()
    output = capsys.readouterr().out
    assert "portfolio" in output and "etap_raw" in output
    assert "etap_model" not in {name for name, *_ in run_all.STAGES}


def test_no_stage_reads_the_result_of_a_later_stage():
    """The reserve check needs the intake of the revised campus. It used to run first and took the saved file of an older run."""
    order = {name: i for i, (name, *_) in enumerate(run_all.STAGES)}
    needs = {
        "standby_options": ["campus", "standby"], "campus_revised": ["campus", "standby_options"], "rms_recovery": ["validate", "dynamics"],
        "reserve_check": ["reserve", "campus_revised", "voltage_support", "peak_support"], "frequency_check": ["reserve_check"], "fault_study": ["dynamics_long", "rms_recovery"],
        "integrated": ["reserve", "campus_revised"], "other_blocks": ["integrated"], "integrated_dynamics": ["integrated"], "integrated_fault": ["integrated", "fault_study"],
        "fault_plant": ["integrated_fault"], "final_check": ["integrated"], "economics": ["integrated", "standby_options", "reserve"], "report": ["fault_benchmark", "rms_recovery", "vendor_compare", "economics"],
    }
    for stage, inputs in needs.items():
        assert all(order[i] < order[stage] for i in inputs), stage


def test_etap_pairs_by_bus_and_rejects_missing_rows(tmp_path, monkeypatch):
    expected = etap_check.arc_flash()
    for year in (2002, 2018):
        relative = Path(f"AF_{year}") / "BusArcFlash.csv"
        rows = pd.read_csv(etap_check.E / relative)
        target = tmp_path / relative
        target.parent.mkdir()
        (rows if year == 2002 else rows.iloc[::-1]).to_csv(target, index=False)
    monkeypatch.setattr(etap_check, "E", tmp_path)
    pd.testing.assert_frame_equal(etap_check.arc_flash(), expected)
    rows.iloc[:1].to_csv(target, index=False)
    with pytest.raises(ValueError, match="different buses"):
        etap_check.arc_flash()


def test_unmatched_pscad_or_matlab_trials_cannot_disappear():
    cases = pd.DataFrame({"scr": [2, 3], "v": [0.1, 0.2]})
    paired = pscad_collect.paired_results(cases, cases.iloc[::-1], ["scr"])
    assert paired.v_pscad.equals(paired.v_matlab)
    with pytest.raises(ValueError, match="Unmatched"):
        pscad_collect.paired_results(cases, cases.iloc[:1], ["scr"])
    with pytest.raises(pd.errors.MergeError):
        pscad_collect.paired_results(cases, cases.iloc[[0, 0]], ["scr"])


def test_uniformly_truncated_pscad_exports_are_rejected(tmp_path):
    (tmp_path / "grid.csv").write_text("1,3,10,1,1\n")
    (tmp_path / "run_0001.csv").write_text("1,1,1,1,1\n2,1,1,1,1\n")
    with pytest.raises(SystemExit, match="incomplete"):
        pscad_collect.part(tmp_path, [(0, 3, 10)], "dip1")
