"""landing-party: render markdown reports from Jinja2 templates and live lookups.

Templates live in ``templates/``, lookups (Python functions that run
commands) in ``lookups.py``, and rendered pages go to ``reports/``.
See README.md.
"""

from __future__ import annotations

import argparse
import contextvars
import getpass
import importlib.util
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import textwrap
import traceback
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import jinja2
import yaml
from packaging.version import InvalidVersion, Version

__version__ = "0.1.0"
__all__ = ["LookupFailed", "lookup", "main"]

TIMEOUT = 60  # seconds, for each command run by ctx.run

# The configurable lines of the page layout. report.yaml's `layout:` overrides
# them, and "" removes one. They are Jinja, with `report` and `page`.
LAYOUT = {
    "heading": "# {{ page.title }}",
    "updated": ("> **Updated** {{ report.updated.strftime('%Y-%m-%d %H:%M %Z') }} by "
                "{{ report.updated_by }}. Values were current at the time of this update. "
                "They are not live."),
    "footer": "<sub>Rendered from `{{ report.template }}` on {{ report.host }}.</sub>",
}


class ReportError(Exception):
    """A problem with the reports repo itself: bad config, template or rule."""


class LookupFailed(Exception):
    """A lookup couldn't get its data. Raised by ``ctx.run``; lookups may raise it too."""

    def __init__(self, message: str, *, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


def lookup(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Mark ``fn(ctx, ...)`` as a lookup that templates call as ``fn(...)``."""
    fn.__report_lookup__ = True
    return fn


# --------------------------------------------------------------------------
# Unknown and traffic lights
# --------------------------------------------------------------------------

class Unknown:
    """The value of a lookup that failed: falsy, and empty when looped over."""

    def __bool__(self) -> bool:
        return False

    def __iter__(self):
        return iter(())

    def __str__(self) -> str:
        return "⚪ Unknown"


@dataclass(frozen=True)
class Status:
    name: str
    emoji: str

    def __str__(self) -> str:
        return f"{self.emoji} {self.name.capitalize()}"


GREEN, AMBER, RED, UNKNOWN = (Status("green", "🟢"), Status("amber", "🟡"),
                              Status("red", "🔴"), Status("unknown", "⚪"))
_THRESHOLD = re.compile(r"^>=\s*(\S+)$")


def _bands(name: str, rule: Any) -> list[tuple[Status, Version]]:
    """A rule such as {green: ">= 13", amber: ">= 12"} as [(GREEN, 13), (AMBER, 12)]."""
    if not isinstance(rule, Mapping) or not rule or set(rule) - {"green", "amber"}:
        raise ReportError(f'status rule {name!r} must set green and/or amber, e.g. green: ">= 13"')
    bands = []
    for status in (GREEN, AMBER):
        if status.name in rule:
            m = _THRESHOLD.match(str(rule[status.name]).strip())
            try:
                bands.append((status, Version(m.group(1)) if m else None))
            except InvalidVersion:
                bands.append((status, None))
            if bands[-1][1] is None:
                raise ReportError(f'status rule {name!r}: {status.name} must be ">= <version>", '
                                  f"not {rule[status.name]!r}")
    return bands


def _rag(value: Any, rule: str) -> Status:
    """Traffic-light ``value`` against the page's ``status.<rule>``: the first
    band it is at least wins, anything else is red, and a missing value or one
    that isn't a version is unknown. Every call is counted in the summary."""
    page = _PAGE.get()
    if rule not in page.rules:
        raise ReportError(f"rag: no status rule {rule!r} in this page's frontmatter")
    status = UNKNOWN
    if value is not None and not isinstance(value, Unknown) and str(value).strip():
        try:
            version = Version(str(value).strip())
        except InvalidVersion:
            pass
        else:
            status = next((s for s, v in _bands(rule, page.rules[rule]) if version >= v), RED)
    page.counts[status.name] += 1
    return status


# --------------------------------------------------------------------------
# ctx: the first argument of every lookup
# --------------------------------------------------------------------------

_PARSERS: dict[str, Callable[[str], Any]] = {
    "json": json.loads,
    "lines": lambda text: [line.strip() for line in text.splitlines() if line.strip()],
}


def _terminal() -> tuple[int, int] | None:
    """The (input, output) fds of the person's terminal, or None if there isn't one."""
    try:
        fds = sys.stdin.fileno(), sys.stderr.fileno()
        return fds if os.name == "posix" and all(map(os.isatty, fds)) else None
    except (AttributeError, OSError, ValueError):
        return None


def _text(data: bytes) -> str:
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _run_on_terminal(argv: list[str], tty_in: int, tty_out: int) -> tuple[int, str, str]:
    """Run a command on a pty, as if typed at the terminal, and return
    (exit code, stdout, stderr). stdout is a pipe; stdin and stderr are the pty,
    which is relayed to and from the person's terminal, so the command can
    prompt for a password. There's no timeout: Ctrl-C reaches the command."""
    import fcntl
    import pty
    import select
    import termios
    import tty

    master, slave = pty.openpty()
    try:
        try:
            size = fcntl.ioctl(tty_out, termios.TIOCGWINSZ, b"\0" * 8)
            fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
        except OSError:
            pass
        try:
            # A new session with the pty as its controlling terminal, so /dev/tty
            # (ssh, sudo, getpass) and Ctrl-C mean the pty.
            proc = subprocess.Popen(argv, stdin=slave, stdout=subprocess.PIPE, stderr=slave,
                                    start_new_session=True,
                                    preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        finally:
            os.close(slave)
        out, err = bytearray(), bytearray()
        readers = {proc.stdout.fileno(), master, tty_in}
        saved = termios.tcgetattr(tty_in)
        tty.setraw(tty_in)  # keystrokes go to the pty as typed; it does the echo
        try:
            while master in readers:
                stdout_open = proc.stdout.fileno() in readers
                ready = select.select(list(readers), [], [], None if stdout_open else 0.1)[0]
                if not ready and proc.poll() is not None:
                    break  # exited; something it left behind may still hold the pty
                for fd in ready:
                    try:
                        data = os.read(fd, 65536)
                    except OSError:  # EIO: the pty's other side is closed
                        data = b""
                    if not data:
                        readers.discard(fd)
                    elif fd == tty_in:
                        os.write(master, data)
                    elif fd == master:
                        os.write(tty_out, data)
                        err += data
                    else:
                        out += data
        finally:
            termios.tcsetattr(tty_in, termios.TCSADRAIN, saved)
            proc.stdout.close()
        return proc.wait(), _text(out), _text(err)
    finally:
        os.close(master)


class Ctx:
    def __init__(self, verbose: bool = False) -> None:
        self._verbose = verbose

    def run(self, args: Sequence[str], *, parse: str | None = None) -> Any:
        """Run a command (an argument list) and return its stdout: as text, or
        parsed with ``parse="json"`` or ``parse="lines"`` (non-blank, stripped).

        On a terminal, the command runs on a pty: its stderr is shown as it
        runs, it can prompt for input, and there's no timeout. Otherwise its
        stdin is empty and it has TIMEOUT seconds.

        Raises LookupFailed on a missing command, a non-zero exit, a timeout or
        output that doesn't parse. The message is the last line of stderr; the
        full stderr is on ``.stderr``.
        """
        argv = [str(a) for a in args]
        prog = os.path.basename(argv[0])
        if self._verbose:
            _err(f"    $ {shlex.join(argv)}")
        terminal = _terminal()
        try:
            if terminal:
                sys.stderr.flush()
                code, stdout, stderr = _run_on_terminal(argv, *terminal)
            else:
                proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                                      encoding="utf-8", errors="replace", timeout=TIMEOUT)
                code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except FileNotFoundError:
            raise LookupFailed(f"{prog}: command not found") from None
        except subprocess.TimeoutExpired:
            raise LookupFailed(f"{prog} timed out after {TIMEOUT}s") from None
        if self._verbose and stdout:
            _err(textwrap.indent(stdout.rstrip("\n"), "    "))
        if code != 0:
            lines = [line.strip() for line in stderr.splitlines() if line.strip()]
            message = lines[-1] if lines else f"{prog} exited with status {code}"
            raise LookupFailed(message, stderr=stderr)
        if parse is None:
            return stdout
        try:
            return _PARSERS[parse](stdout)
        except ValueError as e:
            raise LookupFailed(f"{prog}: output is not valid {parse}: {e}", stderr=stderr) from None


# --------------------------------------------------------------------------
# Loading lookups.py and report.yaml
# --------------------------------------------------------------------------

def load_lookups(root: Path) -> dict[str, Callable[..., Any]]:
    path = root / "lookups.py"
    if not path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("report_user_lookups", path)
    module = importlib.util.module_from_spec(spec)
    # No __pycache__ in the reports repo, and no stale bytecode after a quick edit.
    dont_write_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        frames = traceback.extract_tb(e.__traceback__)
        line = e.lineno if isinstance(e, SyntaxError) else frames[-1].lineno if frames else "?"
        raise ReportError(f"could not load lookups.py:{line}: {type(e).__name__}: {e}") from None
    finally:
        sys.dont_write_bytecode = dont_write_bytecode
    return {name: fn for name, fn in vars(module).items() if getattr(fn, "__report_lookup__", False)}


def load_layout(root: Path) -> dict[str, str]:
    """LAYOUT, overlaid with report.yaml's ``layout:``."""
    path = root / "report.yaml"
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except yaml.YAMLError as e:
        raise ReportError(f"report.yaml: {e}") from None
    config = config or {}
    if not isinstance(config, dict) or set(config) - {"layout"}:
        raise ReportError("report.yaml can only set 'layout'")
    custom = config.get("layout") or {}
    if not isinstance(custom, dict) or set(custom) - set(LAYOUT):
        raise ReportError(f"report.yaml: 'layout' can only set {', '.join(LAYOUT)}")
    for key, value in custom.items():
        if value is not None and not isinstance(value, str):
            raise ReportError(f"report.yaml: layout {key!r} must be a string, not {value!r}")
    return {key: value or "" for key, value in {**LAYOUT, **custom}.items()}


# --------------------------------------------------------------------------
# Rendering a page
# --------------------------------------------------------------------------

@dataclass
class Issue:
    """A lookup that failed."""
    lookup: str
    message: str
    detail: str = ""


class _StrictAbort(Exception):
    def __init__(self, issue: Issue) -> None:
        self.issue = issue


@dataclass
class _Page:
    """What happened while a page rendered: rag counts and failed lookups."""
    rules: Mapping[str, Any]
    strict: bool
    verbose: bool
    counts: Counter = field(default_factory=Counter)
    issues: list[Issue] = field(default_factory=list)


_PAGE: contextvars.ContextVar[_Page] = contextvars.ContextVar("report_page")


def _bind(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    """A lookup as templates call it: ctx is passed in, and a failure becomes
    Unknown and is listed on the page (or, with --strict, stops the page)."""
    def call(*args: Any) -> Any:
        page = _PAGE.get()
        try:
            return fn(Ctx(page.verbose), *args)
        except Exception as e:
            label = f"{name}({', '.join(str(a) for a in args)})"
            if isinstance(e, LookupFailed):
                issue = Issue(label, str(e), e.stderr)
            else:
                issue = Issue(label, f"{type(e).__name__}: {e}", traceback.format_exc())
            if page.strict:
                raise _StrictAbort(issue) from None
            page.issues.append(issue)
            return Unknown()
    return call


def _summary(counts: Mapping[str, int]) -> str:
    """``🔴 1 · 🟡 1 · 🟢 1``, plus ``⚪ n`` if any were unknown; "" if rag never ran."""
    if not sum(counts.values()):
        return ""
    parts = [f"{s.emoji} {counts[s.name]}" for s in (RED, AMBER, GREEN)]
    if counts[UNKNOWN.name]:
        parts.append(f"{UNKNOWN.emoji} {counts[UNKNOWN.name]}")
    return " · ".join(parts)


def _layout(body: str, page: _Page, layout: Mapping[str, str], env: jinja2.Environment,
            report: ReportInfo, meta: Mapping[str, Any]) -> str:
    """The whole page: heading, Updated line, summary, failures, body, legend
    and footer. It runs after the body, so it knows what happened there."""
    def line(key: str) -> str:
        if key == "heading" and "title" not in meta:
            return ""
        try:
            return env.from_string(layout[key]).render(report=report, page=meta).strip()
        except jinja2.TemplateError as e:
            raise ReportError(f"report.yaml: layout {key!r}: {e}") from None

    parts = [line("heading"), line("updated")]
    summary = _summary(page.counts)
    if summary:
        parts.append(f"**Summary:** {summary}")
    if page.issues:
        parts.append("  \n".join(f"> ⚠ `{i.lookup}`: {i.message}" for i in page.issues))
    parts.append(body.strip())
    if page.rules:
        legend = ["---", "", "**Legend.** First matching band wins."]
        for name, rule in page.rules.items():
            bands = [f"{status} ≥ {version}" for status, version in _bands(name, rule)]
            legend.append(f"- `{name}`: " + " · ".join(bands + [f"{RED} otherwise"]))
        legend.append(f"- {UNKNOWN}: no value, or the lookup failed. Never counted as green.")
        parts.append("\n".join(legend))
    parts.append(line("footer"))
    return "\n\n".join(p for p in parts if p) + "\n"


def _width(text: str) -> int:
    """Columns the text takes in an editor: emoji such as 🟢 take two."""
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf")
               else 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in text)


def _align_table(lines: list[str]) -> list[str]:
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    rule = rows[1] if len(rows) > 1 and all(re.fullmatch(r":?-+:?", c) for c in rows[1]) else None
    widths = [max([3] + [_width(r[i]) for r in rows if r is not rule]) for i in range(ncols)]
    out = []
    for r in rows:
        if r is rule:
            cells = [(":" if c.startswith(":") else "-") + "-" * (w - 2) + (":" if c.endswith(":") else "-")
                     for c, w in zip(r, widths)]
        else:
            right = [rule is not None and c.endswith(":") and not c.startswith(":") for c in rule or r]
            cells = [" " * (w - _width(c)) + c if rt else c + " " * (w - _width(c))
                     for c, w, rt in zip(r, widths, right)]
        out.append("| " + " | ".join(cells) + " |")
    return out


def _align_tables(text: str) -> str:
    """Pad every markdown table so its columns line up in the raw text. Only
    spacing changes, so GitHub and GitLab show the same table."""
    out: list[str] = []
    table: list[str] = []
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        if table:
            out += _align_table(table)
            table = []
        out.append(line)
    return "\n".join(out + (_align_table(table) if table else []))


_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", re.S | re.M)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """(frontmatter mapping, the rest of the text)."""
    m = _FRONTMATTER.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise ReportError(f"bad frontmatter: {e}") from None
    if not isinstance(meta, dict):
        raise ReportError("frontmatter must be a YAML mapping")
    return meta, text[m.end():]


class _Loader(jinja2.FileSystemLoader):
    """Blanks out the frontmatter, keeping its lines, so error line numbers match the file."""

    def get_source(self, environment: jinja2.Environment, template: str):
        source, filename, uptodate = super().get_source(environment, template)
        m = _FRONTMATTER.match(source)
        if m:
            source = "\n" * m.group(0).count("\n") + source[m.end():]
        return source, filename, uptodate


def make_environment(root: Path, lookups: Mapping[str, Callable[..., Any]]) -> jinja2.Environment:
    env = jinja2.Environment(
        loader=_Loader(str(root / "templates")), undefined=jinja2.StrictUndefined,
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True, autoescape=False,
    )
    env.filters["rag"] = _rag
    env.globals.update({name: _bind(name, fn) for name, fn in lookups.items()})
    return env


@dataclass(frozen=True)
class ReportInfo:
    """Provenance, captured before any lookup runs. ``report`` in templates."""
    updated: datetime
    updated_by: str
    host: str
    template: str


def _now() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"


def _host() -> str:
    return socket.gethostname()


@dataclass
class PageResult:
    name: str
    path: Path
    text: str | None = None
    error: str | None = None
    issues: list[Issue] = field(default_factory=list)
    summary: str = ""

    @property
    def ok(self) -> bool:
        return self.error is None and not self.issues


def _describe(e: BaseException) -> str:
    """An error in a page, with the template line it came from if there is one."""
    if isinstance(e, jinja2.TemplateSyntaxError):
        return f"templates/{Path(e.filename or e.name or '?').name}:{e.lineno}: {e.message}"
    where = ""
    for frame in traceback.extract_tb(e.__traceback__):
        if frame.filename.endswith(".j2"):
            where = f"templates/{Path(frame.filename).name}:{frame.lineno}: "
    if isinstance(e, (ReportError, jinja2.TemplateError)):
        return f"{where}{e}"
    return f"{where}{type(e).__name__}: {e}"


def _atomic_write(path: Path, text: str) -> None:
    """Write to a temp file, then rename, so a failure never leaves half a page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        umask = os.umask(0)
        os.umask(umask)
        os.chmod(tmp, 0o666 & ~umask)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def render_page(root: Path, template: str, env: jinja2.Environment, layout: Mapping[str, str],
                *, strict: bool = False, verbose: bool = False, dry_run: bool = False) -> PageResult:
    """Render ``templates/<template>`` and, unless dry run, write ``reports/<name>.md``.

    Problems in the page don't raise: they come back in ``.error`` and ``.issues``.
    """
    name = template.removesuffix(".md.j2")
    result = PageResult(name, root / "reports" / f"{name}.md")
    page: _Page | None = None
    try:
        meta, _ = split_frontmatter((root / "templates" / template).read_text(encoding="utf-8"))
        rules = meta.get("status") or {}
        if not isinstance(rules, dict):
            raise ReportError("frontmatter 'status' must be a mapping")
        page = _Page(rules, strict, verbose)
        report = ReportInfo(_now(), _user(), _host(), f"templates/{template}")
        token = _PAGE.set(page)
        try:
            body = env.get_template(template).render(report=report, page=meta)
        finally:
            _PAGE.reset(token)
        text = _align_tables(_layout(body, page, layout, env, report, meta))
    except _StrictAbort as e:
        result.issues = [*page.issues, e.issue]
        result.error = f"{e.issue.lookup}: {e.issue.message}"
        return result
    except Exception as e:
        result.error = _describe(e)
        if page is not None and page.issues:
            result.issues = page.issues
            result.error += f" (after failed lookup {page.issues[0].lookup}: {page.issues[0].message})"
        return result
    result.issues = page.issues
    result.summary = _summary(page.counts)
    frontmatter = {"updated": report.updated, "updated_by": report.updated_by}
    if result.summary:
        frontmatter["summary"] = result.summary
    result.text = ("---\n" + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True, width=1000)
                   + "---\n\n" + text)
    if not dry_run:
        _atomic_write(result.path, result.text)
    return result


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def _err(*parts: Any) -> None:
    print(*parts, file=sys.stderr)


def _print_result(res: PageResult, dry_run: bool, verbose: bool) -> None:
    if res.ok:
        _err(f"✓ {res.name}" + (f"  {res.summary}" if res.summary else ""))
    elif res.error:
        _err(f"✗ {res.name}: {res.error}")
        _err("    not written")
    else:
        first, *rest = res.issues
        _err(f"✗ {res.name}: {first.lookup}: {first.message}")
        for issue in rest:
            _err(f"    {issue.lookup}: {issue.message}")
        _err("    not written (dry run)" if dry_run
             else "    written; values from failed lookups show as ⚪ Unknown")
    if verbose:
        for issue in res.issues:
            if issue.detail.strip():
                _err(f"    --- {issue.lookup} ---")
                for line in issue.detail.rstrip().splitlines():
                    _err(f"    | {line}")


LOOKUPS_STUB = '''"""Lookups for this reports repo. See the landing-party README."""

from landing_party import LookupFailed, lookup
'''

# The defaults, commented out, so later changes to LAYOUT still apply.
REPORT_YAML_STUB = ("# To change a line, uncomment it and `layout:`. An empty value removes it.\n"
                    "# layout:\n"
                    + "".join(f"#   {key}: {json.dumps(value, ensure_ascii=False)}\n"
                              for key, value in LAYOUT.items()))


def cmd_init(args: argparse.Namespace) -> int:
    """Create templates/, reports/, lookups.py and report.yaml. Existing ones are kept."""
    root = Path.cwd()
    stubs = {"lookups.py": LOOKUPS_STUB, "report.yaml": REPORT_YAML_STUB}
    for name in ("templates/", "reports/", *stubs):
        path = root / name
        if path.exists():
            _err(f"kept {name} (already exists)")
            continue
        if name.endswith("/"):
            path.mkdir()
        else:
            path.write_text(stubs[name], encoding="utf-8")
        _err(f"created {name}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    root = Path.cwd()
    if not (root / "templates").is_dir():
        raise ReportError("no templates/ directory here")
    names = sorted(p.name for p in (root / "templates").glob("*.md.j2"))
    if not names:
        raise ReportError("no templates to render in templates/")
    layout = load_layout(root)
    env = make_environment(root, load_lookups(root))
    results: list[PageResult] = []
    for name in names:
        res = render_page(root, name, env, layout,
                          strict=args.strict, verbose=args.verbose, dry_run=args.dry_run)
        results.append(res)
        _print_result(res, args.dry_run, args.verbose)
        if args.dry_run and res.text is not None:
            if len(names) > 1:
                print(f"==> reports/{res.path.name} <==")
            sys.stdout.write(res.text)
            if len(names) > 1:
                print()
        if not res.ok and args.strict:
            break
    failed = sum(not r.ok for r in results)
    line = f"{len(results)} page{'s' if len(results) != 1 else ''}: {len(results) - failed} ok, {failed} failed"
    if len(results) < len(names):
        line += f", {len(names) - len(results)} not rendered (--strict stops at the first failure)"
    if args.dry_run:
        line += "; dry run, nothing written"
    _err(line)
    return 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="landing-party",
                                description="Report-first monitoring: render markdown reports from live lookups.")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    i = sub.add_parser("init", help="create templates/, reports/, lookups.py and report.yaml here")
    i.set_defaults(func=cmd_init)
    r = sub.add_parser("render", help="render every template in templates/ to reports/")
    r.add_argument("--dry-run", action="store_true",
                   help="run the lookups, write nothing, print the markdown to stdout")
    r.add_argument("--strict", action="store_true",
                   help="a failed lookup fails its page: don't write it, stop, exit 1")
    r.add_argument("-v", "--verbose", action="store_true",
                   help="show the commands run, their output, and the full stderr of failures")
    r.set_defaults(func=cmd_render)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.func(args)
    except ReportError as e:
        _err(f"landing-party: {e}")
        return 2
