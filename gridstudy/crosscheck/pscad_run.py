"""PSCAD study: write the run tables, then read the results back.

python -m gridstudy.crosscheck.pscad_run prepare <folder>   the projects with their bess.in; open each in PSCAD and press Run once
python -m gridstudy.crosscheck.pscad_run collect <folder>   judge the runs with the same rules as the MATLAB study -> results/emt/pscad
"""
import shutil, sys
from pathlib import Path
import numpy as np, pandas as pd
from .pscad_case import HERE, build

OUT = HERE.parents[2] / "results" / "emt" / "pscad"; MAT = OUT.parent / "matlab"
SETS = {"scr": (2.4, 10), "dip": (6.05, 10), "pwm": (6.05, 2)}                 # stop time in s, time step in us
MOST = 15e6     # steps in one PSCAD run: its solver leaks one Windows handle per step and stops at 16.7 million


def parts(kind):
    """The cases of a set, split so that no solver process reaches the handle limit."""
    c = cases(kind); stop, step = SETS[kind]; n = int(MOST // (stop / step * 1e6))
    return [c[i:i + n] for i in range(0, len(c), n)]


def cases(kind):
    if kind == "scr":           # 2 % step at SCR values around the MATLAB limit
        rows = []
        for _, r in pd.read_csv(MAT / "min_scr.csv").iterrows():
            g = r.pll_hz == 0; d = np.round(np.arange(-1, 2) * .1 if g else np.arange(-4, 4) * .05, 2)
            rows += [(int(g), round(r.min_stable_scr + x, 2), r.xr, max(r.pll_hz, 1), 0, 0, 1.2, 1.25) for x in d if r.min_stable_scr + x > 1.05]
        return rows
    return [(m, s, 10, 10, int(kind == "pwm"), e, 1.9, 2.05) for e in (1, 2) for m, s in ((0, 3), (0, 5), (0, 10), (1, 2), (1, 3), (1, 5), (1, 10), (1, 20))]


def prepare(folder):
    for k, (stop, step) in SETS.items():
        for n, part in enumerate(parts(k), 1):
            d = Path(folder) / f"{k}{n}"; d.mkdir(parents=True, exist_ok=True); shutil.copy(HERE / "bess_ctrl.f", d)
            (d / "bess.in").write_text("\n".join(" ".join(str(v) for v in c) for c in part) + "\n"); print(build(f"bess_{k}", stop, step, d), len(part), "runs")


if __name__ == "__main__":
    prepare(sys.argv[2]) if sys.argv[1] == "prepare" else __import__("gridstudy.crosscheck.pscad_collect", fromlist=["collect"]).collect(sys.argv[2])
