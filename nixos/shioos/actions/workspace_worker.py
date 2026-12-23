# SPDX-License-Identifier: MIT
"""Fixed project metadata watcher; invoked only as a session-owned app."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sys
import threading

# The Python interpreter runs isolated (-I); this path comes from the packaged
# script, not an environment override, cwd, selected workspace or model input.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store
import workspace


def manifest(root):
    queue = [""]
    dirs = files = inspected = 0
    fully_seen = True
    h = hashlib.sha256()
    while queue and inspected < 16:
        prefix = queue.pop(0)
        data = root.listing(prefix)
        inspected += 1
        fully_seen &= data["complete"]
        for row in data["entries"]:
            h.update(json.dumps((prefix, row), ensure_ascii=True, sort_keys=True).encode())
            if row["type"] == "directory":
                dirs += 1
                if prefix.count("/") < 2:
                    queue.append("/".join(x for x in (prefix, row["name"]) if x))
                else:
                    fully_seen = False
            else:
                files += 1
    return {"files_observed": files, "directories_observed": dirs,
            "complete": fully_seen and not queue, "metadata_revision": h.hexdigest()}


def run(argv):
    if len(argv) != 5 or not re.fullmatch(r"[0-9a-f]{32}", argv[2]):
        return 2
    state, path, session, dev, ino = argv
    state = Path(state)
    # Only same-UID state directory and read policy. The argv numbers pin
    # the independent worker to the same directory inode as the broker.
    with workspace.Workspace(path, "read", state, os.getuid()) as root:
        if workspace.identity(root.st) != (int(dev), int(ino)):
            return 3
        done = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: done.set())
        marker = secrets.token_hex(12)
        with store.Store(state / "renders") as outputs:
            while not done.is_set():
                payload = {"run_id": marker, "session": session, **manifest(root)}
                doc = json.dumps(payload, ensure_ascii=True, sort_keys=True) + "\n"
                try:
                    old = outputs.get("workspace.txt")
                except store.StoreError as exc:
                    if exc.code != "invalid":
                        raise
                    old = None
                if old is None or old["text"] != doc:
                    outputs.put("workspace.txt", doc, old["sha256"] if old else None)
                done.wait(0.35)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1:]))
    except (OSError, ValueError, RuntimeError, workspace.Issue, store.StoreError):
        sys.exit(3)
