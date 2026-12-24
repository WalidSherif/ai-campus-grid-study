"""Harmonic load flow of one 34.5 kV campus section, run inside PowerFactory 15.1 (project Campus_Harmonics).

Circuit: a quarter of the minimum grid fault level (the worst case, as in the Python study), one 120 MVA transformer, cable charging, a 15 % resistive load share, the
converter load as a current source, and the capacitor bank option. PowerFactory reads a balanced spectrum on fixed rows
5,7,11,13,17,19,23,25,29,31,35,37 and ignores the listed orders, so all twelve rows are filled.
"""
import math, json
assert app.GetActiveProject().loc_name == 'Campus_Harmonics'
ORD = [5, 7, 11, 13, 17, 19, 23, 25, 29, 31, 35, 37]
SP = {'Active front end': [2.0, 1.5, 1.0, 0.8, 0.5, 0.4, 0.3, 0.3, 0, 0, 0.3, 0.3], '12-pulse rectifier': [1.5, 1.0, 6.0, 4.5, 0.3, 0.3, 2.0, 1.5, 0, 0, 1.0, 0.9]}
net = [n for n in flat(app.GetCalcRelevantObjects('*.ElmNet')) if 'Summary' not in n.loc_name][0]
def g(n): return flat(net.GetContents(n, 1))
lib = app.GetProjectFolder('equip')
for o in flat(lib.GetContents('zz.TypHmccur')): o.Delete()
for n, v in SP.items():
    h = flat(lib.GetContents(n + '.TypHmccur'))[0]
    for a in ('ifreqs', 'ka', 'kb', 'kc', 'kbal', 'ca_phase', 'cb_phase', 'cc_phase', 'cbal_phase'): h.SetAttributeLength(a, 12)
    h.ifreqs = [float(o) for o in ORD]
    for a in ('ka', 'kb', 'kc', 'kbal'): setattr(h, a, [float(q) for q in v])
conv = g('Converters.ElmLod')[0]; s = g('CapacitorBank.ElmShnt')[0]; x = g('UtilityPOI.ElmXnet')[0]
b = g('2 CAMP35.ElmTerm')[0]; hv = g('1 POI500.ElmTerm')[0]; tr = g('trf_1_2_1.ElmTr2')[0]
x.snss = SK_MVA / 4; x.cmax = 1.0
l = app.GetFromStudyCase('ComLdf'); hl = app.GetFromStudyCase('ComHldf')
hl.iopt_net = 0; hl.iopt_allfrq = 0; hl.iopt_hrmsrc = 0; hl.iopt_thd = 0; hl.frnom = 60.0
def bank(k):
    s.outserv = 1 if k == 0 else 0
    if k == 1: s.shtype = 2; s.qcapn = 15.0
    if k == 2: s.shtype = 0; s.fres = 60 / math.sqrt(.07); s.greaf0 = 0.0; s.qtotn = 15 / 0.93
out = []; worst = 0; bad = 0
for k in (0, 1, 2):
    bank(k); x.usetp = 1.0
    for _ in range(4): l.Execute(); x.usetp = x.usetp / b.GetAttribute('m:u')
    l.Execute(); i1 = conv.GetAttribute('m:I:bus1') * 1000
    for n, sp in SP.items():
        conv.phmc = flat(lib.GetContents(n + '.TypHmccur'))[0]
        for o, pc in zip(ORD, sp):
            hl.fshow = 60.0 * o; bad += hl.Execute(); inj = 100 * conv.GetAttribute('m:I:bus1') / i1; worst = max(worst, abs(inj - pc))
            out.append([k, n, o, round(inj, 6), 100 * b.GetAttribute('m:u'), 100 * hv.GetAttribute('m:u'), tr.GetAttribute('m:I:bushv'), i1])
        l.Execute()
bank(2); conv.phmc = flat(lib.GetContents('Active front end.TypHmccur'))[0]; l.Execute()
f = open(OUT, 'w'); f.write('bank,spectrum,order,injected_pct,v35_pct,vhv_pct,ihv_a,i1_a\n')
for r in out: f.write(','.join(str(q) for q in r) + '\n')
f.close(); print('rows', len(out), 'worst injection error', worst, 'failed runs', bad)
