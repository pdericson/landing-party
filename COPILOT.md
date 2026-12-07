# landing-party: context for an AI assistant

<!-- Paste this whole file at the start of a chat (written for M365 Copilot).
     It is self-contained: the assistant can't see the repo. For coding agents
     working on landing-party itself, see AGENTS.md instead. -->

You're helping me write **lookups** (Python) and **report templates**
(Jinja2 markdown) for `landing-party`, a small CLI. I'm an
engineering manager. I run it by hand with my own CLI logins (e.g. `kubectl`),
commit the rendered markdown to git and share the link. Git history is the
trend over time.

You can't run anything. When you need to know what a command outputs or how
it fails, ask me for a sample (I'll paste JSON or stderr, possibly redacted).
Don't guess at output formats.

## How it works

A reports repo:

```
templates/
  debian-versions.md.j2  # one template per page -> reports/debian-versions.md
lookups.py               # all lookups, in this one file
report.yaml              # optional; only for changing heading/Updated line/footer
reports/                 # rendered output: .md committed; .xlsx git-ignored
```

`landing-party render` renders every `templates/*.md.j2`, or just the ones
named (`landing-party render debian-versions`). `--dry-run`
prints to stdout and writes nothing. `-v` shows each command, its output and
the full stderr of failures. `--strict` makes any failed lookup fail its page.

The tool wraps each template's output in a fixed layout: heading (from
`title`), an "Updated <time> by <user>" line, a traffic-light summary, a list
of failed lookups, **the template's output**, a legend generated from the
rules, and a footer. So a template is only the page body: no heading, no
legend, no "last updated" text. Markdown tables are aligned automatically.

Each page with tables also gets `reports/<name>.xlsx`, a sheet per table,
for ad hoc analysis. A sheet is named after the `##` heading above its
table (the page title before any heading), so give tables headings when a
page has more than one. Right-aligned columns (`--:`) become numbers in the
spreadsheet; mark count and number columns that way.

## Lookups (`lookups.py`)

```python
from landing_party import LookupFailed, lookup

@lookup
def my_lookup(ctx, arg1, arg2):
    data = ctx.run(["kubectl", "get", "pods", "-n", arg1, "-o", "json"], parse="json")
    return [...]  # data, not markdown
```

- `@lookup` (bare, no arguments) makes the function callable from templates
  as `my_lookup(arg1, arg2)`, without `ctx`. Functions without it are private
  helpers.
- **Positional arguments only.** Keyword arguments in a template call fail the
  page.
- Return **data**: dicts, lists, strings, numbers, `None`. Never markdown;
  formatting belongs in the template. Dict keys are read in templates as
  attributes (`row.namespace`).
- **Return sorted lists.** The same data must give byte-identical output so
  git diffs show only real changes.
- `ctx.run(args, parse=None)` runs one command and returns its stdout:
  - `args` is a list, never a shell string. There's no shell.
  - `parse="json"` gives parsed JSON; `parse="lines"` gives the non-blank
    lines, stripped; no `parse` gives the text.
  - On a terminal, the command runs on a pty: I see its stderr as it runs,
    I can answer password prompts, and there's no timeout. When scripted,
    stdin is empty and there's a 60-second timeout.
  - It returns stdout only. A command that writes to stderr needs
    `["sh", "-c", "<command> 2>&1"]`, which only works where there's a shell.
  - It raises `LookupFailed` on a missing command, non-zero exit, timeout, or
    output that doesn't parse. `str(e)` is the last line of stderr; the full
    stderr is `e.stderr`.
- Catch `LookupFailed` only for an **expected** condition you can describe
  (e.g. "no `cat` in the image" → return `None`), and re-raise the rest. You
  can also `raise LookupFailed("message")` yourself.
- **Any exception is a lookup failure, not a crash**, including a `KeyError`
  from unexpected JSON. The tool lists it at the top of the page with its
  error, the lookup's value becomes `Unknown`, and the page still renders.
  So don't wrap everything in `try/except` to hide errors. Failures must be
  visible.
