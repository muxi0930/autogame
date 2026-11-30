import json
import os
import shutil
import subprocess
import time
from unittest.mock import patch

from tools.gamectl.lib.common import GamectlError, file_lock, read_events
from tests.support import Harness, ROOT


class StepTests(Harness):
    def test_standalone_wait_defaults_to_500ms(self):
        code, result = self.cli("wait", "--condition", "fixture")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["waited_ms"], 500)

    def annotation(self, observation, action=None, result="success"):
        data = {"observation_id": observation["observation_id"], "annotation": {
            "image_viewed": True, "state": {"current_screen": "fixture"}, "condition_key": "fixture"}}
        if action:
            data["annotation"]["verification"] = {
                "action_id": action["action_id"], "result": result, "reason": "fixture evidence"}
        return data

    def tap(self, **extra):
        return {"action": {"kind": "tap", "parameters": {"x": 1, "y": 1},
                           "coordinate_space": "native"}, **extra}

    def calls(self):
        path = self.root / "adb-calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_cli_step_verifies_then_acts_waits_and_captures_once(self):
        first = self.controller.observe(self.sid)
        code, action = self.cli("step", "--input-json", json.dumps({**self.annotation(first), **self.tap()}))
        self.assertEqual(code, 0, action)
        self.assertEqual(action["waited_ms"], 500)
        self.assertFalse(action["reused_observation"])
        next_action = self.controller.step(self.sid, {**self.annotation(action, action), **self.tap()})
        state = self.sessions.load(self.sid)
        self.assertEqual(state["pending_action_id"], next_action["action_id"])
        self.assertEqual(state["wait_totals"]["fixture"], 1)
        events = read_events(self.sessions.trace_dir(state) / "events.jsonl")
        kinds = [e["event"] for e in events]
        self.assertLess(kinds.index("verification"), len(kinds) - 1 - kinds[::-1].index("action_started"))
        self.assertEqual(sum(c[:2] == ["exec-out", "screencap"] for c in self.calls()), 3)

    def test_reuse_needs_no_adb_and_refresh_requires_explicit_request(self):
        first = self.controller.step(self.sid, {})
        count = len(self.calls())
        cached = self.controller.step(self.sid, {})
        self.assertEqual(cached["observation_id"], first["observation_id"])
        self.assertTrue(cached["reused_observation"])
        self.assertEqual(len(self.calls()), count)
        refreshed = self.controller.step(self.sid, {"refresh": True})
        self.assertNotEqual(refreshed["observation_id"], first["observation_id"])
        self.assertEqual(refreshed["waited_ms"], 500)

    def test_unknown_or_unviewed_evidence_prevents_next_input(self):
        first = self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        before = len(self.calls())
        for data in ({**self.annotation(action, action, "unknown"), **self.tap()},
                     {**self.annotation(action, action), **self.tap(),
                      "annotation": {"image_viewed": False}}):
            with self.assertRaises(GamectlError):
                self.controller.step(self.sid, data)
        self.assertEqual(len(self.calls()), before)
        with self.assertRaises(GamectlError) as caught:
            self.controller.step(self.sid, {**self.annotation(first), **self.tap()})
        self.assertEqual(caught.exception.code, "STALE_OBSERVATION")

    def test_longer_wait_requires_reason_and_wait_budget_remains_enforced(self):
        self.observe()
        for data in (self.tap(wait_ms=3000), self.tap(wait_ms=0), self.tap(wait_ms=True)):
            with self.assertRaises(GamectlError):
                self.controller.step(self.sid, data)
        self.assertFalse(any(c[:2] == ["shell", "input"] for c in self.calls()))
        state = self.sessions.load(self.sid)
        state["limits"]["wait_threshold_seconds"] = 0.1
        self.sessions.save(state)
        result = self.controller.step(self.sid, self.tap(wait_ms=3000, wait_reason="visible loading"))
        self.assertEqual(result["error"]["code"], "WAIT_LIMIT")
        self.assertEqual(result["action_status"], "succeeded")
        self.assertNotIn("screenshot_path", result)
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], result["action_id"])

    def test_screenshot_failure_keeps_executed_action_pending(self):
        self.observe()
        (self.root / "screenshot-fails").touch()
        result = self.controller.step(self.sid, self.tap())
        self.assertEqual(result["action_status"], "succeeded")
        self.assertEqual(result["command_status"], "error")
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], result["action_id"])

    def test_expiry_allows_finalization_and_reuse_but_not_new_work(self):
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.expire()
        result = self.controller.step(self.sid, self.annotation(action, action))
        self.assertTrue(result["reused_observation"])
        self.assertIsNone(result["pending_action_id"])
        for data in (self.tap(), {"refresh": True}):
            with self.assertRaises(GamectlError) as caught:
                self.controller.step(self.sid, data)
            self.assertEqual(caught.exception.code, "DEADLINE")

    def test_step_keeps_device_lock_during_wait(self):
        self.observe()
        def inspect_lock(*args):
            with self.assertRaises(GamectlError) as caught:
                with file_lock(self.sessions.device_lock("fake:1")):
                    pass
            self.assertEqual(caught.exception.code, "BUSY")
            return {"waited_ms": 500}
        with patch.object(self.controller, "_wait", side_effect=inspect_lock):
            self.controller.step(self.sid, self.tap())

    def test_stop_during_settle_preserves_executed_input(self):
        self.observe()
        process = subprocess.Popen(self.cli_args("step", "--input-json", json.dumps(self.tap())),
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        deadline = time.monotonic() + 3
        path = self.sessions.trace_dir(self.state) / "events.jsonl"
        while time.monotonic() < deadline:
            if any(e["event"] == "wait_started" for e in read_events(path)):
                break
            time.sleep(0.01)
        else:
            self.fail("step did not enter settling wait")
        self.sessions.stop(self.sid)
        output, _ = process.communicate(timeout=2)
        result = json.loads(output)
        self.assertEqual(result["error"]["code"], "STOPPED")
        self.assertEqual(result["action_status"], "succeeded")
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], result["action_id"])

    def test_image_client_returns_result_and_image_in_one_invocation(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js unavailable")
        script = '''
import {createGameClient} from MODULE;
let input = JSON.parse(process.argv[1]);
let client = createGameClient(input);
let images = [], reports = [];
let output = {write: r => reports.push(r), emitImage: async i => images.push(i)};
let first = await client.step({}, output);
let result = await client.step({}, output);
console.log(JSON.stringify({first, result, reports: reports.length,
  images: images.map(i => ({mimeType: i.mimeType, bytes: [...i.bytes.slice(0, 2)]}))}));
'''.replace("MODULE", json.dumps((ROOT / "tools/gamectl/client.mjs").as_uri()))
        options = {"root": str(self.root), "session": self.sid, "adb": str(self.adb),
                   "runtimeDir": str(self.runtime), "venv": os.environ["VIRTUAL_ENV"]}
        completed = subprocess.run([node, "--input-type=module", "-e", script, json.dumps(options)],
                                   capture_output=True, text=True, timeout=10)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        output = json.loads(completed.stdout)
        self.assertTrue(output["result"]["reused_observation"])
        self.assertEqual(output["reports"], 2)
        self.assertEqual(output["images"], [{"mimeType": "image/jpeg", "bytes": [255, 216]}] * 2)
        self.assertEqual(sum(c[:2] == ["exec-out", "screencap"] for c in self.calls()), 1)
