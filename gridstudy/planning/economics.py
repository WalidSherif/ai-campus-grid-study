"""Cost of the final configuration, kept apart by who carries it: grid operation, shared grid measures, plants, campus.

    python -m gridstudy.planning.economics

Reads the reserve-constrained plans, the support packages and the standby comparison. Writes results/economics.
Screening-level estimates in 2025 USD. Nothing here is a quotation.
"""
from __future__ import annotations

import json

import pandas as pd

from ..core import assumptions as A
from ..core.grid import RESULTS
from .optimize import crf

OUT = RESULTS / "economics"
HOURS, BLOCKS = 8760, 6  # hours per year, 50 MW blocks on the campus
# Fixed operation and maintenance and overnight cost, 2022 USD: U.S. Energy Information Administration, Cost and
# Performance Characteristics of New Generating Technologies, Annual Energy Outlook 2023, Table 1.
EIA = dict(pv=dict(om=17.16, capital=1448.0), wind=dict(om=29.64, capital=2098.0))


def read(name):
    f = RESULTS / name
    return pd.read_csv(f) if f.suffix == ".csv" else json.loads(f.read_text())


def cheapest(t, tag):
    return t[t.tag == tag].sort_values("net_cost").iloc[0]


def plants():
    """Yearly cost of the solar and wind plants: capital at the study price, maintenance, and the EIA capital as a check."""
    pv, wind = A.PROJECT["pv_mw"], A.PROJECT["wind_mw"]
    r = crf(A.PLANT["life"], A.ECON["rate"])
    capital = 1e3 * (pv + wind) * A.PLANT["usd_per_kw"] / 1e6
    eia = 1e3 * (pv * EIA["pv"]["capital"] + wind * EIA["wind"]["capital"]) / 1e6
    return dict(capital_musd=capital, capital_musd_yr=capital * r, om_musd_yr=1e3 * (pv * EIA["pv"]["om"] + wind * EIA["wind"]["om"]) / 1e6,
                capital_eia_musd=eia, capital_eia_musd_yr=eia * r)


