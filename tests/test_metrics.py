from tools.gamectl.lib.common import GamectlError
from tools.gamectl.lib.evaluation import evaluate
from tools.gamectl.lib.metrics import record_measurement, summarize_measurements
from tests.support import Harness


class MetricTests(Harness):
    def record(self, kind, mid, **fields):
        observation = self.observe()
        return record_measurement(self.sessions, self.sid, {
            "kind": kind, "id": mid, "observation_ids": [observation["observation_id"]], **fields})

    def test_task_revision_preserves_planned_denominator(self):
        fields = {"description": "target", "completion_criteria": "visible result"}
        self.record("task", "first", result=None, **fields)
        self.record("task", "second", result="unknown", **fields)
        self.record("task", "first", result="success", expected_revision=1, **fields)
        report = evaluate(self.sessions, self.sid)["report"]
        self.assertEqual(report["task_success_rate"], {"numerator": 1, "denominator": 2, "value": 0.5})
        self.assertEqual(report["task_unknown_count"], 1)
        with self.assertRaises(GamectlError):
            self.record("task", "first", result="success", expected_revision=1, **fields)

    def test_overlapping_resource_windows_are_not_double_counted(self):
        fields = {"resource": "energy", "unit": "point", "acquired": 3, "spent": 2, "duration_seconds": 10,
                  "started_at": "2026-11-05T00:00:00+00:00", "ended_at": "2026-11-05T00:00:10+00:00"}
        self.record("resource", "one", **fields)
        self.record("resource", "two", **fields)
        summaries = summarize_measurements(self.sessions.trace_dir(self.sessions.load(self.sid)))
        self.assertTrue(summaries["resource_efficiency"][0]["overlapping_intervals"])
        self.assertIsNone(summaries["resource_efficiency"][0]["acquired_per_second"])

    def test_unknown_deaths_and_coverage_stay_unknown(self):
        self.record("combat", "encounter", result="unknown", deaths=None)
        self.record("coverage", "screens", domain="screens", known=["a", "b"], explored=["a"], total=None)
        report = evaluate(self.sessions, self.sid)["report"]
        self.assertIsNone(report["combat"]["observed_deaths"])
        self.assertEqual(report["combat"]["death_count_unknown_encounters"], 1)
        self.assertIsNone(report["exploration"]["coverage_rate"])

    def test_resource_samples_require_consistent_positive_intervals(self):
        with self.assertRaises(GamectlError):
            self.record("resource", "bad", resource="energy", unit="point", acquired=3, spent=0,
                        duration_seconds=20, started_at="2026-11-05T00:00:00+00:00", ended_at="2026-11-05T00:00:10+00:00")
