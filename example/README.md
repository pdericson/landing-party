# Example

A report on Debian versions in a Kubernetes cluster: running workloads whose
images are based on Debian: 🟢 for the current stable release, 🟡 for
oldstable, 🔴 for anything older.

Needs `kubectl` logged in to a cluster (it uses the current context).

```sh
cd example
landing-party render --dry-run  # preview on stdout
landing-party render            # writes reports/debian-versions.md
```

It reads `/etc/os-release` in one pod per workload with
`kubectl exec -- cat`. Containers it can't look inside (no `cat`) aren't
listed. The stable and oldstable releases are written in the template's
frontmatter (`green: ">= 13"`, `amber: ">= 12"`), to be bumped when Debian
14 is released.

## Test workloads

Debian 11, 12 and 13:

```sh
N=report-demo
kubectl create ns $N
for v in 11 12 13; do
  kubectl run -n $N debian$v --image=debian:$v --restart=Never -- sleep infinity
done
```

Remove them with `kubectl delete ns report-demo`.
