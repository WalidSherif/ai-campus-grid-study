import numpy as np, pytest
import pandapower as pp, pandapower.networks as nw
from pandapower.converter.pypower.to_ppc import to_ppc
from gridstudy.core.grid import *
from gridstudy.core.grid import from_arrays
from gridstudy.core.acpf import solve
from gridstudy.core.linear import Linear
from conftest import case_from_pp


@pytest.mark.parametrize("fn", [nw.case9, nw.case39, nw.case118])
def test_ac_matches_pandapower(fn):
    net, c = case_from_pp(fn)
    r = solve(c, qlim=False)
    assert r.converged
    np.testing.assert_allclose(r.vm[: len(net.bus)], net.res_bus.vm_pu.values, atol=1e-6)
    want = net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum()
    assert r.losses == pytest.approx(want, abs=0.01)


def test_lodf_equals_resolved_outage():
    _, c = case_from_pp(nw.case39)
    L = Linear(c)
    inj = np.random.default_rng(0).normal(0, 100, len(c.bus)); inj[L.ref] -= inj.sum()
    f0 = L.flows(inj)
    D = L.lodf(np.arange(len(c.branch)))
    checked = 0
    for k in range(len(c.branch)):
        if np.isnan(D[:, k]).any():
            continue
        c2 = c.copy(); c2.branch[k, BSTAT] = 0
        np.testing.assert_allclose(f0 + D[:, k] * f0[k], Linear(c2).flows(inj), atol=1e-6)
        checked += 1
    assert checked > 20


def test_radial_outage_is_islanding_not_secure():
    _, c = case_from_pp(nw.case39)
    L = Linear(c)
    radial = np.flatnonzero(np.isnan(L.lodf(np.arange(len(c.branch)))).any(0))
    c.branch[radial[0], BSTAT] = 0
    assert solve(c).status == "islanded"


def test_q_limits_hold():
    _, c = case_from_pp(nw.case118)
    r = solve(c)
    assert r.converged
    qmx = np.bincount(c.gen[:, GBUS].astype(int), c.gen[:, QMAX], len(c.bus))
    pv = c.bus[:, BTYPE] == 2
    assert (r.Qg[pv] <= qmx[pv] + 1e-3).all()
