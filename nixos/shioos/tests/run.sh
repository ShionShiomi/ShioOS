#!/bin/sh
set -eu
tests=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
src=$(dirname "$tests")
SHIO_M4_SOURCE="$src" python3 -IB "$tests/test_readiness.py"
# Mirror packaging with shioYlpReadiness disabled: no adjacent probe module.
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
mkdir "$tmp/tests"
cp "$src/shioctl.py" "$tmp/"
cp "$tests/test_m1_regression.py" "$tmp/tests/"
python3 -B "$tmp/tests/test_m1_regression.py"
(cd "$tests/m6" && python3 -B -m unittest test_m6.py test_m8.py)
(cd "$tests/m9" && python3 -B -m unittest test_m9.py)
(cd "$tests/m10" && python3 -B -m unittest test_m10.py)
(cd "$tests/m11" && python3 -B -m unittest test_m11.py)
