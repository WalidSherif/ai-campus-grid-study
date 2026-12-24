# Peak AC corrective screen

The [original Oilton comparison](oilton_before.csv) isolates transformer outage 814 and line outage 815 at system peak. With idle machines off, Plan F introduces or materially worsens twelve low-voltage readings under the study’s 0.005 pu rule. Each row compares the same outage and bus on the two grids.

The [corrected results](corrected.csv) apply absolute limits on the energized main island. Each of two peak snapshots uses both the no-project grid and Plan F. Each case retains its own costed economic upgrades, disconnects idle thermal units, restores the minimum MW of online machines and starts more units if needed to provide at least 2,400 MW of intact headroom. The [actions table](actions.csv) records the actual generator starts and intact STATCOM injections.

The candidate uses the existing [light-load package](../voltage_support/capital.json) and adds shared peak voltage support and 50% branch-rating increases. The latter leave reactances unchanged. New voltage controllers occupy buses without generators. Their symmetric reactive limits apply during the power-flow solution. Peak-only controllers are offline in the light-load tests.

The [post-outage responses](responses.csv) use the same instructions at both peaks on both grids. For outage 296, the Uvalde STATCOM target falls from 1.00 to 0.98 pu. This lowers the maximum loading at system peak without the project from 101.22% to 99.29%. For outage 891, a 62.5 Mvar section of the existing Fort Worth bank switches out. The calculations assume successful operation before the final steady state. They do not test the timing or feasibility of the switching sequence.

The [outage records](outages.csv) retain islanding, isolated load, slack excursions and shunt switching separately. The voltage bands are 0.95–1.05 pu intact and 0.90–1.10 pu after a branch outage on buses above 60 kV. The branch limit is 100% of the modeled rating. All 12,824 main-island solutions meet these screens. In each group of 3,206 outages, 450 disconnect at least one bus and five isolate demand. Maximum isolated demand is 43.30 MW at system peak and 40.68 MW at evening peak.

The [capital estimate](capital.json) prices 750 Mvar at 18 additional locations and nine more uprates at $236.79 million. Combined with the light-load package, this gives $546.86 million in capital and $47.02 million in annual capital recovery. Sonora is included. The same equipment is available to both grids. These capital recovery amounts are separate from the economic dispatch objective. The screen does not optimize costs, model ramping and control timing, price starts and changed fuel burn, or verify that reserve can reach every area.

## Optional thermal margin

The Lufkin–Willis line reaches 99.9944% after loss of Glen Rose transformer 1379 in the evening reference. The [replay table](rating_sensitivity.csv) covers all 104 peak cases above 95%. Fourteen of those cases exceed 99%, involving five distinct circuits. The [optional sensitivity](rating_sensitivity.json) raises those five ratings by 50%. It keeps impedances, dispatch and controls unchanged and reapplies higher ratings to the same solved MVA flows. Events at or below 95% cannot increase under this assumption.

The highest remaining peak loading is 98.789%. The five rating increases add $81.54 million of capital and $6.84 million of annual recovery. Including the separate [light-load option](../voltage_support/rating_sensitivity.json) brings this to six circuits at $90.21 million and $7.56 million per year. Both options are outside the shared package totals above.

Run the following commands from the repository root after the economic dispatch and AC validation stages.

```powershell
python -m gridstudy.steady_state.peak_support --workers 4
python -m gridstudy.steady_state.peak_margin
python -m pytest tests/test_peak_support.py tests/test_peak_margin.py -q
```
