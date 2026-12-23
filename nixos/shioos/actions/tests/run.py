"""Run ordinary-user tests in disposable dirs. Optional SHIO_TEST_ENTRY = actual Nix executable."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
src = here.parent
if not sys.platform.startswith("linux") or os.getuid() == 0:
    raise SystemExit("Use ordinary non-root Linux for the local action integration tests.")
if ctypes.CDLL(None).prctl(38,1,0,0,0) != 0:
    raise SystemExit("Cannot set no-new-privileges on the disposable test harness.")
with tempfile.TemporaryDirectory(prefix="shio-m20-test-") as d:
    tmp = Path(d)
    for f in ("store.py", "processes.py", "user_service.py", "runtime.py", "paths.py"):
        shutil.copyfile(src/f, tmp/f)
    for f in ("test_store.py", "test_processes.py", "fixture_program.py", "test_user_service.py"):
        shutil.copyfile(here/f, tmp/f)
    for f in ("test_store.py", "test_processes.py", "test_user_service.py"):
        subprocess.run([sys.executable, "-B", str(tmp/f)], cwd=tmp, check=True)
    subprocess.run([sys.executable, "-B", str(here/"test_entry_boundaries.py")], check=True)
    entry = os.environ.get("SHIO_TEST_ENTRY") or subprocess.check_output(
        [sys.executable, "-IB", str(here/"stage.py"), str(tmp/"stage"), "--readiness"],text=True).strip()
    if not Path(entry).is_absolute() or not os.access(entry,os.X_OK):
        raise SystemExit("No actual executable at SHIO_TEST_ENTRY")
    subprocess.run([sys.executable,"-IB", str(here/"test_m20_stdio.py")],
                   env={**os.environ,"SHIO_TEST_ENTRY": entry}, check=True)
