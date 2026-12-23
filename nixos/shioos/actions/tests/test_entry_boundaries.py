"""CLI/identity filesystem negative cases, all without touching an actual service."""
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from stage import stage


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def runcli(self, exe, state, *args):
        return subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=3, env={**os.environ, "XDG_STATE_HOME": str(state)})

    def test_wrong_configured_uid_and_zero_refused_before_state(self):
        for n, uid in enumerate((0, os.getuid()+1)):
            exe = stage(self.base / ("stage"+str(n)), uid)
            target = self.base / ("state"+str(n))
            reply = self.runcli(exe, target, "mcp")
            self.assertNotEqual(reply.returncode, 0)
            self.assertEqual(reply.stdout, b"")
            self.assertFalse(target.exists())

    def test_bad_state_locations(self):
        exe = stage(self.base / "stage", os.getuid())
        real = self.base / "real"
        real.mkdir(mode=0o700)
        link = self.base / "link"
        link.symlink_to(real, target_is_directory=True)
        self.assertNotEqual(self.runcli(exe, link, "mcp").returncode, 0)
        self.assertFalse((real / "shio-actions").exists())
        self.assertNotEqual(self.runcli(exe, "relative", "mcp").returncode, 0)
        real.chmod(0o777)
        self.assertNotEqual(self.runcli(exe, real, "mcp").returncode, 0)
        self.assertFalse((real / "shio-actions").exists())

    def test_two_sessions_duplicate_denied_while_first_remains_usable(self):
        exe = stage(self.base / "stage", os.getuid())
        target = self.base / "state"
        target.mkdir(mode=0o700)
        env = {**os.environ, "XDG_STATE_HOME": str(target)}
        p = subprocess.Popen([exe, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=env)
        try:
            p.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'); p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline())["result"], {})
            second = self.runcli(exe, target, "mcp")
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(json.loads(second.stderr)["error"], "session_in_use")
            p.stdin.write(b'{"jsonrpc":"2.0","id":2,"method":"ping"}\n'); p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline())["result"], {})
        finally:
            p.stdin.close(); p.wait(timeout=2); p.stdout.close()
        self.assertEqual(self.runcli(exe, target, "audit-status").returncode, 0)
        self.assertEqual(stat.S_IMODE((target/"shio-actions/.session-lock").stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main(verbosity=2)
