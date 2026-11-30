"""Descriptive paired knowledge comparison with explicit comparability limits."""
from datetime import datetime

from .common import GamectlError, new_id, now, read_events, write_json
from .records import Records


def compare_sessions(sessions, sid, data):
    state = sessions.load(sid)
    baseline = sessions.load(data["baseline_session_id"])
    treatment = sessions.load(data["knowledge_session_id"])
    if baseline["game_id"] != state["game_id"] or treatment["game_id"] != state["game_id"]:
        raise GamectlError("WRONG_GAME", "知识效果对照只能比较同一游戏")
    reasons = []
    if baseline["session_id"] == treatment["session_id"]:
        reasons.append("same_session")
    for field in ("game_version", "package_name", "device_id"):
        if baseline[field] != treatment[field]:
            reasons.append(f"different_{field}")
    for field in ("description", "completion_criteria"):
        if not baseline["active_task"].get(field) or baseline["active_task"].get(field) != treatment["active_task"].get(field):
            reasons.append(f"different_task_{field}")
    conditions = data.get("initial_conditions", {})
    required = {"progress", "resources", "scene", "difficulty"}
    left, right = conditions.get("baseline"), conditions.get("knowledge")
    if not isinstance(left, dict) or not isinstance(right, dict) or not required <= left.keys() or not required <= right.keys():
        reasons.append("missing_initial_conditions")
    elif left != right or any(left[key] is None for key in required):
        reasons.append("different_or_unknown_initial_conditions")
    if baseline.get("knowledge_used") or not treatment.get("knowledge_used"):
        reasons.append("knowledge_treatment_not_established")
    if treatment.get("knowledge_used"):
        try:
            Records(sessions).evidence(treatment, treatment["knowledge_used"])
        except GamectlError:
            reasons.append("missing_knowledge_evidence")
    if baseline.get("human_adaptation") or treatment.get("human_adaptation"):
        reasons.append("human_adaptation")
    if baseline["status"] == "active" or treatment["status"] == "active":
        reasons.append("session_not_finished")
    evidence = []
    for arm, selected in (("baseline", baseline), ("knowledge", treatment)):
        oid = data.get("initial_observations", {}).get(arm)
        records = Records(sessions)
        evidence.extend(records.observations(selected, [oid] if oid else []))
        path, observation = records.find(selected, oid)
        events = read_events(sessions.trace_dir(selected) / "events.jsonl")
        first_input = next((e for e in events if e["event"] == "action_started" and
                            e.get("action") not in {"app_launch", "app_stop"}), None)
        if path.parent != sessions.trace_dir(selected) or (first_input and observation["captured_at"] >= first_input["started_at"]):
            reasons.append(f"{arm}_initial_observation_not_pre_action")
    def stats(selected):
        events = read_events(sessions.trace_dir(selected) / "events.jsonl")
        end = selected.get("ended_at")
        return {"session_id": selected["session_id"], "result": selected["active_task"]["result"],
                "input_calls": sum(e["event"] == "action_started" for e in events),
                "elapsed_seconds": (datetime.fromisoformat(end) - datetime.fromisoformat(selected["started_at"])).total_seconds() if end else None,
                "blocked_reason": selected["blocked_reason"], "knowledge_used": selected["knowledge_used"]}
    report = {"comparison_id": new_id("comparison"), "at": now(), "game_id": state["game_id"],
              "baseline": stats(baseline), "knowledge": stats(treatment), "initial_conditions": conditions,
              "comparable": not reasons, "noncomparability_reasons": reasons, "evidence": evidence,
              "pairs": 1, "causal_improvement_established": False,
              "limitations": "起始条件由已看图记录声明；单对描述性比较不能证明稳定收益，控制会话不证明全新 Codex 聊天隔离"}
    path = sessions.root / "games" / state["game_id"] / "evaluations" / f"{report['comparison_id']}.json"
    write_json(path, report)
    return {"report_path": sessions.reference(path), "report": report}
