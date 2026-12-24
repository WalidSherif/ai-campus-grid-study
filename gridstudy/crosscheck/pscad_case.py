"""Write the PSCAD 4.5 project gridstudy/crosscheck/pscad/bess_weakgrid.pscx: the 200 MW plant of emt.py on a Thevenin grid.

Circuit in PSCAD library parts, control in bess_ctrl.f, settings in bess.in (see pscad_run.py). Open it in PSCAD and press Run.
"""
from pathlib import Path
from xml.sax.saxutils import escape
import math

HERE = Path(__file__).parent / "pscad"
ZB = 34.5**2 / 200; WB = 2 * math.pi * 60
RF, LF, CF, RD = .005 * ZB, .15 * ZB / WB, .05 / ZB / WB * 1e6, .15 * ZB
_id = [410000000]


def nid():
    _id[0] += 1013
    return _id[0]


def plist(d, link="-1"):
    return f'<paramlist link="{link}" name="">' + "".join(f'<param name="{k}" value="{escape(str(v), {chr(34): "&quot;"})}" />' for k, v in d.items()) + "</paramlist>"


def comp(defn, x, y, orient=0, i=None, w=40, h=40, **p):
    return f'<User classid="UserCmp" name="" defn="{defn}" id="{i or nid()}" x="{x}" y="{y}" w="{w}" h="{h}" z="1" orient="{orient}" link="-1">{plist(p)}</User>\n'


def wire(x, y, x2, y2):
    return f'<Wire classid="WireOrthogonal" name="" x="{x}" y="{y}" w="{abs(x2-x)+8}" h="{abs(y2-y)+8}" orient="0"><vertex x="0" y="0" /><vertex x="{x2-x}" y="{y2-y}" /></Wire>\n'


def label(name, x, y): return comp("master:datalabel", x, y, Name=name)


def note(t, x, y, w, h, font=1):
    return (f'<Sticky classid="Sticky" x="{x}" y="{y}" w="{w}" h="{h}"><paramlist><param name="font" value="{font}" /><param name="align" value="0" /><param name="style" value="0" />'
            f'<param name="arrows" value="0" /><param name="fg_color" value="0" /><param name="bg_color" value="15792890" /></paramlist><![CDATA[{t}]]></Sticky>\n')


def source(name, sig, x, y):
    """Ideal voltage source to ground, terminal at (x, y), value set by the control signal in kV."""
    s = comp("master:source_1", x, y + 36, 1, w=35, h=105, Name=name, Type=6, Grnd=1, Spec=0, Cntrl=1, AC=0, Vm="1.0 [kV]", Tc="0.0 [s]", Ph="0.0 [deg]", f="0.0 [Hz]", P="0.0 [MW]", Q="0.0 [MVAR]",
             R="1.0 [ohm]", Rs="1.0 [ohm]", Rp="1.0 [ohm]", Lp="0.1 [H]", R_="1.0 [ohm]", L="0.1 [H]", C="1.0 [uF]", L_="0.1 [H]", C_="1.0 [uF]", CUR="")
    return s + wire(x - 72, y + 36, x - 36, y + 36) + label(sig, x - 72, y + 36)


def phase(p, y):
    s = source(f"Conv{p}", f"U{p}", 180, y) + wire(180, y, 216, y) + comp("master:ammeter", 216, y, Name=f"I{p}") + wire(252, y, 270, y)
    s += comp("master:resistor", 270, y, R=f"{RF:.5g} [ohm]") + wire(306, y, 360, y) + comp("master:inductor", 360, y, L=f"{LF*1e3:.5g} [mH]") + wire(396, y, 558, y)
    s += comp("master:voltmetergnd", 432, y, Name=f"V{p}")
    s += comp("master:resistor", 504, y, 1, R=f"{RD:.4g} [ohm]") + wire(504, y + 36, 504, y + 72) + comp("master:capacitor", 504, y + 72, 1, C=f"{CF:.4g} [uF]") + comp("master:ground", 504, y + 108, 1)
    return s + comp("bess_weakgrid:grid_rl", 594, y, w=80, h=30) + wire(630, y, 702, y) + source(f"Grid{p}", f"E{p}", 702, y)


INS = ["VA", "VB", "VC", "IA", "IB", "IC"]; OUTS = ["UA", "UB", "UC", "EA", "EB", "EC", "VPCC", "IPCC", "PPCC", "FREQ"]
CX, CY = 1026, 342


def port(n, x, y, mode): return f'<port model="Transfer" name="{n}" x="{x}" y="{y}" dim="1" mode="{mode}" type="Real" internal="false"><![CDATA[true]]></port>\n'


def text(t, x, y, a="Middle"): return f'<text x="{x}" y="{y}" stroke="Black" fill="Black" font-size="Small" text-anchor="{a}"><![CDATA[{t}]]></text>\n'


