"""One test or more for every fault that the independent review of the final design found and that was corrected."""
import inspect
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from gridstudy import compare_runs
from gridstudy.campus_design import campus, campus_revised
from gridstudy.core.grid import RESULTS
from gridstudy.crosscheck import fault_plant, final_check
from gridstudy.planning import selection
from gridstudy.stability import fault_emt, integrated_fault


def csv(name):
    return pd.read_csv(RESULTS / name)


def js(name):
    return json.loads((RESULTS / name).read_text())


# ---- which plan the study uses ---------------------------------------------------------------------------------------
def table(other, gap):
    return pd.DataFrame(dict(tag=["F", "F"], load_poi=[1.0, 2.0], re_poi=[9.0, 9.0], net_cost=[5.0, other], bound_gap_usd=[gap, gap]))


def test_a_site_changes_only_for_a_proven_saving():
    first = pd.DataFrame(dict(tag=["F", "F"], load_poi=[1.0, 2.0], re_poi=[9.0, 9.0], net_cost=[1.0, 2.0]))
    assert selection.chosen(table(4.0, 2e6), "F", first).load_poi == 1  # 1 million cheaper, 2 million of uncertainty
    assert selection.chosen(table(2.5, 2e6), "F", first).load_poi == 2  # 2.5 million cheaper: certain
    assert selection.chosen(table(4.0, 0.0), "F", first).load_poi == 2  # an exact solution leaves no doubt


def test_every_stage_uses_the_same_plan():
    from gridstudy.steady_state.integrated import selected

    f = selection.chosen(csv("reserve/alternatives.csv"), "F")
    s = selected()
    assert (s["l"], s["r"], s["bess_mw"]) == (f.load_poi, f.re_poi, f.bess_mw)
    assert js("economics/summary.json")["plan_f"]["net_musd_yr"] == pytest.approx(f.net_cost)
    assert set(csv("reserve/sensitivity.csv").query("tag.str.endswith('|F')", engine="python").load_poi) == {f.load_poi}


# ---- the largest station ---------------------------------------------------------------------------------------------
def test_the_loss_of_the_whole_nuclear_station_stays_an_open_limit():
    t, a = csv("reserve/station.csv"), csv("reserve/alternatives.csv")
    assert not t.covered.any() and not t.feasible.iloc[-1]
    last = t.iloc[-1]
    assert last.reserve_needed_mw > last.spare_capacity_mw  # the reason: too little free capacity in one hour
    assert a.station_loss_mw.max() == pytest.approx(t.loss_mw.iloc[0]) and a.station_highest_hz.max() < 59.3


# ---- costs -----------------------------------------------------------------------------------------------------------
def test_uprates_of_the_published_grid_are_in_the_cost_table():
    c, b = csv("economics/costs.csv").set_index("item"), js("optimize/baseline_plan.json")
    row = c.loc["uprates the grid needs before any project"]
    assert len(b["upgrades"]) == 160 and row.revised_capital_musd == pytest.approx(b["cost"]["capex_grid"] / 1e6) and row.level == "shared grid measures"


def test_shared_uprates_and_plan_uprates_add_up_without_double_counting():
    c, a = csv("economics/costs.csv").set_index("item"), csv("reserve/alternatives.csv")
    f = selection.chosen(a, "F")
    parts = ["further uprates without the project, before the reserve rule", "primary reserve for the largest single loss, with or without the project", "line and transformer uprates against the grid without the project"]
    assert c.loc[parts].revised_capital_musd.sum() == pytest.approx(f.cost_capex_grid / 1e6)


def test_the_overload_penalty_is_shown_apart_from_real_cost():
    s = csv("economics/sensitivity.csv")
    assert "net_overload" in s and set(js("economics/summary.json")["plant_loss_line_limits"]) == {"real_musd_yr", "penalty_musd_yr"}


