"""Local stdio MCP for explicitly enabled ShioOS actions plus the original observers."""
import contextlib
import importlib.util
import json
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("shio_runtime", HERE / "runtime.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)


class Server:
    def __init__(self, observer, actions, scoped=None):
        self.o = observer
        self.original = observer.Server(observer.readiness_helper())
        self.actions = actions
        self.scoped = scoped
        self.names = rt.NAMES | (scoped.names if scoped is not None else set())

    def handle(self, req):
        p = req.get("params", {}) if type(req) is dict else None
        is_action = (type(req) is dict and req.get("method") == "tools/call" and type(p) is dict
                     and type(p.get("name")) is str and p["name"] in self.names)
        if is_action:
            # Reuse original session/notification/ID gates before an action can run.
            gate = self.original.handle({**req, "method": "tools/list", "params": {}})
            if gate is None or "error" in gate:
                return gate
            if set(p) - {"name", "arguments", "_meta"} or not isinstance(p.get("arguments", {}), dict):
                return self.o.fail(req["id"], -32602, "Invalid params")
            target = self.scoped if self.scoped is not None and p["name"] in self.scoped.names else self.actions
            result = target.call(p["name"], p.get("arguments", {}))
            return {"jsonrpc": "2.0", "id": req["id"], "result": {
                "structuredContent": result, "isError": not result["ok"],
                "content": [{"type": "text", "text": self.o.dump(result)}]}}
        result = self.original.handle(req)
        if result is not None and "result" in result:
            if req["method"] == "initialize":
                result["result"].update(serverInfo={"name": "shioctl-actions", "version": "0.2.0"},
                    instructions="Local observers plus explicitly enabled workspace actions; tool booleans and readbacks distinguish attempted actions from verified effects.")
            elif req["method"] == "tools/list":
                result["result"]["tools"].extend(rt.DEFS)
                if self.scoped is not None:
                    result["result"]["tools"].extend(self.scoped.definition)
        return result


def serve(observer, server):
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    while True:
        raw = inp.readline(observer.MAX_FRAME + 1)
        if not raw:
            return
        if len(raw) > observer.MAX_FRAME:
            while raw and not raw.endswith(b"\n"):
                raw = inp.readline(observer.MAX_FRAME + 1)
            reply = observer.fail(None, -32700, "Message too large")
        else:
            try:
                observer.bounded_depth(raw)
                obj = json.loads(raw.decode("utf-8"), object_pairs_hook=observer.distinct,
                                 parse_constant=observer.reject_constant)
                reply = server.handle(obj)
            except (ValueError, UnicodeError, RecursionError):
                reply = observer.fail(None, -32700, "Parse error")
        if reply is not None:
            out.write((observer.dump(reply) + "\n").encode("ascii"))
            out.flush()


def main(args):
    workspace_requested = (len(args) in (3, 4) and args[0] == "mcp-workspace"
                           and args[2] in ("read", "create") and (len(args) == 3 or args[3] == "--watch"))
    if not (workspace_requested or args in (["mcp"], ["audit-status"], ["worker-user"]) or
            len(args) == 2 and args[0] in ("inspect", "acknowledge-reviewed")):
        print(json.dumps({"ok": False, "error": "usage"}))
        return 2
    cfg = rt.settings()
    root = rt.path_api.private_root(cfg["owner_uid"])
    if args == ["worker-user"]:
        worker = rt.load("worker", HERE / "index_worker.py")
        return worker.run(root, "service", secrets.token_hex(16))
    with rt.path_api.exclusive(root):
        if args == ["mcp"] or workspace_requested:
            observer = rt.load("observer", cfg["observer"])
            with contextlib.ExitStack() as stack:
                actions = stack.enter_context(contextlib.closing(rt.Actions(root, cfg)))
                scoped = None
                if workspace_requested:
                    os.umask(0o077)
                    ext = rt.load("workspace_mcp", HERE / "workspace_mcp.py")
                    try:
                        scoped = stack.enter_context(contextlib.closing(ext.Adapter(rt, actions, cfg, args[1], args[2], len(args) == 4)))
                    except ext.ws.Issue as exc:
                        raise rt.path_api.Boundary(exc.code) from None
                serve(observer, Server(observer, actions, scoped))
            return 0
        with rt.files.Store(root / "notes") as notes:
            if args == ["audit-status"]:
                result = {"pending": notes.audit_pending()}
            elif args[0] == "inspect":
                result = notes.get(args[1])
            else:
                result = notes.acknowledge_pending(args[1])
        print(json.dumps({"ok": True, **result}, ensure_ascii=True))
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:
        sys.exit(0)
    except (rt.path_api.Boundary, rt.files.StoreError, OSError, ValueError, KeyError, RuntimeError) as exc:
        # Safe fixed error categories only. Stdout remains purely MCP in server mode.
        code = getattr(exc, "code", None)
        if isinstance(exc, rt.path_api.Boundary):
            code = str(exc)
        print(json.dumps({"ok": False, "error": code or "local_action_unavailable"}),
              file=sys.stderr if sys.argv[1:2] in (["mcp"], ["mcp-workspace"]) else sys.stdout)
        sys.exit(3)
