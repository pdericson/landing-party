# landing-party

[![PyPI](https://img.shields.io/pypi/v/landing-party)](https://pypi.org/project/landing-party/)

_Send a landing party before you build the monitoring._

`landing-party` does **report-first monitoring**: answer today's question
with a point-in-time markdown report, then decide what's worth monitoring
tomorrow. You run it by hand with your own logins, on purpose. There's no
service account, scheduler or server.

Each report is a Jinja2 template that calls **lookups**: small Python
functions that run commands such as `kubectl`. `landing-party render` writes
the result to `reports/`. Commit it and share the link, and git history
becomes the trend.

The value is in the conventions:

- **Provenance stamp**: every page says when it was updated and by whom, and
  that its values are not live.
- **Traffic lights**: thresholds are declared at the top of the template, and
  the legend is generated from them.
- **Readable markdown**: tables are aligned, so the raw file reads well in an
  editor and in diffs.

## Getting started

You need Python 3.9 or later, the default `python3` on RHEL 9. On RHEL 8,
install `python3.9` or later from AppStream and use it in place of `python3`.

In your reports repo:

```sh
python3 -m venv .venv && . .venv/bin/activate
echo landing-party >> requirements.txt
pip install -r requirements.txt
landing-party init   # templates/, reports/, a lookups.py stub, report.yaml, .gitignore
```

## A report

```
templates/
  debian-versions.md.j2  # one template per page -> reports/debian-versions.md
lookups.py               # your lookups
report.yaml              # optional: change the page layout
reports/                 # rendered output: .md committed to git, .xlsx not
```

This is `templates/debian-versions.md.j2`, from
[`example/`](https://github.com/pdericson/landing-party/tree/main/example):

```jinja
---
title: Debian versions
status:
  debian:
    green: ">= 13"   # stable: 13 (trixie); bump both when 14 is released
    amber: ">= 12"   # oldstable: 12 (bookworm)
---

Running workloads whose images are based on Debian, and whether they're on
the current stable release. Oldstable is amber; anything older is red.
Images based on other distributions, such as Ubuntu or Alpine, aren't listed.

| Namespace | Workload | Pods | Image | Debian | Status |
|---|---|--:|---|---|---|
{% for w in workloads() %}
{% set os = os_release(w.namespace, w.pod, w.container) %}
{% if os and os.id == "debian" %}
| {{ w.namespace }} | {{ w.workload }} | {{ w.pods }} | `{{ w.image }}` | {{ os.version_id }} ({{ os.codename }}) | {{ os.version_id | rag("debian") }} |
{% endif %}
{% endfor %}

Containers that couldn't be checked (no `cat` in the image) aren't listed
either. Failed checks are listed at the top.
```

`landing-party render` writes `reports/debian-versions.md`:

```markdown
---
updated: 2026-11-30 11:27:32+13:00
updated_by: pdericson
summary: 🔴 1 · 🟡 1 · 🟢 1
---

# Debian versions

> **Updated** 2026-11-30 11:27 NZDT by pdericson. Values were current at the time of this update. They are not live.

**Summary:** 🔴 1 · 🟡 1 · 🟢 1

Running workloads whose images are based on Debian, and whether they're on
the current stable release. Oldstable is amber; anything older is red.
Images based on other distributions, such as Ubuntu or Alpine, aren't listed.

| Namespace   | Workload     | Pods | Image       | Debian        | Status   |
| ----------- | ------------ | ---: | ----------- | ------------- | -------- |
| report-demo | Pod/debian11 |    1 | `debian:11` | 11 (bullseye) | 🔴 Red   |
| report-demo | Pod/debian12 |    1 | `debian:12` | 12 (bookworm) | 🟡 Amber |
| report-demo | Pod/debian13 |    1 | `debian:13` | 13 (trixie)   | 🟢 Green |

Containers that couldn't be checked (no `cat` in the image) aren't listed
either. Failed checks are listed at the top.

---

**Legend.** First matching band wins.
- `debian`: 🟢 Green ≥ 13 · 🟡 Amber ≥ 12 · 🔴 Red otherwise
- ⚪ Unknown: no value, or the lookup failed. Never counted as green.

<sub>Rendered from `templates/debian-versions.md.j2` on dev.</sub>
```

## The template

The frontmatter between the `---` lines is YAML. `title` is the page heading
and `status` holds the [traffic-light](#traffic-lights) rules. The whole
frontmatter is available to the template as `page`, so you can add keys of
your own.

The rest is markdown with Jinja2 (`for`, `if`, `set`, `{{ ... }}`). Block
tags on their own line leave no blank line behind. A typo such as
`{{ w.namesapce }}` fails the page loudly rather than rendering an empty
cell. Nothing is HTML-escaped.

A template is only the page's body: `landing-party` adds the heading, stamp,
summary, failures, legend and footer (see [Page layout](#page-layout)).

## Lookups

Lookups live in `lookups.py`, next to `templates/`:

```python
from landing_party import lookup

@lookup
def namespaces(ctx):
    """Namespace names, sorted."""
    data = ctx.run(["kubectl", "get", "namespaces", "-o", "json"], parse="json")
    return sorted(ns["metadata"]["name"] for ns in data["items"])
```

- `@lookup` makes the function callable from templates by its name, without
  `ctx`: `{% for ns in namespaces() %}`. Functions without it are private
  helpers.
- Lookups return **data** (dicts, lists, strings), never markdown, and
  return lists sorted, so the same data gives byte-identical output.
- `@lookup` returns the function unchanged, so you can unit-test it with
  `namespaces(landing_party.Ctx())`.

### `ctx.run`

`ctx.run(args, parse=None)` runs a command and returns its stdout.

- `args` is an argument list, never a shell string.
- `parse="json"` parses the output as JSON. `parse="lines"` returns the
  non-blank lines, stripped. Without `parse`, you get the text.
- On a terminal, the command runs on a pty, as if you'd typed it: its
  stderr shows as it runs, it can prompt for a password, and Ctrl-C stops
  it. Otherwise (scripted or piped) it gets an empty stdin and a 60-second
  timeout.

It raises `LookupFailed` for a missing command, a non-zero exit, a timeout,
or output that doesn't parse. The message is the last line of stderr, and
the full stderr is on `.stderr`. A lookup can raise `LookupFailed("...")`
itself, or catch it to handle an expected error, as the example's
`os_release` does for images without `cat`.

### When a lookup fails

Any exception from a lookup is a lookup failure: `LookupFailed`, a `KeyError`
from unexpected JSON, anything.

- The page lists it near the top:
  ``> ⚠ `os_release(apps, api-7d9f, api)`: error: unable to upgrade connection``.
- The lookup's value is ⚪ Unknown. It is falsy, so `{% if os %}` skips it,
  and a loop over it runs zero times.
- The page is still written, the run carries on, and the exit code is 1.

## Traffic lights

`{{ value | rag("debian") }}` gives `🟢 Green`, `🟡 Amber`, `🔴 Red` or
`⚪ Unknown`, using the `debian` rule under `status:` in the frontmatter.

- At least `green` is green, otherwise at least `amber` is amber, otherwise
  red. A rule can have just one of the two.
- Thresholds are `>= <version>`, and values compare as versions, so
  `"9" < "12"`.
- **⚪ Unknown is never green.** A missing value, one that isn't a version
  (such as `trixie/sid`), or a failed lookup is unknown.
- Every `rag` call counts towards the summary, and the legend is generated
  from the rules.
- A `rag` naming a missing rule, or a malformed rule, fails the page.

## Page layout

The template renders first, then goes into a fixed layout: heading, Updated
line, summary, failed lookups, the template's output, legend, footer. Because
the template renders first, the summary and failures know what happened.

Every markdown table is padded so its columns line up (emoji count as two
columns). Only spacing changes, so GitHub and GitLab show the same table.

The output frontmatter (`updated`, `updated_by`, `summary`) lets other tools
check how old a page is. Before any lookup runs, `landing-party` captures
`report.updated`, `report.updated_by`, `report.host` and `report.template`,
which templates and layout lines can use.

### The spreadsheet

If a page has tables, `render` also writes `reports/<name>.xlsx`: a
companion for ad hoc analysis (sorting, filtering, pivot tables). It's
rebuilt on every render and git-ignored. Commit the markdown, and save a
spreadsheet somewhere else if it's worth keeping.

- Each table gets a sheet, named after the heading above it (the page title
  for a table before any `##` heading).
- Cells are plain text: backticks, bold and link syntax are dropped. Columns
  you right-align (`--:`) become numbers where they can, so they sort and
  sum; other columns stay text, so a version such as `12.10` keeps its zero.
- A cell that is just a traffic light (`🔴 Red`) is also coloured red,
  amber, green or grey, because Excel draws emoji in monochrome.
- The first sheet, About, carries the provenance: title, when and by whom it
  was updated, the template, the summary and any failed lookups, and that
  the values are not live.

### Changing the layout

The heading, Updated line and footer can be changed in `report.yaml`. They
are Jinja, with `report` and `page`. An empty value removes the line. These
are the defaults:

```yaml
layout:
  heading: "# {{ page.title }}"
  updated: "> **Updated** {{ report.updated.strftime('%Y-%m-%d %H:%M %Z') }} by {{ report.updated_by }}. Values were current at the time of this update. They are not live."
  footer: "<sub>Rendered from `{{ report.template }}` on {{ report.host }}.</sub>"
```

`layout` is the only setting. An unknown key fails the run; a line that
doesn't render fails the page.

## Command line

```
landing-party init
landing-party render [--dry-run] [--strict] [-v] [REPORT ...]
```

`init` creates the skeleton in the current directory. It never overwrites.

`render` renders every `templates/*.md.j2` to `reports/`, atomically, so a
failed page leaves the previous version in place. Name reports to render
just those, e.g. `landing-party render debian-versions` (or
`templates/debian-versions.md.j2`, so tab completion works).

- `--dry-run` runs the lookups, writes nothing and prints the markdown. It's
  a quick check that your logins work.
- `--strict` makes a failed lookup fail its page: it isn't written, the run
  stops, and the exit code is 1. Use it when the run is scripted.
- `-v` shows each command and its output, and the full stderr of each failure.

```
✓ debian-versions  🔴 1 · 🟡 1 · 🟢 1
1 page: 1 ok, 0 failed
```

| Exit code | Meaning                                                                                             |
| --------- | --------------------------------------------------------------------------------------------------- |
| 0         | Every page rendered with no failed lookups                                                          |
| 1         | A page failed, or a lookup failed                                                                   |
| 2         | A repo problem: no `templates/`, a bad `report.yaml`, a broken `lookups.py`, an unknown report name |

## Non-goals

- caching of any kind
- a plugin registry, installer or self-update command (pip covers these)
- other output: HTML, PDF, email or Confluence (the spreadsheet is a
  companion to the markdown, not a replacement)
- a scheduler, a server, a web UI or a service-account mode
- Ansible as the runtime (Ansible can be a data source through `ctx.run`)

## Development

```sh
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -e ".[test]"
python -m pytest
UPDATE_GOLDEN=1 python -m pytest tests/test_golden.py   # after an intended output change
```

Supported: Python 3.9+ with jinja2 >= 3.0, pyyaml >= 6.0, packaging >= 21.0
and openpyxl >= 3.0.
GitHub Actions runs the tests on each supported Python, and with the minimum
dependencies on 3.9. `ci/matrix.sh` does the same locally in podman.

## Open questions

- **Capturing stderr.** `ctx.run` returns stdout only, so a command that
  writes to stderr needs `sh -c "... 2>&1"`, which fails in images without a
  shell.
- **The summary shows zero counts** (`🔴 0 · 🟡 1 · 🟢 2`). Should they be
  hidden?
- **Debian testing has no `VERSION_ID`,** so the example shows
  `None (forky)` for it.

## Licence

MIT
