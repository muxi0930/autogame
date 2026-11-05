import os
from unittest.mock import patch

from tools.gamectl.lib.common import GamectlError, write_json
from tools.gamectl.lib.comparison import compare_sessions
from tests.support import Harness


class HandoffComparisonTests(Harness):
    def test_handoff_preserves_budget_and_excludes_old_actor(self):
        original = self.sessions.load(self.sid)
        self.sessions.handoff(self.sid, "main", "explorer-1", "fixture")
        with self.assertRaises(GamectlError):
            self.controller.observe(self.sid)
        with patch.dict(os.environ, {"GAMECTL_ACTOR": "explorer-1"}):
            self.controller.observe(self.sid)
            self.sessions.handoff(self.sid, "explorer-1", "main", "complete")
        current = self.sessions.load(self.sid)
        self.assertEqual(current["deadline_epoch"], original["deadline_epoch"])
        self.assertEqual(current["wait_totals"], original["wait_totals"])
        self.assertEqual(current["controller_actor"], "main")

    def test_pending_action_prevents_handoff(self):
        self.observe()
        self.controller.action(self.sid, "tap", {"x": 1, "y": 1})
        with self.assertRaises(GamectlError):
            self.sessions.handoff(self.sid, "main", "explorer-1", "cannot skip verification")

    def test_different_start_state_is_not_a_comparable_knowledge_trial(self):
        baseline = self.sid
        self.records.checkpoint(baseline, {"active_task": {"completion_criteria": "visible result"}})
        before = self.observe()
        self.sessions.end(baseline)
        treatment = self.sessions.start("test", "fake:1", goal="test goal")["session_id"]
        observation = self.controller.observe(treatment)
        self.records.annotate(treatment, observation["observation_id"], {
            "image_viewed": True, "state": {"current_screen": "fixture"}, "condition_key": "fixture"})
        self.records.checkpoint(treatment, {"active_task": {"completion_criteria": "visible result"},
                                           "knowledge_used": ["knowledge/fixture.json"]})
        self.sessions.end(treatment)
        initial = {"progress": "start", "resources": 10, "scene": "fixture", "difficulty": "normal"}
        result = compare_sessions(self.sessions, treatment, {
            "baseline_session_id": baseline, "knowledge_session_id": treatment,
            "initial_observations": {"baseline": before["observation_id"], "knowledge": observation["observation_id"]},
            "initial_conditions": {"baseline": initial, "knowledge": {**initial, "resources": 20}}})["report"]
        self.assertFalse(result["comparable"])
        self.assertIn("different_or_unknown_initial_conditions", result["noncomparability_reasons"])
        self.assertFalse(result["causal_improvement_established"])

    def test_game_listing_and_foreign_evidence_do_not_merge_games(self):
        write_json(self.root / "games/other/manifest.json", {"game_id": "other", "name": "Other"})
        code, result = self.cli("game", "list")
        self.assertEqual(code, 0)
        self.assertEqual({g["game_id"] for g in result["games"]}, {"test", "other"})
        with self.assertRaises(GamectlError):
            self.records.evidence(self.state, ["../other/manifest.json"])
