#!/bin/sh
# Run the tests in a podman container for each supported Python, plus once
# with the minimum dependencies on the oldest.
#
#   ci/matrix.sh             # every version below
#   ci/matrix.sh 3.9 3.14    # just these
set -eu
cd "$(dirname "$0")/.."
versions=${*:-3.9 3.10 3.11 3.12 3.13 3.14}
oldest=${versions%% *}
results=

run() {  # run <python version> [min]
  label="python $1${2:+ (minimum dependencies)}"
  echo "=== $label"
  # The repo is mounted read-only and copied, so nothing is written to it.
  if podman run --rm -v "$PWD:/src:ro,Z" -v landing-party-pip:/root/.cache/pip \
      "docker.io/library/python:$1-slim" sh -c '
        mkdir /tmp/src && tar -C /src --exclude=./.venv --exclude=./.git -cf - . | tar -C /tmp/src -xf -
        exec /tmp/src/ci/test.sh "$@"' sh ${2:-}; then
    results="$results
ok      $label"
  else
    results="$results
FAILED  $label"
  fi
}

for v in $versions; do run "$v"; done
run "$oldest" min

echo "$results"
case $results in *FAILED*) exit 1 ;; esac
