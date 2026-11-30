import json
from pathlib import Path
import shutil

from tools.gamectl.lib.common import GamectlError, write_json
from tools.gamectl.lib.controller import Controller
from tools.gamectl.lib.evaluation import evaluate
from tests.support import Harness


class PathTests(Harness):
    def test_relative_json_input_is_resolved_from_project_root(self):
        observation = self.controller.observe(self.sid)
        write_json(self.root / "annotation.json", {
            "image_viewed": True, "condition_key": "fixture", "state": {"current_screen": "fixture"}})
        code, result = self.cli("observation", "annotate", "--observation", observation["observation_id"],
                                "--input-file", "annotation.json")
        self.assertEqual(code, 0, result)

    def test_outputs_and_evidence_use_project_relative_references(self):
        observation = self.observe()
        reference = observation["screenshot_path"]
        self.assertFalse(Path(reference).is_absolute())
        self.assertTrue((self.root / reference).is_file())
        self.assertEqual(self.records.evidence(self.state, [reference]), [reference])
        state = self.records.checkpoint(self.sid, {"active_task": {
            "result": "success", "completion_criteria": "fixture image", "evidence": [reference]}})
        self.assertEqual(state["root"], ".")
        result = evaluate(self.sessions, self.sid)
        self.assertFalse(Path(result["report_path"]).is_absolute())
        self.assertTrue((self.root / result["report_path"]).is_file())
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_copied_project_can_recover_evidence_without_original_location(self):
        observation = self.observe()
        self.records.checkpoint(self.sid, {"active_task": {"completed_steps": ["fixture step"]},
                                            "knowledge_used": []})
        self.sessions.stop(self.sid)
        relocated = self.root / "relocated project"
        shutil.copytree(self.root / "games", relocated / "games")
        controller = Controller(relocated, adb=str(self.adb), runtime=self.root / "new-runtime")
        state = controller.sessions.start("test", "fake:1")
        from tools.gamectl.lib.records import Records
        records = Records(controller.sessions)
        self.assertEqual(records.evidence(state, [observation["screenshot_path"]]), [observation["screenshot_path"]])
        self.assertEqual(state["active_task"]["completed_steps"], ["fixture step"])
        loaded = controller.sessions.load(state["session_id"])
        self.assertEqual(loaded["root"], ".")

    def test_absolute_or_foreign_evidence_is_rejected(self):
        observation = self.observe()
        write_json(self.root / "games/other/manifest.json", {"game_id": "other"})
        for path in (str(self.root / observation["screenshot_path"]), "../outside.jpg",
                     "games/other/manifest.json"):
            with self.subTest(path=path), self.assertRaises(GamectlError):
                self.records.evidence(self.state, [path])

    def test_absolute_input_file_is_rejected(self):
        path = self.root / "checkpoint.json"
        write_json(path, {"active_task": {"completed_steps": []}})
        code, result = self.cli("session", "checkpoint", "--input-file", str(path))
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "RELATIVE_PATH_REQUIRED")