# ---- both plants at the faulted bus ----------------------------------------------------------------------------------
def test_the_circuit_holds_both_plants_and_the_retuned_loop_keeps_them_damped():
    d = csv("integrated/fault_strength.csv")
    of = lambda loop, plants: d[(d.name == js("integrated/severe_fault.json")["selected"]) & (d.current_loop == loop) & (d.plants == plants)].set_index("network_impedance").mode_damping_pct
    assert of("original", 1)[1.5] > 5 > 0 > of("original", 2)[1.5]  # one plant alone hid the oscillation
    assert (of("retuned", 2)[lambda x: x.index <= 2] >= fault_emt.STEADY["damping_pct"]).all()


def test_the_current_loop_follows_the_written_rule():
    for name, chosen in (("fault_study/current_loop.csv", js("fault_study/selection.json")), ("integrated/fault_current_loop.csv", js("integrated/severe_fault.json"))):
        d = csv(name)
        assert fault_emt.choose_loop(d) == {k: pytest.approx(v) for k, v in chosen["current_loop"].items()}
        old = d[(d.current_loop_hz == 300) & (d.feed_forward_hz == 400)].iloc[0]
        assert old[[f"damping_pct_{z:g}" for z in fault_emt.LOOP_IMPEDANCE]].min() < 0 and not old.selected


def test_the_trigger_lies_above_the_rise_that_each_plant_causes_itself():
    d = csv("integrated/severe_fault.csv")
    rise = d[d.disturbance == "severe fault"][["own_rise_re", "own_rise_315"]].max().max()
    from gridstudy.stability.rms_solver import REGC

    assert 0.1 < rise < REGC["vrise"]


# ---- harmonics -------------------------------------------------------------------------------------------------------
def test_each_harmonic_order_has_its_own_limit():
    assert [campus.order_limit(h, 30) for h in (3, 5, 11, 17, 23, 35, 49)] == [2.0, 2.0, 1.0, 0.75, 0.30, 0.15, 0.15]
    assert campus.order_limit(5, 20) == 1.0 and campus.order_limit(5, 60) == 3.0
    x = campus.order_check({5: 1.0, 23: 0.31, 35: 0.14}, 30)
    assert x["orders_over"] == "23" and x["worst_order"] == 23


def test_no_harmonic_case_is_called_compliant_while_an_order_is_over():
    for name in ("campus/harmonics.csv", "standby_options/revised_harmonics.csv"):
        d = csv(name)
        assert (d.totals == "pass").sum() == 1 and not (d.status == "pass").any() and d.orders_over.notna().all()


# ---- outage study ----------------------------------------------------------------------------------------------------
def test_powerfactory_repeats_the_most_severe_outages():
    e = csv("integrated/outages.csv").query("case == 'F' and status == 'ok'")
    for name, slug in final_check.pf_plan.SLUG.items():
        k = set(csv(f"pf/final/{slug}_n1_pf.csv").k)
        assert set(e[e.block == name].nlargest(10, "max_loading_pct").outage) <= k


def test_outage_loading_in_current_stays_within_the_rating():
    d, e = csv("integrated/security.csv"), csv("integrated/outages.csv")
    assert d.n1_current_pct.max() == pytest.approx(e.max_current_pct.max()) and d.n1_current_pct.max() < 100
    assert e[e.max_loading_pct > 85].max_current_pct.notna().all()


# ---- voltage and ratings of the final grid ---------------------------------------------------------------------------
def test_all_voltage_support_stays_in_service_and_low_load_needs_it():
    from gridstudy.stability.reserve_check import support
    from gridstudy.steady_state import peak_support, voltage_support

    assert support() == {**voltage_support.DEVICES, **peak_support.EXTRA}
    d = csv("integrated/low_load_voltage.csv")
    n = d.groupby(["case", "support"]).violations.sum().unstack()
    assert (n["peak devices off"] > 0).all()                               # why the devices stay on
    assert (n["all devices on, bank at Alice switched"] == 0).all()


