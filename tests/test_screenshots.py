import json

from PIL import Image

from tools.gamectl.lib.common import GamectlError, read_json
from tools.gamectl.lib.images import compress_screenshot
from tests.support import Harness


class ScreenshotTests(Harness):
    def screenshot(self, size):
        Image.new("RGB", size, (60, 120, 180)).save(self.root / "screenshot.png")

    def input_calls(self):
        return [row for line in (self.root / "adb-calls.jsonl").read_text().splitlines()
                if (row := json.loads(line))[:2] == ["shell", "input"]]

    def test_only_jpeg_is_saved_with_native_mapping(self):
        self.screenshot((1080, 1920))
        obs = self.observe()
        directory = self.sessions.trace_dir(self.state)
        self.assertFalse(list(directory.glob("*.png")))
        self.assertEqual((obs["width"], obs["height"]), (1080, 1920))
        self.assertEqual((obs["screenshot_width"], obs["screenshot_height"]), (360, 640))
        with Image.open(self.root / obs["screenshot_path"]) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (360, 640)))
        self.assertEqual(obs["screenshot_to_native"]["scale_y"], 3)

    def test_landscape_and_small_images_preserve_aspect_without_upscaling(self):
        for original, expected in [((1920, 1080), (640, 360)), ((16, 32), (16, 32))]:
            with self.subTest(size=original):
                self.screenshot(original)
                _, width, height = compress_screenshot((self.root / "screenshot.png").read_bytes())
                self.assertEqual((width, height), expected)

    def test_only_images_at_or_above_760_short_edge_are_resized(self):
        for original, expected in [((640, 380), (640, 380)), ((380, 640), (380, 640)),
                                   ((1280, 720), (1280, 720)), ((1200, 759), (1200, 759)),
                                   ((1200, 760), (568, 360)), ((760, 1200), (360, 568))]:
            with self.subTest(size=original):
                self.screenshot(original)
                _, width, height = compress_screenshot((self.root / "screenshot.png").read_bytes())
                self.assertEqual((width, height), expected)

    def test_low_resolution_step_coordinates_are_native_one_to_one(self):
        self.screenshot((640, 380))
        observation = self.observe()
        self.assertEqual((observation["width"], observation["height"]), (640, 380))
        self.assertEqual((observation["screenshot_width"], observation["screenshot_height"]), (640, 380))
        self.assertEqual(observation["screenshot_to_native"], {"scale_x": 1, "scale_y": 1})
        with Image.open(self.root / observation["screenshot_path"]) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (640, 380)))
        actions = [
            ("tap", {"x": 639, "y": 379}),
            ("long_press", {"x": 638, "y": 378, "duration_ms": 100}),
            ("swipe", {"from_x": 0, "from_y": 0, "to_x": 639, "to_y": 379, "duration_ms": 100}),
            ("pinch", {"center_x": 320, "center_y": 190, "start_distance": 100,
                       "end_distance": 200, "duration_ms": 100})]
        for kind, parameters in actions:
            with self.subTest(kind=kind):
                result = self.controller.step(self.sid, {"action": {
                    "kind": kind, "parameters": parameters, "coordinate_space": "screenshot"}, "wait_ms": 1})
                self.assertEqual(result["action_status"], "succeeded")
                action = read_json(self.sessions.trace_dir(self.state) / f"{result['action_id']}.json")
                self.assertEqual(action["input_parameters"], parameters)
                self.assertEqual(action["parameters"], parameters)
                self.annotate(result, action=action)

    def test_cli_uses_compressed_coordinates_and_configured_short_edge(self):
        self.screenshot((1080, 1920))
        code, obs = self.cli("--screenshot-short-edge", "640", "observe")
        self.assertEqual(code, 0)
        self.assertEqual((obs["screenshot_width"], obs["screenshot_height"]), (640, 1138))
        self.annotate(obs)
        code, result = self.cli("tap", "--x", "320", "--y", "569", "--coordinate-space", "screenshot")
        self.assertEqual(code, 0)
        self.assertEqual(result["parameters"], {"x": 540, "y": 960})
        self.assertEqual(self.input_calls()[-1], ["shell", "input", "tap", "540", "960"])

    def test_swipe_and_long_press_map_all_points(self):
        self.screenshot((1080, 1920))
        self.observe()
        actions = [
            ("swipe", {"from_x": 0, "from_y": 0, "to_x": 359, "to_y": 639, "duration_ms": 100},
             ["shell", "input", "swipe", "0", "0", "1077", "1917", "100"]),
            ("long_press", {"x": 180, "y": 213, "duration_ms": 100},
             ["shell", "input", "swipe", "540", "639", "540", "639", "100"]),
        ]
        for kind, parameters, expected in actions:
            with self.subTest(kind=kind):
                action = self.controller.action(self.sid, kind, parameters, observe=True, coordinate_space="screenshot")
                self.assertEqual(self.input_calls()[-1], expected)
                self.annotate(action, action=action)

    def test_native_coordinates_and_compressed_bounds(self):
        self.screenshot((1080, 1920))
        self.observe()
        for x, y in [(360, 0), (0, 640), (-1, 0)]:
            with self.assertRaisesRegex(GamectlError, "压缩截图范围"):
                self.controller.action(self.sid, "tap", {"x": x, "y": y}, coordinate_space="screenshot")
        self.assertFalse(self.input_calls())
        self.controller.action(self.sid, "tap", {"x": 1000, "y": 1800}, coordinate_space="native")
        self.assertEqual(self.input_calls()[-1], ["shell", "input", "tap", "1000", "1800"])

    def test_invalid_image_and_short_edge_reject_without_input(self):
        with self.assertRaises(GamectlError):
            compress_screenshot(b"not an image")
        code, result = self.cli("--screenshot-short-edge", "0", "observe")
        self.assertNotEqual(code, 0)
        self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")
