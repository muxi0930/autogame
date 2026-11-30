from tools.gamectl.lib.common import GamectlError
from tools.gamectl.lib.maps import Maps
from tests.support import Harness


class MapTests(Harness):
    def sample(self, **changes):
        observation = self.observe()
        oid = observation["observation_id"]
        return {"map_id": "area", "scope": "instance", "instance_id": "round-1",
                "coordinate_system": "topological", "known_total_regions": None,
                "nodes": [{"id": name, "type": "region", "explored": True,
                           "position": None, "observation_ids": [oid]} for name in ("a", "b", "c")],
                "connections": [{"from": "a", "to": "b", "status": "probable", "observation_ids": [oid]},
                                {"from": "b", "to": "c", "status": "probable", "observation_ids": [oid]}],
                **changes}

    def test_directed_route_and_confidence_filter(self):
        maps = Maps(self.sessions)
        maps.record(self.sid, self.sample())
        self.assertIsNone(maps.route(self.sid, "area", "a", "c", instance_id="round-1")["route"])
        route = maps.route(self.sid, "area", "a", "c", instance_id="round-1", allow_probable=True)
        self.assertEqual(route["route"], ["a", "b", "c"])
        self.assertFalse(route["executed"])
        self.assertIsNone(maps.route(self.sid, "area", "c", "a", instance_id="round-1", allow_probable=True)["route"])

    def test_instance_and_revision_are_not_interchangeable(self):
        maps = Maps(self.sessions)
        data = self.sample()
        maps.record(self.sid, data)
        with self.assertRaises(GamectlError):
            maps.show(self.sid, "area", "round-2")
        with self.assertRaisesRegex(GamectlError, "最新修订"):
            maps.record(self.sid, data)
        result = maps.record(self.sid, {**data, "expected_revision": 1})
        self.assertEqual(result["map"]["revision"], 2)

    def test_confirmation_needs_independent_matching_experiments(self):
        maps = Maps(self.sessions)
        data = self.sample()
        conditions = {"map_id": "area", "instance_id": "round-1", "from": "a", "to": "b"}
        experiments, observations = [], []
        for _ in range(2):
            before = self.observe()
            action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
            self.annotate(action, action=action)
            experiment = self.records.experiment(self.sid, {
                "hypothesis": "a connects to b", "conditions": conditions, "result": "supported",
                "before_observation_id": before["observation_id"], "after_observation_id": action["observation_id"],
                "action_id": action["action_id"], "reason": "fixture transition"})
            experiments.append(experiment["experiment_id"])
            observations.append(action["observation_id"])
        edge = {"from": "a", "to": "b", "status": "confirmed", "observation_ids": observations,
                "applicable_conditions": conditions, "experiments": experiments[:1] * 2}
        with self.assertRaises(GamectlError):
            maps.record(self.sid, {**data, "connections": [edge]})
        maps.record(self.sid, {**data, "connections": [{**edge, "experiments": experiments}]})
        self.assertEqual(maps.route(self.sid, "area", "a", "b", instance_id="round-1")["route"], ["a", "b"])

    def test_old_version_and_unviewed_evidence_are_rejected(self):
        maps = Maps(self.sessions)
        maps.record(self.sid, self.sample())
        state = self.sessions.load(self.sid)
        state["game_version"] = "2"
        self.sessions.save(state)
        with self.assertRaises(GamectlError):
            maps.route(self.sid, "area", "a", "b", instance_id="round-1", allow_probable=True)
        observation = self.controller.observe(self.sid)
        with self.assertRaises(GamectlError):
            self.records.observations(self.sessions.load(self.sid), [observation["observation_id"]])
