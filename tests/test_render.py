"""Rendering: frontmatter, layout, report.yaml, tables, output files, command line."""

import os

import pytest

import landing_party

UPDATED = ("> **Updated** 2026-11-29 16:00 NZDT by tester. Values were current at the time "
           "of this update. They are not live.")
FOOTER = "<sub>Rendered from `templates/p.md.j2` on testhost.</sub>"


class TestFrontmatter:
    def test_available_as_page(self, project):
        _, body = project.quick("{{ page.title }} {{ page.mine }}", "title: Hello\nmine: 3")
        assert body == "Hello 3\n"

    def test_empty(self, project):
        project.template("p", "---\n---\nhi\n")
        assert project.render().code == 0

    def test_bad_yaml(self, project):
        project.template("p", "---\ntitle: [unclosed\n---\nhi\n")
        result = project.render()
        assert result.code == 1 and "bad frontmatter" in result.err

    def test_must_be_a_mapping(self, project):
        project.template("p", "---\n- a\n---\nhi\n")
        assert "frontmatter must be a YAML mapping" in project.render().err

    def test_status_must_be_a_mapping(self, project):
        result, _ = project.quick("x", "status: [a]")
        assert result.code == 1 and "'status' must be a mapping" in result.err

    def test_error_line_numbers_match_the_file(self, project):
        project.template("p", "---\ntitle: x\nnotes: |\n  a\n  b\n---\nline 7\n{{ nope }}\n")
        assert "✗ p: templates/p.md.j2:8: 'nope' is undefined" in project.render().err


class TestJinja:
    def test_undefined_names_fail_the_page(self, project):
        result, body = project.quick("{{ w.namesapce }}", "")
        assert result.code == 1 and body is None

    def test_block_lines_leave_no_blank_lines(self, project):
        _, body = project.quick("""
            {% for x in [1, 2] %}
            {% if x %}
            - {{ x }}
            {% endif %}
            {% endfor %}
            """)
        assert body == "- 1\n- 2\n"

    def test_no_html_escaping(self, project):
        _, body = project.quick("{{ '<b>&' }}")
        assert body == "<b>&\n"


class TestLayout:
    def test_default(self, project):
        project.template("p", "---\ntitle: Hello\n---\nBody")
        project.render()
        assert project.body("p") == f"# Hello\n\n{UPDATED}\n\nBody\n\n{FOOTER}\n"

    def test_no_title_no_heading(self, project):
        project.template("p", "Body")
        project.render()
        assert project.body("p") == f"{UPDATED}\n\nBody\n\n{FOOTER}\n"

    def test_summary_and_failures_come_before_the_body(self, project):
        project.lookups("""
            @lookup
            def broken(ctx):
                raise LookupFailed("token expired")
            """)
        project.template("p", '---\nstatus: {x: {green: ">= 1"}}\n---\nBODY {{ 2 | rag("x") }} {{ broken() }}')
        project.render()
        page = project.body("p")
        assert (page.index("**Summary:** 🔴 0 · 🟡 0 · 🟢 1")
                < page.index("> ⚠ `broken()`: token expired")
                < page.index("BODY")
                < page.index("**Legend.**"))

    def test_lines_can_be_changed_in_report_yaml(self, project):
        project.write("report.yaml", """
            layout:
              heading: "## {{ page.title | upper }}"
              updated: "Snapshot by {{ report.updated_by }}"
            """)
        project.template("p", "---\ntitle: Hello\n---\nBody")
        project.render()
        assert project.body("p") == f"## HELLO\n\nSnapshot by tester\n\nBody\n\n{FOOTER}\n"

    def test_empty_line_removes_it(self, project):
        project.write("report.yaml", 'layout: {heading: "", updated: "", footer: null}\n')
        project.template("p", "---\ntitle: Hello\n---\nBody")
        project.render()
        assert project.body("p") == "Body\n"

    @pytest.mark.parametrize("yaml, message", [
        ("[a]", "report.yaml can only set 'layout'"),
        ("timeout: 5", "report.yaml can only set 'layout'"),
        ("layout: [a]", "'layout' can only set heading, updated, footer"),
        ("layout: {headng: x}", "'layout' can only set heading, updated, footer"),
        ("layout: {footer: 3}", "layout 'footer' must be a string"),
        ("layout: {footer: [unclosed", "report.yaml:"),
    ])
    def test_bad_report_yaml_is_a_repo_error(self, project, yaml, message):
        project.write("report.yaml", yaml + "\n")
        project.template("p", "Body")
        result = project.render()
        assert result.code == 2 and message in result.err

    @pytest.mark.parametrize("line", ["'{{ nope }}'", "'{% if %}'"])
    def test_broken_layout_line_fails_the_page(self, project, line):
        project.write("report.yaml", f"layout: {{footer: {line}}}\n")
        project.template("p", "Body")
        result = project.render()
        assert result.code == 1 and "report.yaml: layout 'footer':" in result.err
        assert not (project.root / "reports" / "p.md").exists()


