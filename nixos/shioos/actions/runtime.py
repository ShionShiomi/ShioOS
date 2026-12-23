"""Typed local action adapter; no network transport or caller-defined command."""
import importlib.machinery
import importlib.util
import json
import os
import secrets
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, path):
    loader = importlib.machinery.SourceFileLoader("shio_local_" + name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


path_api = load("paths", HERE / "paths.py")
files = load("store", HERE / "store.py")
proc = load("processes", HERE / "processes.py")
svc = load("service", HERE / "user_service.py")

NAME = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}\.(txt|md)$"}
SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
TASKS = ("sort-unique-lines", "count-words")
APPS = ("notes-preview", "notes-user-service")
VERBS = ("start", "status", "stop")


def option(choices):
    return {"type": "string", "enum": list(choices)}


def tool(name, desc, properties, required, read):
    return {"name": name, "description": desc,
            "inputSchema": {"type": "object", "properties": properties, "required": required,
                            "additionalProperties": False},
            "annotations": {"readOnlyHint": read, "destructiveHint": name in ("shio_note_put", "shio_app_control"),
                            "idempotentHint": read, "openWorldHint": False}}


DEFS = [
    tool("shio_note_put", "Create a private workspace note, or replace only the exact prior SHA-256 revision.",
         {"name": NAME, "text": {"type": "string", "maxLength": 8192},
          "previous_sha256": {"anyOf": [SHA, {"type": "null"}]}}, ["name", "text"], False),
    tool("shio_note_get", "Read one workspace note and its revision.", {"name": NAME}, ["name"], True),
    tool("shio_note_list", "List workspace note names, sizes and revisions.", {}, [], True),
    tool("shio_run_task", "Run one packaged single-process local task on the exact revision, using stdin, not a shell.",
         {"task": option(TASKS), "name": NAME, "sha256": SHA}, ["task", "name", "sha256"], False),
    tool("shio_app_control", "Start, stop or inspect the private notebook preview; only status is supported for the fixed-name systemd USER unit (package provenance unverified).",
         {"app": option(APPS), "verb": option(VERBS)}, ["app", "verb"], False),
]
# Model-visible conditional capability: only the process we start and own
# supports mutation. A fixed-name service provides an observational status.
for d in DEFS:
    if d["name"] == "shio_app_control":
        d["inputSchema"]["allOf"] = [{
            "if": {"properties": {"app": {"const": "notes-user-service"}}, "required": ["app"]},
            "then": {"properties": {"verb": {"const": "status"}}},
        }]
NAMES = {d["name"] for d in DEFS}


def settings():
    cfg = json.loads((HERE / "config.json").read_text())
    path_api.require(type(cfg) is dict and set(cfg) == {"owner_uid", "observer", "wc", "sort", "systemctl"},
                     "invalid_package_config")
    path_api.ordinary(cfg["owner_uid"])
    for k in ("observer", "wc", "sort", "systemctl"):
        path_api.require(type(cfg[k]) is str and Path(cfg[k]).is_absolute()
                         and ".." not in Path(cfg[k]).parts, "invalid_package_config")
    return cfg


def validargs(args, req, optional=()):
    if type(args) is not dict or not set(req) <= set(args) <= set((*req, *optional)):
        raise files.StoreError("invalid")


def uncertain():
    return {"ok": False, "error": "outcome_unknown", "retry": False, "owner_readback_required": True}


