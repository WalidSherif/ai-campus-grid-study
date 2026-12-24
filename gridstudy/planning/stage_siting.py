"""Stage 3: rank candidate POIs and find AC-verified N-1 hosting capacity on the grid as it is today."""
import json
import numpy as np, pandas as pd
from ..core.grid import *
from ..core.grid import RESULTS, load_case
from ..core.linear import Linear
from .optimize import RESOURCE
from ..core.security import balanced, n1, branch_label
from .siting import add_load, add_plant, ac_secure, fault_mva, hosting, participation, transfer_limits
from ..core import assumptions as A

OUT = RESULTS / "siting"
RE_AREAS = (1, 2, 3, 4)            # areas that already host most wind and solar


def critical_outages(c, r, parts, n=110):
    """Outages with the highest DC post-contingency loading once the project is in, plus every local branch."""
    L = Linear(c)
    inj = np.zeros(len(c.bus))
    for bus, mw in parts: inj[bus] += mw
    inj += participation(c, inj.sum() < 0) * abs(inj.sum())
    f = r.Sf.real + L.flows(inj)
    D = L.lodf(np.arange(len(f)))
    radial = np.isnan(D).any(0); D[:, radial] = 0
    df = L.flows(inj)
    post = np.abs(f[:, None] + D * f[None, :]) / c.branch[:, [RATEA]] * 100
    sens = np.abs(df[:, None] + D * df[None, :]) > 0.02 * max(abs(mw) for _, mw in parts)
    np.fill_diagonal(post, 0)
    worst = np.where(sens, post, 0).max(0)
    worst[radial] = 0
    ks = set(np.argsort(-worst)[:n].tolist())
    for bus, _ in parts: ks |= set(np.flatnonzero((c.branch[:, F] == bus) | (c.branch[:, T] == bus)).tolist())
    return np.array(sorted(ks))


def pick(d, per_area=2, total=8):
    return d.sort_values("limit_mw", ascending=False).groupby("area").head(per_area).head(total)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    c = load_case(); r = balanced(c)
    cache = {}
    ehv = np.flatnonzero(c.bus[:, BKV] >= 200)
    sc, xr = fault_mva(c, ehv)
    tabs = {}
    for kind in ("load", "re"):
        f = OUT / f"screen_{kind}.csv"
        d = transfer_limits(c, r, ehv, kind == "load")
        d["area"], d["kv"], d["name"] = c.bus[d.bus, AREA].astype(int), c.bus[d.bus, BKV], [c.label(b) for b in d.bus]
        d["fault_mva"], d["xr"] = sc, xr
        d["limiting_element"] = [branch_label(c, k) for k in d.element]
        d["limiting_outage"] = ["none (N-0)" if k < 0 else branch_label(c, k) for k in d.outage]
        d.to_csv(f, index=False); tabs[kind] = d
    cand = {"load": pick(tabs["load"]), "re": pick(tabs["re"][tabs["re"].area.isin(RE_AREAS)])}
    final = {}
    for kind, d in cand.items():
        rows = []
        for _, w in d.iterrows():
            b = int(w.bus)
            hi = 2000.0
            probe = min(max(w.limit_mw, 300), hi)
            ks = critical_outages(c, r, [(b, -probe if kind == "load" else probe)])
            def test(mw):
                def make(cc):
                    if kind == "load": add_load(cc, b, mw); return mw
                    add_plant(cc, b, mw, mw, "wind", vset=r.vm[b]); return -mw
                return ac_secure(c, r, make, ks, mw, cache)
            cap, why = hosting(test, hi)
            own = np.flatnonzero((c.branch[:, F] == b) | (c.branch[:, T] == b))
            weak = min(float(fault_mva(c, [b], (k,))[0][0]) for k in own)
            rate = 300.0 if kind == "load" else 1000.0       # 800 MW renewables plus 200 MW battery share one POI
            wind, pv = RESOURCE[int(w.area)]
            rows.append(dict(bus=b, ext=int(c.ext[b]), name=w["name"], area=int(w.area), kv=w.kv, dc_limit_mw=w.limit_mw, ac_hosting_mw=cap, ac_limit=why,
                             fault_mva=w.fault_mva, fault_mva_n1=weak, scr_n1=weak / rate, resource=(3 * wind + 5 * pv) / 8, outages_checked=len(ks),
                             dc_limiting_element=w.limiting_element, dc_limiting_outage=w.limiting_outage))
            print(kind, rows[-1]["name"], f"DC {w.limit_mw:.0f} AC {cap:.0f} SCR {weak / rate:.1f} | {why}", flush=True)
        t = pd.DataFrame(rows)
        need = 300.0 if kind == "load" else 800.0
        t["score"] = 0.5 * np.minimum(t.ac_hosting_mw / need, 2) / 2 + 0.3 * np.minimum(t.scr_n1 / 10, 1) + 0.2 * (np.minimum(t.resource / t.resource.max(), 1) if kind == "re" else 1.0)
        t = t.sort_values("score", ascending=False)
        t.to_csv(OUT / f"candidates_{kind}.csv", index=False)
        final[kind] = t
    best = dict(load=[int(b) for b in final["load"].bus[:3]], re=[int(b) for b in final["re"].bus[:3]])
    # keep one strong-resource western site in the shortlist so the optimizer can weigh resource against wires
    if not set(final["re"].set_index("bus").area.loc[best["re"]]) & {1, 3}:
        west = final["re"][final["re"].area.isin((1, 3))]
        if len(west): best["re"][2] = int(west.bus.iloc[0])
    (OUT / "shortlist.json").write_text(json.dumps(best))
    print(best, flush=True)
    lb, rb = best["load"][0], best["re"][0]
    ks = critical_outages(c, r, [(lb, -600.0), (rb, 1000.0)], 130)
    reg = []
    for lm in (0, 300, 600, 900, 1200):
        for gm in (0, 400, 800, 1200, 1600):
            def make(cc):
                if lm: add_load(cc, lb, lm)
                if gm: add_plant(cc, rb, gm, gm, "wind", vset=r.vm[rb])
                return lm - gm
            ok, why = ac_secure(c, r, make, ks, max(lm, gm, 1), cache)[:2]
            reg.append(dict(load_mw=lm, re_mw=gm, secure=ok, reason=why))
    pd.DataFrame(reg).to_csv(OUT / "joint_region.csv", index=False)
    print(pd.DataFrame(reg).pivot(index="load_mw", columns="re_mw", values="secure"))


if __name__ == "__main__":
    main()
