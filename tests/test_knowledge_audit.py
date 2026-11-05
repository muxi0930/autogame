from tools.gamectl.lib.common import append_json, read_json, write_json
from tools.gamectl.lib.regression import audit_knowledge
from tests.support import Harness


class KnowledgeAuditTests(Harness):
    def fixture_knowledge(self):
        observation = self.observe()
        directory = self.root / "games/test"
        experiment = {"experiment_id": "experiment-supported", "game_version": "1", "conditions": {"scene": "fixture"},
                      "result": "supported", "action_id": "action-first", "hypothesis": "fixture hypothesis",
                      "evidence": [observation["screenshot_path"]]}
        append_json(directory / "experiments/records.jsonl", experiment)
        knowledge = {"id": "fixture", "game_id": "test", "game_version": "1", "status": "probable",
                     "applicable_conditions": {"scene": "fixture"}, "revision": 1,
                     "statement": "fixture hypothesis", "experiments": [experiment["experiment_id"]],
                     "verified_count": 1, "evidence": [observation["screenshot_path"]]}
        path = directory / "knowledge/fixture.json"
        write_json(path, knowledge)
        return path, knowledge, experiment

    def test_unreferenced_counterexample_requires_review_without_mutation(self):
        path, original, experiment = self.fixture_knowledge()
        append_json(self.root / "games/test/experiments/records.jsonl", {
            **experiment, "experiment_id": "experiment-counterexample", "action_id": "action-second", "result": "refuted"})
        report = audit_knowledge(self.sessions, self.sid)["report"]
        self.assertEqual(report["needs_review"], 1)
        self.assertIn("counterexample_requires_review", report["entries"][0]["issues"])
        self.assertFalse(report["gameplay_verified"])
        self.assertEqual(read_json(path), original)

    def test_missing_evidence_and_version_change_are_explicit(self):
        path, original, _ = self.fixture_knowledge()
        write_json(path, {**original, "game_version": "old", "evidence": ["missing.png"]})
        issues = audit_knowledge(self.sessions, self.sid)["report"]["entries"][0]["issues"]
        self.assertIn("version_changed", issues)
        self.assertIn("missing_evidence", issues)
