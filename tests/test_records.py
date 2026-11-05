from tools.gamectl.lib.common import GamectlError, read_json, write_json
from tools.gamectl.lib.evaluation import evaluate
from tests.support import Harness


class RecordTests(Harness):
    def experiment(self, result="supported"):
        before = self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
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
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
        with self.assertRaisesRegex(GamectlError, "之前"):
            self.annotate(before, action=action)

    def test_unknown_and_zero_samples_are_not_success(self):
        empty = evaluate(self.sessions, self.sid)["report"]
        self.assertIsNone(empty["game_success_rate"]["value"])
        self.assertIsNone(empty["repeated_failure_rate"]["value"])
        self.assertIsNone(empty["exploration"]["coverage_rate"])
        self.assertEqual(empty["task_unknown_count"], 1)
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True)
        self.annotate(action, action=action, result="unknown")
        report = evaluate(self.sessions, self.sid)["report"]
        self.assertEqual(report["control_success_rate"]["value"], 1)
        self.assertEqual(report["game_success_rate"]["value"], 0)
        self.assertEqual(report["unverified_or_unknown_actions"], 1)
        self.assertIsNone(report["model_usage"])
        self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])

    def test_game_isolation_rejects_foreign_evidence(self):
        foreign = self.root / "games" / "other" / "evidence.json"
        write_json(foreign, {"observation": "other game"})
        with self.assertRaises(GamectlError):
            self.records.evidence(self.state, [str(foreign)])
