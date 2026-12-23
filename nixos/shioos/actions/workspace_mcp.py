# SPDX-License-Identifier: MIT
"""M21 typed MCP tools only for an owner-authorized project directory."""
import json
import re
import sys
import time

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("shio_work_scope", Path(__file__).with_name("workspace.py"))
ws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ws)

PATH = {"type": "string", "maxLength": 256}
TEXT = {"type": "string", "maxLength": ws.MAX_BYTES}
HASH = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
TASKS = ("sort-unique-lines", "count-text", "format-json", "search-literal", "copy-text")
VERBS = ("start", "status", "stop")


def spec_tool(name, desc, props, required, read):
    return {"name": name, "description": desc, "inputSchema": {
        "type": "object", "properties": props, "required": list(required), "additionalProperties": False},
        "annotations": {"readOnlyHint": read, "idempotentHint": read, "destructiveHint": False, "openWorldHint": False}}


BASE = [
    spec_tool("shio_workspace_info", "Read the owner's local workspace grant, caps and remaining quotas.", {}, (), True),
    spec_tool("shio_workspace_list", "List one granted project directory; use an empty path for the project root.",
              {"path": PATH}, ("path",), True),
    spec_tool("shio_workspace_read", "Read one small UTF-8 project file and its exact revision.", {"path": PATH}, ("path",), True),
]
CREATE = [
    spec_tool("shio_workspace_mkdir", "Create one new directory in the owner-authorized project, never replace.",
              {"path": PATH}, ("path",), False),
    spec_tool("shio_workspace_create", "Create a new text/data file by an atomic no-replace commit, then read it back.",
              {"path": PATH, "text": TEXT}, ("path", "text"), False),
]
WATCH = spec_tool("shio_workspace_watch", "Start, check or stop the configured project's metadata watcher, only for this session.",
                  {"verb": {"type": "string", "enum": list(VERBS)}}, ("verb",), False)


def taskdef(allow_create):
    more = {"output_path": PATH} if allow_create else {}
    return spec_tool("shio_workspace_task", "Run a fixed text operation on the exact revision. GNU sort/wc run real bounded processes; JSON, search and copy never interpret code.",
                     {"task": {"type": "string", "enum": list(TASKS)}, "path": PATH, "sha256": HASH,
                      "query": {"type": "string", "maxLength": 100}, **more},
                     ("task", "path", "sha256"), not allow_create)


ACTIONS = {"shio_workspace_info": "workspace.info", "shio_workspace_list": "workspace.list",
           "shio_workspace_read": "workspace.read", "shio_workspace_mkdir": "workspace.mkdir",
           "shio_workspace_create": "workspace.create", "shio_workspace_task": "workspace.task"}
REASONS = {"denied", "error", "conflict", "invalid", "quota", "unavailable"}