class TestStamp:
    def test_captured_before_any_lookup_runs(self, project, monkeypatch):
        events = []
        monkeypatch.setattr(landing_party, "_now", lambda: events.append("stamp") or landing_party.datetime.now())
        project.lookups("""
            import landing_party

            @lookup
            def first(ctx):
                landing_party._events.append("lookup")
                return 1
            """)
        monkeypatch.setattr(landing_party, "_events", events, raising=False)
        project.quick("{{ first() }}")
        assert events == ["stamp", "lookup"]

    def test_output_frontmatter(self, project):
        project.quick('{{ 1 | rag("x") }}', 'status: {x: {green: ">= 1"}}')
        assert project.page("t").startswith(
            "---\nupdated: 2026-11-29 16:00:00+13:00\nupdated_by: tester\n"
            "summary: 🔴 0 · 🟡 0 · 🟢 1\n---\n\n")

    def test_output_frontmatter_without_traffic_lights(self, project):
        project.quick("x")
        assert project.page("t").startswith(
            "---\nupdated: 2026-11-29 16:00:00+13:00\nupdated_by: tester\n---\n\n")

    def test_output_frontmatter_is_valid_yaml(self, project):
        project.quick('{{ 1 | rag("x") }}', 'status: {x: {green: ">= 1"}}')
        meta, _ = landing_party.split_frontmatter(project.page("t"))
        assert meta["updated"].isoformat() == "2026-11-29T16:00:00+13:00"
        assert meta["summary"] == "🔴 0 · 🟡 0 · 🟢 1"


class TestTables:
    def test_columns_line_up(self, project):
        _, body = project.quick("""
            | Workload | Pods | Status |
            |---|--:|---|
            | Pod/debian11 | 1 | 🔴 Red |
            | Deployment/api | 12 | ⚪ Unknown |
            """)
        assert body == (
            "| Workload       | Pods | Status     |\n"
            "| -------------- | ---: | ---------- |\n"
            "| Pod/debian11   |    1 | 🔴 Red     |\n"
            "| Deployment/api |   12 | ⚪ Unknown |\n")

    def test_alignment_markers_are_kept(self, project):
        _, body = project.quick("| a | b | c |\n|:--|:-:|--:|\n| x | y | z |\n")
        assert body.splitlines()[1] == "| :-- | :-: | --: |"

    def test_short_rows_are_filled(self, project):
        _, body = project.quick("| a | b |\n|---|---|\n| long cell |\n")
        assert body.splitlines()[2] == "| long cell |     |"

    def test_an_escaped_pipe_is_part_of_its_cell(self, project):
        _, body = project.quick("| a | n |\n|---|--:|\n| `x\\|y` | 1 |\n")
        assert body.splitlines() == ["| a      |   n |", "| ------ | --: |", "| `x\\|y` |   1 |"]

    def test_a_long_row_keeps_the_alignment(self, project):
        _, body = project.quick("| a | n |\n|---|--:|\n| x | 1 | extra |\n")
        assert body.splitlines()[1:] == ["| --- | --: | ----- |", "| x   |   1 | extra |"]

    def test_separate_tables_are_aligned_separately(self, project):
        _, body = project.quick("| a |\n|---|\n| xx |\n\ntext\n\n| bbbbbb |\n|---|\n")
        assert body.splitlines() == ["| a   |", "| --- |", "| xx  |", "", "text", "",
                                     "| bbbbbb |", "| ------ |"]


class TestOutputFiles:
    def test_deterministic(self, project):
        project.template("p", '---\nstatus: {x: {green: ">= 2"}}\n---\n| a |\n|---|\n| {{ 3 | rag("x") }} |\n')
        project.render()
        first = project.page("p")
        project.render()
        assert project.page("p") == first

    def test_failed_page_leaves_the_previous_output(self, project):
        project.template("p", "good")
        project.render()
        good = project.page("p")
        project.template("p", "{{ broken }}")
        assert project.render().code == 1
        assert project.page("p") == good

    def test_interrupted_write_leaves_the_previous_output_and_no_temp_files(self, project, monkeypatch):
        project.template("p", "good")
        project.render()
        good = project.page("p")
        project.template("p", "new")

        def crash(src, dst):
            raise OSError("disk on fire")
        monkeypatch.setattr(os, "replace", crash)
        with pytest.raises(OSError):
            project.render()
        assert project.page("p") == good
        assert [p.name for p in (project.root / "reports").iterdir()] == ["p.md"]


