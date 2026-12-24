"""Main assumed and design values. Comments say where a number comes from; "assumed" means no outside source.

Kept beside the code that uses them: daily profiles and resource factors (optimize.py), campus equipment (campus.py),
zero-sequence ratios (pf_plan.py), machine and converter dynamics (dynamics.py, emt.py).
"""
PROJECT = dict(load_mw=300.0, load_pf=0.95, pv_mw=500.0, wind_mw=300.0, bess_mw=200.0, bess_mwh=800.0)   # proposal 6.2-6.3
VNORM, VPOST, LOADMAX = (0.95, 1.05), (0.90, 1.10), 100.0                                            # proposal 16
IBR_PF = 0.95            # plant reactive capability at the POI (0.95 lead/lag at rated P), assumed
SENS_CUT = 0.03          # an element counts as project-affected above 3 % of project MW, assumed
XD2_SYNC = 0.20          # subtransient reactance on machine base, assumed (not in the case file)
IBR_ISC = 1.2            # converter fault current, pu of rating, assumed
DISPATCHABLE = ("ng", "coal")   # units that balance the project, pro rata to headroom
IBR_FUELS = ("wind", "solar")
# Building the solar and wind plants. NOT in the optimizer, which takes the plants as given; used by stage_optimize.plant_cost.
# Solar: about 1.1 USD/W (dc) in the National Laboratory of the Rockies "Fall 2025 Solar Industry Update"; the ac value is higher.
# Wind: the same number, ASSUMED. Capital only: no operation and maintenance, no tax credit.
PLANT = dict(usd_per_kw=1100.0, life=30)

# ECONOMICS: all screening-level assumptions, 2025 USD. Vary them in the sensitivity study.
ECON = dict(
    rate=0.08, life_grid=40, life_bess=15, life_statcom=30,
    reconductor_per_mile={500: 1.6e6, 230: 0.9e6, 161: 0.7e6, 115: 0.6e6},
    ohm_per_mile={500: 0.60, 230: 0.75, 161: 0.77, 115: 0.78},   # series X used to infer line length
    trafo_per_mva=14e3, statcom_per_mvar=90e3,
    bess_per_kwh=230.0, bess_per_kw=120.0, gfm_adder=0.03, bess_om_frac=0.015,
    bess_eff=0.92,            # one way; about 85 % round trip
    bess_wear=8.0,            # USD per MWh discharged, degradation proxy
    curtail_penalty=5.0,      # USD/MWh curtailed
    uprate=0.5,               # reconductoring raises the rating 50 % at unchanged impedance
    shed_cost=9000.0,         # value of lost load USD/MWh, used only to expose infeasibility
)
