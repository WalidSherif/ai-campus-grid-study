"""Stage 1: base case, reconciliation with pandapower, N-1 of the grid as it is, frozen baseline plan."""
import json, sys, platform
import numpy as np, pandas as pd
from .grid import *
from .grid import RESULTS, load_case, find_case_file
from .security import balanced, n1, violations, branch_label
from .acpf import solve
from . import assumptions as A


def pandapower_check(c, r):
    import pandapower as pp, warnings
    from pandapower.converter.pypower.from_ppc import from_ppc
    warnings.filterwarnings("ignore")
    def run(case, **kw):
        ppc = dict(version="2", baseMVA=case.baseMVA, bus=case.bus[:, :13].copy(), gen=case.gen[:, :21].copy(), branch=case.branch[:, :13].copy())
        net = from_ppc(ppc, f_hz=60)
        pp.runpp(net, calculate_voltage_angles=True, init="dc", trafo_model="pi", tolerance_mva=1e-6, numba=False, max_iteration=40, **kw)
        return net
    # pandapower never releases a unit once it hits a reactive limit, so its own limit logic is reported
    # separately and the engine comparison uses identical bus types
    own = run(c, enforce_q_lims=True).res_bus.vm_pu.reindex(range(len(c.bus))).values
    low, high = r.limits
    cc, gb = c.copy(), c.gen[:, GBUS].astype(int)
    cc.bus[low | high, BTYPE] = 1
    k = (low | high)[gb] & (c.gen[:, GSTAT] > 0)
    cc.gen[k, QG] = np.where(high[gb[k]], c.gen[k, QMAX], c.gen[k, QMIN])
    net = run(cc)
    vm = net.res_bus.vm_pu.reindex(range(len(c.bus))).values
    va = np.deg2rad(net.res_bus.va_degree.reindex(range(len(c.bus))).values)
    V = vm * np.exp(1j * va)
    from .acpf import admittance
    _, Yf, _ = admittance(c)
    Sf = V[c.branch[:, F].astype(int)] * (Yf @ V).conj() * c.baseMVA
    loss = float(net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum() + (net.res_impedance.pl_mw.sum() if len(net.impedance) else 0))
    pub = c.bus[:, VM]
    d = np.abs(Sf.real - r.Sf.real); lim = np.maximum(1, 0.01 * np.abs(r.Sf.real))
    dq = np.abs(Sf.imag - r.Sf.imag); limq = np.maximum(1, 0.01 * np.abs(r.Sf.imag))
    return dict(pandapower_limit_logic_dv_vs_published=float(np.nanmax(np.abs(own - pub))), max_dv_pu=float(np.nanmax(np.abs(vm - r.vm))), max_dp_mw=float(d.max()), max_dq_mvar=float(dq.max()),
                branches_outside_tolerance=int(((d > lim) | (dq > limq)).sum()), losses_pandapower_mw=loss, losses_here_mw=r.losses,
                passed=bool(np.nanmax(np.abs(vm - r.vm)) <= 1e-3 and not ((d > lim) | (dq > limq)).any()))


def main():
    out = RESULTS / "base"; out.mkdir(parents=True, exist_ok=True)
    c = load_case()
    r0 = solve(c)
    check = pandapower_check(c, r0)
    print("pandapower", check, flush=True)
    r = balanced(c)
    ld = r.loading(c)
    viol, stat = n1(c, r)
    viol.to_csv(out / "n1_violations.csv", index=False); stat.to_csv(out / "n1_status.csv", index=False)
    top = np.argsort(-ld)[:15]
    summ = dict(case=c.name, file=find_case_file().name, sha256=c.checksum, buses=len(c.bus), branches=len(c.branch), generators=len(c.gen),
                load_mw=c.bus[:, PD].sum(), losses_mw=r.losses, v_min=float(r.vm.min()), v_max=float(r.vm.max()), max_loading_pct=float(ld.max()),
                max_dv_vs_published=float(np.abs(r0.vm - c.bus[:, VM]).max()), pandapower=check, n0_violations=len(violations(c, r, A.VNORM)),
                n1_status=stat.status.value_counts().to_dict(), n1_violations=len(viol),
                top_loading=[(branch_label(c, int(k)), float(ld[k])) for k in top], python=platform.python_version())
    (out / "summary.json").write_text(json.dumps(summ, indent=1, default=float))
    np.save(out / "loading.npy", ld); np.save(out / "vm.npy", r.vm)
    print(json.dumps({k: v for k, v in summ.items() if k != "top_loading"}, default=float), flush=True)


if __name__ == "__main__":
    main()
