"""Five years of ERA5 proxy weather. Re-run candidate generation only, holding system profiles fixed."""

import gzip
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core.assumptions import PROJECT
from ..core.grid import RESULTS, ROOT
from .optimize import profiles
from .stage_optimize import planner

OUT = RESULTS / "weather"
SOURCE = ROOT / "data" / "weather" / "era5.json.gz"
SITES = {311: (32.5, -99.75), 111: (33.75, -95.5)}
YEARS = tuple(range(2020, 2025))


def conversion(speed, irradiance, rated=12):
    """Screening assumptions, without losses or tracking. Wind cut-in/rated/cut-out at 3/12/25 m/s."""
    wind = np.clip((speed**3 - 3**3) / (rated**3 - 3**3), 0, 1)
    return PROJECT["wind_mw"] * np.where(speed >= 25, 0, wind), PROJECT[
        "pv_mw"
    ] * np.clip(irradiance / 1000, 0, 1)


def read_weather(rated=12):
    with gzip.open(SOURCE, "rt", encoding="utf-8") as f:
        raw = json.load(f)
    expected = pd.date_range("2020-01-01", "2025-01-02", freq="h", inclusive="left")
    for (site, coords), item in zip(SITES.items(), raw, strict=True):
        if (item["latitude"], item["longitude"]) != coords or item[
            "utc_offset_seconds"
        ] != 0:
            raise ValueError("Weather grid point or time zone changed")
        units = item["hourly_units"]
        if units["wind_speed_100m"] != "m/s" or units["shortwave_radiation"] != "W/m²":
            raise ValueError("Expected m/s and W/m²")
        d = pd.DataFrame(item["hourly"])
        if not pd.DatetimeIndex(d.time).equals(expected):
            raise ValueError("Incomplete or duplicate weather timestamps")
        speed, ghi = d.wind_speed_100m.to_numpy(), d.shortwave_radiation.to_numpy()
        if not np.isfinite([speed, ghi]).all() or min(speed.min(), ghi.min()) < 0:
            raise ValueError("Missing or negative weather data")
        # Radiation is the preceding hour's mean. Average endpoint wind speeds
        # for that same interval, then label its start in fixed UTC-6 time.
        wind, pv = conversion((speed[1:] + speed[:-1]) / 2, ghi[1:], rated)
        df = pd.DataFrame(
            {"wind_mw": wind, "pv_mw": pv}, index=expected[:-1] - pd.Timedelta(hours=6)
        )
        yield site, df.loc["2020":"2024"]


def weather_blocks(d):
    """Project hourly production onto the original three eight-block days."""
    periods = np.select(
        [d.index.month.isin([6, 7, 8]), d.index.month.isin([11, 12, 1, 2])], [0, 1], 2
    )
    means = d.groupby([periods, d.index.hour // 3]).mean()
    if len(means) != 24 or means.isna().any().any():
        raise ValueError("Incomplete weather blocks")
    blocks = profiles()[["day", "hour", "weight"]].join(means.reset_index(drop=True))
    blocks["available_mw"] = blocks.wind_mw + blocks.pv_mw
    return blocks


def site_run(job):
    year, site, profile = job
    p = planner()
    sol = p.solve([1502], [site], bess="none", gap=5e-6, plant_profiles={site: profile})
    if sol.dispatch is None:
        raise RuntimeError(f"Unsolved weather case {year}, {site}: {sol.status}")
    step = sol.log[-1]
    # The single-site objective omits a constant charge for available generation.
    # The incumbent-bound difference is invariant to restoring that constant.
    cost = sum(v for k, v in sol.cost.items() if k != "capex_grid")
    gap = step["objective"] - step["mip_dual_bound"]
    return {
        "year": year,
        "site": site,
        "name": p.c.label(site),
        "upgrades": len(sol.upgrades),
        "re_gwh": sol.plant.re_mw @ sol.plant.weight / 1000,
        "cost_usd": cost,
        "lower_bound_usd": cost - gap,
        "gap_usd": gap,
        "relative_gap": step["mip_gap"],
    }


def turbine_check():
    """Wind capacity factor over the five years if the turbine reaches its rated output at a lower wind speed."""
    rows = [
        {"site": site, "rated_m_s": rated, "wind_cf": d.wind_mw.mean() / PROJECT["wind_mw"]}
        for rated in (12, 11, 10)
        for site, d in read_weather(rated)
    ]
    pd.DataFrame(rows).to_csv(OUT / "turbine.csv", index=False)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    turbine_check()
    blocks, jobs, energy = [], [], []
    for site, d in read_weather():
        for year in YEARS:
            sample = d[d.index.year == year]
            b = weather_blocks(sample)
            blocks.append(b.assign(year=year, site=site))
            energy.append(
                {
                    "year": year,
                    "site": site,
                    "hours": len(sample),
                    "wind_gwh": sample.wind_mw.sum() / 1000,
                    "pv_gwh": sample.pv_mw.sum() / 1000,
                    "weighted_gwh": b.available_mw @ b.weight / 1000,
                }
            )
            jobs.append((year, site, b.available_mw.to_numpy()))
    pd.concat(blocks, ignore_index=True).to_csv(OUT / "blocks.csv", index=False)
    pd.DataFrame(energy).to_csv(OUT / "energy.csv", index=False)
    results = []
    with ProcessPoolExecutor(3) as ex:
        for row in ex.map(site_run, jobs):
            print(row, flush=True)
            results.append(row)
    df = pd.DataFrame(results).sort_values(["year", "cost_usd"])
    df["above_cheapest_usd"] = df.cost_usd - df.groupby("year").cost_usd.transform(
        "min"
    )
    df["separated"] = (
        df.lower_bound_usd > df.groupby("year").cost_usd.transform("min") + 0.01
    )
    df.to_csv(OUT / "comparison.csv", index=False)


if __name__ == "__main__":
    main()
