import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pandapower as pp
from pandapower.converter.pypower.to_ppc import to_ppc


def case_from_pp(fn, qlim=False):
    net = fn()
    # The archived IEEE fixtures use constant transformer impedances. Older
    # fixture tables omit the flag required by pandapower's current schema.
    if "tap_dependency_table" not in net.trafo and not len(net.get("characteristic", ())):
        net.trafo["tap_dependency_table"] = False
    # pi model: to_ppc drops the conductance column that the default T model creates
    pp.runpp(net, enforce_q_lims=qlim, tolerance_mva=1e-8, trafo_model="pi")
    ppc = to_ppc(net, init="flat", calculate_voltage_angles=True, trafo_model="pi")
    from gridstudy.core.grid import from_arrays
    c = from_arrays(fn.__name__, ppc["baseMVA"], ppc["bus"].real, ppc["gen"].real, ppc["branch"].real)
    return net, c