class TestCommandLine:
    def test_renders_every_template(self, project):
        project.template("b", "B")
        project.template("a", "A")
        result = project.render()
        assert result.code == 0
        assert result.err.splitlines() == ["✓ a", "✓ b", "2 pages: 2 ok, 0 failed"]
        assert sorted(p.name for p in (project.root / "reports").iterdir()) == ["a.md", "b.md"]

    def test_dry_run_writes_nothing_and_prints_the_page(self, project):
        project.template("p", "hello")
        result = project.render("--dry-run")
        assert result.code == 0
        assert not (project.root / "reports").exists()
        assert result.out.startswith("---\nupdated: ") and "\n\nhello\n\n" in result.out
        assert result.err.endswith("1 page: 1 ok, 0 failed; dry run, nothing written\n")

    def test_dry_run_of_several_pages_has_headers(self, project):
        project.template("a", "A")
        project.template("b", "B")
        out = project.render("--dry-run").out
        assert out.index("==> reports/a.md <==\n") < out.index("A\n") < out.index("==> reports/b.md <==\n")

    def test_dry_run_with_a_failed_lookup(self, project):
        project.lookups("""
            @lookup
            def broken(ctx):
                raise LookupFailed("nope")
            """)
        project.template("p", "{{ broken() }}")
        result = project.render("--dry-run")
        assert result.code == 1 and "    not written (dry run)" in result.err

    def test_no_templates_directory(self, project):
        (project.root / "templates").rmdir()
        result = project.render()
        assert result.code == 2 and "landing-party: no templates/ directory here" in result.err

    def test_no_templates(self, project):
        result = project.render()
        assert result.code == 2 and "no templates to render" in result.err

    def test_template_error_after_a_failed_lookup_names_both(self, project):
        project.lookups("""
            @lookup
            def broken(ctx):
                raise LookupFailed("nope")
            """)
        project.template("p", "{{ broken() }}{{ undefined_thing }}")
        result = project.render()
        assert ("✗ p: templates/p.md.j2:1: 'undefined_thing' is undefined "
                "(after failed lookup broken(): nope)") in result.err

    def test_command_is_required(self, capsys):
        with pytest.raises(SystemExit) as e:
            landing_party.main([])
        assert e.value.code == 2

    def test_python_dash_m(self, project):
        import subprocess
        import sys
        project.template("p", "x")
        proc = subprocess.run([sys.executable, "-m", "landing_party", "render", "--dry-run"],
                              capture_output=True, text=True, cwd=project.root)
        assert proc.returncode == 0 and "1 page: 1 ok" in proc.stderr


class TestNamedReports:
    @pytest.fixture
    def three(self, project):
        for name in ("a", "b", "c"):
            project.template(name, name)
        return project

    def test_renders_only_the_named_reports(self, three):
        result = three.render("c", "a")
        assert result.code == 0
        assert result.err.splitlines() == ["✓ c", "✓ a", "2 pages: 2 ok, 0 failed"]
        assert sorted(p.name for p in (three.root / "reports").iterdir()) == ["a.md", "c.md"]

    @pytest.mark.parametrize("arg", ["b", "templates/b.md.j2", "reports/b.md", "b.md"])
    def test_a_report_can_be_named_by_its_template_or_page(self, three, arg):
        assert three.render(arg).err.splitlines()[0] == "✓ b"

    def test_a_name_given_twice_renders_once(self, three):
        assert three.render("a", "templates/a.md.j2").err.splitlines()[-1] == "1 page: 1 ok, 0 failed"

    def test_an_unknown_name_renders_nothing(self, three):
        result = three.render("a", "nope")
        assert result.code == 2
        assert result.err == "landing-party: no template templates/nope.md.j2 (there are: a, b, c)\n"
        assert not (three.root / "reports").exists()


class TestInit:
    def test_creates_a_skeleton(self, project):
        (project.root / "templates").rmdir()
        result = project.run("init")
        assert result.code == 0
        assert (project.root / "templates").is_dir() and (project.root / "reports").is_dir()
        assert "from landing_party import LookupFailed, lookup" in (project.root / "lookups.py").read_text()
        assert result.err == ("created templates/\ncreated reports/\ncreated lookups.py\n"
                              "created report.yaml\ncreated .gitignore\n")
        assert "reports/*.xlsx" in (project.root / ".gitignore").read_text()

    def test_says_to_ignore_spreadsheets_in_an_existing_gitignore(self, project):
        project.write(".gitignore", "*.log\n")
        result = project.run("init")
        assert "kept .gitignore (already exists)\n    add reports/*.xlsx to it" in result.err
        assert (project.root / ".gitignore").read_text() == "*.log\n"
        project.write(".gitignore", "reports/*.xlsx\n")
        assert "add reports/*.xlsx" not in project.run("init").err

    def test_report_yaml_is_the_defaults_commented_out(self, project):
        project.run("init")
        text = (project.root / "report.yaml").read_text()
        assert landing_party.load_layout(project.root) == landing_party.LAYOUT
        uncommented = "\n".join(line[2:] for line in text.splitlines() if line.startswith("# "))
        (project.root / "report.yaml").write_text(uncommented.split("\n", 1)[1])
        assert landing_party.load_layout(project.root) == landing_party.LAYOUT

    def test_keeps_what_exists(self, project):
        project.lookups("# mine\n")
        project.write("report.yaml", "layout: {footer: mine}\n")
        project.template("p", "x")
        result = project.run("init")
        assert result.code == 0 and "kept templates/ (already exists)" in result.err
        assert "kept lookups.py (already exists)" in result.err
        assert "kept report.yaml (already exists)" in result.err
        assert (project.root / "report.yaml").read_text() == "layout: {footer: mine}\n"
        assert (project.root / "lookups.py").read_text().endswith("# mine\n")
        assert (project.root / "templates" / "p.md.j2").exists()

    def test_skeleton_loads(self, project):
        project.run("init")
        project.template("p", "x")
        assert project.render().code == 0
