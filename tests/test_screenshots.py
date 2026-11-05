from io import BytesIO
import json

from PIL import Image

from tools.gamectl.lib.common import GamectlError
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
        self.assertEqual((obs["screenshot_width"], obs["screenshot_height"]), (768, 1365))
        with Image.open(obs["screenshot_path"]) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (768, 1365)))
        self.assertEqual(obs["screenshot_to_native"]["scale_y"], 1920 / 1365)

    def test_landscape_and_small_images_preserve_aspect_without_upscaling(self):
        for original, expected in [((1920, 1080), (1365, 768)), ((16, 32), (16, 32))]:
            with self.subTest(size=original):
                self.screenshot(original)
                _, width, height = compress_screenshot((self.root / "screenshot.png").read_bytes())
                self.assertEqual((width, height), expected)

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
            ("swipe", {"from_x": 0, "from_y": 0, "to_x": 767, "to_y": 1364, "duration_ms": 100},
             ["shell", "input", "swipe", "0", "0", "1079", "1919", "100"]),
            ("long_press", {"x": 384, "y": 455, "duration_ms": 100},
             ["shell", "input", "swipe", "540", "640", "540", "640", "100"]),
        ]
        for kind, parameters, expected in actions:
            with self.subTest(kind=kind):
                action = self.controller.action(self.sid, kind, parameters, observe=True, coordinate_space="screenshot")
                self.assertEqual(self.input_calls()[-1], expected)
                self.annotate(action, action=action)

    def test_native_default_and_compressed_bounds(self):
        self.screenshot((1080, 1920))
        self.observe()
        for x, y in [(768, 0), (0, 1365), (-1, 0)]:
            with self.assertRaisesRegex(GamectlError, "压缩截图范围"):
                self.controller.action(self.sid, "tap", {"x": x, "y": y}, coordinate_space="screenshot")
        self.assertFalse(self.input_calls())
        self.controller.action(self.sid, "tap", {"x": 1000, "y": 1800})
        self.assertEqual(self.input_calls()[-1], ["shell", "input", "tap", "1000", "1800"])

    def test_invalid_image_and_short_edge_reject_without_input(self):
        with self.assertRaises(GamectlError):
            compress_screenshot(b"not an image")
        code, result = self.cli("--screenshot-short-edge", "0", "observe")
        self.assertNotEqual(code, 0)
        self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")
