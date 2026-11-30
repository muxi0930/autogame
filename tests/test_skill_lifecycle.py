from tools.gamectl.lib.common import GamectlError, read_json
from tools.gamectl.lib.skills import SkillLifecycle
from tools.gamectl.lib.proposals import Proposals
from tests.support import Harness


class SkillLifecycleTests(Harness):
    def candidate(self):
        observation = self.observe()
        return SkillLifecycle(self.sessions).candidate(self.sid, {
            "skill_id": "interaction", "reason": "fixture", "applicable_conditions": {"scene": "fixture"},
            "exit_conditions": ["done"], "required_cases": ["first", "second"], "knowledge_ids": [],
            "observation_ids": [observation["observation_id"]], "entrypoint": "SKILL.md",
            "files": {"SKILL.md": "fixture operation\n"}})["candidate"]

    def validation(self, cid, case, result="pass"):
        self.observe()
        action = self.controller.action(self.sid, "tap", {"x": 1, "y": 1}, observe=True, coordinate_space="native")
        self.annotate(action, action=action)
        return SkillLifecycle(self.sessions).validate(self.sid, cid, {
            "case": case, "result": result, "reason": "fixture evidence", "applicable_conditions": {"scene": "fixture"},
            "action_ids": [action["action_id"]], "observation_ids": [action["observation_id"]]})

    def test_unverified_candidate_cannot_replace_formal_skill(self):
        lifecycle = SkillLifecycle(self.sessions)
        candidate = self.candidate()
        cid = candidate["candidate_id"]
        with self.assertRaises(GamectlError):
            lifecycle.activate(self.sid, cid)
        self.validation(cid, "first")
        with self.assertRaises(GamectlError):
            lifecycle.activate(self.sid, cid)
        self.validation(cid, "second")
        lifecycle.activate(self.sid, cid)
        directory = lifecycle.directory(self.sessions.load(self.sid))
        self.assertEqual(read_json(directory / "active.json"), {"interaction": cid})
        self.assertIn("MANAGED.md", (directory / "INDEX.md").read_text())

    def test_latest_failure_and_modified_candidate_block_activation(self):
        lifecycle = SkillLifecycle(self.sessions)
        cid = self.candidate()["candidate_id"]
        self.validation(cid, "first")
        self.validation(cid, "second")
        self.validation(cid, "second", "fail")
        with self.assertRaises(GamectlError):
            lifecycle.activate(self.sid, cid)
        path = lifecycle.directory(self.sessions.load(self.sid)) / "candidates" / cid / "files/SKILL.md"
        path.write_text("changed after regression")
        with self.assertRaises(GamectlError):
            self.validation(cid, "second")

    def test_reusing_an_action_does_not_pass_another_case(self):
        lifecycle = SkillLifecycle(self.sessions)
        cid = self.candidate()["candidate_id"]
        first = self.validation(cid, "first")
        with self.assertRaises(GamectlError):
            lifecycle.validate(self.sid, cid, {**first, "case": "second"})

    def test_generic_proposal_needs_actual_decision_and_regression(self):
        observation = self.observe()
        proposals = Proposals(self.sessions)
        evidence = [observation["screenshot_path"]]
        pending = proposals.record(self.sid, {"skill_name": "sample", "reason": "fixture",
            "evidence": evidence, "files": {"SKILL.md": "new instructions\n"}, "regressions": []})["proposal"]
        with self.assertRaises(GamectlError):
            proposals.apply(self.sid, pending["proposal_id"])
        proposals.decide(self.sid, pending["proposal_id"], {
            "decision": "approved", "user_reference": "fixture approval", "reason": "fixture"})
        with self.assertRaises(GamectlError):
            proposals.apply(self.sid, pending["proposal_id"])
        self.assertFalse((self.root / ".agents/skills/sample/SKILL.md").exists())

    def test_proposal_refuses_changed_base(self):
        observation = self.observe()
        proposals = Proposals(self.sessions)
        evidence = [observation["screenshot_path"]]
        proposal = proposals.record(self.sid, {"skill_name": "sample", "reason": "fixture", "evidence": evidence,
            "files": {"SKILL.md": "candidate\n"}, "regressions": [{"case": "fixture", "result": "pass", "evidence": evidence}]})["proposal"]
        proposals.decide(self.sid, proposal["proposal_id"], {
            "decision": "approved", "user_reference": "fixture approval", "reason": "fixture"})
        target = self.root / ".agents/skills/sample/SKILL.md"
        target.parent.mkdir(parents=True)
        target.write_text("someone else's change\n")
        with self.assertRaises(GamectlError):
            proposals.apply(self.sid, proposal["proposal_id"])
        self.assertEqual(target.read_text(), "someone else's change\n")
