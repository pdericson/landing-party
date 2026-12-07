"""Golden file: render the example's page with fake lookups and compare it
with tests/golden/debian-versions.md.

After an intended output change, regenerate it and review the diff:

    UPDATE_GOLDEN=1 python -m pytest tests/test_golden.py
"""

import os
import re
import shutil

import openpyxl
import pytest

import landing_party
from conftest import REPO

GOLDEN = REPO / "tests" / "golden" / "debian-versions.md"


@pytest.fixture
def demo(tmp_path, monkeypatch):
    dest = tmp_path / "demo"
    shutil.copytree(REPO / "tests" / "fixtures" / "demo", dest,
                    ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.chdir(dest)
    return dest


def test_fixture_template_is_the_example(demo):
    example = REPO / "example" / "templates" / "debian-versions.md.j2"
    assert (demo / "templates" / "debian-versions.md.j2").read_text() == example.read_text()


@pytest.mark.parametrize("doc, block, source", [
    ("README.md", "jinja", "example/templates/debian-versions.md.j2"),
    ("README.md", "markdown", "example/reports/debian-versions.md"),
    ("COPILOT.md", "jinja", "example/templates/debian-versions.md.j2"),
    ("COPILOT.md", "python", "example/lookups.py"),
])
def test_docs_embed_the_example(doc, block, source):
    text = (REPO / doc).read_text(encoding="utf-8")
    example = (REPO / source).read_text(encoding="utf-8")
    # The stamp changes whenever the example is re-rendered; the rest mustn't.
    stamp = re.compile(r"^(updated: |> \*\*Updated\*\* ).*$", re.M)
    assert stamp.sub(r"\1...", f"```{block}\n{example}```\n") in stamp.sub(r"\1...", text)


def test_golden(demo, capsys):
    assert landing_party.main(["render"]) == 1  # one exec fails
    err = capsys.readouterr().err
    assert ("✗ debian-versions: os_release(apps, batch-5c6b-fghij, batch): "
            "error: unable to upgrade connection: container not found") in err
    actual = (demo / "reports" / "debian-versions.md").read_text()
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(actual, encoding="utf-8")
    assert actual == GOLDEN.read_text(encoding="utf-8")
    wb = openpyxl.load_workbook(demo / "reports" / "debian-versions.xlsx")
    assert wb.sheetnames == ["About", "Debian versions"]
    rows = list(wb["Debian versions"].iter_rows(values_only=True))
    assert rows[0] == ("Namespace", "Workload", "Pods", "Image", "Debian", "Status")
    assert rows[-1] == ("sandbox", "Pod/sid", 1, "debian:sid", "None (forky)", "⚪ Unknown")
