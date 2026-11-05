import json
import subprocess
import time

from tools.gamectl.lib.common import GamectlError, read_json
from tests.support import Harness


class ControllerTests(Harness):
    def test_partial_result_preserves_executed_input(self):
        self.observe()
        (self.root / "screenshot-fails").touch()
        result = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
        self.assertEqual(result["command_status"], "error")
        self.assertEqual(result["action_status"], "succeeded")
        self.assertEqual(result["verification_status"], "unverified")
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], result["action_id"])
        with self.assertRaisesRegex(GamectlError, "未核实"):
            self.controller.action(self.sid, "tap", {"x": 1, "y": 1})

    def test_recovery_requires_fresh_observation_and_pending_verification(self):
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
        self.sessions.stop(self.sid)
        self.sid = self.sessions.start("test", "fake:1")["session_id"]
        with self.assertRaises(GamectlError):
            self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        observation = self.controller.observe(self.sid)
        self.annotate(observation, action=action)
        self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        next_action = self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, observe=True)
        self.assertEqual(next_action["action_status"], "succeeded")

    def test_three_semantic_failures_require_replanning(self):
        self.observe()
        for _ in range(3):
            action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
            self.annotate(action, action=action, result="failure")
        with self.assertRaisesRegex(GamectlError, "连续失败"):
            self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
        self.annotate(self.controller.observe(self.sid), strategy_update="重新观察后调整目标位置")
        self.assertEqual(self.controller.action(self.sid, "tap", {"x": 2, "y": 2})["action_status"], "succeeded")

    def test_stop_interrupts_adb_and_preserves_unknown(self):
        self.observe()
        (self.root / "slow-input").touch()
        process = subprocess.Popen(self.cli_args("tap", "--x", "1", "--y", "1"), stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        until = time.monotonic() + 3
        calls = self.root / "adb-calls.jsonl"
        while time.monotonic() < until:
            if any(json.loads(row)[:3] == ["shell", "input", "tap"] for row in calls.read_text().splitlines()):
                break
            time.sleep(0.01)
        self.sessions.stop(self.sid)
        output, _ = process.communicate(timeout=2)
        result = json.loads(output)
        self.assertEqual(result["action_status"], "unknown")
        self.assertEqual(result["error"]["code"], "STOPPED")

    def test_success_breaks_consecutive_failure_sequence(self):
        self.observe()
        for _ in range(2):
            action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
            self.annotate(action, action=action, result="failure")
        success = self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, observe=True)
        self.annotate(success, action=success)
        failure = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
        self.annotate(failure, action=failure, result="failure")
        self.assertEqual(list(self.sessions.load(self.sid)["failure_streak"].values()), [1])

    def test_coordinate_bounds_and_actual_image_required(self):
        obs = self.controller.observe(self.sid)
        with self.assertRaisesRegex(GamectlError, "看图"):
            self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
        self.annotate(obs)
        with self.assertRaisesRegex(GamectlError, "超出"):
            self.controller.action(self.sid, "tap", {"x": 16, "y": 1})
        self.assertEqual(read_json(self.sessions.trace_dir(self.state) / f"{obs['observation_id']}.json")["width"], 16)

    def test_one_hundred_fixture_operations_keep_trace_results_separate(self):
        self.observe()
        for _ in range(100):
            action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
            # This measures control only; fixture verification is not real gameplay evidence.
            self.annotate(self.controller.observe(self.sid), action=action)
        actions = list(self.sessions.trace_dir(self.state).glob("action-*.json"))
        self.assertEqual(len(actions), 100)
        self.assertTrue(all(read_json(path)["action_status"] == "succeeded" for path in actions))

    def test_disconnect_is_error_not_success(self):
        self.observe()
        (self.root / "disconnect").touch()
        code, result = self.cli("observe")
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "ADB_FAILED")
