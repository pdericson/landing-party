#!/bin/sh
# Install landing-party with its test extra and run the tests, with whatever
# python3 is on PATH. ci/matrix.sh runs this in each container; a GitHub
# Actions job can run it as is. With "min", install the minimum dependencies.
set -eu
cd "$(dirname "$0")/.."
constraints=
if [ "${1:-}" = min ]; then constraints="-c ci/min.txt"; fi
python3 -m pip install --quiet --disable-pip-version-check --root-user-action=ignore \
  $constraints -e ".[test]"
python3 -m pip list --format=freeze 2>/dev/null | grep -iE '^(jinja2|pyyaml|packaging|openpyxl)=='
python3 -m pytest -q -p no:cacheprovider
