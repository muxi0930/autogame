from unittest.mock import patch

from tests.support import Harness
from tools.gamectl.lib.common import GamectlError, read_events, read_json
from tools.gamectl.lib.evaluation import evaluate


class ActionCloseTests(Harness):
    def pending(self):
        self.before = self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.annotate(action, action=action, result="unknown")
        return action

    def close(self, action, **kwargs):
        return self.records.close_action(self.sid, action["action_id"], **{
            "user_approved": True, "authorization": "用户：允许按失败关闭", "reason": "历史证据不足",
            **kwargs})

    def test_cli_requires_authorization_and_reason_without_mutation(self):
        action = self.pending()
        args = ("action", "close", "--action", action["action_id"])
        for extra in (("--authorization", "同意", "--reason", "无法核实"),
                      ("--user-approved", "--authorization", " ", "--reason", "无法核实"),
                      ("--user-approved", "--authorization", "同意", "--reason", " "),
                      ("--user-approved", "--authorization", "同意")):
            with self.subTest(extra=extra):
                code, _ = self.cli(*args, *extra)
                self.assertNotEqual(code, 0)
                self.assertEqual(self.sessions.load(self.sid)["pending_action_id"], action["action_id"])
        code, result = self.cli(*args, "--user-approved", "--authorization", "同意", "--reason", "无法核实")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["verification_status"], "failure")
        self.assertIsNone(result["pending_action_id"])

    def test_preserves_evidence_budget_and_failure_streak(self):
        action = self.pending()
        state = self.sessions.load(self.sid)
        path = self.sessions.trace_dir(state) / f"{action['action_id']}.json"
        original = read_json(path)
        self.expire()
        before = self.sessions.load(self.sid)
        self.close(action)
        closed = read_json(path)
        for key in original.keys() - {"verification_status"}:
            self.assertEqual(closed[key], original[key], key)
        self.assertEqual(closed["resolution"]["previous_verification_status"], "unknown")
        after = self.sessions.load(self.sid)
        for key in ("deadline_epoch", "failure_streak", "recovery_required", "active_task"):
            self.assertEqual(before[key], after[key], key)
        events = read_events(self.sessions.trace_dir(after) / "events.jsonl")
        self.assertEqual(events[-1]["event"], "action_closed")
        with self.assertRaises(GamectlError) as caught:
            self.controller.observe(self.sid)
        self.assertEqual(caught.exception.code, "DEADLINE")

    def test_inherited_action_requires_current_owner_and_actor(self):
        action = self.pending()
        old_sid = self.sid
        self.expire()
        self.sid = self.sessions.start("test", "fake:1")["session_id"]
        with self.assertRaises(GamectlError) as caught:
            self.records.close_action(old_sid, action["action_id"], user_approved=True,
                                      authorization="同意", reason="无法核实")
        self.assertEqual(caught.exception.code, "NOT_OWNER")
        with patch.dict("os.environ", {"GAMECTL_ACTOR": "other"}):
            with self.assertRaises(GamectlError) as caught:
                self.close(action)
        self.assertEqual(caught.exception.code, "WRONG_CONTROLLER")
        self.close(action)
        state = self.sessions.load(self.sid)
        self.assertEqual(state["unresolved_actions"], [])
        self.assertTrue(state["recovery_required"])
        self.observe()
        self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, coordinate_space="native")

    def test_only_selected_pending_action_can_be_closed(self):
        action = self.pending()
        with self.assertRaises(GamectlError) as caught:
            self.close({"action_id": "action-other"})
        self.assertEqual(caught.exception.code, "ACTION_NOT_PENDING")
        self.close(action)
        with self.assertRaises(GamectlError):
            self.close(action)
        next_action = self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, observe=True, coordinate_space="native")
        self.annotate(next_action, action=next_action)
        with self.assertRaises(GamectlError):
            self.close(next_action)

    def test_manual_close_is_not_game_failure_or_experiment_evidence(self):
        action = self.pending()
        self.close(action)
        report = evaluate(self.sessions, self.sid)["report"]
        self.assertEqual(report["user_closed_actions"], 1)
        self.assertEqual(report["unverified_or_unknown_actions"], 0)
        self.assertEqual(report["failure_categories"], {"user_authorized_close": 1})
        self.assertIsNone(report["game_success_rate"]["value"])
        self.assertIsNone(report["invalid_operation_rate"]["value"])
        self.assertIsNone(report["repeated_failure_rate"]["value"])
        self.assertEqual(report["observed_control_cycle_latency"]["samples"], 0)
        with self.assertRaises(GamectlError) as caught:
            self.records.experiment(self.sid, {
                "hypothesis": "tap advances", "conditions": {}, "result": "refuted", "reason": "closed",
                "action_id": action["action_id"], "before_observation_id": self.before["observation_id"],
                "after_observation_id": action["observation_id"]})
        self.assertEqual(caught.exception.code, "INVALID_EXPERIMENT")

    def test_close_does_not_clear_other_unresolved_actions(self):
        first = self.pending()
        second = self.controller.action(self.sid, "app_launch", {})
        self.close(second)
        state = self.sessions.load(self.sid)
        self.assertIsNone(state["pending_action_id"])
        self.assertEqual(state["unresolved_actions"], [first["action_id"]])
        with self.assertRaises(GamectlError) as caught:
            self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, coordinate_space="native")
        self.assertEqual(caught.exception.code, "PENDING_ACTION")

    def test_duplicate_verification_after_close_recovers_without_new_authorization(self):
        action = self.pending()
        self.expire()
        self.sid = self.sessions.start("test", "fake:1")["session_id"]
        self.close(action)
        state = self.sessions.load(self.sid)
        deadline = state["deadline_epoch"]
        self.assertEqual(state["recovery_checkpoint"]["pending_action_id"], action["action_id"])
        observation = self.controller.observe(self.sid)
        with self.assertRaises(GamectlError) as caught:
            self.annotate(observation, action=action)
        self.assertEqual(caught.exception.code, "ALREADY_VERIFIED")
        self.assertEqual(caught.exception.details, {
            "action_id": action["action_id"], "verification_status": "failure",
            "resolution_kind": "user_authorized_close", "pending_action_id": None,
            "unresolved_actions": [], "recovery_required": True})
        before = self.sessions.load(self.sid)
        self.assertIsNone(before["state_estimate"])
        with self.assertRaises(GamectlError) as blocked:
            self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        self.assertEqual(blocked.exception.code, "RECOVERY_UNVERIFIED")
        self.annotate(observation)
        self.records.checkpoint(self.sid, {"recovery_confirmed": True})
        result = self.controller.action(self.sid, "tap", {"x": 2, "y": 2}, coordinate_space="native")
        self.assertEqual(result["action_status"], "succeeded")
        after = self.sessions.load(self.sid)
        self.assertFalse(after["recovery_required"])
        self.assertEqual(after["deadline_epoch"], deadline)
        _, closed = self.records.find(after, action["action_id"])
        self.assertEqual(closed["resolution"]["kind"], "user_authorized_close")
        events = read_events(self.sessions.trace_dir(after) / "events.jsonl")
        self.assertEqual(sum(event["event"] == "action_closed" for event in events), 1)
