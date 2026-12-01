from __future__ import annotations

import textwrap
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import landing_party

FROZEN = datetime(2026, 11, 29, 16, 0, tzinfo=timezone(timedelta(hours=13), "NZDT"))
REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    """Freeze the provenance stamp so rendered output is byte-for-byte stable."""
    monkeypatch.setattr(landing_party, "_now", lambda: FROZEN)
    monkeypatch.setattr(landing_party, "_user", lambda: "tester")
    monkeypatch.setattr(landing_party, "_host", lambda: "testhost")
    monkeypatch.setattr(landing_party, "_terminal", lambda: None)  # even with pytest -s


@dataclass
class Result:
    code: int
    out: str
    err: str


class Project:
    """A throwaway reports repo in tmp_path, with the cwd set to it."""

    def __init__(self, root: Path, capsys) -> None:
        self.root = root
        self.capsys = capsys

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
        return path

    def template(self, name: str, text: str) -> Path:
        return self.write(f"templates/{name}.md.j2", text)

    def lookups(self, text: str) -> Path:
        header = "from landing_party import LookupFailed, lookup\n"
        return self.write("lookups.py", header + textwrap.dedent(text))

    def run(self, *args: str) -> Result:
        self.capsys.readouterr()
        code = landing_party.main(list(args))
        captured = self.capsys.readouterr()
        return Result(code, captured.out, captured.err)

    def render(self, *args: str) -> Result:
        return self.run("render", *args)

    def page(self, name: str) -> str:
        return (self.root / "reports" / f"{name}.md").read_text(encoding="utf-8")

    def body(self, name: str) -> str:
        """A rendered page without the output frontmatter."""
        text = self.page(name)
        return text.split("---\n", 2)[2].lstrip("\n")

    def quick(self, body: str, frontmatter: str = "", *args: str) -> tuple[Result, str | None]:
        """Render a one-off template 't' without the layout; return (result, body or None)."""
        fm = f"---\n{textwrap.dedent(frontmatter).strip()}\n---\n" if frontmatter.strip() else ""
        self.write("templates/t.md.j2", fm + textwrap.dedent(body).lstrip("\n"))
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(landing_party, "_layout", lambda body, *rest: body.strip("\n") + "\n")
            result = self.render(*args)
        path = self.root / "reports" / "t.md"
        return result, (self.body("t") if path.exists() else None)


@pytest.fixture
def project(tmp_path, monkeypatch, capsys) -> Project:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "templates").mkdir()
    return Project(tmp_path, capsys)
