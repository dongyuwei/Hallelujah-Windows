import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
PYTHON_DIR = REPO_ROOT / "python"
for _p in (str(PYTHON_DIR), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hallelujah_keys import (  # noqa: E402
    VK_ESCAPE,
    VK_NEXT,
    VK_PRIOR,
    VK_RETURN,
    VK_SPACE,
    build_key_msg,
)

MSG_PREFIX = "PIME_MSG|"


class HallelujahIPCProcessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home_dir = Path(self.tmp.name)
        self.sub_file = self.home_dir / "hallelujah.json"

        self.seq = 0
        self.lines = queue.Queue()
        self.noise_lines = []
        self.stderr_lines = []

        self._start_server()
        self.addCleanup(self._stop_server)

    def _start_server(self):
        env = dict(os.environ)
        env.update(
            {
                "USERPROFILE": str(self.home_dir),
                "userprofile": str(self.home_dir),
                "LOCALAPPDATA": str(self.home_dir),
                "HOME": str(self.home_dir),
                "PYTHONIOENCODING": "utf-8:ignore",
            }
        )
        ime_json = json.loads(
            (
                PYTHON_DIR
                / "input_methods"
                / "hallelujah"
                / "ime.json"
            ).read_text(encoding="utf-8")
        )
        self.guid = ime_json["guid"].lower()

        self.proc = subprocess.Popen(
            [sys.executable, str(PYTHON_DIR / "server.py")],
            cwd=str(PYTHON_DIR),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        for stream, target in (
            (self.proc.stdout, self._read_stdout),
            (self.proc.stderr, self._read_stderr),
        ):
            thread = threading.Thread(target=target, args=(stream,), daemon=True)
            thread.start()

    def _read_stderr(self, stream):
        for line in stream:
            self.stderr_lines.append(line.rstrip("\r\n"))

    def _read_stdout(self, stream):
        for line in stream:
            line = line.rstrip("\r\n")
            if line.startswith(MSG_PREFIX):
                self.lines.put(line)
            else:
                self.noise_lines.append(line)

    def _stop_server(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
                self.fail(
                    "server.py did not exit on stdin EOF.\n"
                    + self._server_diagnostics()
                )
        for stream in (self.proc.stdout, self.proc.stderr):
            if stream and not stream.closed:
                stream.close()

    def _server_diagnostics(self):
        return (
            f"returncode={self.proc.poll()}\n"
            f"noise stdout={self.noise_lines[-20:]}\n"
            f"stderr={self.stderr_lines[-30:]}"
        )

    def raw_request(self, client_id, msg, expect_reply=True):
        self.seq += 1
        msg = {**msg, "seqNum": self.seq}
        payload = f"{client_id}|{json.dumps(msg)}\n"
        self.proc.stdin.write(payload)
        self.proc.stdin.flush()
        if not expect_reply:
            return None

        import time

        deadline = time.monotonic() + 20
        while True:
            try:
                line = self.lines.get(timeout=0.2)
            except queue.Empty:
                if time.monotonic() >= deadline or self.proc.poll() is not None:
                    self.fail(
                        f"Timed out waiting for reply to {msg}\n"
                        + self._server_diagnostics()
                    )
                continue
            prefix = f"{MSG_PREFIX}{client_id}|"
            if line.startswith(prefix):
                reply = json.loads(line[len(prefix):])
                self.assertEqual(reply.get("seqNum"), msg["seqNum"], self._server_diagnostics())
                self.assertTrue(reply.get("success"), f"{reply}\n{self._server_diagnostics()}")
                return reply

    def init_client(self, client_id):
        reply = self.raw_request(
            client_id,
            {
                "method": "init",
                "id": self.guid,
                "isWindows8Above": True,
                "isMetroApp": False,
                "isUiLess": False,
                "isConsole": False,
            },
        )
        self.raw_request(
            client_id, {"method": "onActivate", "isKeyboardOpen": True}
        )
        return reply

    def key_down(self, client_id, key_code, char_code=None, **kwargs):
        msg = build_key_msg(key_code, char_code=char_code, **kwargs)
        filt = self.raw_request(client_id, {**msg, "method": "filterKeyDown"})
        if filt.get("return"):
            return self.raw_request(client_id, {**msg, "method": "onKeyDown"})
        return filt

    def type_text(self, client_id, text):
        last = {}
        for ch in text:
            last = self.key_down(client_id, ord(ch.upper()), char_code=ord(ch))
        return last

    def assert_clean_protocol(self):
        bad = [
            line
            for line in self.noise_lines
            if line.startswith("ERROR:") or "Traceback" in line
        ]
        self.assertEqual(bad, [], self._server_diagnostics())

    def test_two_clients_share_engine_after_deactivate(self):
        client_a = "client-a"
        client_b = "client-b"
        self.init_client(client_a)

        typed = self.type_text(client_a, "hel")
        self.assertEqual(typed["compositionString"], "hel")
        self.assertTrue(typed["showCandidates"])

        page1 = self.key_down(client_a, VK_NEXT)
        self.assertTrue(page1.get("return"))
        self.assertLessEqual(len(page1["candidateList"]), 9)
        self.assertNotEqual(page1["candidateList"], typed["candidateList"])
        page0 = self.key_down(client_a, VK_PRIOR)
        self.assertEqual(page0["candidateList"], typed["candidateList"])

        for ch in ("V", "C"):
            ctrl_reply = self.key_down(
                client_a, ord(ch), char_code=ord(ch.lower()), ctrl=True
            )
            self.assertFalse(ctrl_reply.get("return", False))

        esc = self.key_down(client_a, VK_ESCAPE)
        self.assertEqual(esc["compositionString"], "")
        self.assertFalse(esc["showCandidates"])
        self.assertNotIn("commitString", esc)

        self.raw_request(client_a, {"method": "onDeactivate"})

        self.init_client(client_b)
        typed_b = self.type_text(client_b, "hel")
        self.assertEqual(typed_b["compositionString"], "hel")
        self.assertGreater(len(typed_b["candidateList"]), 1)
        enter_b = self.key_down(client_b, VK_RETURN)
        self.assertTrue(enter_b["commitString"])
        self.assertEqual(enter_b["compositionString"], "")

        fuzzy = self.type_text(client_b, "kerrage")
        words_on_page0 = {d.split(" ", 1)[0] for d in fuzzy["candidateList"]}
        self.assertIn("courage", words_on_page0)

        self.assert_clean_protocol()

    def test_text_expander_hot_reload_and_commit_rules(self):
        self.sub_file.write_text(
            json.dumps({"yem": "you expand me"}), encoding="utf-8"
        )
        client = "client-expander"
        self.init_client(client)

        typed = self.type_text(client, "yem")
        self.assertEqual(typed["candidateList"][0], "you expand me")
        space_reply = self.key_down(client, VK_SPACE)
        self.assertEqual(space_reply["commitString"], "you expand me ")
        self.assertEqual(space_reply["compositionString"], "")

        self.sub_file.write_text(
            json.dumps(
                {
                    "yem": "you expand me now",
                    "todo": ["fix [bug] now", "fix issue"],
                }
            ),
            encoding="utf-8",
        )
        mtime = self.sub_file.stat().st_mtime_ns
        os.utime(self.sub_file, ns=(mtime + 1_000_000, mtime + 1_000_000))

        typed2 = self.type_text(client, "yem")
        self.assertEqual(typed2["candidateList"][0], "you expand me now")
        num_reply = self.key_down(client, ord("1"), char_code=ord("1"))
        self.assertEqual(num_reply["commitString"], "you expand me now ")

        self.type_text(client, "todo")
        first = self.key_down(client, VK_RETURN)
        self.assertEqual(first["commitString"], "fix [bug] now")

        self.type_text(client, "todo")
        second = self.key_down(client, ord("2"), char_code=ord("2"))
        self.assertEqual(second["commitString"], "fix issue ")

        self.assert_clean_protocol()
        self.assertEqual(list(self.home_dir.rglob("*.sqlite3")), [])


if __name__ == "__main__":
    unittest.main()
