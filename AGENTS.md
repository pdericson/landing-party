# AGENTS.md

Read `README.md` first.

- **Python 3.9.** It's the default `python3` on RHEL 9. Don't use `match`,
  `X | Y` at runtime or 3.10+ stdlib. GitHub Actions and
  `ci/matrix.sh` (podman, locally) test every supported version.
- **Dependencies:** jinja2, pyyaml, packaging and openpyxl. Ask before adding
  any.
- **Features:** `example/` defines what the tool supports. Ask before adding
  anything it doesn't use, and prefer removing to adding.
- **Public interface:** `@lookup`, `ctx.run`, `LookupFailed`, `status:`
  rules, `layout:` and the command line. Ask before changing any of them,
  and update `COPILOT.md` to match.
