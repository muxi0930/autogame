import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.gamectl.lib.common import write_json
from tools.gamectl.lib.controller import Controller
from tools.gamectl.lib.records import Records


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "tools" / "gamectl" / "gamectl.py"


class Harness(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime = self.root / "runtime"
        self.adb = self.root / "fake-adb"
        self.adb.write_text((ROOT / "tests" / "fixtures" / "fake_adb.py").read_text())
        self.adb.chmod(0o755)
        write_json(self.root / "games" / "test" / "manifest.json", {
            "game_id": "test", "name": "Test", "device_id": "fake:1", "package_name": "fake.game", "game_version": "1"})
        self.controller = Controller(self.root, adb=str(self.adb), runtime=self.runtime)
        self.sessions = self.controller.sessions
        self.records = Records(self.sessions)
        self.state = self.sessions.start("test", "fake:1", goal="test goal")
        self.sid = self.state["session_id"]

    def cli_args(self, *args):
        return [sys.executable, str(ENTRY), "--root", str(self.root), "--adb", str(self.adb),
                "--runtime-dir", str(self.runtime), "--session", self.sid, *args]

    def cli(self, *args):
        result = subprocess.run(self.cli_args(*args), capture_output=True, text=True, timeout=10,
                                env={k: v for k, v in os.environ.items() if k != "GAMECTL_SESSION"})
        return result.returncode, json.loads(result.stdout)

    def observe(self):
        obs = self.controller.observe(self.sid)
        self.annotate(obs)
        return obs

    def annotate(self, obs, *, action=None, result="success", **extra):
        data = {"image_viewed": True, "state": {"current_screen": "fixture"}, "condition_key": "fixture", **extra}
        if action:
            data["verification"] = {"action_id": action["action_id"], "result": result, "reason": "fixture evidence"}
        return self.records.annotate(self.sid, obs["observation_id"], data)

    def expire(self):
        state = self.sessions.load(self.sid)
        state["deadline_epoch"] = 0
        self.sessions.save(state)
