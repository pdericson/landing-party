"""Traffic lights: the `status:` rule in the frontmatter, `rag`, summary and legend."""

import pytest

RULE = 'status: {debian: {green: ">= 13", amber: ">= 12"}}'


@pytest.mark.parametrize("value, expected", [
    ("13", "🟢 Green"),
    ("14", "🟢 Green"),
    ("12", "🟡 Amber"),
    ("12.9", "🟡 Amber"),
    ("11", "🔴 Red"),
    ("9", "🔴 Red"),       # compared as versions, not text: "9" < "12"
    (13, "🟢 Green"),
])
def test_bands(project, value, expected):
    project.lookups(f"""
        @lookup
        def v(ctx):
            return {value!r}
        """)
    _, body = project.quick('{{ v() | rag("debian") }}', RULE)
    assert body == expected + "\n"


@pytest.mark.parametrize("value", ["None", "''", "'trixie/sid'"])
def test_missing_or_not_a_version_is_unknown(project, value):
    project.lookups(f"""
        @lookup
        def v(ctx):
            return {value}
        """)
    _, body = project.quick('{{ v() | rag("debian") }}', RULE)
    assert body == "⚪ Unknown\n"


def test_failed_lookup_is_unknown_never_green(project):
    project.lookups("""
        @lookup
        def v(ctx):
            raise LookupFailed("nope")
        """)
    _, body = project.quick('{{ v() | rag("debian") }}', RULE)
    assert body == "⚪ Unknown\n"


def test_green_or_amber_alone(project):
    _, body = project.quick('{{ "5" | rag("x") }} {{ "4" | rag("x") }}', 'status: {x: {amber: ">= 5"}}')
    assert body == "🟡 Amber 🔴 Red\n"


def test_every_call_is_counted(project):
    project.template("p", f"""
        ---
        {RULE}
        ---
        {{{{ "13" | rag("debian") }}}} {{{{ "12" | rag("debian") }}}} {{{{ "11" | rag("debian") }}}}
        {{{{ "11" | rag("debian") }}}} {{{{ none | rag("debian") }}}}
        """)
    result = project.render()
    assert "**Summary:** 🔴 2 · 🟡 1 · 🟢 1 · ⚪ 1\n" in project.page("p")
    assert "✓ p  🔴 2 · 🟡 1 · 🟢 1 · ⚪ 1" in result.err


def test_legend_comes_from_the_rule(project):
    project.template("p", f"---\n{RULE}\n---\nx\n")
    project.render()
    assert ("---\n\n**Legend.** First matching band wins.\n"
            "- `debian`: 🟢 Green ≥ 13 · 🟡 Amber ≥ 12 · 🔴 Red otherwise\n"
            "- ⚪ Unknown: no value, or the lookup failed. Never counted as green.\n") in project.page("p")


def test_no_rules_no_legend_or_summary(project):
    project.template("p", "x\n")
    project.render()
    assert "Legend" not in project.page("p") and "Summary" not in project.page("p")


def test_rule_not_in_frontmatter_fails_the_page(project):
    result, body = project.quick('{{ "13" | rag("nope") }}', RULE)
    assert result.code == 1 and body is None
    assert "rag: no status rule 'nope'" in result.err


@pytest.mark.parametrize("rule", [
    '{green: "> 13"}',
    '{green: "13"}',
    '{green: ">= not.a.version!"}',
    '{red: ">= 13"}',
    '{green: ">= 13", red: "< 12"}',
    "{}",
    '">= 13"',
])
def test_bad_rule_fails_the_page_even_if_unused(project, rule):
    project.template("p", f"---\nstatus: {{x: {rule}}}\n---\nx\n")
    result = project.render()
    assert result.code == 1 and "status rule 'x'" in result.err
    assert not (project.root / "reports" / "p.md").exists()
