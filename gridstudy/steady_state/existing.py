"""Which elements stand behind the violations that already exist without the project.

The AC check counts one violation per element and outage. A bus that is already low in the intact grid is therefore
counted again after almost every outage, and the total says little about how widespread the problem is.
Run after validate: python -m gridstudy.steady_state.existing. Writes results/validate/existing.csv.
"""

import json
from types import SimpleNamespace

import pandas as pd

from ..core import assumptions as A
from . import validate
from ..core.grid import load_case
from ..core.security import branch_label, violations
from ..planning.stage_baseline_plan import apply


def label(c, kind, element):
    return branch_label(c, int(element)) if kind == "thermal" else c.label(int(element))


def describe(planner, tag, name, t):
    f = json.loads((validate.OUT / f"plan_{tag}.json").read_text(encoding="utf-8"))
    plan = {"tag": tag, "l": f["load_poi"], "r": f["re_poi"]}
    if f.get("extra_uprates") or f.get("statcom"):
        raise ValueError(f"Plan {tag} has corrective measures that are not modeled here")
    c0, r0, *_ = validate.solved_pair(planner, t, plan)
    intact = violations(c0, r0, A.VNORM)
    d = {}
    validate.check(planner, name, t, plan, diagnostics=d)
    old = d["attributed"]
    old = old[old.origin == "pre-existing"]
    n = old.groupby(["type", "element"]).outage.nunique().sort_values(ascending=False)
    row = {
        "tag": tag,
        "block": name,
        "violations": len(old),
        "elements": len(n),
        "intact_reference": len(intact),
        "lowest_reference": min((v for kind, _, v in intact if kind == "low V"), default=float("nan")),
    }
    for k in (0, 1):
        (kind, e), count = (n.index[k], int(n.iloc[k])) if len(n) > k else (("", -1), 0)
        row[f"top{k + 1}"] = label(c0, kind, e) if count else ""
        row[f"top{k + 1}_outages"] = count
    return row


def main():
    planner = SimpleNamespace(c=apply(load_case()), prof=validate.profiles())
    rows = []
    for tag in ("F", "A"):
        for name, t in validate.blocks().items():
            rows.append(describe(planner, tag, name, t))
            print(rows[-1], flush=True)
    d = pd.DataFrame(rows)
    s = pd.read_csv(validate.OUT / "summary.csv").set_index(["tag", "block"]).n1_preexisting
    if not all(s[(r.tag, r.block)] == r.violations for r in d.itertuples()):
        raise ValueError("The recount differs from summary.csv")
    d.to_csv(validate.OUT / "existing.csv", index=False)


if __name__ == "__main__":
    main()
