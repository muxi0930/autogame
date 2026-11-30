import json
import subprocess
import sys
import time

from tools.gamectl.lib.common import GamectlError, file_lock, read_events
from tools.gamectl.lib.runner import supervise
from tests.support import Harness


class SessionTests(Harness):
    def test_device_ownership_persists_across_cli_processes(self):
        with self.assertRaisesRegex(GamectlError, "独占"):
            self.sessions.start("test", "fake:1")
        first = self.cli("session", "status")[1]
        second = self.cli("session", "status")[1]
        self.assertEqual(first["deadline_epoch"], second["deadline_epoch"])
        self.assertEqual(first["session_id"], second["session_id"])

    def test_stopped_session_cannot_steal_control_back(self):
        self.sessions.stop(self.sid)
        newer = self.sessions.start("test", "fake:1")
        with self.assertRaises(GamectlError):
            self.controller.observe(self.sid)
        self.assertNotEqual(newer["session_id"], self.sid)

    def test_stop_bypasses_busy_device_lock(self):
        with file_lock(self.sessions.device_lock("fake:1")):
            code, result = self.cli("session", "stop")
            self.assertEqual(code, 0)
            self.assertTrue(result["stop_requested"])
        with self.assertRaisesRegex(GamectlError, "停止"):
            self.controller.observe(self.sid)

    def test_wait_budget_cannot_reset_by_new_process(self):
        state = self.sessions.load(self.sid)
        state["limits"]["wait_threshold_seconds"] = 0.1
        self.sessions.save(state)
        self.assertEqual(self.cli("wait", "--duration-ms", "60", "--condition", "energy")[0], 0)
        code, result = self.cli("wait", "--duration-ms", "60", "--condition", "energy")
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "WAIT_LIMIT")
        self.assertEqual(self.sessions.load(self.sid)["failure_streak"], {})

    def test_expired_session_rejects_input_before_adb(self):
        self.expire()
        code, result = self.cli("tap", "--x", "1", "--y", "1", "--coordinate-space", "native")
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "DEADLINE")
        self.assertFalse((self.root / "adb-calls.jsonl").exists())

    def test_stop_interrupts_active_wait(self):
        process = subprocess.Popen(self.cli_args("wait", "--duration-ms", "5000", "--condition", "timer"),
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        until = time.monotonic() + 2
        while not self.sessions.load(self.sid)["wait_totals"] and time.monotonic() < until:
            time.sleep(0.01)
        self.sessions.stop(self.sid)
        output, _ = process.communicate(timeout=2)
        self.assertEqual(json.loads(output)["error"]["code"], "STOPPED")

    def test_supervisor_cancels_agent_without_tool_boundary(self):
        state = self.sessions.load(self.sid)
        state["deadline_epoch"] = time.time() + 0.2
        self.sessions.save(state)
        result = supervise(self.sessions, state, [sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertEqual(result["reason"], "deadline")
        self.assertLess(result["elapsed_seconds"], 2)
        self.assertNotEqual(result["agent_returncode"], 0)
        self.assertTrue(self.sessions.stop_path(self.sid).exists())

    def test_invalid_limits_and_truncated_last_trace(self):
        self.sessions.stop(self.sid)
        for limits in ({"segment_timeout_seconds": float("nan")}, {"wait_threshold_seconds": -1},
                       {"same_action_failure_threshold": 1.5}, {"unknown": 1}):
            with self.subTest(limits=limits), self.assertRaises(GamectlError):
                self.sessions.start("test", "fake:1", limits=limits)
        path = self.root / "events.jsonl"
        path.write_text('{"event":"durable"}\n{"event":')
        self.assertEqual(read_events(path), [{"event": "durable"}])

    def test_run_deadline_has_consistent_json_and_exit_code(self):
        self.sessions.stop(self.sid)
        agent = self.root / "fake-codex"
        agent.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n")
        agent.chmod(0o755)
        limits = self.root / "limits.json"
        limits.write_text('{"segment_timeout_seconds":0.2}')
        code, result = self.cli("run", "--game", "test", "--device", "fake:1", "--goal", "deadline check",
                                "--limits-file", limits.name, "--codex", str(agent))
        self.assertEqual(code, 1)
        self.assertEqual(result["command_status"], "error")
        self.assertEqual(result["error"]["code"], "DEADLINE")
