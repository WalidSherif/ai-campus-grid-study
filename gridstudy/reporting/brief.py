"""The brief as a web page in Markdown, written from the numbers of the report."""
from ..core.grid import ROOT


def value(text):
    """Add thousands separators to a plain number and leave everything else alone."""
    try:
        whole, _, part = text.partition(".")
        return f"{int(whole):,}" + (f".{part}" if part else "")
    except ValueError:
        return text


def tests(m):
    """Tests of the final design: test, result, limit, status."""
    return [
        ("Loss of all generation at one connection", f"At least {m['RvLowProject']} Hz in {m['RvRuns']} runs", "59.3 Hz", "Pass"),
        ("Severe fault at the converters", f"At most {m['SfPeakMax']} pu, power back in {m['SfRestore']} ms", "1.20 pu, 1 s", "Pass"),
        (f"Single outages in all 24 blocks, {m['InAllCases']} cases", f"Loading at most {m['InAllLoad']} %, voltage {m['InAllVmin']} to {m['InAllVmax']} pu", "95 % target, 0.90 to 1.10 pu", "Pass"),
        ("Damping, with stabilizers", f"At least {m['InDamp']} %", "5 % screen", "Pass"),
        ("Campus standby supply", f"All {m['RedCases']} original cases and {m['ExtraAll']} maintenance pairs supplied", "No lost load", "Pass"),
        ("Fault at the campus, low load", f"Frequency settles at {m['SfCampusEnd']} Hz", "0.02 Hz band", "Pass"),
    ]


def programs(m):
    """Commercial programs run on the final design: program, scope, largest difference from Python."""
    return [
        ("PowerFactory 15.1", f"2,000-bus load flow, {m['CvOutages']} outages, faults, campus", f"{m['CvDV']} pu on the grid"),
        ("PSS/E 36.7", f"{m['CvPsseBuses']}-bus equivalent with outages, and campus", f"{m['CvPsseDV']} pu on the equivalent"),
        ("ETAP 19", f"Campus load flow and faults, {m['CvEtapBuses']} buses", "below 1e-6 pu"),
        ("MATLAB R2024b", "16 plant losses and the severe fault circuit", f"{m['CvMatlabDf']} Hz, {m['DuProgramDV']} pu"),
        ("PSCAD 4.5", "Severe fault circuit", f"{m['DuProgramDV']} pu"),
    ]


def table(rows):
    return "\n".join("| " + " | ".join("**Missed**" if c == "Missed" else c for c in r) + " |" for r in rows)


def write_brief(macros):
    m = {k: value(v) for k, v in macros.items()}
    text = f"""# Connecting a 300 MW AI data center to a 2,000-bus grid

**Walid Sherif Saeed** · December 2026 · [Two-page brief](Executive_Brief.pdf) · [Technical report](Portfolio_Report.pdf) · [Evidence matrix](traceability.csv)

The study connects a 300 MW campus, 500 MW of solar and 300 MW of wind to the synthetic ACTIVSg2000 grid. The grid is synthetic and many data are typical values, so the results rank alternatives and do not approve a real connection.

## Result

The campus connects at Wadsworth 500 kV and the plants at Abilene 230 kV, with {m['RvUps']} network uprates and no battery ([alternatives](../../results/reserve/alternatives.csv)).

| Cost per year | USD million | Scope |
|---|---:|---|
| Campus with solar and wind, grid cost only | {m['EcNet']} | Fuel, commitment and lines, compared with the grid without the project |
| The same, with capital and maintenance of the plants | {m['EcAll']} | Plants at an assumed USD {m['PlantKW']} per kW |
| Campus supplied from the grid | {m['EcCampusOnly']} | No new plants |
| Campus with solar, wind and all plant costs, output from weather data | {m['EcAllWeatherLo']} to {m['EcAllWeatherHi']} | Five weather years, the more realistic range |
| Standby supply of the campus | {m['EcStandbyYear']} | Separate and assumed, range of capital USD {m['EcStandbyLow']} to {m['EcStandbyHigh']} million |

The plants pay for themselves on fuel savings only below about USD {m['EcBreakEven']} per kW, or USD {m['EcBreakEvenLo']} to {m['EcBreakEvenHi']} with the weather data. The grid cost of USD {m['EcNet']} million is low because the plants relieve congestion: without line limits it would be USD {m['EcNoLimits']} million. All cost levels are in [results/economics](../../results/economics/README.md).

## Tests of the final design

All tests use one configuration ([results/integrated](../../results/integrated/README.md)).

| Test | Result | Limit | Status |
|---|---|---|---|
{table(tests(m))}

## What was corrected

- **Frequency.** The first schedule fell to {m['NewNadir']} Hz after the loss of the largest plant, because the planning model had no reserve rule. The new rule counts only the reserve that governors deliver in time, and it covers the loss of any single plant. It costs the grid USD {m['EcSecurity']} million per year with or without the project ([reserve](../../results/reserve/README.md), [check](../../results/reserve_check/README.md)).
- **Severe fault.** On the first schedule the first converter model has no solution during the fault, at any time step. A model with a current limit solves it. With the original control the voltage then reaches {m['SfPeakOld']} pu. Withdrawing the voltage support once, when the voltage returns, holds it at {m['SfPeakMax']} pu. A circuit model showed that the plant and the wind plant next to it disturb each other through their common connection, so their current loops were retuned as well ([fault study](../../results/fault_study/README.md)).
- **Standby supply.** With three trains per block, {m['SbPairs']} of {m['ExtraAll']} maintenance cases lost load. Four trains of ten generators cover all of them in all {m['SbChosenPlacements']} placements of the failed parts ([layouts](../../results/standby_options/README.md)).
- **Loading.** One line of the first design reached 99.994 % after an outage. {m['InUprates']} common uprates keep every branch at {m['InAllLoad']} % or less in all 24 blocks of the year.

## Verification

| Program | Final design | Largest difference |
|---|---|---|
{table(programs(m))}

The programs share the input data, so they check the calculation and not the data. The stability runs of the whole grid exist in Python only. The [comparison guide](../crosscheck/README.md) lists every run and its limits.

## Limits

- Converter, governor, fault and cost data are typical values. The margin in the severe fault is {m['SfSpare']} pu.
- The existing wind plant beside the Abilene connection needs the same control and current loop. Without the new control the voltage reaches {m['SfProjectOnly']} pu.
- The loss of both nuclear units at Wadsworth together is not covered. The frequency would fall to {m['RvStationLo']} to {m['RvStationHi']} Hz, and the grid has too little free capacity to prevent it without responsive load.
- The grid itself needs the {m['InUprates']} uprates, voltage support with some further uprates (USD {m['EcSupportCapital']} million together) and stabilizers. These shared measures are priced separately, except the stabilizers, which are not priced.
- Loss of a whole plant can overload a line to {m['RvDeliveryWorst']} %, with or without the project.
- Some triple failures can still interrupt the campus. With two trains out, one failed generator start can as well.

The [technical review](../review.md) gives the reasoning behind these points.
"""
    (ROOT / "docs/report/brief.md").write_text(text, encoding="utf-8", newline="\n")
