# Weather inputs for the site comparison

[Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) supplied hourly ERA5 reanalysis from the Copernicus Climate Change Service (C3S) via ECMWF. The archive contains modified Copernicus Climate Change Service information for 2020–2025. Neither the European Commission nor ECMWF is responsible for the use of this information. Credit Open-Meteo for the weather data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The [original request](https://archive-api.open-meteo.com/v1/archive?latitude=32.45,33.66&longitude=-99.73,-95.55&start_date=2020-01-01&end_date=2025-01-01&hourly=wind_speed_100m,shortwave_radiation&wind_speed_unit=ms&timezone=GMT&models=era5) selects the ERA5 model explicitly. The response is preserved as [era5.json.gz](era5.json.gz) so the model can run offline. Its SHA-256 digest is `9c8c0aac2ef0a95eb5b8d3384a21a81dad762a91ba9395b03b987e586877cd16`.

| Synthetic connection | Requested location | Returned ERA5 grid point |
|---|---|---|
| Abilene 3088 | 32.45° N, 99.73° W | 32.50° N, 99.75° W |
| Paris 2 2021 | 33.66° N, 95.55° W | 33.75° N, 95.50° W |

The coordinates are city proxies chosen from the bus names. They carry no information about actual parcels or utility facilities.

## From hours to planning blocks

Run `python -m gridstudy.planning.weather` to regenerate [energy](../../results/weather/energy.csv), [blocks](../../results/weather/blocks.csv) and [site objectives](../../results/weather/comparison.csv).

1. The raw irradiance value is the preceding hour's mean. Average the two instantaneous 100 m wind samples bracketing that hour, then label the interval by its start in fixed UTC−6. The extra day supplies the end of 2024. Each site has 43,848 complete intervals including both leap days.
2. Assume a generic 300 MW turbine fleet with a cubic power curve from 3 to 12 m/s, rated output up to 25 m/s and zero output outside the operating range. Scale 500 MW of PV linearly with horizontal irradiance up to 1,000 W/m². The proxies omit tilt, temperature, availability and other losses. A [turbine check](../../results/weather/turbine.csv) repeats the wind estimate for rated speeds of 11 and 10 m/s. The yield rises at both sites and Abilene stays ahead.
3. Average power by season and three-hour interval. June–August represents summer and November–February represents winter. The other months form the mild season. Use the original 90, 120 and 155 day weights, totaling 8,760 hours. Raw annual production and the weighted estimate are reported separately.
4. Change the new plant profile only. Hold the campus at Wadsworth and exclude storage. Compare both sites in each year with a relative MILP gap of 0.000005. The reported lower bound restores the same fixed-site constant as the objective. Separation applies to each solved cut model.

The seasonal means smooth extremes. In 2022 the Abilene proxy reaches 800 MW for one or more individual hours, while the highest planning block averages about 461 MW. This comparison assesses economic ranking. A connection decision would require chronological AC checks, site measurements and project-specific equipment data.
