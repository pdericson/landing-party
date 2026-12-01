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
