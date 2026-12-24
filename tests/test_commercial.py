"""Check published comparisons against the saved exports without starting licensed tools."""

import json

import numpy as np
import pandas as pd
import pytest

from gridstudy.crosscheck import rms_crosscheck as rms
from gridstudy.core.grid import RESULTS
from gridstudy.crosscheck.pf_plan import SLUG


def paired_exports(folder, stem, tool, key, expected_count):
    """An inner join on its own could hide a missing bus or a failed contingency."""

    def read(suffix):
        table = pd.read_csv(folder / f"{stem}_{suffix}.csv")
        assert len(table) == expected_count
        assert table[key].notna().all()
        return table.set_index(key, verify_integrity=True).sort_index()

    python, vendor = read("python"), read(tool)
    pd.testing.assert_index_equal(python.index, vendor.index)
    return python, vendor


def test_powerfactory_plan_f_sample_and_maxima():
    folder = RESULTS / "pf" / "plan_F"
    summary = pd.read_csv(folder / "comparison_loadflow_n1.csv").set_index(
        "hour", verify_integrity=True
    )
    assert set(summary.index) == set(SLUG)
    sampled = set()
    for hour, slug in SLUG.items():
        row = summary.loc[hour]
        py, pf = paired_exports(folder, f"{slug}_bus", "pf", "bus", 2000)
        dv = (py.vm - pf.vm).abs()
        assert dv.notna().all() and dv.max() == pytest.approx(row.max_dv_pu)
        assert dv.max() < 2.2e-5
        py, pf = paired_exports(folder, f"{slug}_n1", "pf", "k", 60)
        sampled.update(py.index)
        assert py.converged.all() and pf.converged.eq(1).all()
        assert (
            row.outages_solved_python == row.outages_solved_pf == row.outages == len(py)
        )
        delta = (py.max_loading - pf.max_loading).abs()
        assert delta.notna().all() and delta.max() == pytest.approx(
            row.n1_max_dloading_pct
        )
        assert delta.max() < 0.00061
    assert (
        len(sampled) == 62
    )  # The same branch can be sampled at several operating points.


@pytest.mark.parametrize("tag", ["sync", "ibr"])
def test_powerfactory_fault_quantities_and_coverage(tag):
    folder = RESULTS / "pf" / "plan_F"
    summary = pd.read_csv(folder / "comparison_faults.csv")
    stats = summary[summary.converters == (tag == "ibr")].set_index(
        "quantity", verify_integrity=True
    )
    py = pd.read_csv(folder / "peak_sc_python.csv").set_index(
        "bus", verify_integrity=True
    )
    three = pd.read_csv(folder / f"peak_sc_pf_k3_{tag}.csv").set_index(
        "bus", verify_integrity=True
    )
    single = pd.read_csv(folder / f"peak_sc_pf_k1_{tag}.csv").set_index(
        "bus", verify_integrity=True
    )
    assert set(py.index) == set(three.index) == set(single.index)
    z1 = np.hypot(three.r, three.x)
    z_error = 100 * (z1 / py[f"z1_{tag}"] - 1).abs()
    assert len(z_error) == stats.at["fault impedance Z1", "buses"] == 2000
    assert z_error.notna().all() and z_error.max() == pytest.approx(
        stats.at["fault impedance Z1", "max_pct"]
    )
    v_before = np.sqrt(3) * z1 * three.ka / py.kv
    i_error = 100 * (single.ka / v_before / py[f"k1_{tag}"] - 1).abs()[py.kv >= 60]
    assert len(i_error) == stats.at["line-to-ground current", "buses"] == 1551
    assert i_error.notna().all() and i_error.max() == pytest.approx(
        stats.at["line-to-ground current", "max_pct"]
    )


@pytest.mark.parametrize("slug, failed", [("peak", []), ("highre", [23])])
def test_psse_matches_python_including_failed_outages(slug, failed):
    folder = RESULTS / "psse"
    py, psse = paired_exports(folder, f"planF_{slug}_bus", "psse", "bus", 28)
    np.testing.assert_allclose(py.vm, psse.vm, atol=1.4e-7, rtol=0, equal_nan=False)
    py, psse = paired_exports(folder, f"planF_{slug}_n1", "psse", "k", 15)
    assert (
        py.index[~py.converged].tolist()
        == psse.index[psse.converged == 0].tolist()
        == failed
    )
    columns = py.filter(regex=r"^v\d+$").columns
    assert len(columns) == 28
    np.testing.assert_allclose(
        py.drop(failed)[columns],
        psse.drop(failed)[columns],
        atol=5e-5,
        rtol=0,
        equal_nan=False,
    )


