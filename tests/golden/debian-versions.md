---
updated: 2026-11-29 16:00:00+13:00
updated_by: tester
summary: 🔴 1 · 🟡 2 · 🟢 1 · ⚪ 1
---

# Debian versions

> **Updated** 2026-11-29 16:00 NZDT by tester. Values were current at the time of this update. They are not live.

**Summary:** 🔴 1 · 🟡 2 · 🟢 1 · ⚪ 1

> ⚠ `os_release(apps, batch-5c6b-fghij, batch)`: error: unable to upgrade connection: container not found

Running workloads whose images are based on Debian, and whether they're on
the current stable release. Oldstable is amber; anything older is red.
Images based on other distributions, such as Ubuntu or Alpine, aren't listed.

| Namespace | Workload          | Pods | Image                          | Debian        | Status     |
| --------- | ----------------- | ---: | ------------------------------ | ------------- | ---------- |
| apps      | Deployment/api    |    3 | `registry.example.com/api:2.1` | 13 (trixie)   | 🟢 Green   |
| apps      | Deployment/worker |    2 | `python:3.12-slim-bookworm`    | 12 (bookworm) | 🟡 Amber   |
| edge      | Deployment/web    |    2 | `nginx:1.27`                   | 12 (bookworm) | 🟡 Amber   |
| legacy    | Pod/old-cron      |    1 | `debian:11`                    | 11 (bullseye) | 🔴 Red     |
| sandbox   | Pod/sid           |    1 | `debian:sid`                   | None (forky)  | ⚪ Unknown |

Containers that couldn't be checked (no `cat` in the image) aren't listed
either. Failed checks are listed at the top.

---

**Legend.** First matching band wins.
- `debian`: 🟢 Green ≥ 13 · 🟡 Amber ≥ 12 · 🔴 Red otherwise
- ⚪ Unknown: no value, or the lookup failed. Never counted as green.

<sub>Rendered from `templates/debian-versions.md.j2` on testhost.</sub>
