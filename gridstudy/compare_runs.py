"""Compare the results of a fresh run with the saved ones, value by value.

    python -m gridstudy.compare_runs <folder of the other copy> [--since <file>] [--out results/reproduction]

Every CSV, JSON and NPZ file under results/ is compared. Text has to be equal, and decimal numbers inside a text count as numbers. For
a number the difference is divided by the larger of the two values and of one thousandth of the largest value in its column, so that
noise around zero does not count.
Run times, file dates and the Python version are left out. A copy of the repository already holds the saved results. With --since, a file that is
older than the given one was not written by the fresh run and counts as "not regenerated".
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from gridstudy.core.grid import RESULTS

TIMES = ("seconds", "runtime", "run_time", "elapsed", "minutes", "_s_wall", "wall_s", "solve_s", "date", "generated")
EXPORT = re.compile(r"_(pf|psse)(_\w+)?\.csv$|/(matlab|pscad)_|StudyCase\.csv$|/matlab/")     # written by a commercial program


def timed(name):
    return name == "python" or any(k in str(name).lower() for k in TIMES)  # "python" holds the version of the interpreter


def difference(a, b):
    """Largest relative difference of two number arrays, and the count of values that differ by more than 1e-6."""
    a, b = np.asarray(a, float).ravel(), np.asarray(b, float).ravel()
    if a.size != b.size: return np.inf, max(a.size, b.size)
    if not a.size: return 0.0, 0
    both = np.isnan(a) & np.isnan(b)
    if (np.isnan(a) != np.isnan(b)).any(): return np.inf, int((np.isnan(a) != np.isnan(b)).sum())
    a, b = a[~both], b[~both]
    if not a.size: return 0.0, 0
    same = a == b
    scale = np.maximum(np.maximum(abs(a), abs(b)), 1e-3 * max(abs(a).max(), abs(b).max()))
    d = np.where(same, 0.0, abs(a - b) / np.where(scale > 0, scale, 1))
    return float(d.max()), int((d > 1e-6).sum())


NUMBER = re.compile(r"(?<![\w.])-?\d+\.\d+(?:e[+-]?\d+)?", re.I)


def text_difference(a, b):
    """Text has to be equal, except for decimal numbers inside it. They have the same tolerance as numbers in their own column."""
    if NUMBER.sub("#", a) != NUMBER.sub("#", b): return np.inf, 1
    return difference([float(x) for x in NUMBER.findall(a)], [float(x) for x in NUMBER.findall(b)])


def flat(x, key=""):
    if isinstance(x, dict):
        for k, v in x.items(): yield from flat(v, f"{key}.{k}" if key else str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x): yield from flat(v, f"{key}[{i}]")
    else: yield key, x


def columns(path):
    """The content of a file as {name: values}, or None for a format that is not compared."""
    if path.suffix == ".csv":
        t = pd.read_csv(path, low_memory=False)
        return {c: t[c].to_numpy() for c in t.columns if not timed(c)}
    if path.suffix == ".json":
        return {k: np.array([v], dtype=object if v is None or isinstance(v, str) else None)
                for k, v in flat(json.loads(path.read_text(encoding="utf-8"))) if not timed(k)}
    if path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as z: return {k: z[k] for k in z.files if not timed(k)}
    return None


def compare(saved, fresh):
    a, b = columns(saved), columns(fresh)
    if list(a) != list(b): return dict(status="different fields", worst=np.inf, field=str(sorted(set(a) ^ set(b))[:4]), changed=0)
    worst, field, changed = 0.0, "", 0
    for k in a:
        if len(a[k]) != len(b[k]) if np.ndim(a[k]) else False:
            return dict(status="different length", worst=np.inf, field=k, changed=abs(len(a[k]) - len(b[k])))
        if np.asarray(a[k]).dtype.kind in "fiub" and np.asarray(b[k]).dtype.kind in "fiub":
            d, n = difference(a[k], b[k])
        else:
            found = [text_difference(str(x), str(y)) for x, y in zip(np.ravel(a[k]), np.ravel(b[k])) if str(x) != str(y)]
            d, n = max([q[0] for q in found], default=0.0), sum(q[1] for q in found)
        changed += n
        if d > worst: worst, field = d, k
    status = "equal" if worst <= 1e-6 else "within 0.1 %" if worst <= 1e-3 else "within 1 %" if worst <= 1e-2 else "different"
    return dict(status=status, worst=worst, field=field, changed=changed)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("other", type=Path)
    ap.add_argument("--since", type=Path, help="any file written at the start of the fresh run")
    ap.add_argument("--out", type=Path, default=RESULTS / "reproduction")
    a = ap.parse_args(argv)
    other = a.other / "results"
    if not other.is_dir(): ap.error(f"{other} does not exist")
    start = a.since.stat().st_mtime if a.since else 0.0
    rows = []
    for p in sorted(RESULTS.rglob("*")):
        name = p.relative_to(RESULTS).as_posix()
        if not p.is_file() or p.suffix not in (".csv", ".json", ".npz") or name.startswith(("reproduction/", "dash/")): continue
        q = other / name
        row = dict(file=name, kind="vendor export" if EXPORT.search(name) else "result")
        if not q.exists(): rows.append(row | dict(status="missing", worst=np.inf, field="", changed=0))
        elif q.stat().st_mtime < start: rows.append(row | dict(status="not regenerated", worst=np.nan, field="", changed=0))
        else: rows.append(row | compare(p, q))
    t = pd.DataFrame(rows)
    a.out.mkdir(parents=True, exist_ok=True)
    t.to_csv(a.out / "comparison.csv", index=False, float_format="%.3g")
    count = t[t.kind == "result"].status.value_counts()
    print(count.to_string())
    print(t[(t.kind == "result") & ~t.status.isin(["equal", "within 0.1 %"])].to_string(index=False, max_colwidth=60))


if __name__ == "__main__":
    main()
