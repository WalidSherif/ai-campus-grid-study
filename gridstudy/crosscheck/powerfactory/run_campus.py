# Runs inside PowerFactory 15.1 (Python 3.3): load flow of every transfer state and IEC 60909 faults of the revised campus.
# Expects app, flat and D (results/pf/campus_revised) to be defined by the caller.
import csv, json

def rd(name):
    with open(D + '\\' + name + '.csv') as f: return list(csv.DictReader(f))

def wr(name, head, rows):
    with open(D + '\\' + name + '.csv', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)

def A(o, a):
    v = o.GetAttribute(a)
    return v[-1] if isinstance(v, (list, tuple)) else v

u = flat(app.GetCurrentUser())[0]
NAME = 'Campus_Revised'
if not [x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == NAME]:
    if not flat(app.GetFromStudyCase('ComPsse')):
        [x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == 'Campus_SC'][0].Activate()
    o = flat(app.GetFromStudyCase('ComPsse'))[0]
    o.rawname = D + '\\campus_revised_v30.raw'; o.targname = NAME; o.ifrq = 60.0; o.iopt_fonly = 0
    assert o.Execute() == 0, 'import failed'
[x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == NAME][0].Activate()
if not flat(app.GetActiveStudyCase()):
    flat(flat(app.GetProjectFolder('study'))[0].GetContents('*.IntCase'))[0].Activate()

rel = lambda k: flat(app.GetCalcRelevantObjects(k))
term = dict((int(t.loc_name.split()[0]), t) for t in rel('*.ElmTerm'))
load = dict((int(x.loc_name.split('_')[1]), x) for x in rel('*.ElmLod'))
trafo = dict((tuple(int(i) for i in x.loc_name.split('_')[1:3]), x) for x in rel('*.ElmTr2'))
info = json.load(open(D + '\\faults_input.json')); sec = info['sections']
print(NAME, len(term), 'buses', len(load), 'loads', len(trafo), 'transformers')
for x in rel('ZZ_*.ElmXnet'): x.outserv = 1
for x in rel('*.ElmSym'): x.outserv = 0

# 1. load flow of every state
ldf = flat(app.GetFromStudyCase('ComLdf'))[0]; ldf.iopt_lim = 0; ldf.iopt_at = 0; ldf.iopt_asht = 0; ldf.iopt_pq = 0
ldf.errlf = 1e-4; ldf.erreq = 1e-3
main = dict((s, trafo.get((1, b)) or trafo.get((b, 1))) for s, b in sec.items())
mid = [t for (a, b), t in trafo.items() if abs(min(term[a].uknom, term[b].uknom) - 13.8) < 0.1 and max(term[a].uknom, term[b].uknom) < 40]
print(len(main), 'main and', len(mid), 'block transformers')
loads = {}
for r in rd('loads'): loads.setdefault(int(r['state']), []).append((int(r['bus']), float(r['mw']), float(r['mvar'])))
def mva(t): return max(t.GetAttribute('m:S:bushv'), t.GetAttribute('m:S:buslv'))
rows = []
def setup(n, lost):
    for s, t in main.items(): t.outserv = 1 if s in lost else 0
    for b, p, q in loads[n]: load[b].plini = p; load[b].qlini = q
for r in rd('states_python'):
    n = int(r['state']); lost = r['lost_mains'].split(); setup(n, lost)
    ok = ldf.Execute() == 0
    if not ok: rows.append((n, 0) + ('',) * 6); continue
    on = [t for t in main.values() if not t.outserv]
    p = sum(t.GetAttribute('m:P:bushv') for t in on); q = sum(t.GetAttribute('m:Q:bushv') for t in on)
    served = [1] + [b for s, b in sec.items() if s not in lost] + [b for b, x, y in loads[n] if x > 0]
    # the 34.5 kV end of each served train and the cable end at the 480 V board
    for (a, b), t in trafo.items():
        if t not in main.values():
            lo, hi = sorted((a, b), key=lambda i: term[i].uknom)
            if lo in served: served.append(hi)
    v = [A(term[b], 'm:u') for b in served if A(term[b], 'm:u') > 0.1]
    rows.append((n, 1, p, q, 100 * max(mva(t) for t in on) / 120.0, 100 * max(mva(t) for t in mid if A(term[1], 'm:u') > 0 and not t.outserv and t.HasResults(0)) / 30.0, min(v), max(v)))
    if n == 0: wr('bus_pf', ['bus', 'vm'], [(b, A(t, 'm:u')) for b, t in sorted(term.items())])
wr('states_pf', ['state', 'converged', 'poi_mw', 'poi_mvar', 'main_pct', 'mid_pct', 'vmin', 'vmax'], rows)
print(len(rows), 'states,', sum(r[1] for r in rows), 'converged')
setup(0, [])

# 2. IEC 60909 three-phase faults: utility at the connection point, motors and standby sets at the 13.8 kV bus of train 1
grid = term[1].GetParent()
def source(name, bus):
    x = [i for i in rel(name + '.ElmXnet')] or flat(grid.GetContents(name + '.ElmXnet'))
    if x: return x[0]
    x = flat(grid.CreateObject('ElmXnet', name))[0]
    x.bus1 = flat(term[bus].CreateObject('StaCubic', 'Cub_' + name))[0]
    return x
B = info['buses']; mv = B['13.8 kV block bus']
util, motor, sets = source('ZZ_Utility', 1), source('ZZ_Motor', mv), source('ZZ_Sets', mv)
for x in rel('*.ElmSym'): x.outserv = 1
for x, s, smin, xr in ((util, info['sk_max'], info['sk_min'], info['xr']), (motor, info['motor_mva'], info['motor_mva'], 1e4), (sets, info['sets_mva'], info['sets_mva'], 1e4)):
    x.snss = s; x.snssmin = smin; x.xntrn = xr; x.xntrnmin = xr; x.rntxn = 1.0 / xr; x.rntxnmin = 1.0 / xr; x.cmax = 1.1; x.cmin = 1.0; x.bustp = 'SL' if x is util else 'PQ'
shc = flat(app.GetFromStudyCase('ComShc'))[0]
shc.iopt_mde = 1; shc.iopt_allbus = 2; shc.iopt_shc = '3psc'; shc.iopt_asc = 0; shc.Rf = 0; shc.Xf = 0
out = []
for case, which, on in (('maximum', 0, (1, 1, 0)), ('minimum', 1, (1, 0, 0)), ('closed transition, all sets with the utility', 0, (1, 1, 1))):
    for x, s in zip((util, motor, sets), on): x.outserv = 1 - s
    shc.iopt_cur = which
    assert shc.Execute() == 0, case
    print(case, 'c factor', shc.cfac)
    for name, b in B.items(): out.append((case, name, A(term[b], 'm:Ikss'), A(term[b], 'm:ip')))
wr('faults_pf', ['case', 'bus', 'pf_ka', 'pf_peak_ka'], out)
for x in (util, motor, sets): x.outserv = 1
for x in rel('*.ElmSym'): x.outserv = 0
for r in out: print(r)
