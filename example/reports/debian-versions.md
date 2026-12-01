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
