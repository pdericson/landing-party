"""Fake lookups for the golden test: the example's debian-versions page, with
canned data instead of kubectl. One exec fails, so the page shows a visible
failure as well as every status."""

from landing_party import LookupFailed, lookup

_PODS = [
    ("apps", "Deployment/api", "api", "registry.example.com/api:2.1", "api-7d9f-abcde", 3),
    ("apps", "Deployment/batch", "batch", "registry.example.com/batch:1.0", "batch-5c6b-fghij", 1),
    ("apps", "Deployment/worker", "worker", "python:3.12-slim-bookworm", "worker-6f7a-klmno", 2),
    ("edge", "DaemonSet/proxy", "proxy", "registry.example.com/proxy:0.9", "proxy-pqrst", 4),
    ("edge", "Deployment/web", "web", "nginx:1.27", "web-8e9d-uvwxy", 2),
    ("legacy", "Pod/old-cron", "old-cron", "debian:11", "old-cron", 1),
    ("legacy", "Deployment/tools", "tools", "ubuntu:24.04", "tools-1a2b-zabcd", 1),
    ("sandbox", "Pod/sid", "sid", "debian:sid", "sid", 1),
]

_OS = {
    "api-7d9f-abcde": {"id": "debian", "version_id": "13", "codename": "trixie"},
    "worker-6f7a-klmno": {"id": "debian", "version_id": "12", "codename": "bookworm"},
    "web-8e9d-uvwxy": {"id": "debian", "version_id": "12", "codename": "bookworm"},
    "old-cron": {"id": "debian", "version_id": "11", "codename": "bullseye"},
    "tools-1a2b-zabcd": {"id": "ubuntu", "version_id": "24.04", "codename": "noble"},
    "sid": {"id": "debian", "version_id": None, "codename": "forky"},
    "proxy-pqrst": None,  # distroless: no cat
}


@lookup
def workloads(ctx):
    return [{"namespace": ns, "workload": wl, "container": c, "image": image, "pod": pod, "pods": n}
            for ns, wl, c, image, pod, n in _PODS]


@lookup
def os_release(ctx, namespace, pod, container):
    if pod not in _OS:
        raise LookupFailed("error: unable to upgrade connection: container not found")
    return _OS[pod]
