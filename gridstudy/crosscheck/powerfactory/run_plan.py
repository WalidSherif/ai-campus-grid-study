# Runs inside PowerFactory 15.1 (Python 3.3): load flow, N-1 and short circuit of plan F for one operating hour.
# Expects app, flat, D (results/pf/plan_F) and SLUG to be defined by the caller. PREFIX names the project, so that
# another configuration (results/pf/final) does not reuse the archived one.
import csv, time

def rd(name):
    with open(D + '\\' + SLUG + '_' + name + '.csv') as f: return list(csv.DictReader(f))

def wr(name, head, rows):
    with open(D + '\\' + SLUG + '_' + name + '.csv', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)

def A(o, a):
    v = o.GetAttribute(a)
    return v[-1] if isinstance(v, (list, tuple)) else v

u = flat(app.GetCurrentUser())[0]
NAME = globals().get('PREFIX', 'PlanF_') + SLUG
prj = [x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == NAME]
if not prj:
    o = flat(app.GetFromStudyCase('ComPsse'))[0]
    o.rawname = D + '\\' + SLUG + '.raw'; o.targname = NAME; o.ifrq = 60.0; o.iopt_fonly = 0
    assert o.Execute() == 0, 'import failed'
    prj = [x for x in flat(u.GetContents('*.IntPrj')) if x.loc_name == NAME]
prj[0].Activate()
if not flat(app.GetActiveStudyCase()):
    flat(flat(app.GetProjectFolder('study'))[0].GetContents('*.IntCase'))[0].Activate()

terms = flat(app.GetCalcRelevantObjects('*.ElmTerm')); num = dict((int(t.loc_name.split()[0]), t) for t in terms)
eq = dict((x.loc_name, x) for k in ('*.ElmLne', '*.ElmTr2', '*.ElmSym') for x in flat(app.GetCalcRelevantObjects(k)))
br = rd('branch_python')
def elem(b):
    p = 'trf' if b['is_trafo'] == 'True' else 'lne'
    return eq.get('%s_%s_%s_%s' % (p, b['f'], b['t'], b['ckt'])) or eq.get('%s_%s_%s_%s' % (p, b['t'], b['f'], b['ckt']))
E = [elem(b) for b in br]
is_tr = dict((e.loc_name, b['is_trafo'] == 'True') for b, e in zip(br, E))   # GetClassName() is very slow
print(NAME, 'buses', len(num), 'branches', len(E), 'not found', E.count(None))

# an interrupted run can leave an outage switched in the saved project: every branch starts in service
for e in E:
    if e.outserv: print('switched back in:', e.loc_name); e.outserv = 0

# 1. load flow with reactive limits
ldf = flat(app.GetFromStudyCase('ComLdf'))[0]; ldf.iopt_lim = 1; ldf.iopt_at = 0; ldf.iopt_asht = 0
ldf.errlf = 0.01; ldf.erreq = 0.01
assert ldf.Execute() == 0, 'load flow did not converge'
wr('bus_pf', ['bus', 'vm', 'va'], [(b, A(t, 'm:u'), A(t, 'm:phiu')) for b, t in sorted(num.items())])
def ends(e): return ('bushv', 'buslv') if is_tr[e.loc_name] else ('bus1', 'bus2')
END = [ends(e) for e in E]
def mva(i):
    try: return E[i].GetAttribute('m:S:' + END[i][0]), E[i].GetAttribute('m:S:' + END[i][1])
    except Exception: return 0.0, 0.0
wr('branch_pf', ['k', 's1', 's2'], [(b['k'],) + mva(i) for i, b in enumerate(br)])

# 2. N-1
t0 = time.time(); rows = []
rate = [float(b['rate']) for b in br]; hv = [(b, t) for b, t in num.items() if t.uknom > 60]
for r in rd('n1_python'):
    k = int(r['k']); e = E[k]; e.outserv = 1
    try:
        ok = ldf.Execute() == 0
        if ok:
            ld = max(100 * max(mva(i)) / s for i, s in enumerate(rate) if s > 0 and i != k)
            v, b = min((A(t, 'm:u'), b) for b, t in hv)
            rows.append((k, 1, ld, v, b, A(num[7095], 'm:u'), A(num[3088], 'm:u')))
        else: rows.append((k, 0, '', '', '', '', ''))
    finally: e.outserv = 0
wr('n1_pf', ['k', 'converged', 'max_loading', 'vmin', 'vmin_bus', 'v_load_poi', 'v_re_poi'], rows)
print('N-1', len(rows), 'outages', sum(r[1] for r in rows), 'converged', round(time.time() - t0), 's')
