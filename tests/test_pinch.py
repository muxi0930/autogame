import json
import subprocess
import time
from unittest.mock import patch

from PIL import Image

from tools.gamectl.lib.common import GamectlError, read_json
from tools.gamectl.lib.pinch import normalize
from tests.support import Harness


class PinchTests(Harness):
    def parameters(self, **changes):
        return {"center_x": 180, "center_y": 320, "start_distance": 60,
                "end_distance": 180, "duration_ms": 400, **changes}

    def prepare(self):
        Image.new("RGB", (1080, 1920)).save(self.root / "screenshot.png")
        return self.observe()

    def calls(self):
        return [json.loads(line) for line in (self.root / "adb-calls.jsonl").read_text().splitlines()]

    def gestures(self):
        return [call for call in self.calls() if len(call) > 5 and call[2] == "app_process"]

    def test_cli_maps_center_and_distances_and_keeps_single_pending_action(self):
        self.prepare()
        code, action = self.cli("pinch", "--center-x", "180", "--center-y", "320",
                                "--start-distance", "60", "--end-distance", "180",
                                "--duration-ms", "400", "--coordinate-space", "screenshot", "--observe")
        self.assertEqual(code, 0, action)
        self.assertEqual(action["action_status"], "succeeded")
        self.assertEqual(action["parameters"], self.parameters(center_x=540, center_y=960,
                                                             start_distance=180, end_distance=540))
        gesture = self.gestures()[-1]
        self.assertEqual(gesture[5], "pinch")
        self.assertEqual(gesture[7:], ["540", "960", "180", "540", "400"])
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])
        with self.assertRaisesRegex(GamectlError, "未核实"):
            self.controller.action(self.sid, "pinch", self.parameters(), coordinate_space="native")

    def test_step_supports_zoom_in_then_zoom_out_after_verification(self):
        first = self.prepare()
        action = {"kind": "pinch", "parameters": self.parameters(), "coordinate_space": "screenshot"}
        code, zoom_in = self.cli("step", "--input-json", json.dumps({"action": action, "wait_ms": 1}))
        self.assertEqual(code, 0, zoom_in)
        zoom_out = self.controller.step(self.sid, {
            "observation_id": zoom_in["observation_id"],
            "annotation": {"image_viewed": True, "state": {}, "condition_key": "fixture",
                           "verification": {"action_id": zoom_in["action_id"], "result": "success",
                                            "reason": "fixture zoom"}},
            "action": {**action, "parameters": self.parameters(start_distance=180, end_distance=60)},
            "wait_ms": 1})
        self.assertEqual(zoom_out["action_status"], "succeeded")
        self.assertNotEqual(zoom_out["observation_id"], first["observation_id"])
        self.assertEqual(self.gestures()[-1][7:], ["540", "960", "540", "180", "400"])

    def test_invalid_geometry_types_and_duration_never_dispatch(self):
        self.prepare()
        for changes in ({"center_x": 20}, {"center_y": 640}, {"start_distance": 0},
                        {"end_distance": -1}, {"end_distance": 60}, {"center_x": True},
                        {"center_x": 180.0}, {"duration_ms": 0}, {"duration_ms": 5001}):
            with self.subTest(changes=changes), self.assertRaises(GamectlError):
                self.controller.action(self.sid, "pinch", self.parameters(**changes),
                                       coordinate_space="screenshot")
        self.assertFalse(self.gestures())
        self.assertIsNone(self.sessions.load(self.sid)["pending_action_id"])

    def test_native_coordinates_and_portrait_geometry_use_horizontal_distance(self):
        obs = self.prepare()
        self.assertEqual(normalize(self.parameters(), obs, "native"), self.parameters())
        for space in ("unsupported", "screenshot"):
            with self.assertRaises(GamectlError):
                normalize(self.parameters(extra=1), obs, space)
        with self.assertRaises(GamectlError):
            normalize(self.parameters(), obs, "unsupported")
        # Very wide source images have different X/Y scale after JPEG rounding.
        obs.update(width=1001, height=503, screenshot_width=716, screenshot_height=360)
        mapped = normalize(self.parameters(center_x=358, center_y=180), obs, "screenshot")
        self.assertEqual((mapped["center_x"], mapped["center_y"], mapped["end_distance"]),
                         (500, 252, 252))

    def test_deployment_failure_is_not_an_unknown_input(self):
        self.prepare()
        (self.root / "push-fails").touch()
        result = self.controller.action(self.sid, "pinch", self.parameters(), coordinate_space="native")
        self.assertEqual(result["action_status"], "failed")
        self.assertIsNone(self.sessions.load(self.sid)["pending_action_id"])
        self.assertFalse(self.gestures())

    def test_missing_helper_does_not_dispatch(self):
        self.prepare()
        with patch("tools.gamectl.lib.pinch.HELPER", self.root / "missing.jar"):
            result = self.controller.action(self.sid, "pinch", self.parameters(), coordinate_space="native")
        self.assertEqual(result["error"]["code"], "PINCH_HELPER_MISSING")
        self.assertEqual(result["action_status"], "failed")
        self.assertFalse(self.gestures())

    def test_injection_failure_requests_cancel_and_keeps_pending(self):
        self.prepare()
        (self.root / "pinch-fails").touch()
        result = self.controller.action(self.sid, "pinch", self.parameters(), coordinate_space="native")
        self.assertEqual(result["action_status"], "unknown")
        self.assertEqual(result["touch_release"], "release_injected")
        self.assertEqual([call[5] for call in self.gestures()], ["pinch", "cancel"])
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], result["action_id"])

    def test_stop_interrupts_gesture_and_records_device_cancel(self):
        self.prepare()
        (self.root / "slow-input").touch()
        process = subprocess.Popen(self.cli_args("pinch", "--center-x", "540", "--center-y", "960",
                                                "--start-distance", "180", "--end-distance", "540",
                                                "--duration-ms", "4000", "--coordinate-space", "native"), stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        until = time.monotonic() + 3
        while not self.gestures() and time.monotonic() < until:
            time.sleep(0.01)
        self.assertTrue(self.gestures(), "gesture did not start")
        self.sessions.stop(self.sid)
        output, _ = process.communicate(timeout=4)
        result = json.loads(output)
        self.assertEqual(result["error"]["code"], "STOPPED")
        self.assertEqual(result["action_status"], "unknown")
        self.assertEqual(result["touch_release"], "release_injected")
        state = self.sessions.load(self.sid)
        saved = read_json(self.sessions.trace_dir(state) / f"{result['action_id']}.json")
        self.assertEqual(saved["touch_release"], "release_injected")

    def test_capture_failure_preserves_successful_gesture(self):
        self.prepare()
        (self.root / "screenshot-fails").touch()
        result = self.controller.action(self.sid, "pinch", self.parameters(), observe=True, coordinate_space="native")
        self.assertEqual(result["action_status"], "succeeded")
        self.assertEqual(result["command_status"], "error")
        self.assertNotIn("touch_release", result)
        self.assertEqual(len(self.gestures()), 1)
