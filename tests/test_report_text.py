"""The technical report must quote the saved results, and only values that exist."""

import re

import pytest

from gridstudy.reporting import report_numbers
from gridstudy.reporting.report_numbers import OUT


@pytest.fixture(scope="module")
def rebuilt(tmp_path_factory):
    folder = tmp_path_factory.mktemp("report")
    assert report_numbers.main(folder) == 0
    return folder


def test_saved_numbers_and_tables_match_the_results(rebuilt):
    names = ["numbers.tex"] + [f"tables/{p.name}" for p in (rebuilt / "tables").iterdir()]
    assert len(names) == 44  # numbers.tex and 43 tables
    for name in names:
        assert (OUT / name).read_text(encoding="utf-8") == (rebuilt / name).read_text(encoding="utf-8"), name


def test_every_quoted_macro_table_and_figure_exists():
    text = "".join(p.read_text(encoding="utf-8") for p in OUT.glob("*.tex") if p.name != "numbers.tex")
    defined = set(re.findall(r"\\(?:re)?newcommand\*?\{\\(\w+)\}", (OUT / "numbers.tex").read_text(encoding="utf-8")))
    quoted = set(re.findall(r"\\(?:qty|num|musd|usd|ang)\{\\([A-Z]\w*)\}", text))
    assert quoted and quoted <= defined, quoted - defined
    for table in re.findall(r"\\tabin\{(\w+)\}", text):
        assert (OUT / "tables" / f"{table}.tex").stat().st_size > 0
    for figure in re.findall(r"\\includegraphics(?:\[[^]]*\])?\{(\w+)\}", text):
        assert any((d / f"{figure}.{e}").exists() for d in (OUT / "figures", OUT.parent / "figures") for e in ("pdf", "png")), figure


def test_every_citation_is_in_the_bibliography_and_used():
    text = "".join(p.read_text(encoding="utf-8") for p in OUT.glob("*.tex"))
    cited = {k.strip() for group in re.findall(r"\\cite\{([^}]*)\}", text) for k in group.split(",")}
    entries = set(re.findall(r"^@\w+\{([^,]+),", (OUT / "refs.bib").read_text(encoding="utf-8"), re.M))
    assert cited == entries
