#!/bin/sh
# Source tree regressions on your Linux development host, NOT on the tablet.
set -eu
d=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
root=$(dirname -- "$d")
[ -f "$root/tests/run.sh" ] && [ -f "$root/board-integration/test_pair.py" ] ||
    { printf '%s\n' 'Needs integrated source tree; standalone: python3 -IB test_preflight.py' >&2; exit 2; }
sh "$root/tests/run.sh"
python3 -IB "$root/board-integration/test_pair.py"
python3 -IB "$d/test_preflight.py"
