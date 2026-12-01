"""Lookups: loading lookups.py, calling them from templates, and failures."""

import landing_party
from landing_party import lookup


def test_decorator_returns_the_function_so_it_can_be_unit_tested():
    @lookup
    def double(ctx, n):
        return n * 2
    assert double(landing_party.Ctx(), 4) == 8


def test_templates_call_lookups_without_ctx(project):
    project.lookups("""
        @lookup
        def greet(ctx, name):
            return f"hello {name} ({type(ctx).__name__})"
        """)
    _, body = project.quick('{{ greet("prod") }}')
    assert body == "hello prod (Ctx)\n"


def test_only_decorated_functions_are_lookups(project):
    project.lookups("""
        def helper(ctx):
            return 1
        """)
    result, _ = project.quick("{{ helper() }}")
    assert result.code == 1 and "'helper' is undefined" in result.err


def test_no_lookups_py_is_fine(project):
    result, body = project.quick("plain")
    assert result.code == 0 and body == "plain\n"


def test_broken_lookups_py_is_a_repo_error(project):
    project.write("lookups.py", "x = 1\nraise RuntimeError('boom')\n")
    project.template("p", "x")
    result = project.render()
    assert result.code == 2
    assert "landing-party: could not load lookups.py:2: RuntimeError: boom" in result.err


def test_syntax_error_in_lookups_py(project):
    project.write("lookups.py", "def f(:\n")
    project.template("p", "x")
    result = project.render()
    assert result.code == 2 and "could not load lookups.py:1: SyntaxError" in result.err


def test_no_bytecode_is_written(project):
    project.lookups("""
        @lookup
        def one(ctx):
            return 1
        """)
    project.quick("{{ one() }}")
    assert not (project.root / "__pycache__").exists()


class TestFailures:
    LOOKUPS = """
        @lookup
        def pods(ctx, cluster):
            if cluster == "prod-b":
                raise LookupFailed("token expired", stderr="detail line\\ntoken expired\\n")
            return [cluster + "-pod"]
        """

    def test_failed_lookup_is_falsy_and_empty(self, project):
        project.lookups(self.LOOKUPS)
        _, body = project.quick("""
            {% for p in pods("prod-b") %}
            {{ p }}
            {% else %}
            none
            {% endfor %}
            {{ "yes" if pods("prod-b") else "no" }}
            {{ pods("prod-b") }}
            """)
        assert body == "none\nno\n⚪ Unknown\n"

    def test_failure_is_listed_above_the_body_and_the_page_is_written(self, project):
        project.lookups(self.LOOKUPS)
        project.template("p", '{{ pods("prod-a") }} {{ pods("prod-b") }}')
        result = project.render()
        assert result.code == 1
        assert "> ⚠ `pods(prod-b)`: token expired\n\n['prod-a-pod'] ⚪ Unknown\n" in project.page("p")
        assert result.err.splitlines() == [
            "✗ p: pods(prod-b): token expired",
            "    written; values from failed lookups show as ⚪ Unknown",
            "1 page: 0 ok, 1 failed",
        ]

    def test_several_failures_are_all_listed(self, project):
        project.lookups(self.LOOKUPS)
        project.template("p", '{{ pods("prod-b") }}{{ pods("prod-b") }}')
        result = project.render()
        assert "✗ p: pods(prod-b): token expired\n    pods(prod-b): token expired\n" in result.err

    def test_any_exception_is_a_lookup_failure(self, project):
        project.lookups("""
            @lookup
            def items(ctx):
                return {}["items"]
            """)
        project.template("p", "{{ items() }}")
        result = project.render()
        assert result.code == 1 and "✗ p: items(): KeyError: 'items'" in result.err

    def test_verbose_shows_full_stderr(self, project):
        project.lookups(self.LOOKUPS)
        project.template("p", '{{ pods("prod-b") }}')
        assert "detail line" not in project.render().err
        assert "    --- pods(prod-b) ---\n    | detail line\n    | token expired\n" in project.render("-v").err

    def test_strict_writes_nothing_and_stops(self, project):
        project.lookups(self.LOOKUPS)
        project.template("a", '{{ pods("prod-a") }}')
        project.template("b", '{{ pods("prod-b") }}')
        project.template("c", '{{ pods("prod-c") }}')
        result = project.render("--strict")
        assert result.code == 1
        assert [p.name for p in (project.root / "reports").iterdir()] == ["a.md"]
        assert result.err.splitlines() == [
            "✓ a",
            "✗ b: pods(prod-b): token expired",
            "    not written",
            "2 pages: 1 ok, 1 failed, 1 not rendered (--strict stops at the first failure)",
        ]

    def test_strict_keeps_the_previous_page(self, project):
        project.lookups(self.LOOKUPS)
        project.template("b", "old")
        project.render()
        old = project.page("b")
        project.template("b", '{{ pods("prod-b") }}')
        project.render("--strict")
        assert project.page("b") == old
