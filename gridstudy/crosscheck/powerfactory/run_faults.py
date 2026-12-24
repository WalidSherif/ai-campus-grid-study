# Runs inside PowerFactory 15.1: bolted 3ph, LL, SLG and LLG faults at every bus, complete method, 1.0 pu pre-fault.
# Machine reactances and zero-sequence assumptions are those of gridstudy.crosscheck.pf_plan. Expects app, flat, D, SLUG,
# SETUP (write the machine and zero-sequence data) and CASES, a list of (fault, 'sync' or 'ibr').
import csv, time

def rd(name):
    with open(D + '\\' + SLUG + '_' + name + '.csv') as f: return list(csv.DictReader(f))

u = flat(app.GetCurrentUser())[0]
[x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == globals().get('PREFIX', 'PlanF_') + SLUG][0].Activate()
if not flat(app.GetActiveStudyCase()):
    flat(flat(app.GetProjectFolder('study'))[0].GetContents('*.IntCase'))[0].Activate()
Sym = dict((x.loc_name, x) for x in flat(app.GetCalcRelevantObjects('*.ElmSym')))
Br = dict((x.loc_name, x) for k in ('*.ElmLne', '*.ElmTr2') for x in flat(app.GetCalcRelevantObjects(k)))
T = dict((int(x.loc_name.split()[0]), x) for x in flat(app.GetCalcRelevantObjects('*.ElmTerm')))

class OutOfTime(Exception): pass
START = time.time()

def put(o, a, v):
    """Write only what differs: a write takes about 35 ms, so setup is resumable. Stored values are single precision."""
    w = o.GetAttribute(a)
    if w == v or (isinstance(v, float) and abs(w - v) <= 1e-5 * max(abs(v), 1e-9)): return
    if time.time() - START > 480: raise OutOfTime('call again to continue')
    o.SetAttribute(a, v)

mach = [(Sym['sym_%s_%s' % (m['bus'], m['id'])], m) for m in rd('machines')]
if SETUP:
    for s, m in mach:
        ty = s.typ_id; x = float(m['xdss'])
        for a, v in (('xdss', x), ('xdsss', x), ('x2sy', x), ('r2sy', 0.0), ('rstr', 0.0), ('x0sy', 0.1), ('r0sy', 0.0), ('nslty', 2 if m['grounded'] == '1' else 1)): put(ty, a, v)
    for b in rd('branch_python'):
        tr = b['is_trafo'] == 'True'
        n = ('trf' if tr else 'lne') + '_%s_%s_%s'
        e = Br.get(n % (b['f'], b['t'], b['ckt'])) or Br.get(n % (b['t'], b['f'], b['ckt']))
        ty = e.typ_id
        if not tr:
            put(ty, 'rline0', 3 * ty.rline); put(ty, 'xline0', 3 * ty.xline); put(ty, 'bline0', 0.6 * ty.bline)
        else:
            put(ty, 'uk0tr', ty.uktr); put(ty, 'ur0tr', ty.pcutr / 10.0 / ty.strn)
            if b['delta'] != '0':
                dbus = int(b['f'] if b['delta'] == '1' else b['t'])
                lv = int(e.buslv.GetParent().loc_name.split()[0])
                if lv == dbus: put(ty, 'tr2cn_l', 'D'); put(ty, 'nt2ag', 1.0)
                else: put(ty, 'tr2cn_h', 'D'); put(ty, 'nt2ag', 1.0)

shc = flat(app.GetFromStudyCase('ComShc'))[0]
shc.iopt_mde = 3; shc.iopt_allbus = 2; shc.ildfinit = 0; shc.cfac_full = 1.0; shc.iopt_asc = 0; shc.Rf = 0; shc.Xf = 0
def service(tag):   # state always comes from the exported file, so an interrupted run cannot leave a wrong one behind
    for s, m in mach: put(s, 'outserv', 1 if (m['on'] == '0' or (tag == 'sync' and m['ibr'] == '1')) else 0)

KIND = {'k3': '3psc', 'k2': '2psc', 'k1': 'spgf', 'k2e': '2pgf'}   # unbalanced types take about 2 minutes each
try:
    for name, tag in CASES:
        service(tag); shc.iopt_shc = KIND[name]
        assert shc.Execute() == 0, name + ' failed'
        rows = [(b, t.GetAttribute('m:Ikss') if name == 'k3' else max(t.GetAttribute('m:Ikss:' + p) for p in 'ABC'),) + ((t.GetAttribute('m:R'), t.GetAttribute('m:X')) if name == 'k3' else ()) for b, t in sorted(T.items())]
        with open(D + '\\' + SLUG + '_sc_pf_' + name + '_' + tag + '.csv', 'w', newline='') as f:
            w = csv.writer(f); w.writerow(['bus', 'ka'] + (['r', 'x'] if name == 'k3' else [])); w.writerows(rows)
        print(name, tag, len(rows), 'POI', [r for r in rows if r[0] == 7095], 'RE', [r for r in rows if r[0] == 3088], round(time.time() - START), 's')
finally:
    service('ibr')
