"""Write the campus one-line as an ETAP 'Excel - Open Format' workbook for DataX import.

The template is an Open Format export of ETAP's own Example-ANSI project (results/etap/example_ansi_openformat.xlsx).
Its mapping row (Excel row 10) holds export formulas that the importer cannot reverse, so each used sheet gets a
new mapping row of plain field tags ([NominalkV], [AnsiMVA], ...) and the export-parameter sheet points at it.
Values are in ETAP's stored units: ratings in kVA, impedances in percent or ohms.

The network mirrors gridstudy.campus_design.campus: the fault path is utility -> one main transformer -> 34.5 kV section ->
feeder (two runs) -> block switchgear -> one 34.5/13.8 kV transformer -> 13.8 kV bus -> MV cable -> one 3 MVA
LV transformer -> 480 V switchboard, with the 8 MW cooling motors on the 13.8 kV bus.
"""
from __future__ import annotations
import json
import math
import openpyxl
from openpyxl.utils import get_column_letter
from ..core.grid import RESULTS
from ..campus_design.campus import D

TEMPLATE = RESULTS / "etap" / "example_ansi_openformat.xlsx"
OUT = RESULTS / "etap" / "campus_openformat.xlsx"
MAP, FIRST = 10, 11


def sheets():
    s = json.loads((RESULTS / "campus" / "summary.json").read_text())
    sk, xr, kv = s["sk_max"], s["xr"], s["poi_kv"]
    d = D
    S = {}
    bus_tags = ["ID", "NominalkV", "Vmag", "InService", "Description"]
    S["Bus"] = (bus_tags, [
        ["POI-500", kv, 100.0, True, "utility connection, Texas2k bus 7095"],
        ["MV35-A", 34.5, 100.0, True, "34.5 kV campus section A"],
        ["BLK1-35", 34.5, 100.0, True, "block 1 34.5 kV switchgear"],
        ["BLK1-13.8", 13.8, 100.0, True, "block 1 13.8 kV bus"],
        ["BLK1-MV", 13.8, 100.0, True, "13.8 kV end of LV feeder"],
        ["SWBD-480", 0.48, 100.0, True, "block 1 480 V switchboard"]])
    x_tags = ["ID", "FromBus", "ToBus", "InService", "MVAButton", "AnsiMVA", "AnsiMaxMVA", "PrimkV", "SeckV",
              "AnsiPosZ", "AnsiPosXR", "AnsiZeroZ", "AnsiZeroXOverR", "PrimPercentTap", "SecPercentTap", "Description"]
    x2 = lambda i, f, t, mva, pk, sk_, z, r, tap, desc: [i, f, t, True, 0, mva * 1e3, mva * 1e3, pk, sk_, z, r, z, r, 0.0, tap, desc]
    S["Two-Winding Transformer"] = (x_tags, [
        x2("T-MAIN1", "POI-500", "MV35-A", d["main_mva"], kv, 34.5, d["main_z"] * 100, d["main_xr"], 0.0, "one of 4 x 120 MVA; faults are fed through one"),
        x2("T-MID1", "BLK1-35", "BLK1-13.8", d["mid_mva"], 34.5, 13.8, d["mid_z"] * 100, d["mid_xr"], 0.0, "one of 2 x 60 MVA (2N)"),
        x2("T-LV1", "BLK1-MV", "SWBD-480", d["lv_mva"], 13.8, 0.48, d["lv_z"] * 100, d["lv_xr"], 0.0, "3 MVA LV transformer")])
    # ETAP's Open Format importer has no Impedance or Reactor sheet, so the two feeders are cables with
    # user impedance in ohms per 1000 ft per conductor (the project is in English units; lengths in ft).
    c_tags = ["ID", "FromBus", "ToBus", "InService", "PhaseValue", "LengthValue", "CableLengthUnit", "ImpedanceUnits",
              "OhmsPerLengthValue", "OhmsPerLengthUnit", "RPosValue", "XPosValue", "YPosValue", "RZeroValue", "XZeroValue", "YZeroValue", "Description"]
    ft, kft = 1 / 0.3048 * 1000, 0.3048     # ft per km, km per 1000 ft
    S["Cable"] = (c_tags, [
        ["C-FDR1", "MV35-A", "BLK1-35", True, d["feeder_runs"], d["feeder_km"] * ft, 0, 0, 1000, 0,
         d["feeder_r"] * kft, d["feeder_x"] * kft, 0, 3 * d["feeder_r"] * kft, 3 * d["feeder_x"] * kft, 0, "34.5 kV feeder, 2 runs x 1.2 km"],
        ["C-MV1", "BLK1-13.8", "BLK1-MV", True, 1, d["mv_km"] * ft, 0, 0, 1000, 0,
         d["mv_r"] * kft, d["mv_x"] * kft, 0, 3 * d["mv_r"] * kft, 3 * d["mv_x"] * kft, 0, "13.8 kV cable to LV transformer, 0.35 km"]])
    S["Utility"] = (["ID", "Bus", "InService", "KV", "PdeStatus", "MVAButton", "ThreePhase", "ThreePhaseXoverR", "OnePhase", "OnePhaseXoverR", "Description"], [
        ["U-GRID", "POI-500", True, kv, "Swing", 0, sk * 1e3, xr, sk * 1e3, xr, "maximum short circuit at Wadsworth 500 kV"]])
    l_tags = ["ID", "Bus", "InService", "kV", "MVAButton", "MVA", "PF", "MTLoadPercent", "LRC", "XOverR", "Xpp", "Xp", "Tdp", "Description"]
    s_block = d["block_mw"] / d["pf"] * 1e3
    mot = d["motor_mw"] / d["motor_pf"] * 1e3
    lv = d["lv_max_load"] * d["lv_mva"] * 1e3
    # Full block 1 on A1, plus the two remaining half-blocks on that section.
    # Deduct the motor and board in P and Q so the block still draws 50 MW at 0.95 PF.
    residual_kw = (s_block - lv) * d["pf"] - d["motor_mw"] * 1e3
    residual_kvar = ((s_block - lv) * math.sqrt(1 - d["pf"]**2)
                     - mot * math.sqrt(1 - d["motor_pf"]**2))
    static = math.hypot(residual_kw, residual_kvar)
    xpp = d["motor_xd2"] * 100
    S["Lumped Load"] = (l_tags, [
        ["L-BLK3-5", "MV35-A", True, 34.5, 1, s_block, d["pf"] * 100, 0, 600, 10, 17, 25, 0.2, "half each of blocks 3 and 5"],
        ["L-BLK1", "BLK1-13.8", True, 13.8, 1, static, 100 * residual_kw / static, 0, 600, 10, 17, 25, 0.2, "block 1 static load"],
        ["M-CHILL1", "BLK1-13.8", True, 13.8, 1, mot, d["motor_pf"] * 100, 100, 100 / d["motor_xd2"], 10, xpp, xpp * 1.5, 0.2, "8 MW cooling motors, X'' 16.7 %"],
        ["L-SWBD", "SWBD-480", True, 0.48, 1, lv, d["pf"] * 100, 0, 600, 10, 17, 25, 0.2, "LV board at 80 %"]])
    return S