def test_the_exported_final_grid_has_the_ratings_of_the_outage_screen():
    m = csv("integrated/margin_uprates.csv").set_index("branch").revised_mva
    assert (csv("integrated/margin_uprates.csv").eval("present_mva > original_mva")).any()   # one line needs a second step
    for slug in final_check.pf_plan.SLUG.values():
        b = csv(f"pf/final/{slug}_branch_python.csv").set_index("k").rate
        assert np.allclose(b[m.index], m, rtol=1e-4)


def test_new_statcoms_use_the_current_limited_model():
    s = integrated_fault.converters("once", False, {5: 100.0, 9: 50.0})
    assert {5, 9, integrated_fault.fs.NEAR} == set(s["override"]) and all(q["quick"] == 2.0 for q in s["override"].values())


def test_the_fault_control_follows_the_written_rule():
    """Every fault and the circuit passed, then fewest changes, then lowest voltage."""
    a, c, s = csv("integrated/fault_candidates.csv"), csv("integrated/fault_circuit.csv"), js("integrated/severe_fault.json")
    c = c[c.current_loop == "retuned"]
    ok = a.groupby("name").accepted.all() & c.groupby("name").circuit_ok.all()
    best = a[a.name.map(ok) & (a.fault == "original")].sort_values(["changes", "v_poi_peak"]).name.iloc[0]
    assert s["selected"] == best and set(s["accepted"]) == set(ok[ok].index)


# ---- repeatability ---------------------------------------------------------------------------------------------------
def test_no_stage_starts_psse_by_itself():
    assert inspect.signature(campus_revised.main).parameters["psse"].default is False
    assert csv("standby_options/check_faults.csv").query("case in ('minimum', 'maximum')").psse_ka.notna().all()
    assert csv("standby_options/check_load_flow.csv").tool.str.startswith("PSS").any()


def test_the_first_campus_fault_comparison_follows_the_present_python_results():
    a, b = csv("pf/campus_sc_comparison.csv"), csv("campus/faults.csv").set_index(["case", "bus"]).ik3_ka
    assert np.allclose(a.python_ik3_ka, [b[k] for k in zip(a.case, a.bus)], atol=0.006)


def test_the_plant_comparison_runs_without_the_raw_program_files(tmp_path, monkeypatch):
    shutil.copy(fault_plant.OUT / "waves.npz", tmp_path)
    monkeypatch.setattr(fault_plant, "OUT", tmp_path)  # as in a fresh copy of the repository: no raw files
    for program in ("python", "matlab", "pscad"):
        w = fault_plant.load(program, "selected")
        assert len(w["v"]) == len(w["t"]) and np.isfinite(w["v"]).all()
    with pytest.raises(FileNotFoundError):
        fault_plant.load("pscad", "a case that was never run")


def test_two_result_folders_are_compared_value_by_value(tmp_path):
    for k, v in (("a", 1.0), ("b", 1.0 + 1e-9), ("c", 1.02)):
        pd.DataFrame(dict(x=[v, 2.0], name=["p", "q"], seconds=[ord(k), 1])).to_csv(tmp_path / f"{k}.csv", index=False)
    f = lambda n: compare_runs.compare(tmp_path / "a.csv", tmp_path / f"{n}.csv")["status"]
    assert f("a") == f("b") == "equal" and f("c") == "different"  # run times do not count
    pd.DataFrame(dict(x=[1.0])).to_csv(tmp_path / "d.csv", index=False)
    assert f("d") == "different fields"
    for k, v in (("a", "[('thermal', 481, 100.31211676083949)]"), ("e", "[('thermal', 481, 100.31211676083943)]"), ("g", "[('thermal', 481, 100.41)]"), ("h", "[('thermal', 482, 100.31211676083949)]")):
        pd.DataFrame(dict(name=[v])).to_csv(tmp_path / f"{k}.csv", index=False)
    assert (f("e"), f("g"), f("h")) == ("equal", "within 0.1 %", "different")  # numbers inside a text count as numbers, the rest has to match


