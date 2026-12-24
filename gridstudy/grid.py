"""Grid case container, MATPOWER reader and locating the study case."""
from __future__ import annotations
import hashlib, re
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
RESULTS = ROOT / "results"

# MATPOWER column numbers
BUS_I, BTYPE, PD, QD, GS, BS, AREA, VM, VA, BKV, ZONE, VMAX, VMIN = range(13)
GBUS, PG, QG, QMAX, QMIN, VG, MBASE, GSTAT, PMAX, PMIN = range(10)
F, T, R, X, B, RATEA, RATEB, RATEC, TAP, SHIFT, BSTAT = range(11)


@dataclass
class Case:
    """Network with buses renumbered 0..n-1; `ext` holds the original bus numbers."""
    name: str
    baseMVA: float
    bus: np.ndarray
    gen: np.ndarray
    branch: np.ndarray
    ext: np.ndarray
    gencost: np.ndarray | None = None
    fuel: list = field(default_factory=list)
    bus_name: list = field(default_factory=list)
    checksum: str = ""

    def copy(self) -> "Case":
        return Case(self.name, self.baseMVA, self.bus.copy(), self.gen.copy(), self.branch.copy(),
                    self.ext, None if self.gencost is None else self.gencost.copy(),
                    list(self.fuel), self.bus_name, self.checksum)

    @property
    def idx(self) -> dict:
        return {int(e): i for i, e in enumerate(self.ext)}

    def label(self, i: int) -> str:
        nm = self.bus_name[i].strip() if self.bus_name else ""
        return f"{int(self.ext[i])} {nm}".strip()


def from_arrays(name, baseMVA, bus, gen, branch, gencost=None, fuel=(), bus_name=(), checksum="") -> Case:
    bus, gen, branch = (np.array(a, float) for a in (bus, gen, branch))
    ext = bus[:, BUS_I].astype(int)
    look = {e: i for i, e in enumerate(ext)}
    bus[:, BUS_I] = np.arange(len(bus))
    gen[:, GBUS] = [look[int(b)] for b in gen[:, GBUS]]
    for c in (F, T):
        branch[:, c] = [look[int(b)] for b in branch[:, c]]
    return Case(name, float(baseMVA), bus, gen, branch, ext, gencost, list(fuel), list(bus_name), checksum)


def read_matpower(path) -> Case:
    path = Path(path)
    raw = path.read_bytes()
    text = re.sub(r"%[^\n]*", "", raw.decode("utf-8", "replace"))

    def matrix(key):
        m = re.search(rf"mpc\.{key}\s*=\s*\[(.*?)\]\s*;", text, re.S)
        if not m:
            return None
        rows = [r.split() for r in re.split(r"[;\n]", m.group(1).replace(",", " ")) if r.strip()]
        width = max(map(len, rows))
        return np.array([[float(v) for v in r] + [0.0] * (width - len(r)) for r in rows])

    def cells(key):
        m = re.search(rf"mpc\.{key}\s*=\s*\{{(.*?)\}}\s*;", text, re.S)
        return re.findall(r"'([^']*)'", m.group(1)) if m else []

    base = float(re.search(r"mpc\.baseMVA\s*=\s*([\d.eE+]+)", text).group(1))
    bus, gen, branch = matrix("bus"), matrix("gen"), matrix("branch")
    if bus is None or gen is None or branch is None:
        raise ValueError(f"{path.name}: bus, gen or branch table not found")
    ng = len(gen)
    fuel = cells("genfuel")
    names = cells("bus_name")
    return from_arrays(path.stem, base, bus, gen, branch, matrix("gencost"),
                       fuel if len(fuel) == ng else (), names if len(names) == len(bus) else (),
                       hashlib.sha256(raw).hexdigest())


def find_case_file() -> Path:
    """Series25 if the owner has placed it in data/raw, otherwise bundled ACTIVSg2000."""
    files = sorted(RAW.rglob("*.m"))
    hit = [f for f in files if re.search(r"series ?25|texas2k", f.name, re.I)] or files
    if hit:
        return hit[0]
    try:
        import matpower
        found = list(Path(matpower.__file__).parent.rglob("case_ACTIVSg2000.m"))
    except ImportError:
        found = []
    if not found:
        raise FileNotFoundError(
            "No grid case. Put the Texas2k Series25 MATPOWER .m file in data/raw "
            "(https://electricgrids.engr.tamu.edu/texas2k-series25/) or `pip install matpower`.")
    return found[0]


def load_case() -> Case:
    return read_matpower(find_case_file())
