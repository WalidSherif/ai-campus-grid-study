# Third-party data and software

The [MIT License](LICENSE) covers the code and documentation written for this study. The items below keep their own terms.

## Data

| Item | Source and terms | Where it is used | Changes |
|---|---|---|---|
| ACTIVSg2000 synthetic grid | A. B. Birchfield, T. Xu, K. M. Gegner, K. S. Shetye and T. J. Overbye. [Test case page](https://electricgrids.engr.tamu.edu/electric-grid-test-cases/activsg2000/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Read from the `matpower` package. Derived networks and solutions are saved in `data/control_benchmark/`, `results/pf/`, `results/psse/` and `results/validate/` | Study loads, plants, line ratings, dispatch and voltage support added. Files converted to PSS/E RAW, CSV and NumPy formats |
| ERA5 weather, 2020 to 2025 | Copernicus Climate Change Service via [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | `data/weather/era5.json.gz` and `results/weather/` | Compressed response, averaged into planning blocks. See the [weather notes](data/weather/README.md) |
| Nine-bus test system | Network and machine values from the nine-bus example supplied with PowerFactory 15.1 | `results/pf/`, `results/psse/` and `results/fault_benchmark/` | Rewritten as RAW and DYR files. No vendor project file is included |

Work that uses the grid case should cite its authors: "Grid Structural Characteristics as Validation Criteria for Synthetic Networks," *IEEE Transactions on Power Systems*, vol. 32, no. 4, pp. 3258–3265, July 2017, [doi:10.1109/TPWRS.2016.2616385](https://doi.org/10.1109/TPWRS.2016.2616385).

## Python packages

[requirements.txt](requirements.txt) lists the packages. They are installed separately and are not part of this repository. ANDES and KVXOPT are published under GPL-3.0-or-later. A combined distribution that includes them must follow that license.

## Commercial programs

PowerFactory, PSS/E, ETAP, MATLAB and PSCAD are trademarks of their owners. The repository contains input files written by this study and numerical results exported from licensed installations. It contains no program files, libraries or license data. The vendors did not review or endorse this work.
