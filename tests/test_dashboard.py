"""The dashboard shows the saved results, needs no network and keeps the missed criterion visible."""
import json
import re

import pandas as pd
import pytest

from gridstudy.core.grid import RESULTS, ROOT
from gridstudy.planning.selection import plans

PAGE = ROOT / "docs" / "dashboard" / "index.html"


@pytest.fixture(scope="module")
def data():
    text = PAGE.read_text(encoding="utf-8")
    return json.loads(re.search(r"^const D = (\{.*\});$", text, re.M).group(1))


def test_page_loads_nothing_from_the_network():
    text = PAGE.read_text(encoding="utf-8")
    assert not re.findall(r"""(?:src|href)=["'](?:https?:)?//""", text)
    assert set(re.findall(r"https?://[^\"'\s]+", text)) == {"http://www.w3.org/2000/svg"}
    for target in re.findall(r'href="([^"]+)"', text):
        assert (PAGE.parent / target).exists(), target


def test_frequency_and_reserve_match_the_results(data):
    trips = pd.read_csv(RESULTS / "reserve_check/trips.csv")
    for case, key in (("Plan F", "project"), ("no project", "grid")):
        lowest = trips[trips.case == case].groupby("t").nadir_hz.min()
        assert [b[key]["low"] for b in data["frequency"]["blocks"]] == pytest.approx(lowest.tolist(), abs=5e-4)
    assert all(b["reserve"] > b["loss"] for b in data["frequency"]["blocks"])


def test_outages_costs_and_standby_match_the_results(data):
    final = pd.read_csv(RESULTS / "integrated/security.csv").query("case == 'F'").set_index("block")
    for r in data["outages"]:
        assert r["after"] == pytest.approx(final.n1_loading_pct[r["name"]], abs=5e-3)
    cost = pd.read_csv(RESULTS / "economics/costs.csv")
    assert sum(x[2] for x in data["costs"]["levels"]) == pytest.approx(cost.revised_musd_yr.sum(), abs=0.2)
    macro = dict(re.findall(r"newcommand\{\\(\w+)\}\{([^}]*)\}", (ROOT / "docs/report/latex/numbers.tex").read_text(encoding="utf-8")))
    final_cost = {name[0]: new for name, _, new in data["costs"]["plans"]}
    assert (final_cost["F"], final_cost["A"]) == (float(macro["EcNet"]), float(macro["EcCampusOnly"]))  # the selected sites, as in the report
    assert final_cost["C"] == float(macro["RvObjC"])
    selected = plans(pd.read_csv(RESULTS / "reserve/alternatives.csv")).net_cost
    assert final_cost == pytest.approx(selected.to_dict(), abs=5e-3)
    assert data["costs"]["levels"][0][2] == pytest.approx(final_cost["F"], abs=0.05)
    lost = {k: sum(cell[1] > 0 for row in data["standby"][k] for cell in row) for k in ("first", "revised")}
    assert lost == {"first": 6, "revised": 0}


def test_tiles_and_test_table_follow_the_results(data):
    end = pd.read_csv(RESULTS / "integrated/severe_fault.csv").set_index("case").f_end["fault at the campus"]
    tile = next(t for t in data["tiles"] if t[0] == "Frequency after a fault at the campus")
    assert tile[5] is bool(abs(end - 60) <= 0.02)
    assert [t[0] for t in data["tiles"] if t[5] is False] == [] and [t[3] for t in data["tests"]].count("Missed") == 0


def test_every_value_lies_inside_the_axis_of_its_chart(data):
    """The loading chart once ended at 102 % while two values of the first screen were 110 and 116 %."""
    text = PAGE.read_text(encoding="utf-8")
    axis = lambda title: [float(x) for x in re.search(re.escape(f'title: "{title}"') + r".*?y: \[([^\]]+)\]", text).group(1).split(",")]
    lo, hi = axis("Highest loading after any outage")
    assert all(lo < r[k] < hi for r in data["outages"] for k in ("before", "after"))
    lo, hi = axis("Range of voltage after any outage, final design")
    assert all(lo < r["low"] and r["high"] < hi for r in data["outages"])
    for title, rows in (("Grid cost of each plan, before plant capital", data["costs"]["plans"]), ("Cost of the final design by who pays", data["costs"]["levels"])):
        end = float(re.search(re.escape(f'title: "{title}"') + r".*?max: ([\d.]+)", text).group(1))
        assert max(max(r[1:]) for r in rows) < 0.9 * end, title  # room for the number behind the bar
    lo, hi = axis("Largest frequency movement on the grid")
    assert all(lo <= y <= hi for s in data["swings"].values() for k in ("none", "pss") for y in s[k])