def test_a_schedule_with_every_other_unit_at_full_output_can_still_be_balanced():
    """In block 13 all running units without a governor are at full output. The last 2 MW of losses then come from a small idle
    unit, and the reserve stays as scheduled. The step used to stop here, so this block had no simulated trip."""
    from gridstudy.core.grid import GSTAT, PG, PMAX
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.stability import reserve_check as rc

    p = planner()
    c, r, _ = rc.secured_case(p, "reference", None, None, 13, statcom=rc.support())
    with np.load(rc.PLAN / "plan_reference_None_None.npz") as z:
        units, live, plan = z["gens"][z["units"]], z["commit"][:, 13] > 0.5, z["dispatch"][z["units"], 13]
        others = np.setdiff1d(z["gens"][z["dispatch"][:, 13] < 1e-6], units)
    assert r.converged and np.abs(c.gen[units[live], PG] - plan[live]).max() < 1e-9
    started = others[c.gen[others, GSTAT] > 0]
    assert len(started) == 1 and 1 < c.gen[started[0], PG] <= c.gen[started[0], PMAX] < 10


def test_no_unit_stays_at_a_reactive_limit_that_no_longer_binds():
    """In block 2 the power flow used to stop releasing units after seven rounds. About 100 stayed at their absorbing limit with
    a voltage up to 0.2 pu below the set point, and the result was still reported as converged."""
    from gridstudy.core.grid import GBUS, GSTAT, VG
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.stability import reserve_check as rc

    c, r, _ = rc.secured_case(planner(), "reference", None, None, 2, statcom=rc.support())
    on = c.gen[:, GSTAT] > 0
    vset = np.ones(len(c.bus))
    vset[c.gen[on, GBUS].astype(int)] = c.gen[on, VG]
    low, high = r.limits
    assert r.converged and not (low & (r.vm < vset - 1e-4)).any() and not (high & (r.vm > vset + 1e-4)).any()
    assert r.vm.min() > 0.9


def test_opened_banks_close_again_when_the_voltage_falls_below_the_normal_range():
    """Opening every bank near a high voltage left up to 68 buses below 0.95 pu in blocks that had no outage screen."""
    from gridstudy.core.grid import BKV
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.steady_state import integrated

    p = planner()
    c, f, _ = integrated.case(p, 4, "reference")
    d, g, _ = integrated.case(p, 4, "F", c)
    for case, flow in ((c, f), (d, g)):
        v = flow.vm[case.bus[:, BKV] > 60]
        assert flow.converged and 0.95 <= v.min() and v.max() <= 1.05 + 1e-6


def test_an_existing_bank_switches_when_an_outage_leaves_a_voltage_limit():
    """The bank positions were chosen for four operating points. In another block an outage can need a bank in another position."""
    from gridstudy.core.grid import BS
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.steady_state import integrated, other_blocks

    p = planner()
    c, f, _ = integrated.case(p, 0, "reference")
    full = np.maximum(np.r_[p.c.bus[:, BS], np.zeros(len(c.bus) - len(p.c.bus))], c.bus[:, BS])
    for k, low in ((3187, True), (493, False)):  # Teague to Streetman ends at 0.87 pu, Rio Grande City to Edinburg at 1.12 pu
        e = dict(zip(other_blocks.COLS, other_blocks.evaluate(c, f, k, full), strict=True))
        steps = {int(b): x for b, x in json.loads(e["banks_mvar"]).items()}
        assert e["violations_before_switching"] > 0 and (e["first_vmin"] < 0.90 if low else e["first_vmax"] > 1.10)
        assert e["violations"] == [] and e["min_voltage"] >= 0.90 and e["max_voltage"] <= 1.10
        assert steps and all((x > 0) == low and 0 <= c.bus[b, BS] + x <= full[b] + 0.01 for b, x in steps.items())
    assert dict(zip(other_blocks.COLS, other_blocks.evaluate(c, f, 0, full)))["banks_mvar"] == ""  # an outage without a violation moves nothing