class Actions:
    def __init__(self, root, cfg):
        self.session = secrets.token_hex(16)
        self.worker = str(HERE / "index_worker.py")
        self.root = root
        self.service = svc.UserService(cfg["systemctl"], cfg["owner_uid"])
        self.proc = proc.Processes(
            {"sort-unique-lines": (cfg["sort"], "-u"), "count-words": (cfg["wc"], "-w")},
            {"notes-preview": (sys.executable, "-IB", self.worker, str(root), "session", self.session)})
        self.notes = files.Store(root / "notes")
        try:
            self.renders = files.Store(root / "renders")
        except Exception:
            self.notes.close()
            raise

    def close(self):
        try:
            self.proc.close()
        finally:
            self.renders.close()
            self.notes.close()

    def preview(self):
        try:
            raw = json.loads(self.renders.get("session.txt")["text"])
            if (type(raw) is dict and raw.get("session") == self.session and type(raw.get("run_id")) is str
                    and type(raw.get("notes")) is list and len(raw["notes"]) == raw.get("note_count")):
                return {k: raw[k] for k in ("run_id", "notes", "note_count")}
        except (files.StoreError, ValueError, TypeError):
            pass
        return None

    def control(self, app, verb):
        if app == "notes-user-service":
            out = self.service.act(verb)
            if out["outcome"] == "unknown":
                return {**out, **uncertain()}
            return {**out, "ok": out["outcome"] == "ok"}
        prior = self.preview()
        result = self.proc.app("notes-preview", verb)
        if not result["ok"] or result["state"] != "running":
            return result
        deadline = time.monotonic() + 1.2
        first = verb == "start" and not result.get("already_running", False)
        while True:
            obs = self.preview()
            if obs is not None and (not first or prior is None or prior["run_id"] != obs["run_id"]):
                live = self.proc.app("notes-preview", "status")
                if live["ok"] and live["state"] == "running":
                    return {**result, "preview": obs}
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(0.03)
        return {**result, **uncertain()}

    def call(self, name, args):
        action = {"shio_note_put": "write", "shio_note_get": "read", "shio_note_list": "list",
                  "shio_run_task": "run"}.get(name)
        if name == "shio_app_control":
            if type(args) is not dict or args.get("verb") not in VERBS:
                return {"ok": False, "error": "invalid"}
            # Deny unverified unit mutation before either audit or backend.
            if args.get("app") == "notes-user-service" and args["verb"] != "status":
                return {"ok": False, "verb": args["verb"], "unit": svc.UNIT,
                        "outcome": "denied", "observed": None, "changed": False,
                        "reason": "unit_provenance_unverified", "provenance_verified": False,
                        "effect_not_started": True}
            action = "app." + args["verb"]
        if not action:
            return {"ok": False, "error": "invalid"}
        # Irreversible effects may already exist after a crash. A later client
        # must not silently replay them or certify success just by reconnecting.
        try:
            self.notes.audit(action, "pre", "pending")
        except files.StoreError as e:
            return {"ok": False, "error": e.code, "effect_not_started": True}
        try:
            outcome = "ok"
            if name == "shio_note_put":
                validargs(args, ("name", "text"), ("previous_sha256",))
                value = self.notes.put(args["name"], args["text"], args.get("previous_sha256"))
            elif name == "shio_note_get":
                validargs(args, ("name",))
                value = self.notes.get(args["name"])
            elif name == "shio_note_list":
                validargs(args, ())
                value = {"notes": self.notes.index()}
            elif name == "shio_run_task":
                validargs(args, ("name", "sha256", "task"))
                if args["task"] not in TASKS or type(args["sha256"]) is not str or not files.SHA.fullmatch(args["sha256"]):
                    raise files.StoreError("invalid")
                note = self.notes.get(args["name"])
                if note["sha256"] != args["sha256"]:
                    raise files.StoreError("conflict")
                value = self.proc.run(args["task"], note["text"])
            else:
                validargs(args, ("app", "verb"))
                if args["app"] not in APPS:
                    raise files.StoreError("invalid")
                value = self.control(args["app"], args["verb"])
            value = {"ok": True, **value}
            if value.get("owner_readback_required"):
                return value  # preserve unmatched pre, no automatic replay
            if not value["ok"]:
                outcome = value["outcome"] if value.get("outcome") in ("unavailable", "denied") else "error"
        except files.StoreError as e:
            if e.code == "unavailable" and action == "write":
                return uncertain()
            value, outcome = {"ok": False, "error": e.code}, e.code
        except (RuntimeError, OSError, ValueError, TypeError):
            return uncertain()
        try:
            self.notes.audit(action, "post", outcome)
        except files.StoreError:
            return uncertain()
        return value
