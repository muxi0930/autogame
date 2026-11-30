import json

from tests.support import Harness
from tools.gamectl.lib.common import GamectlError, read_json, read_events


class ActionTitleTests(Harness):
    def test_step_title_persists_before_input_and_survives_verification(self):
        obs = self.controller.observe(self.sid)
        code, result = self.cli("step", "--input-json", json.dumps({
            "observation_id": obs["observation_id"],
            "annotation": {"image_viewed": True, "state": {"current_screen": "fixture"}, "condition_key": "fixture"},
            "action": {"kind": "tap", "title": "  收集木板  ", "parameters": {"x": 1, "y": 1},
                       "coordinate_space": "native"}}))
        self.assertEqual(code, 0, result)
        self.assertEqual(result["title"], "收集木板")
        self.annotate(result, action=result)
        directory = self.sessions.trace_dir(self.sessions.load(self.sid))
        record = read_json(directory / f"{result['action_id']}.json")
        self.assertEqual(record["title"], "收集木板")
        self.assertEqual(record["verification_status"], "success")
        events = read_events(directory / "events.jsonl")
        started = next(e for e in events if e["event"] == "action_started")
        self.assertEqual(started["title"], "收集木板")
        self.assertEqual(started["action_status"], "not_started")

    def test_direct_cli_title_and_optional_title(self):
        code, result = self.cli("app", "launch", "--title", "启动游戏")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["title"], "启动游戏")
        result = self.controller.action(self.sid, "app_launch", {})
        self.assertIsNone(result["title"])

    def test_invalid_title_rejected_before_annotation_or_input(self):
        obs = self.controller.observe(self.sid)
        for value in [" ", 123, []]:
            with self.subTest(value=value), self.assertRaises(GamectlError) as error:
                self.controller.step(self.sid, {
                    "observation_id": obs["observation_id"],
                    "annotation": {"image_viewed": True, "state": {}, "condition_key": "fixture"},
                    "action": {"kind": "tap", "title": value, "parameters": {"x": 1, "y": 1},
                               "coordinate_space": "native"}})
            self.assertEqual(error.exception.code, "INVALID_TITLE")
        state = self.sessions.load(self.sid)
        self.assertIsNone(state["state_estimate"])
        self.assertIsNone(state["pending_action_id"])

    def test_failure_keeps_title(self):
        self.observe()
        result = self.controller.action(self.sid, "unsupported", {}, title="尝试输入")
        self.assertEqual(result["action_status"], "failed")
        record = read_json(self.sessions.trace_dir(self.sessions.load(self.sid)) / f"{result['action_id']}.json")
        self.assertEqual(record["title"], "尝试输入")
