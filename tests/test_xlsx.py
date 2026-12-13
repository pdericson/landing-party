"""reports/<name>.xlsx: a page's tables as a spreadsheet, for ad hoc analysis."""

from datetime import datetime

import openpyxl


def workbook(project, name="p"):
    return openpyxl.load_workbook(project.root / "reports" / f"{name}.xlsx")


def values(sheet):
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def test_a_sheet_per_table_named_after_the_heading_above_it(project):
    project.template("p", """
        ---
        title: Page
        ---
        | a |
        |---|
        | 1 |

        ## Nodes

        | b |
        |---|
        | 2 |

        | c |
        |---|
        | 3 |
        """)
    project.render()
    wb = workbook(project)
    assert wb.sheetnames == ["About", "Page", "Nodes", "Nodes (2)"]
    assert values(wb["Nodes (2)"]) == [["c"], ["3"]]


def test_without_a_title_the_first_sheet_is_named_after_the_page(project):
    project.template("p", "| a |\n|---|\n| 1 |\n")
    project.render()
    assert workbook(project).sheetnames == ["About", "p"]


def test_sheet_names_are_valid_and_unique(project):
    project.template("p", """
        ## About
        | a |
        |---|

        ## What: [x]/y? *really* and a heading far longer than thirty-one characters
        | a |
        |---|

        ## What: [x]/y? *really* and a heading far longer than thirty-one characters
        | a |
        |---|
        """)
    project.render()
    names = workbook(project).sheetnames
    assert names == ["About", "About (2)", "What x y really and a heading f",
                     "What x y really and a headi (2)"]
    assert all(len(n) <= 31 for n in names)


def test_cells_are_plain_text_and_right_aligned_columns_are_numbers(project):
    project.template("p", """
        | Name | Image | Version | Pods | Ratio | Status |
        |---|---|---|--:|--:|---|
        | **web** | `debian:12` | 12.10 | 3 | 0.5 | 🟢 Green |
        | [api](https://x) | `a\\|b` | 13 | n/a | | ⚪ Unknown |
        """)
    project.render()
    assert values(workbook(project)["p"]) == [
        ["Name", "Image", "Version", "Pods", "Ratio", "Status"],
        ["web", "debian:12", "12.10", 3, 0.5, "🟢 Green"],
        ["api", "a|b", "13", "n/a", None, "⚪ Unknown"],
    ]


def test_traffic_light_cells_are_coloured(project):
    # Excel draws emoji in monochrome; LibreOffice shows them in colour.
    project.template("p", """
        ---
        status:
          v:
            green: ">= 3"
            amber: ">= 2"
        ---
        | v | Status |
        |---|---|
        {% for v in [3, 2, 1, none] %}
        | {{ v }} | {{ v | rag("v") }} |
        {% endfor %}
        """)
    project.render()
    sheet = workbook(project)["p"]
    cells = [sheet.cell(row, 2) for row in range(2, 6)]
    assert [c.value for c in cells] == ["🟢 Green", "🟡 Amber", "🔴 Red", "⚪ Unknown"]
    assert [c.fill.fgColor.rgb[-6:] for c in cells] == ["C6EFCE", "FFEB9C", "FFC7CE", "D9D9D9"]
    assert sheet["A2"].fill.fill_type is None
    assert values(workbook(project)["About"])[5] == ["Summary", "🔴 1 · 🟡 1 · 🟢 1 · ⚪ 1"]


def test_backslashes_are_kept(project):
    project.template("p", r"""
        | Share | Code |
        |---|---|
        | \\server\share | `C:\x\*` |
        """)
    project.render()
    assert values(workbook(project)["p"])[1] == [r"\\server\share", r"C:\x\*"]


def test_text_that_looks_like_a_formula_stays_text(project):
    project.template("p", "| a |\n|---|\n| =1+1 |\n")
    project.render()
    cell = workbook(project)["p"]["A2"]
    assert cell.value == "=1+1" and cell.data_type == "s"


def test_header_row_is_bold_frozen_and_filtered(project):
    project.template("p", "| a | b |\n|---|---|\n| 1 | 2 |\n")
    project.render()
    sheet = workbook(project)["p"]
    assert sheet["A1"].font.bold and not sheet["A2"].font.bold
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == "A1:B2"


def test_about_sheet_and_properties_carry_the_provenance(project):
    project.template("p", """
        ---
        title: Page
        status:
          v:
            green: ">= 2"
        ---
        | v |
        |---|
        | {{ 3 | rag("v") }} |
        """)
    project.render()
    wb = workbook(project)
    assert values(wb["About"]) == [
        ["Title", "Page"],
        ["Updated", "2026-11-29 16:00 NZDT"],
        ["Updated by", "tester"],
        ["Host", "testhost"],
        ["Template", "templates/p.md.j2"],
        ["Summary", "🔴 0 · 🟡 0 · 🟢 1"],
        [None, None],
        ["Values were current at the time of this update. They are not live.", None],
    ]
    assert wb.properties.title == "Page"
    assert wb.properties.creator == "tester"
    assert wb.properties.created == datetime(2026, 11, 29, 3, 0)  # UTC
    assert "not live" in wb.properties.description


def test_failed_lookups_are_listed_on_the_about_sheet(project):
    project.lookups("""
        @lookup
        def rows(ctx):
            raise LookupFailed("error: Unauthorized")
        """)
    project.template("p", """
        | a |
        |---|
        {% for r in rows() %}
        | {{ r }} |
        {% endfor %}
        """)
    assert project.render().code == 1
    wb = workbook(project)
    assert values(wb["About"])[-2:] == [["Failed lookups", None], ["rows()", "error: Unauthorized"]]
    assert values(wb["p"]) == [["a"]]


def test_dry_run_writes_no_spreadsheet(project):
    project.template("p", "| a |\n|---|\n| 1 |\n")
    project.render("--dry-run")
    assert not (project.root / "reports" / "p.xlsx").exists()


def test_a_page_without_tables_has_no_spreadsheet_and_loses_an_old_one(project):
    project.template("p", "| a |\n|---|\n| 1 |\n")
    project.render()
    assert (project.root / "reports" / "p.xlsx").exists()
    project.template("p", "No tables now, and | this | isn't one.\n\n| nor | this |\n")
    project.render()
    assert not (project.root / "reports" / "p.xlsx").exists()
