"""Which of the solved plans the study carries on with.

The solver proves each cost only to within a gap of a few million USD per year. A smaller difference between two sites
says nothing. The sites of the first design are therefore kept, unless a plan at other sites is certainly cheaper: its
cost must lie below the lower bound that the solver proved for the kept sites.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..core.grid import RESULTS


def cheapest(t, tag):
    return t[t.tag == tag].sort_values("net_cost").iloc[0]


def chosen(t, tag, first=None):
    """The plan of one kind that the study uses. t: alternatives under the reserve rule. first: those of the first design."""
    first = pd.read_csv(RESULTS / "optimize" / "alternatives.csv") if first is None else first
    old, best = cheapest(first, tag), cheapest(t, tag)
    same = t[(t.tag == tag) & (t.load_poi == old.load_poi) & ((t.re_poi == old.re_poi) | (pd.isna(old.re_poi) & t.re_poi.isna()))]
    if same.empty:
        return best
    kept = same.iloc[0]
    return best if best.net_cost < kept.net_cost - np.nan_to_num(kept.bound_gap_usd) / 1e6 else kept


def plans(t, tags="ABCF"):
    """The chosen plan of every kind, by tag."""
    return pd.DataFrame([chosen(t, k) for k in tags]).set_index("tag")
