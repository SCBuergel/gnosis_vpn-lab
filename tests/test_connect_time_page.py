"""The step table in a connect-time write-up equals the steps.tsv next to it."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted(ROOT.glob("results/*/steps.tsv"))


@pytest.mark.parametrize("steps", PAGES, ids=lambda p: p.parent.name)
def test_readme_table_equals_steps(steps):
    want = [line.rstrip("\n").split("\t") for line in steps.read_text().splitlines()[1:]]
    table = {}
    for line in (steps.parent / "README.md").read_text().splitlines():
        cells = [c.strip().strip("*") for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == len(want[0]):
            table[cells[0]] = ["" if c == "not logged" else c for c in cells[1:]]
    assert want, "steps.tsv is empty"
    for name, *values in want:
        assert table.get(name) == values, name


@pytest.mark.parametrize("steps", PAGES, ids=lambda p: p.parent.name)
def test_no_address_in_folder(steps):
    import re

    for path in steps.parent.iterdir():
        if path.is_file():
            assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", path.read_text()), path.name