def line(x1, x2, y): return f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="Black" stroke-width="0.2" stroke-dasharray="none" port="" />\n'


def definition(name, desc, svg, script):
    return (f'<Definition classid="UserCmpDefn" name="{name}" group="" url="" version="" build="" crc="0" instances="1" key="" view="false" date="0"><paramlist name=""><param name="Description" value="{desc}" /></paramlist>'
            f'<form name="" w="320" h="400" splitter="60" /><svg viewBox="-200 -200 200 200">{svg}</svg><script>{script}</script></Definition>\n')


def rect(x, y, w, h): return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" stroke="Black" stroke-width="0.2" stroke-dasharray="none" fill-style="Hollow" fill-fg="Black" fill-bg="Black" port="" />\n'


def build(name="bess_weakgrid", stop=3.0, step=10, folder=HERE):
    svg = rect(-72, -180, 144, 360) + text("Plant control", 0, -8) + text("bess_ctrl.f", 0, 8) + text("100 us sampling", 0, 24); schem = ""
    for k, n in enumerate(INS):
        y = -90 + 36 * k; svg += port(n, -108, y, "Input") + line(-108, -72, y) + text(n, -66, y + 3, "Start"); schem += wire(CX - 144, CY + y, CX - 108, CY + y) + label(n, CX - 144, CY + y)
    for k, n in enumerate(OUTS):
        y = -162 + 36 * k; svg += port(n, 108, y, "Output") + line(72, 108, y) + text(n, 66, y + 3, "End"); schem += wire(CX + 108, CY + y, CX + 144, CY + y) + label(n, CX + 144, CY + y)
    call = "#FUNCTION INTEGER EMTDC_RUN Current run number\n#LOCAL INTEGER IVD1_1\n      CALL BESS_CTRL(EMTDC_RUN(),IVD1_1,TIME,DELT,$VA,$VB,$VC,$IA,$IB,$IC,\n     &  $UA,$UB,$UC,$EA,$EB,$EC,$VPCC,$IPCC,$PPCC,$FREQ)\n      CALL MRUNVINI(IVD1_1,1,0)"
    ctrl = definition("bess_ctrl", "Plant control and source voltages", svg, f'<segment name="Dsdyn"><![CDATA[{call}]]></segment>')
    ep = "".join(f'<port model="Natural" name="{n}" x="{x}" y="0" dim="1" mode="Electrical" type="NonRemovable" internal="false"><![CDATA[true]]></port>\n' for n, x in (("NA", -36), ("NB", 36)))
    grid = definition("grid_rl", "Grid resistance and inductance from SCR and X/R", ep + rect(-27, -14, 54, 28) + line(-36, -27, 0) + line(27, 36, 0) + text("Grid R-L", 0, 3),
                      '<segment name="Branch"><![CDATA[BR = $NA $NB 1.0 0.01 0.0]]></segment><segment name="Dsdyn"><![CDATA[#BEGIN\n#LOCAL REAL RVD1_1\n#LOCAL REAL RVD1_2\n'
                      '      CALL BESS_GRID(RVD1_1,RVD1_2)\n      CALL E_BRANCH_CFG($BR,$SS,1,1,0,RVD1_1,RVD1_2,0.0)\n#ENDBEGIN]]></segment>')
    body = note("200 MW battery plant on a weak grid", 54, 18, 700, 36, 2)
    body += note("Each line of bess.in is one run: mode (0 grid-following, 1 grid-forming), SCR, X/R, PLL Hz, switching (0/1), event (0 2 % step, 1 dip to 0.3 pu, 2 phase A to ground), start s, end s. "
                 "Without the file: grid-following, SCR 3, dip at 1.9 s.", 54, 612, 640, 72)
    for k, p in enumerate("ABC"): body += phase(p, 126 + 162 * k)
    body += comp("bess_weakgrid:bess_ctrl", CX, CY, w=220, h=370) + schem
    chans = [("PCC voltage", "VPCC", "pu", 0, 1.4), ("Converter current", "IPCC", "pu", 0, 1.8), ("Active power", "PPCC", "pu", -1.4, 1.4), ("Control frequency", "FREQ", "Hz", 55, 65), ("Phase A voltage", "VA", "kV", -45, 45), ("Phase A current", "IA", "kA", -9, 9)]
    ids = []
    for k, (n, s, u, lo, hi) in enumerate(chans):
        x, y = 846 + 180 * (k % 3), 594 + 54 * (k // 3); i = nid(); ids.append(i)
        body += label(s, x, y) + wire(x, y, x + 36, y) + comp("master:pgb", x + 36, y, i=i, w=105, h=37, Name=n, Group="Plant", Display=1, Scale="1.0", Units=u, mrun=0, Pol=0, Min=lo, Max=hi)
    fid = nid(); graphs = ""; mainp = plist({"xmin": 0, "xmax": 3}, fid)
    for (n, s, u, lo, hi), i in list(zip(chans, ids))[:4]:
        g = nid(); lim = plist({"ymin": lo, "ymax": hi}, g); mainp += lim
        graphs += (f'<Graph classid="OverlayGraph" id="{g}" link="-1">' + plist(dict(title=n, units=u, gridvalue=(hi - lo) / 5, yintervalue=0, grid="true", ticks="false", glyphs="false", yinter="true", xinter="true", marker="false", trigger="false",
                   autocolor="false", invertcolor="false", crosshair="false", manualscale="false")) + f'<Curve classid="Curve" name="{n}" link="{i}" color="33554432" bold="0" show="255" mode="0" />{lim}</Graph>')
    body += (f'<Frame classid="GraphFrame" name="frame" x="1386" y="54" w="540" h="630" id="{fid}" link="-1">' + plist(dict(Icon="-1,-1", state=1, title="Plant response", XLabel="", Pan="false,75", markers="false", glyphs="false", ticks="false", grid="false",
             yinter="false", xinter="false", snapaperture="false", dynaperture="true", minorgrids="false", lockmarkers="false", deltareadout="false", xmarker=0, omarker=0)) + plist({"xmin": 0, "xmax": 3}, fid) + graphs + "</Frame>\n")
    body += '<FileCmp classid="FileCmp" x="846" y="54" w="72" h="54" name="bess_ctrl.f" />\n'
    st = dict(creator="flagship study", time_duration=stop, time_step=step, sample_step=100, chatter_threshold=0.001, branch_threshold=0.0000001, latency_count=100, StartType=0, PlotType=1, output_filename="bess.out", SnapType=0, SnapTime=0.3,
              snapshot_filename="bess.snp", MrunType=0, Mruns=10, multirun_filename="mrun", Scenario="", Advanced=1279, Options=0, Build=20, Warn=1, Check=7, description="Battery plant on a weak grid", revisor="flagship study", architecture="windows",
              Source="", Debug=0, startup_filename="")
    mid = nid(); sid = nid(); canvas = '<param name="monitor_bus_voltage" value="0" /><param name="show_grid" value="0" /><param name="size" value="2" /><param name="orient" value="1" /><param name="show_border" value="0" />'
    doc = (f'<project name="{name}" version="4.5.0" schema="0" Target="EMTDC">\n<paramlist name="Settings">' + "".join(f'<param name="{k}" value="{v}" />\n' for k, v in st.items()) + "</paramlist>\n"
           f'<hierarchy><call name="Station" link="{sid}" z="0" instance="-1" view="false"><call name="Main" link="{mid}" z="0" view="true" instance="0" /></call></hierarchy>\n<definitions>\n'
           f'<Definition classid="StationDefn" name="Station" group="" url="" version="" build="" crc="0" instances="1" key="" view="false"><paramlist name=""><param name="Description" value="" /></paramlist>'
           f'<schematic classid="StationCanvas" zoomlevel="6" scrollx="0" scrolly="0"><paramlist>{canvas}</paramlist><Wire classid="WireBranch" name="Main" x="180" y="180" w="62" h="80" orient="0" id="{mid}" I="0" J="0" K="0">'
           f'<vertex x="0" y="0" /><vertex x="0" y="18" /><vertex x="54" y="54" /><vertex x="54" y="72" /><User classid="UserCmp" name="Main" id="{mid}" x="0" y="0" w="0" h="0" z="-1" orient="0" defn="Main" link="{mid}">'
           + plist({}) + mainp + "</User></Wire></schematic></Definition>\n" + ctrl + grid +
           f'<Definition classid="UserCmpDefn" name="Main" group="" url="" version="" build="" crc="0" instances="1" key="" view="false" date="0"><paramlist><param name="Description" value="Main Page" /></paramlist><form name="" w="320" h="400" splitter="60" />'
           '<svg viewBox="-200 -200 200 200" /><script /><schematic classid="UserCanvas" zoomlevel="6" scrollx="0" scrolly="0"><paramlist><param name="show_signal" value="0" /><param name="show_virtual" value="0" />'
           f'<param name="show_sequence" value="0" /><param name="auto_sequence" value="1" />{canvas}</paramlist>\n{body}</schematic></Definition>\n</definitions>\n<paramlist name="Libs" />\n</project>\n')
    p = Path(folder) / f"{name}.pscx"; p.write_text(doc.replace("bess_weakgrid:", name + ":"), encoding="utf-8"); return p


if __name__ == "__main__":
    import xml.dom.minidom
    p = build(); xml.dom.minidom.parse(str(p)); print("wrote", p, p.stat().st_size, "bytes")