def campus_losses(price):
    """Energy the campus transformers and cables lose per year, at the average fuel cost of campus supply."""
    t = read("standby_options/revised_intake.csv")
    row = t[(t.layout == "after") & t.method.str.contains("four detuned banks")].iloc[0]
    return dict(losses_mw=float(row.losses_mw), losses_gwh=float(row.losses_mw) * HOURS / 1e3, losses_musd_yr=float(row.losses_mw) * HOURS * price / 1e6)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    new, old = read("reserve/alternatives.csv"), read("optimize/alternatives.csv")
    ref, free = new[new.tag == "reference"].iloc[0], new[new.tag == "unsecured"].iloc[0]
    f, a, c = (cheapest(new, k) for k in "FAC")
    f0, a0, c0 = (cheapest(old, k) for k in "FAC")
    support = read("peak_support/capital.json")
    margin = read("integrated/margin_uprates.csv")[["capital_usd", "annual_usd"]].sum() / 1e6
    blocks = BLOCKS
    sb = read("standby_options/comparison.csv").set_index("option")
    before, after = sb.loc["3x11"], sb.loc[sb[sb.eligible].annual_middle_musd.idxmin()]
    pl = plants()
    price = (a.net_fuel + a.net_no_load) * 1e6 / (A.PROJECT["load_mw"] * HOURS)
    loss = campus_losses(price)
    secure = sum(ref[f"cost_{k}"] - free[f"cost_{k}"] for k in ("grid", "fuel", "no_load", "reserve", "wear", "curtail", "overload")) / 1e6

    rows = []
    add = lambda level, item, was, now, capital, status, basis: rows.append(dict(level=level, item=item, original_musd_yr=was, revised_musd_yr=now, revised_capital_musd=capital, status=status, basis=basis))
    grid = lambda x: float(x.cost_capex_grid) / 1e6
    add("grid operation, Plan F", "fuel and generator commitment against the grid without the project", f0.net_fuel, f.net_fuel + f.net_no_load, 0.0, "calculated", "results/reserve/alternatives.csv")
    add("grid operation, Plan F", "line and transformer uprates against the grid without the project", f0.net_grid, f.net_grid, grid(f), "estimated unit costs", "results/reserve/alternatives.csv")
    add("grid operation, Plan F", "battery", f0.net_bess, f.net_bess, 0.0, "calculated", "size chosen by the planner")
    add("shared grid measures", "voltage support and common uprates, with or without the project", support["combined_annual_usd"] / 1e6, support["combined_annual_usd"] / 1e6, support["combined_capital_usd"] / 1e6, "estimated unit costs", "results/peak_support/capital.json")
    add("shared grid measures", "ratings that keep every branch below 95 % after an outage, with or without the project", 0.0, margin.annual_usd, margin.capital_usd, "estimated unit costs", "results/integrated/margin_uprates.csv")
    add("shared grid measures", "primary reserve for the largest plant loss, with or without the project", 0.0, secure, 0.0, "calculated", "secured minus unsecured reference in results/reserve/alternatives.csv")
    add("plants", "capital of the solar and wind plants", pl["capital_musd_yr"], pl["capital_musd_yr"], pl["capital_musd"], "estimated unit costs", "assumptions.PLANT")
    add("plants", "fixed operation and maintenance", 0.0, pl["om_musd_yr"], 0.0, "published average", "EIA, Annual Energy Outlook 2023")
    add("campus", "standby sets, UPS, distribution: capital and upkeep", blocks * before.annual_middle_musd, blocks * after.annual_middle_musd, blocks * after.capital_middle_musd, "mostly assumed unit costs", "results/standby_options/comparison.csv")
    add("campus", "losses inside the campus", 0.0, loss["losses_musd_yr"], 0.0, "calculated", "results/standby_options/revised_intake.csv")
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "costs.csv", index=False)

    level = t.groupby("level")[["original_musd_yr", "revised_musd_yr", "revised_capital_musd"]].sum()
    w = read("reserve/weather.csv")
    s = read("reserve/sensitivity.csv")
    s = s[s.tag.str.endswith("|F")].assign(case=lambda x: x.tag.str[2:-2])
    s[["case", "bess_mw", "bess_mwh", "n_upgrades", "net_cost", "net_fuel", "net_no_load", "net_grid", "net_bess", "lowest_hz"]].to_csv(OUT / "sensitivity.csv", index=False)
    best = w[w.re_poi == f.re_poi]
    others = w[w.re_poi != f.re_poi].set_index("year").net_cost - best.set_index("year").net_cost
    second = new[(new.tag == "F") & (new.re_poi != f.re_poi) & (new.load_poi == f.load_poi)].sort_values("net_cost").iloc[0]
    out = dict(
        plan_f=dict(load=f.load_name, plants=f.re_name, battery_mw=float(f.bess_mw), net_musd_yr=float(f.net_cost), original_net_musd_yr=float(f0.net_cost), bound_gap_musd=float(f.bound_gap_usd) / 1e6),
        campus_only=dict(net_musd_yr=float(a.net_cost), original_net_musd_yr=float(a0.net_cost)),
        full_battery=dict(net_musd_yr=float(c.net_cost), original_net_musd_yr=float(c0.net_cost), added_musd_yr=float(c.net_cost - f.net_cost)),
        plants=pl, with_plants_musd_yr=float(f.net_cost) + pl["capital_musd_yr"], with_plants_and_om_musd_yr=float(f.net_cost) + pl["capital_musd_yr"] + pl["om_musd_yr"],
        with_plants_eia_musd_yr=float(f.net_cost) + pl["capital_eia_musd_yr"] + pl["om_musd_yr"],
        saving_by_plants_musd_yr=float(a.net_cost - f.net_cost), breakeven_usd_per_kw=1e3 * float(a.net_cost - f.net_cost - pl["om_musd_yr"]) / crf(A.PLANT["life"], A.ECON["rate"]) / (A.PROJECT["pv_mw"] + A.PROJECT["wind_mw"]),
        frequency_security_musd_yr=secure, support=dict(capital_musd=support["combined_capital_usd"] / 1e6, annual_musd=support["combined_annual_usd"] / 1e6), rating_margin=dict(capital_musd=margin.capital_usd, annual_musd=margin.annual_usd),
        standby=dict(layout=str(after.name), capital_musd=[blocks * float(after[f"capital_{k}_musd"]) for k in ("low", "middle", "high")], annual_musd=[blocks * float(after[f"annual_{k}_musd"]) for k in ("low", "middle", "high")],
                     before_capital_musd=[blocks * float(before[f"capital_{k}_musd"]) for k in ("low", "middle", "high")], before_annual_musd=[blocks * float(before[f"annual_{k}_musd"]) for k in ("low", "middle", "high")]),
        campus_losses=loss, campus_supply_usd_per_mwh=float(price), weather=dict(plan_f_musd_yr=[float(best.net_cost.min()), float(best.net_cost.max())], lead_over_second_site_musd_yr=[float(others.min()), float(others.max())]),
        second_site=dict(name=second.re_name, above_musd_yr=float(second.net_cost - f.net_cost)), levels={k: v.to_dict() for k, v in level.iterrows()},
        excluded=["land, permits and taxes", "tax credits, power contracts and energy market revenue", "stabilizer retrofits on existing units", "generator start-up cost and wear", "campus buildings, IT equipment and civil work", "financing during construction"])
    (OUT / "summary.json").write_text(json.dumps(out, indent=1, default=float))
    print(t.round(2).to_string())
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