def main():
    if not TEMPLATE.is_file():
        raise SystemExit(f"Legacy ETAP workbook needs {TEMPLATE}. Use python -m gridstudy.crosscheck.etap_raw for the tested import.")
    wb = openpyxl.load_workbook(TEMPLATE)
    data = sheets()
    ex = wb["__E_T_A_P__E_X_P_O_R_T__"]
    addr = {}
    for r in range(1, ex.max_row + 1):
        if str(ex.cell(r, 1).value or "").endswith("_WorksheetName"):
            addr[ex.cell(r, 2).value] = r + 2          # the DataAddress row follows XmlTag
    for ws in wb.worksheets:
        if ws.title.startswith("_") or ws.title == "Project Information":
            continue
        for r in range(MAP, ws.max_row + 1):
            for c in range(1, ws.max_column + 1):
                ws.cell(r, c).value = None
        if ws.title not in data:
            continue
        tags, rows = data[ws.title]
        for j, t in enumerate(tags):
            ws.cell(MAP, j + 1).value = f"[{t}]"
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                ws.cell(FIRST + i, j + 1).value = v
        ex.cell(addr[ws.title], 2).value = f"A{MAP}:{get_column_letter(len(tags))}{MAP}"
    wb.save(OUT)
    print("wrote", OUT, {k: len(v[1]) for k, v in data.items()})


if __name__ == "__main__":
    main()
