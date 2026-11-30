from unittest.mock import patch

from tools.gamectl.lib.common import GamectlError, read_json
from tools.gamectl.lib.evaluation import evaluate
from tests.support import Harness


class RecordTests(Harness):
    def test_expired_session_can_finalize_saved_evidence_without_extending_budget(self):
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.expire()
        deadline = self.sessions.load(self.sid)["deadline_epoch"]
        self.annotate(action)
        self.annotate(action, action=action, result="unknown")
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])
        self.annotate(action, action=action)
        state = self.records.checkpoint(self.sid, {"active_task": {
            "completion_criteria": "fixture evidence", "result": "success",
            "evidence": [action["screenshot_path"]]}})
        self.assertIsNone(state["pending_action_id"])
        self.assertEqual(state["deadline_epoch"], deadline)
        for call in (lambda: self.controller.observe(self.sid),
                     lambda: self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, coordinate_space="native"),
                     lambda: self.controller.wait(self.sid, 1, "fixture"),
                     lambda: self.records.checkpoint(self.sid, {"recovery_confirmed": True})):
            with self.subTest(call=call), self.assertRaises(GamectlError) as caught:
                call()
            self.assertEqual(caught.exception.code, "DEADLINE")

    def test_stopped_and_ended_sessions_can_finalize_saved_evidence(self):
        for ending in ("stop", "end"):
            with self.subTest(ending=ending):
                self.observe()
                action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
                getattr(self.sessions, ending)(self.sid)
                self.annotate(action, action=action)
                self.assertIsNone(self.sessions.load(self.sid)["pending_action_id"])
                with self.assertRaises(GamectlError):
                    self.controller.observe(self.sid)
                self.sid = self.sessions.start("test", "fake:1")["session_id"]
                self.annotate(self.controller.observe(self.sid))
                self.records.checkpoint(self.sid, {"recovery_confirmed": True})

    def test_finalization_preserves_controller_and_session_ownership(self):
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.expire()
        with patch.dict("os.environ", {"GAMECTL_ACTOR": "other"}):
            with self.assertRaises(GamectlError) as caught:
                self.annotate(action, action=action)
            self.assertEqual(caught.exception.code, "WRONG_CONTROLLER")
        old_sid = self.sid
        self.sid = self.sessions.start("test", "fake:1")["session_id"]
        with self.assertRaises(GamectlError) as caught:
            self.records.annotate(old_sid, action["observation_id"], {
                "image_viewed": True, "state": {}, "condition_key": "fixture",
                "verification": {"action_id": action["action_id"], "result": "success", "reason": "fixture"}})
        self.assertEqual(caught.exception.code, "NOT_OWNER")
        self.assertEqual(read_json(self.sessions.trace_dir(self.state) / f"{action['action_id']}.json")["verification_status"],
                         "unverified")
        self.annotate(self.controller.observe(self.sid), action=action)
        state = self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        self.assertEqual(state["unresolved_actions"], [])

    def experiment(self, result="supported"):
        before = self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.annotate(action, action=action)
        return self.records.experiment(self.sid, {
            "hypothesis": "tap advances", "conditions": {"scene": "fixture"},
            "before_observation_id": before["observation_id"], "after_observation_id": action["observation_id"],
            "action_id": action["action_id"], "result": result, "reason": "direct evidence"})

    def knowledge(self, experiments, status="confirmed", **extra):
        return {"id": "tap", "statement": "tap advances", "status": status,
                "applicable_conditions": {"scene": "fixture"},
                "experiments": [e["experiment_id"] for e in experiments], **extra}

    def test_confirmed_requires_independent_verification(self):
        first = self.experiment()
        with self.assertRaises(GamectlError):
            self.records.knowledge(self.sid, self.knowledge([first, first]))
        probable = self.records.knowledge(self.sid, self.knowledge([first], "probable"))
        second = self.experiment()
        confirmed = self.records.knowledge(self.sid, self.knowledge([first, second]))
        self.assertEqual(confirmed["verified_count"], 2)
        self.assertEqual(confirmed["revision"], probable["revision"] + 1)
        self.assertTrue((self.root / "games/test/knowledge/history.jsonl").exists())

    def test_counterexample_or_condition_mismatch_blocks_confirmation(self):
        first, second, refuted = self.experiment(), self.experiment(), self.experiment("refuted")
        with self.assertRaises(GamectlError):
            self.records.knowledge(self.sid, self.knowledge([first, second, refuted]))
        with self.assertRaises(GamectlError):
            self.records.knowledge(self.sid, self.knowledge([first, second], applicable_conditions={"scene": "other"}))
        with self.assertRaises(GamectlError):
            self.records.knowledge(self.sid, self.knowledge([first, second], unresolved_conflicts=["counterexample"]))

    def test_checkpoint_cannot_change_budget_or_declare_unsupported_success(self):
        for data in ({"deadline_epoch": 9999999999}, {"device_id": "other"},
                     {"active_task": {"result": "success"}}):
            with self.subTest(data=data), self.assertRaises(GamectlError):
                self.records.checkpoint(self.sid, data)
        self.records.checkpoint(self.sid, {"blocked_reason": {"kind": "resource_shortage", "details": "need 8, have 2"}})
        self.assertIsNone(self.sessions.load(self.sid)["active_task"]["result"])

    def test_old_counterexample_cannot_be_silently_dropped(self):
        first, second, refuted = self.experiment(), self.experiment(), self.experiment("refuted")
        self.records.knowledge(self.sid, self.knowledge([refuted], "rejected"))
        with self.assertRaises(GamectlError):
            self.records.knowledge(self.sid, self.knowledge([first, second]))

    def test_stale_screenshot_cannot_verify_new_action(self):
        before = self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, coordinate_space="native")
        with self.assertRaisesRegex(GamectlError, "之前"):
            self.annotate(before, action=action)

    def test_unknown_and_zero_samples_are_not_success(self):
        empty = evaluate(self.sessions, self.sid)["report"]
        self.assertIsNone(empty["game_success_rate"]["value"])
        self.assertIsNone(empty["repeated_failure_rate"]["value"])
        self.assertIsNone(empty["exploration"]["coverage_rate"])
        self.assertEqual(empty["task_unknown_count"], 1)
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.annotate(action, action=action, result="unknown")
        report = evaluate(self.sessions, self.sid)["report"]
        self.assertEqual(report["control_success_rate"]["value"], 1)
        self.assertEqual(report["game_success_rate"]["value"], 0)
        self.assertEqual(report["unverified_or_unknown_actions"], 1)
        self.assertIsNone(report["model_usage"])
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])