def distinct(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError
        values[key] = value
    return values


def reject_constant(_):
    raise ValueError


class Adapter:
    def __init__(self, rt, existing, cfg, path, mode, allow_watch):
        self.rt, self.existing = rt, existing
        self.workspace = ws.Workspace(path, mode, existing.root, cfg["owner_uid"], allow_watch)
        self.creates = mode == "create"
        self.definition = [*BASE, taskdef(self.creates), *(CREATE if self.creates else []), *([WATCH] if allow_watch else [])]
        self.names = {s["name"] for s in self.definition}
        recipes = {"sort-unique-lines": (cfg["sort"], "-u"),
                   "count-text": (cfg["wc"], "-l", "-w", "-c")}
        self.watch_before = self.watch_run = None
        app = str(Path(__file__).with_name("workspace_worker.py"))
        dev, ino = ws.identity(self.workspace.st)
        apps = {"workspace-watch": (sys.executable, "-IB", app, str(existing.root), path,
                                    existing.session, str(dev), str(ino))} if allow_watch else {}
        try:
            self.proc = rt.proc.Processes(recipes, apps)
        except BaseException:
            self.workspace.close()
            raise

    def close(self):
        try:
            self.proc.close()
        finally:
            self.workspace.close()

    def peek(self):
        try:
            v = json.loads(self.existing.renders.get("workspace.txt")["text"])
            if (type(v) is dict and v.get("session") == self.existing.session
                    and type(v.get("run_id")) is str and re.fullmatch(r"[0-9a-f]{24}", v["run_id"])):
                return v
        except (self.rt.files.StoreError, ValueError):
            pass
        return None

    def watch(self, verb):
        self.workspace.check_live()
        before = self.peek() if verb == "start" else None
        r = self.proc.app("workspace-watch", verb)
        if not r["ok"] or r["state"] != "running":
            self.watch_run = None
            return r
        if verb == "start" and not r["already_running"]:
            self.watch_before = before["run_id"] if before else None
            self.watch_run = None
        until = time.monotonic() + 0.85
        while True:
            try:
                value = self.peek()
                if (value is not None and value["run_id"] != self.watch_before
                        and (self.watch_run is None or self.watch_run == value["run_id"])):
                    # Don't report a stale observation from a stopped run.
                    if self.proc.app("workspace-watch", "status")["state"] != "running":
                        return {"ok": False, "state": "stopped", "error": "unavailable"}
                    self.watch_run = value["run_id"]
                    return {**r, "ready": True, "snapshot": {k: value[k] for k in
                        ("run_id", "files_observed", "directories_observed", "metadata_revision", "complete")}}
            except (self.rt.files.StoreError, ValueError, KeyError):
                pass
            if time.monotonic() >= until:
                return {**r, "ready": False}
            time.sleep(0.04)

    def task(self, a):
        self.rt.validargs(a, ("task", "path", "sha256"), ("query", "output_path"))
        task = a["task"]
        ws.require(type(task) is str and task in TASKS
                   and type(a["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", a["sha256"]), "invalid")
        if "output_path" in a:
            ws.require(self.creates)
            ws.text_file(ws.relative(a["output_path"]))
        if task == "search-literal":
            q = a.get("query")
            ws.require(type(q) is str and 1 <= len(q) <= 100 and not any(x in q for x in ("\n", "\r", "\0")), "invalid")
        else:
            ws.require("query" not in a, "invalid")
        source = self.workspace.read(a["path"])
        ws.require(a["sha256"] == source["sha256"], "conflict")
        text = source["text"]
        result = {"source_sha256": source["sha256"], "task": task}
        if task in ("sort-unique-lines", "count-text"):
            proc = self.proc.run(task, text)
            result.update(proc)
            if not proc["ok"]:
                return result
            if task == "count-text":
                fields = proc["stdout"].split()
                ws.require(len(fields) == 3 and all(x.isascii() and x.isdecimal() for x in fields), "error")
                result["counts"] = dict(zip(("newline_count", "word_count", "bytes"), map(int, fields)))
            output = proc["stdout"]
        elif task == "format-json":
            try:
                parsed = json.loads(text, object_pairs_hook=distinct, parse_constant=reject_constant)
                output = json.dumps(parsed, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
            except (ValueError, RecursionError):
                raise ws.Issue("invalid") from None
            ws.bytes_text(output)
            result.update({"stdout": output, "backend": "json", "state": "completed"})
        elif task == "search-literal":
            matches = []
            complete = True
            for number, line in enumerate(text.splitlines(), 1):
                if q in line:
                    if len(matches) == 24:
                        complete = False
                        break
                    matches.append({"line": number, "text": line[:180], "truncated": len(line) > 180})
            output = "\n".join(f"{m['line']}:{m['text']}" for m in matches)
            output += "\n" if matches else ""
            result.update({"matches": matches, "complete": complete, "backend": "literal", "state": "completed"})
        else:
            output = text
            result.update({"stdout": output, "backend": "copy", "state": "completed"})
        if "output_path" in a:
            result["output"] = self.workspace.create(a["output_path"], output)
        return result

    def call(self, name, a):
        if name not in self.names:
            return {"ok": False, "error": "invalid", "effect_not_started": True}
        action = ACTIONS.get(name)
        if name == "shio_workspace_watch":
            if type(a) is not dict or set(a) != {"verb"} or a["verb"] not in VERBS:
                return {"ok": False, "error": "invalid", "effect_not_started": True}
            action = "workspace.watch." + a["verb"]
        try:
            self.existing.notes.audit(action, "pre", "pending")
        except self.rt.files.StoreError as exc:
            return {"ok": False, "error": exc.code, "effect_not_started": True}
        outcome = "ok"
        try:
            if name == "shio_workspace_info":
                self.rt.validargs(a, ())
                result = self.workspace.info()
            elif name == "shio_workspace_list":
                self.rt.validargs(a, ("path",))
                result = self.workspace.listing(a["path"])
            elif name == "shio_workspace_read":
                self.rt.validargs(a, ("path",))
                result = self.workspace.read(a["path"])
            elif name == "shio_workspace_mkdir":
                self.rt.validargs(a, ("path",))
                result = self.workspace.mkdir(a["path"])
            elif name == "shio_workspace_create":
                self.rt.validargs(a, ("path", "text"))
                result = self.workspace.create(a["path"], a["text"])
            elif name == "shio_workspace_watch":
                result = self.watch(a["verb"])
            else:
                result = self.task(a)
            result = {"ok": True, **result}
            if not result["ok"]:
                outcome = "error"
        except (ws.Issue, self.rt.files.StoreError) as exc:
            if exc.code == "outcome_unknown":
                return self.rt.uncertain()
            outcome = exc.code if exc.code in REASONS else "error"
            result = {"ok": False, "error": outcome}
        except (OSError, RuntimeError):
            return self.rt.uncertain()
        try:
            self.existing.notes.audit(action, "post", outcome)
        except self.rt.files.StoreError:
            return self.rt.uncertain()
        return result
