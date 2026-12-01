"""ctx.run: run a command, return its stdout, raise LookupFailed when it can't."""

import os
import pty
import select
import sys
import termios
import threading
import time

import pytest

import landing_party
from landing_party import LookupFailed


def py(code):
    return [sys.executable, "-c", code]


@pytest.fixture
def ctx():
    return landing_party.Ctx()


def test_returns_stdout(ctx):
    assert ctx.run(py("print('hello')")) == "hello\n"


def test_arguments_are_not_passed_through_a_shell(ctx):
    assert ctx.run(py("import sys; print(sys.argv[1])") + ["$HOME; echo x"]) == "$HOME; echo x\n"


def test_parse_json(ctx):
    assert ctx.run(py('print(\'{"items": [1, 2]}\')'), parse="json") == {"items": [1, 2]}


def test_parse_lines_drops_blank_lines_and_strips(ctx):
    assert ctx.run(py("print('  a  \\n\\n b')"), parse="lines") == ["a", "b"]


def test_output_that_does_not_parse(ctx):
    with pytest.raises(LookupFailed, match="output is not valid json"):
        ctx.run(py("print('not json')"), parse="json")


def test_missing_command(ctx):
    with pytest.raises(LookupFailed, match="^no-such-command-xyz: command not found$"):
        ctx.run(["no-such-command-xyz"])


def test_failure_message_is_the_last_line_of_stderr(ctx):
    code = "import sys; sys.stderr.write('detail\\nerror: Unauthorized\\n'); sys.exit(1)"
    with pytest.raises(LookupFailed) as e:
        ctx.run(py(code))
    assert str(e.value) == "error: Unauthorized"
    assert e.value.stderr == "detail\nerror: Unauthorized\n"


def test_failure_without_stderr(ctx):
    with pytest.raises(LookupFailed, match="exited with status 3$"):
        ctx.run(py("import sys; sys.exit(3)"))


def test_timeout(ctx, monkeypatch):
    monkeypatch.setattr(landing_party, "TIMEOUT", 0.2)
    with pytest.raises(LookupFailed, match="timed out after 0.2s"):
        ctx.run(py("import time; time.sleep(5)"))


def test_stdin_is_empty_so_nothing_waits_for_input(ctx):
    assert ctx.run(py("import sys; print(repr(sys.stdin.read()))")) == "''\n"


def test_verbose_shows_the_command(capsys):
    landing_party.Ctx(verbose=True).run(py("pass"))
    assert "    $ " in capsys.readouterr().err


def test_verbose_shows_stdout(capsys):
    landing_party.Ctx(verbose=True).run(py("print('hello')"))
    assert "    hello" in capsys.readouterr().err


# On a terminal: a fake one, a pty whose other side plays the person typing.

@pytest.fixture
def terminal(monkeypatch):
    person, tty = pty.openpty()
    monkeypatch.setattr(landing_party, "_terminal", lambda: (tty, tty))
    yield person
    os.close(person)
    os.close(tty)


def at_terminal(person, fn, *, prompt=b"", typed=b""):
    """Call fn() while reading the terminal, typing `typed` once `prompt` shows.
    Returns (fn's result or exception, what the person saw)."""
    result = []

    def call():
        try:
            result.append(fn())
        except Exception as e:
            result.append(e)

    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    seen, deadline = b"", time.monotonic() + 10
    while (thread.is_alive() or select.select([person], [], [], 0)[0]) and time.monotonic() < deadline:
        if select.select([person], [], [], 0.05)[0]:
            seen += os.read(person, 1024)
            if typed and prompt in seen:
                os.write(person, typed)
                typed = b""
    assert not thread.is_alive(), "command didn't finish"
    return result[0], seen


def test_on_a_terminal_a_command_can_prompt_for_a_password(terminal):
    ctx = landing_party.Ctx()
    out, seen = at_terminal(terminal, lambda: ctx.run(py("import getpass; print(getpass.getpass('Password: '))")),
                            prompt=b"Password: ", typed=b"s3cret\r")
    assert out == "s3cret\n"
    assert b"Password: " in seen
    assert b"s3cret" not in seen  # not echoed


def test_on_a_terminal_stderr_is_shown_and_still_captured(terminal):
    code = "import sys; sys.stderr.write('detail\\nerror: Unauthorized\\n'); sys.exit(1)"
    e, seen = at_terminal(terminal, lambda: landing_party.Ctx().run(py(code)))
    assert isinstance(e, LookupFailed)
    assert str(e) == "error: Unauthorized"
    assert e.stderr == "detail\nerror: Unauthorized\n"
    assert b"error: Unauthorized\r\n" in seen


def test_on_a_terminal_stdout_is_returned_not_shown(terminal):
    out, seen = at_terminal(terminal, lambda: landing_party.Ctx().run(py('print(\'{"a": 1}\')'), parse="json"))
    assert out == {"a": 1}
    assert b'"a"' not in seen


def test_on_a_terminal_there_is_no_timeout(terminal, monkeypatch):
    monkeypatch.setattr(landing_party, "TIMEOUT", 0.1)
    out, _ = at_terminal(terminal, lambda: landing_party.Ctx().run(py("import time; time.sleep(0.5); print('done')")))
    assert out == "done\n"


def test_on_a_terminal_ctrl_c_stops_the_command(terminal):
    code = "import sys, time; sys.stderr.write('waiting\\n'); sys.stderr.flush(); time.sleep(30)"
    e, _ = at_terminal(terminal, lambda: landing_party.Ctx().run(py(code)), prompt=b"waiting", typed=b"\x03")
    assert isinstance(e, LookupFailed)


def test_on_a_terminal_its_settings_are_restored(terminal):
    tty = landing_party._terminal()[0]
    before = termios.tcgetattr(tty)
    at_terminal(terminal, lambda: landing_party.Ctx().run(py("pass")))
    assert termios.tcgetattr(tty) == before