def test_a_rating_step_changes_the_loading_and_not_the_flow():
    """The other blocks repeat only the outages whose highest loading or current was on an uprated branch."""
    from gridstudy.core.grid import BS, RATEA
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.steady_state import integrated, other_blocks

    p = planner()
    c, f, _ = integrated.case(p, 9, "reference", margin=integrated.DESIGN)
    full = np.maximum(np.r_[p.c.bus[:, BS], np.zeros(len(c.bus) - len(p.c.bus))], c.bus[:, BS])
    a = dict(zip(other_blocks.COLS, other_blocks.evaluate(c, f, 636, full)))  # Gregory to Taft
    hot = json.loads(a["above_margin"])
    assert a["max_loading_pct"] > 99 and str(a["loading_branch"]) in hot
    m = integrated.margin_ratings()
    c.branch[m.index, RATEA] = m
    b = dict(zip(other_blocks.COLS, other_blocks.evaluate(c, f, 636, full)))
    assert b["above_margin"] == "" and b["max_loading_pct"] <= integrated.MARGIN
    assert (a["min_voltage"], a["max_voltage"]) == pytest.approx((b["min_voltage"], b["max_voltage"]), abs=1e-9)


def test_the_calculated_effect_of_a_bank_matches_a_small_step_of_the_power_flow():
    """The bank that switches is chosen by its calculated effect on the worst bus, so this effect has to be right."""
    from gridstudy.core.acpf import solve
    from gridstudy.core.grid import BKV, QD
    from gridstudy.core.security import outage_flow
    from gridstudy.planning.stage_optimize import planner
    from gridstudy.steady_state import integrated, other_blocks

    c, f, _ = integrated.case(planner(), 4, "reference")
    g, r, _ = outage_flow(c, f.V, 134, f.limits, main_island=True)  # Savoy to Bells, where the nearest banks are not enough
    worst = int(np.where(g.bus[:, BKV] > 60, r.vm, 9.0).argmin())
    gain = other_blocks.effect(g, r, worst)
    for b in np.argsort(-gain)[:3]:
        d = g.copy()
        d.bus[b, QD] -= 1.0
        assert solve(d, r.V, limits=r.limits).vm[worst] - r.vm[worst] == pytest.approx(gain[b], rel=0.02)


# ---- converter settings on the rating of the plant ---------------------------------------------------------------------
def test_the_switch_converts_the_five_settings_that_andes_leaves_on_100_mva(monkeypatch):
    from gridstudy.stability import dynamics as dy

    class Recorder:
        def __init__(self):
            self.used = {}

        def add(self, model, param_dict=None, **k):
            self.used[model] = {**(param_dict or {}), **k}
            return "x"

    def settings(on):
        monkeypatch.setattr(dy, "MACHINE_BASE", on)
        rec = Recorder()
        dy._ibr(rec, "g", 1, 880.0, "T", 1.0)
        return {k: v for m in rec.used.values() for k, v in m.items()}

    raw, converted = settings(False), settings(True)
    changed = {k for k in raw if isinstance(raw[k], float) and raw[k] != converted[k]}
    assert changed == {"Kqv", "Iqh1", "Iql1", "Rrpwr", "Lvpl1", "Khv"}
    assert all(converted[k] == pytest.approx(8.8 * raw[k]) for k in changed)
    audit = csv("fault_study/base_audit.csv")
    left = set(audit[(~audit.converted) & audit.model.isin(["REECB1", "REGCA1"])].parameter)
    assert left <= changed


def test_the_critical_runs_keep_the_limits_with_the_converted_settings():
    t = csv("integrated/converter_base.csv")
    done = t[t.finished]
    assert (done[done.quantity == "nadir_hz"].converted > 59.3).all() and (done[done.quantity == "v_grid_peak"].converted <= 1.10).all()
    lowest = csv("reserve_check/trips.csv").query("case == 'Plan F'").sort_values("nadir_hz").lost.iloc[0]
    assert t.case.str.contains(lowest, regex=False).any()  # the loss with the lowest frequency is among the repeated runs
    stopped = t[~t.finished].case.unique()
    assert len(stopped) == 1 and "fault at renewable POI" in stopped[0]  # the severe fault, which the generic model cannot solve
