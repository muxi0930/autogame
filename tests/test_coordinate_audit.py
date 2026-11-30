from PIL import Image

from tests.support import Harness
from tools.gamectl.lib.common import GamectlError, read_events, read_json


class CoordinateAuditTests(Harness):
    def calls(self):
        path = self.root / "adb-calls.jsonl"
        return path.read_text() if path.exists() else ""

    def test_controller_requires_explicit_space_for_every_coordinate_action(self):
        self.observe()
        before = self.calls()
        actions = {
            "tap": {"x": 8, "y": 8},
            "long_press": {"x": 8, "y": 8, "duration_ms": 100},
            "swipe": {"from_x": 2, "from_y": 2, "to_x": 8, "to_y": 8, "duration_ms": 100},
            "pinch": {"center_x": 8, "center_y": 8, "start_distance": 4,
                      "end_distance": 8, "duration_ms": 100}}
        for kind, parameters in actions.items():
            for space in (None, "unknown"):
                with self.subTest(kind=kind, space=space), self.assertRaises(GamectlError) as caught:
                    if space is None:
                        self.controller.action(self.sid, kind, parameters)
                    else:
                        self.controller.action(self.sid, kind, parameters, coordinate_space=space)
                self.assertEqual(caught.exception.code, "COORDINATE_SPACE_REQUIRED")
        self.assertEqual(self.calls(), before)
        self.assertFalse(list(self.sessions.trace_dir(self.state).glob("action-*.json")))
        self.assertIsNone(self.sessions.load(self.sid)["pending_action_id"])

    def test_cli_rejects_omitted_space_before_device_work(self):
        commands = [
            ("tap", "--x", "8", "--y", "8"),
            ("long-press", "--x", "8", "--y", "8", "--duration-ms", "100"),
            ("swipe", "--from-x", "2", "--from-y", "2", "--to-x", "8", "--to-y", "8",
             "--duration-ms", "100"),
            ("pinch", "--center-x", "8", "--center-y", "8", "--start-distance", "4",
             "--end-distance", "8", "--duration-ms", "100")]
        for command in commands:
            with self.subTest(command=command[0]):
                code, result = self.cli(*command)
                self.assertNotEqual(code, 0)
                self.assertIn("--coordinate-space", result["error"]["message"])
        self.assertEqual(self.calls(), "")

    def test_step_rejects_missing_space_before_saving_annotation(self):
        observation = self.controller.observe(self.sid)
        before = self.calls()
        for value in ({}, {"coordinate_space": "unknown"}):
            with self.subTest(value=value), self.assertRaises(GamectlError) as caught:
                self.controller.step(self.sid, {
                    "observation_id": observation["observation_id"],
                    "annotation": {"image_viewed": True, "state": {}, "condition_key": "fixture"},
                    "action": {"kind": "tap", "parameters": {"x": 8, "y": 8}, **value}})
            self.assertEqual(caught.exception.code, "COORDINATE_SPACE_REQUIRED")
        self.assertEqual(self.calls(), before)
        self.assertIsNone(self.sessions.load(self.sid)["state_estimate"])

    def test_source_parameters_and_space_survive_conversion_and_persistence(self):
        Image.new("RGB", (1920, 1080)).save(self.root / "screenshot.png")
        self.observe()
        cases = [
            ("tap", {"x": 320, "y": 180}, "screenshot", {"x": 960, "y": 540}),
            ("tap", {"x": 320, "y": 180}, "native", {"x": 320, "y": 180}),
            ("swipe", {"from_x": 10, "from_y": 20, "to_x": 30, "to_y": 40, "duration_ms": 100},
             "screenshot", {"from_x": 30, "from_y": 60, "to_x": 90, "to_y": 120, "duration_ms": 100}),
            ("long_press", {"x": 100, "y": 50, "duration_ms": 100}, "screenshot",
             {"x": 300, "y": 150, "duration_ms": 100}),
            ("pinch", {"center_x": 320, "center_y": 180, "start_distance": 100,
                       "end_distance": 200, "duration_ms": 100}, "screenshot",
             {"center_x": 960, "center_y": 540, "start_distance": 300,
              "end_distance": 600, "duration_ms": 100})]
        for kind, raw, space, expected in cases:
            with self.subTest(kind=kind, space=space):
                action = self.controller.action(self.sid, kind, raw, coordinate_space=space, observe=True)
                self.assertEqual(action["action_status"], "succeeded")
                directory = self.sessions.trace_dir(self.state)
                saved = read_json(directory / f"{action['action_id']}.json")
                events = [e for e in read_events(directory / "events.jsonl")
                          if e.get("action_id") == action["action_id"] and
                          e["event"] in {"action_started", "action_finished"}]
                self.assertEqual(len(events), 2)
                for record in [action, saved, *events]:
                    self.assertEqual(record["input_coordinate_space"], space)
                    self.assertEqual(record["input_parameters"], raw)
                    self.assertEqual(record["parameters"], expected)
                self.annotate(action, action=action)

    def test_source_parameters_remain_available_when_capture_fails(self):
        self.observe()
        (self.root / "screenshot-fails").touch()
        action = self.controller.action(self.sid, "tap", {"x": 8, "y": 8},
                                        coordinate_space="native", observe=True)
        self.assertEqual(action["action_status"], "succeeded")
        saved = read_json(self.sessions.trace_dir(self.state) / f"{action['action_id']}.json")
        self.assertEqual(saved["input_parameters"], {"x": 8, "y": 8})
        self.assertEqual(saved["input_coordinate_space"], "native")
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])

    def test_key_does_not_require_a_coordinate_space(self):
        self.observe()
        code, action = self.cli("key", "--key", "BACK", "--observe")
        self.assertEqual(code, 0, action)
        self.assertEqual(action["action_status"], "succeeded")
        self.assertNotIn("input_coordinate_space", action)
