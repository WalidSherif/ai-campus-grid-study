"""The grid-forming battery must deliver the droop response that the report states."""

import numpy as np
import pytest

from gridstudy.stability import dynamics as dy

BASE, RATING = 100.0, 200.0


@pytest.mark.parametrize("step_mw, limited", [(120.0, False), (2000.0, True)])
def test_battery_power_follows_its_droop_and_rating(step_mw, limited):
    """One generator without a governor limit, one battery and a load step: compare battery power with its droop."""
    import andes

    ss = andes.System(default_config=True, no_output=True)
    for i, kv in ((1, 230.0), (2, 34.5)):
        ss.add("Bus", dict(idx=i, name=f"B{i}", Vn=kv, v0=1.0, a0=0.0, area=1))
    ss.add("Area", dict(idx=1, name="1"))
    ss.add("Line", dict(idx="GSU", bus1=1, bus2=2, r=0.002 * BASE / RATING, x=0.10 * BASE / RATING, b=0.0, tap=1.0,
                        phi=0.0, Sn=BASE, Vn1=230.0, Vn2=34.5, trans=1))
    ss.add("PQ", dict(idx="LOAD", bus=1, p0=20.0, q0=2.0, vmax=1.3, vmin=0.7))
    ss.add("PQ", dict(idx="STEP", bus=1, p0=step_mw / BASE, q0=0.0, vmax=1.3, vmin=0.7))
    limits = dict(pmax=99, pmin=-99, qmax=99, qmin=-99)
    ss.add("Slack", dict(idx="G1", bus=1, p0=20.0, q0=2.0, v0=1.0, a0=0.0, Sn=4000.0, Vn=230.0, **limits))
    ss.add("PV", dict(idx="G2", bus=2, p0=0.0, q0=0.0, v0=1.0, Sn=RATING, Vn=34.5, **limits))
    ss.add("GENROU", dict(idx="M1", bus=1, gen="G1", Sn=4000.0, Vn=230.0, fn=60, M=8.0, **dy.GENROU))
    ss.add("SEXS", dict(idx="X1", syn="M1", TATB=0.1, TB=10.0, K=100.0, TE=0.05, EMIN=-4.0, EMAX=8.0))
    ss.add("TGOV1", dict(idx="T1", syn="M1", R=0.05, VMAX=1.2, VMIN=0.0, T1=0.4, T2=2.0, T3=6.0, Dt=0.0))
    ss.add("REGF1", dict(idx="GFM", bus=2, gen="G2", **dy.grid_forming(RATING, BASE)))
    ss.add("Toggle", dict(model="PQ", dev="STEP", t=1.0))       # load lost: the battery has to charge
    ss.setup()
    assert dy.run(ss, 12.0)

    f = ss.dae.ts.x[:, ss.GENROU.omega.a[0]]
    p = ss.dae.ts.y[:, ss.REGF1.Pe.a[0]] * BASE
    v = ss.dae.ts.y[:, ss.Bus.v.a[1]]
    top = f.argmax()
    assert f[top] > 1.0005
    assert np.ptp(v[ss.dae.ts.t > 11]) < 0.01                # in step, without a voltage swing
    if limited:
        assert f[top] > 1.03                                # droop alone would ask for more than the rating
        assert p[top] == pytest.approx(-RATING, rel=0.02)
    else:
        assert p[-1] == pytest.approx(-RATING * (f[-1] - 1) / 0.02, rel=0.03)
        assert abs(p).max() < RATING
    assert np.isfinite(ss.dae.ts.y).all()