@pytest.mark.parametrize(
    "suffix, expected",
    [
        ("_3cycle", "FAIL"),
        ("", "FAIL (only ANDES loses synchronism)"),
    ],
)
def test_rms_status_from_waveforms(suffix, expected):
    folder = RESULTS / "pf"
    pf = rms.read_pf(folder / f"ninebus_rms_powerfactory{suffix}.csv")
    an = pd.read_csv(folder / f"ninebus_rms_andes{suffix}.csv")
    actual = rms.compare(pf, an)
    saved = pd.read_csv(folder / "rms_comparison.csv")
    saved = saved[saved.case.str.startswith("3-cycle" if suffix else "5-cycle")]
    assert actual.status.eq(expected).all()
    pd.testing.assert_frame_equal(actual, saved[actual.columns].reset_index(drop=True))


def test_nine_bus_clearing_timestamps_and_elapsed_times():
    pf = pd.read_csv(RESULTS / "pf" / "cct_comparison.csv")
    psse = pd.read_csv(RESULTS / "psse" / "ninebus_cct_psse.csv")
    # The standalone PSS/E three-cycle trace starts at zero, outside this sweep.
    psse = psse[psse.t_clear > 0.05]
    start = json.loads((RESULTS / "pf" / "rms_summary.json").read_text())[
        "fault_applied_s"
    ]
    times = json.loads((RESULTS / "psse" / "ninebus_cct.json").read_text())
    for tool, data, angle, elapsed_ms in [
        ("powerfactory", pf, "powerfactory_max_swing", [83.3, 103.3]),
        ("psse", psse, "max_swing_deg", [63.3, 73.3]),
        ("andes", pf, "andes_max_swing", [53.3, 63.3]),
    ]:
        bracket = rms.cct(
            data[["t_clear", angle]].dropna().itertuples(index=False, name=None)
        )
        assert list(bracket) == times[tool]
        np.testing.assert_allclose((np.array(bracket) - start) * 1000, elapsed_ms)


def test_pscad_thresholds_follow_recorded_scr_sweep():
    folder = RESULTS / "emt" / "pscad"
    runs = pd.read_csv(folder / "scr_runs.csv")
    limits = pd.read_csv(folder / "min_scr.csv").set_index(
        ["pll_hz", "xr"], verify_integrity=True
    )
    assert len(runs) == 79 and not runs.duplicated(["pll_hz", "xr", "scr"]).any()
    assert runs.stable.equals((runs.ripple < 0.004) & ((runs.p - 1).abs() < 0.05))
    for key, group in runs.groupby(["pll_hz", "xr"]):
        # A stable point below a later unstable point does not define the limit.
        last_bad = group.loc[~group.stable, "scr"].max()
        higher = group if pd.isna(last_bad) else group[group.scr > last_bad]
        assert higher.scr.min() == pytest.approx(limits.at[key, "pscad_min_scr"])
    assert (limits.pscad_min_scr - limits.matlab_min_scr).abs().max() <= 0.05 + 1e-9


def test_comparison_chart_separates_percentage_points_and_relative_errors():
    from gridstudy.reporting.figures import agreement_table

    table = agreement_table()
    absolute = table.check.str.contains("voltage|loading")
    assert absolute.sum() == 4 and table.loc[absolute, "unit"].eq("pp").all()
    assert table.loc[~absolute, "unit"].eq("%").all()
    impedance = table[table.check.str.contains("|Z1|", regex=False)]
    assert impedance.largest_difference.item() == pytest.approx(0.00196195, abs=1e-8)


def test_voltage_curves_use_each_cases_own_starting_load(monkeypatch):
    from gridstudy.reporting import figures

    # Intercept the figure before save so the test never rewrites the published plots.
    captured = {}
    monkeypatch.setattr(figures, "save", lambda fig, name: captured.update({name: fig}))
    figures.pv()
    fig = captured["pv_curves"]
    try:
        for axis in fig.axes:
            starts = {line.get_label(): line.get_xdata()[0] for line in axis.lines}
            for state in ("intact", "one line out"):
                assert starts[f"without project, {state}"] == 0
                assert starts[f"plan F, {state}"] == 300
    finally:
        figures.plt.close(fig)
