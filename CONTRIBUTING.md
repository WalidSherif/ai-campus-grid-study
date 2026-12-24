# Contributing

## Setup

Follow [Installation and tests](README.md#installation-and-tests). Run every command from the repository root, because the stages read and write `data/`, `results/` and `docs/` relative to it.

## Rules for changes

1. Keep one topic per commit and describe the engineering reason in the message.
2. Put new code in the package that matches its topic. Register a new study stage in [run_all.py](gridstudy/run_all.py) and list its output folder in [results/README.md](results/README.md).
3. Mark assumed values as assumptions and give a source for the others. Shared inputs belong in [assumptions.py](gridstudy/core/assumptions.py).
4. Do not edit saved results or generated report files by hand. Rerun the stage that writes them.
5. Report failed and inconclusive cases with the same visibility as passed ones.
6. Do not commit license files, vendor project files or personal data.

References to "proposal" in code comments give the clause of the original project brief that set the value. The brief is not included.

## Generated files

| File | Written by |
|---|---|
| `results/<study>/` | The stage listed in [results/README.md](results/README.md) |
| `docs/report/tables.md`, `docs/report/traceability.csv`, `docs/report/agreement.csv`, `docs/report/figures/` | `python -m gridstudy.run_all --only report` |
| `docs/report/latex/numbers.tex`, `docs/report/latex/tables/`, `docs/report/latex/figures/` | `python -m gridstudy.run_all --only report,portfolio` |
| `docs/dashboard/index.html` | `python -m gridstudy.run_all --only dashboard` |
| `docs/report/brief.md` and both PDF files | `python -m gridstudy.run_all --only portfolio` |

## Before a commit

```powershell
.\.venv\Scripts\python -m pytest tests -q
.\.venv\Scripts\python -m gridstudy.run_all --only report
```

Rebuild the PDFs as well when a published number or the report text changes. Some tests compare the report with the saved results, so a changed result requires a report rebuild.
