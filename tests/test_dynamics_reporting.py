"""Regression checks for the status and evidence printed in the study report."""

import pandas as pd
import pytest

from gridstudy.reporting import report


def test_saved_results_distinguish_screens_from_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "DOC", tmp_path)
    trace = report.traceability()
    report.tables(trace)
    rows = trace.set_index("case_id")
    assert rows.at["PF-RMS-1", "status"] == "fail"
    assert "83.3-103.3 ms" in rows.at["PF-RMS-1", "result"]
    assert "53.3-63.3 ms" in rows.at["PF-RMS-1", "result"]
    assert "63.3-73.3 ms" in rows.at["PSSE-RMS-1", "result"]
    assert rows.at["RMS-highRE-GFM", "status"] == "modified fault"
    assert "5/5" in rows.at["RMS-highRE-GFM", "result"]
    assert "half the time step" in rows.at["RMS-peak-GFM", "result"]
    assert "0.005 pu" in rows.at["RMS-highRE-none", "result"]
    assert "58.57 Hz" in rows.at["RMS-peak-none", "result"]
    assert rows.at["AI-RIDE", "status"] == "pass"
    assert rows.at["AI-AREA", "status"] == "fail"
    assert "search ceiling" in rows.at["PV-high-intact", "result"]

    lvrt = rows.loc["EMT-LVRT"]
    assert lvrt.evidence == "results/emt/cases.csv"
    assert lvrt.status == "mixed"
    assert "GFL SCR 2 (0/6), 3 (3/6)" in lvrt.result
    tables = (tmp_path / "tables.md").read_text(encoding="utf-8")
    assert "in step (retry)" in tables and "incomplete" not in tables
    assert "60 s extensions" in tables and "58.57 Hz" in tables


def test_no_completed_runs_cannot_pass():
    aborted = pd.DataFrame(
        [
            {
                "block": "system peak",
                "mode": "GFM battery",
                "finished": False,
                "stable": False,
                "f_nadir": 59.98,
            }
        ]
    )
    result, status, *_ = report._rms_summary(aborted, None)
    assert status == "inconclusive"
    assert "59.98" not in result


@pytest.mark.parametrize(
    "finished, stable, nadir, expected",
    [
        (False, False, 59.80, "inconclusive"),
        (True, False, 59.80, "fail"),
        (True, True, 58.60, "low frequency"),
    ],
)
def test_extended_runs_affect_status_without_double_counting(
    finished, stable, nadir, expected
):
    short = pd.DataFrame(
        [
            {
                "block": "system peak",
                "mode": "grid alone",
                "event": "largest unit trip",
                "finished": True,
                "stable": True,
                "f_nadir": 59.90,
            }
        ]
    )
    long = short.assign(finished=finished, stable=stable, f_nadir=nadir)
    result, status, evidence, _ = report._rms_summary(short, long)
    assert "1/1" in result
    assert status == expected
    assert "results/dynamics/events_long.csv" in evidence


def test_scr_uses_selected_bus_and_detects_missing_threshold(monkeypatch):
    sites = pd.DataFrame(
        {
            "bus": [10, 20],
            "ext": [103, 206],
            "scr_n1": [5.0, 2.5],
            "fault_mva_n1": [5000, 2500],
        }
    )
    monkeypatch.setattr(report, "rd", lambda path: sites)
    monkeypatch.setattr(report, "js", lambda path: {"re_poi": 20})
    limits = pd.DataFrame({"pll_hz": [5, 10], "min_stable_scr": [2.2, 3.1]})
    result, status, _ = report._scr_summary(limits, None, None)
    assert "206" in result and status == "fail"
    limits.loc[1, "min_stable_scr"] = float("nan")
    assert report._scr_summary(limits, None, None)[1] == "inconclusive"


def test_other_events_cannot_certify_the_deep_dip():
    cases = pd.DataFrame(
        [{"event": "dip to 0.5 pu with 30 deg jump, 150 ms", "ride_through": True}]
    )
    assert report._dip_summary(cases)[1] == "not assessed"
