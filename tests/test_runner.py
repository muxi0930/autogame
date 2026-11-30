import sys

from tools.gamectl.lib.common import read_events
from tools.gamectl.lib.runner import supervise
from tests.support import Harness, ROOT


class RunnerTests(Harness):
    def run_agent(self, body):
        observation = self.observe()
        source = f"""import json, sys
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from tools.gamectl.lib.session import Sessions
from tools.gamectl.lib.records import Records
sessions = Sessions({str(self.root)!r}, {str(self.runtime)!r})
sid = {self.sid!r}
records = Records(sessions)
evidence = [{observation['screenshot_path']!r}]
counter = Path({str(self.root / 'attempts')!r})
attempt = int(counter.read_text()) + 1 if counter.exists() else 1
counter.write_text(str(attempt))
print(json.dumps({{'type': 'fixture.attempt', 'attempt': attempt}}), flush=True)
{body}
"""
        return supervise(self.sessions, self.sessions.load(self.sid), [sys.executable, "-c", source],
                         prompt="Continue the authorized fixture goal.")

    def test_premature_exit_continues_same_session_until_goal_is_recorded(self):
        deadline = self.sessions.load(self.sid)["deadline_epoch"]
        result = self.run_agent('''
if attempt == 1:
    records.checkpoint(sid, {"active_task": {"completed_steps": ["first step"]}})
else:
    records.checkpoint(sid, {"active_task": {"result": "success",
        "completion_criteria": "fixture complete", "evidence": evidence}})
''')
        self.assertEqual(result["reason"], "completed")
        self.assertEqual(result["agent_attempts"], 2)
        self.assertEqual(result["task_result"], "success")
        self.assertEqual(self.sessions.load(self.sid)["deadline_epoch"], deadline)
        events = read_events(self.sessions.trace_dir(self.state) / "events.jsonl")
        self.assertEqual(sum(e["event"] == "session_started" for e in events), 1)
        self.assertEqual(sum(e["event"] == "agent_continuation" for e in events), 1)
        logs = read_events(self.sessions.trace_dir(self.state) / "agent.jsonl")
        self.assertEqual([e["attempt"] for e in logs], [1, 2])

    def test_repeated_reports_without_progress_stop_as_agent_stalled(self):
        result = self.run_agent('print("{}", flush=True)')
        self.assertEqual(result["reason"], "agent_stalled")
        self.assertEqual(result["command_status"], "error")
        self.assertEqual(result["agent_attempts"], 3)
        self.assertIsNone(result["task_result"])
        self.assertTrue(self.sessions.stop_path(self.sid).exists())

    def test_documented_blocker_with_no_alternative_is_valid_exit(self):
        result = self.run_agent('''
records.checkpoint(sid, {"blocked_reason": {"kind": "resource_shortage",
    "details": "fixture: need 8, have 2; no related task available",
    "no_feasible_tasks": True, "evidence": evidence}})
''')
        self.assertEqual(result["reason"], "blocked")
        self.assertEqual(result["agent_attempts"], 1)
        self.assertEqual(result["command_status"], "completed")
        self.assertIsNone(result["task_result"])
        self.assertEqual(result["blocked_reason"]["kind"], "resource_shortage")

    def test_thinking_or_missing_blocker_evidence_cannot_end_goal(self):
        for blocker in ({"kind": "thinking", "details": "reviewing progress", "no_feasible_tasks": True},
                        {"kind": "waiting", "details": "need a rest", "no_feasible_tasks": True}):
            with self.subTest(blocker=blocker):
                result = self.run_agent(f'records.checkpoint(sid, {{"blocked_reason": {blocker!r}}})')
                self.assertEqual(result["reason"], "agent_stalled")
                self.sid = self.sessions.start("test", "fake:1")["session_id"]

    def test_pending_action_cannot_be_declared_completed(self):
        result = self.run_agent('''
state = sessions.load(sid)
state["active_task"].update(result="success", completion_criteria="fixture complete", evidence=evidence)
state["pending_action_id"] = "action-still-pending"
sessions.save(state)
''')
        self.assertEqual(result["reason"], "agent_stalled")
        self.assertEqual(result["pending_action_id"], "action-still-pending")

    def test_recorded_terminal_failure_does_not_restart(self):
        result = self.run_agent('''
records.checkpoint(sid, {"active_task": {"result": "failure",
    "completion_criteria": "fixture cannot be completed", "evidence": evidence}})
''')
        self.assertEqual(result["reason"], "task_failed")
        self.assertEqual(result["agent_attempts"], 1)
        self.assertEqual(result["command_status"], "error")

    def test_fresh_progress_resets_consecutive_stall_count(self):
        result = self.run_agent('''
if attempt in (2, 4):
    records.checkpoint(sid, {"active_task": {"completed_steps": [str(attempt)]}})
elif attempt == 6:
    records.checkpoint(sid, {"active_task": {"result": "success",
        "completion_criteria": "fixture complete", "evidence": evidence}})
''')
        self.assertEqual(result["reason"], "completed")
        self.assertEqual(result["agent_attempts"], 6)

    def test_stop_or_process_failure_does_not_restart(self):
        for body, reason in [('sessions.stop(sid, "user_stop")', "stopped"),
                             ('raise SystemExit(2)', "agent_failed")]:
            with self.subTest(reason=reason):
                result = self.run_agent(body)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["agent_attempts"], 1)
                self.sid = self.sessions.start("test", "fake:1")["session_id"]

    def test_ending_unfinished_session_is_rejected_without_reset(self):
        result = self.run_agent('sessions.end(sid)')
        self.assertEqual(result["reason"], "premature_exit")
        self.assertEqual(result["agent_attempts"], 1)
        self.assertEqual(result["command_status"], "error")

    def test_cli_distinguishes_valid_blocked_exit_from_goal_success(self):
        observation = self.observe()
        self.sessions.stop(self.sid)
        agent = self.root / "fake-codex"
        agent.write_text(f'''#!{sys.executable}
import os, sys
sys.path.insert(0, {str(ROOT)!r})
from tools.gamectl.lib.session import Sessions
from tools.gamectl.lib.records import Records
prompt = sys.stdin.read()
assert "阶段汇报" in prompt and "不等待用户回复" in prompt
sessions = Sessions(os.getcwd(), os.environ["GAMECTL_RUNTIME_DIR"])
Records(sessions).checkpoint(os.environ["GAMECTL_SESSION"], {{"blocked_reason": {{
    "kind": "waiting", "details": "fixture timer; no alternative task",
    "no_feasible_tasks": True, "evidence": [{observation['screenshot_path']!r}]}}}})
''')
        agent.chmod(0o755)
        code, result = self.cli("run", "--game", "test", "--device", "fake:1", "--goal", "fixture goal",
                                "--codex", str(agent))
        self.assertEqual(code, 0, result)
        self.assertEqual(result["reason"], "blocked")
        self.assertIsNone(result["task_result"])
