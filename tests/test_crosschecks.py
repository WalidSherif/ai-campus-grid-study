"""The saved commercial-tool results still agree with the Python engine, and no result file is empty."""
import numpy as np, pandas as pd, pytest
from gridstudy.crosscheck import etap_check as ec
from gridstudy.core.grid import RESULTS

etap = pytest.mark.skipif(not (RESULTS / "etap" / "LF_Normal").exists(), reason="no saved ETAP exports")


@etap
def test_etap_load_flow_matches():
    d = ec.loadflow()
    assert len(d) == 31 and (d.etap_pct - d.python_pct).abs().max() < 1e-3


@etap
@pytest.mark.parametrize("study,iec", [("SC_IEC_Max", True), ("SC_ANSI", False)])
def test_etap_faults_match(study, iec):
    d = ec.faults(study, iec)
    assert len(d) == 31 and d.filter(like="diff").abs().to_numpy().max() < 0.1


@etap
def test_etap_arc_flash_matches():
    d = ec.arc_flash()
    assert len(d) == 2 and d.diff_2002_pct.abs().max() < 0.1


@pytest.mark.skipif(not (RESULTS / "etap" / "revised" / "SC_IEC_Revised").exists(), reason="no saved ETAP exports of the revised campus")
def test_revised_campus_matches_etap_with_its_transformer_taps():
    b, d = ec.revised()
    assert len(b) == len(d) == 55 and b.difference_pu.abs().max() < 1e-5
    assert d.filter(like="diff").abs().to_numpy().max() < 0.1


def test_powerfactory_harmonic_verdicts_agree():
    d = pd.read_csv(RESULTS / "pf" / "harmonics" / "comparison.csv")
    assert len(d) == 6 and (d.pf_status == d.python_status).all() and (d.pf_totals == d.python_totals).all()


pscad = pytest.mark.skipif(not (RESULTS / "emt" / "pscad" / "comparison_dips.csv").exists(), reason="no saved PSCAD results")


@pscad
def test_pscad_faults_match_matlab():
    d = pd.read_csv(RESULTS / "emt" / "pscad" / "comparison_dips.csv")
    assert len(d) == 32 and (d.rides_through_pscad.astype(int) == d.rides_through_matlab.astype(int)).all()
    assert (d.v_fault_pscad - d.v_fault_matlab).abs().max() < 0.01
    assert d.groupby(["event", "switching", "gfm"]).v_fault_pscad.nunique().min() >= 3      # the grid strength really changes from run to run


@pscad
def test_pscad_weak_grid_limit_matches_matlab():
    d = pd.read_csv(RESULTS / "emt" / "pscad" / "min_scr.csv")
    assert len(d) == 12 and (d.pscad_min_scr - d.matlab_min_scr).abs().max() <= 0.1 + 1e-9


def test_no_result_table_is_empty():
    files = [f for f in RESULTS.rglob("*.csv")]
    bad = [str(f.relative_to(RESULTS)) for f in files if sum(1 for _ in f.open(encoding="utf-8", errors="replace")) < 2]
    assert files and not bad, bad