- Python 3.9 (RHEL 9's default): no `match`, no `X | Y` type unions at
  runtime, no 3.10+ features. Prefer the standard library.
- No caching, config or logging is available: `ctx.run` is the whole API.

## Templates (`templates/<name>.md.j2`)

YAML frontmatter, then markdown with plain Jinja2 (`for`, `if`, `set`,
`{{ }}`):

```jinja
---
title: Page heading
status:
  rulename:
    green: ">= 13"
    amber: ">= 12"
---

Body text explaining what the page shows and what counts as red.

| Col A | Col B | Status |
|---|---|---|
{% for row in my_lookup("a", "b") %}
| {{ row.a }} | {{ row.b }} | {{ row.version | rag("rulename") }} |
{% endfor %}
```

- Frontmatter keys that mean something: `title` and `status`. The whole
  frontmatter is available as `page`.
- Block tags on their own line leave no blank line (`trim_blocks`), so table
  rows can be generated as shown. Nothing is HTML-escaped.
- An undefined variable or a typo'd attribute **fails the page**. It doesn't
  render empty.
- **A failed lookup's value is `Unknown`:** falsy, empty when looped over,
  and printed as `⚪ Unknown`. It has **no attributes**, so guard before
  reading fields: `{% if os and os.id == "debian" %}`, not
  `{% if os.id == "debian" %}`. A loop over a failed lookup simply produces
  no rows. The failure is already listed at the top of the page.
- Also available: `report.updated` (datetime), `report.updated_by`,
  `report.host`, `report.template`.

## Traffic lights (`rag`)

- A rule has `green` and/or `amber`, each `">= <version>"`. Nothing else is
  supported: no other operators, no `red:`, no ranges.
- `{{ value | rag("rulename") }}` gives `🟢 Green`, `🟡 Amber`, `🔴 Red` or
  `⚪ Unknown`. It tries green, then amber; below both is red.
- Values compare as versions (`"9" < "12"`, `"12.9" < "13"`). `None`, empty,
  a non-version like `"trixie/sid"`, or a failed lookup is **Unknown, never
  green**.
- To light something that isn't a version, have the lookup return a number
  (e.g. days until expiry) and set the thresholds on that.
- `rag` naming a rule that isn't in the frontmatter fails the page.

## The reference example

This is the page the tool was designed around. Follow its style.

`templates/debian-versions.md.j2`:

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

`lookups.py`:

```python
"""Lookups for the example: a kubectl-based report on Debian versions.

Uses the current kubectl context. The commands are in ctx.run calls below.
"""

from landing_party import LookupFailed, lookup


# --- workloads ------------------------------------------------------------------

def _owner(pod):
    """The workload a pod belongs to: ("Deployment/invoice-api", "invoice-api-5d9c8").

    The second part tells apart a Deployment's old and new pods mid-rollout.
    """
    refs = pod["metadata"].get("ownerReferences") or [{"kind": "Pod", "name": pod["metadata"]["name"]}]
    kind, name = refs[0]["kind"], refs[0]["name"]
    if kind == "ReplicaSet":  # made by a Deployment: drop the "-<hash>" suffix
        pod_hash = pod["metadata"].get("labels", {}).get("pod-template-hash")
        if pod_hash and name.endswith("-" + pod_hash):
            return f"Deployment/{name[:-len(pod_hash) - 1]}", name
    return f"{kind}/{name}", name


@lookup
def workloads(ctx):
    """Running workloads, one row per (namespace, workload, container).

    Each row names one pod to look inside: pods of a workload share a spec,
    so they have the same image and environment. "pods" counts them. Pods
    being deleted are skipped; mid-rollout, old and new pods are separate rows.
    """
    pods = ctx.run(["kubectl", "get", "pods", "--all-namespaces", "-o", "json",
                    "--field-selector=status.phase=Running"], parse="json")["items"]

    found = {}
    for pod in pods:
        if pod["metadata"].get("deletionTimestamp"):
            continue
        ns = pod["metadata"]["namespace"]
        owner, generation = _owner(pod)
        for container in pod["spec"]["containers"]:
            row = found.setdefault((ns, owner, generation, container["name"]), {
                "namespace": ns, "workload": owner, "container": container["name"],
                "image": container["image"], "pod": pod["metadata"]["name"], "pods": 0,
            })
            row["pods"] += 1
    return [found[key] for key in sorted(found)]


# --- debian-versions ---------------------------------------------------------

@lookup
def os_release(ctx, namespace, pod, container):
    """The OS of a container, from /etc/os-release.

    Returns {"id", "version_id", "codename"} (each may be None; all None if
    there's no os-release file), or None if the image has no `cat`, so it
    can't be checked.
    """
    try:
        lines = ctx.run(["kubectl", "exec", "-n", namespace, pod, "-c", container,
                         "--", "cat", "/etc/os-release"], parse="lines")
    except LookupFailed as e:
        if '"cat"' in e.stderr and "not found" in e.stderr:
            return None
        if "No such file" in e.stderr:
            lines = []
        else:
            raise
    fields = dict(line.split("=", 1) for line in lines if "=" in line)
    get = lambda key: fields[key].strip('"') if key in fields else None
    return {"id": get("ID"), "version_id": get("VERSION_ID"), "codename": get("VERSION_CODENAME")}
```

## How to help me

- Give complete, paste-ready code: the lookup(s) for `lookups.py` and the
  whole template. Keep lookups small; one command per lookup where possible.
- Use only what's described here. Don't invent features (filters, template
  includes or `extends`, config options, keyword arguments, other `rag`
  operators, caching). If something seems to need one, say so instead of
  working around it.
- Say what each page **doesn't** show (skipped items, unchecked cases) in the
  page body, as the example does.
- Tell me the `landing-party render --dry-run` (or `-v`) command to try, and
  what output or failure to expect.
