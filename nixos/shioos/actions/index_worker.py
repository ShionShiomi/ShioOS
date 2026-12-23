"""One non-forking notebook indexer; no commands are read from a note."""
import importlib.util
import json
import os
import re
import secrets
import signal
import sys
import threading
from pathlib import Path


def run(root, role, session):
    if role not in ("session", "service") or not re.fullmatch(r"[0-9a-f]{32}", session):
        return 2
    here = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location("index_store", here / "store.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    finished = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: finished.set())
    run_id = secrets.token_hex(12)
    key = role + ".txt"
    failures = 0
    with api.Store(root / "notes") as notes, api.Store(root / "renders") as renders:
        while not finished.is_set():
            try:
                rows = notes.index()
                # Serialize only local metadata. Source note text is never run or copied.
                document = json.dumps({"run_id": run_id, "session": session, "note_count": len(rows),
                                      "notes": rows}, ensure_ascii=True, separators=(",", ":")) + "\n"
                try:
                    prior = renders.get(key)
                except api.StoreError as e:
                    if e.code != "invalid":
                        raise
                    prior = None
                if prior is None or prior["text"] != document:
                    renders.put(key, document, prior["sha256"] if prior else None)
                failures = 0
            except api.StoreError:
                failures += 1
                if failures >= 6:
                    return 3
            finished.wait(0.30)
    return 0


if __name__ == "__main__":
    # Internal process entry. Production arguments are fixed by the trusted adapter.
    if len(sys.argv) != 4:
        sys.exit(2)
    try:
        sys.exit(run(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
    except (OSError, ValueError, RuntimeError):
        sys.exit(3)
