"""Compare the PowerFactory harmonic load flow and campus faults with the first campus design in Python.

    python -m gridstudy.crosscheck.harm_check
"""
import json
import numpy as np, pandas as pd
from ..core.grid import RESULTS
from ..campus_design import campus

OPTIONS = [("no capacitors", 0, 0.0), ("15 Mvar plain capacitor per section", 15, 0.0), ("15 Mvar detuned 7 % per section", 15, 0.07)]


def faults():
    """Python side of the first-design fault comparison, from the present results. The PowerFactory columns are saved results."""
    f = RESULTS / "pf" / "campus_sc_comparison.csv"
    t = pd.read_csv(f)
    p = t[["case", "bus"]].merge(pd.read_csv(RESULTS / "campus" / "faults.csv"), on=["case", "bus"])
    t["python_ik3_ka"], t["python_peak_ka"] = p.ik3_ka.round(2), p.peak_ka.round(1)
    t["diff_pct"] = (100 * (t.pf_ik3_ka / p.ik3_ka - 1)).round(1)
    t.to_csv(f, index=False)
    print(t.to_string())


def main():
    faults()
    s = json.loads((RESULTS / "campus" / "summary.json").read_text())
    d = pd.read_csv(RESULTS / "pf" / "harmonics" / "orders.csv")
    rows = []
    for k, (name, mvar, det) in enumerate(OPTIONS):
        t, hs, scan = campus.harmonics(s["sk_min"], s["xr"], cap_mvar=mvar, detune=det)
        flat = campus.harmonics(s["sk_min"], s["xr"], cap_mvar=mvar, detune=det, skin_effect=False)[0].set_index("spectrum")   # resistance constant, as PowerFactory has it
        for r in t.itertuples():
            q = d[(d.bank == k) & (d.spectrum.str.lower() == r.spectrum.lower())]
            rss = lambda c: float(np.sqrt((q[c] ** 2).sum()))
            tdd = 100 * rss("ihv_a") / (q.i1_a.iloc[0] * 34.5 / 500)
            totals = rss("v35_pct") <= 5 and rss("vhv_pct") <= 1.5 and tdd <= r.tdd_limit
            single = campus.order_check(dict(zip(q.order, 100 * q.ihv_a / (q.i1_a * 34.5 / 500))), r.isc_over_il)
            rows.append(dict(option=name, spectrum=r.spectrum, pf_thd_34kv=rss("v35_pct"), python_thd_34kv=r.thd_34kv_pct, python_thd_34kv_const_r=flat.thd_34kv_pct[r.spectrum], pf_thd_hv=rss("vhv_pct"), python_thd_hv=r.thd_hv_pct,
                             pf_tdd_hv=tdd, python_tdd_hv=r.tdd_hv_pct, python_tdd_hv_const_r=flat.tdd_hv_pct[r.spectrum], tdd_limit=r.tdd_limit, pf_totals="pass" if totals else "FAIL", python_totals=r.totals, pf_orders_over=single["orders_over"], python_orders_over=r.orders_over,
                             pf_status="pass" if totals and not single["orders_over"] else "FAIL", python_status=r.status))
    out = pd.DataFrame(rows)
    out.to_csv(RESULTS / "pf" / "harmonics" / "comparison.csv", index=False)
    print(out.round(3).to_string())


if __name__ == "__main__":
    main()
