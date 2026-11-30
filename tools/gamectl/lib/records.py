"""Evidence-bound annotations, checkpoints, experiments, and knowledge."""
from pathlib import Path

from .common import GamectlError, append_json, identifier, new_id, now, read_events, read_json, write_json


class Records:
    def __init__(self, sessions):
        self.sessions = sessions

    def evidence(self, state, paths):
        if not isinstance(paths, list) or not paths:
            raise GamectlError("EVIDENCE_REQUIRED", "必须提供实际证据路径列表")
        base = (self.sessions.root / "games" / state["game_id"]).resolve()
        result = []
        for item in paths:
            path = Path(item)
            if path.is_absolute():
                raise GamectlError("INVALID_EVIDENCE", "证据使用相对项目根目录的路径")
            path = (self.sessions.root / path).resolve()
            if not path.is_relative_to(base) or not path.is_file():
                raise GamectlError("INVALID_EVIDENCE", f"证据必须是当前游戏内可读取的文件: {item}")
            result.append(self.sessions.reference(path))
        return result

    def find(self, state, record_id):
        identifier(record_id)
        matches = list((self.sessions.root / "games" / state["game_id"] / "traces").glob(f"*/{record_id}.json"))
        if len(matches) != 1:
            raise GamectlError("RECORD_NOT_FOUND", f"记录不存在或不唯一: {record_id}")
        return matches[0], read_json(matches[0])

    def observations(self, state, ids):
        """Resolve viewed observations without treating the annotation as proof of meaning."""
        if not isinstance(ids, list) or not ids:
            raise GamectlError("EVIDENCE_REQUIRED", "需要已实际看图并标注的 observation_ids")
        evidence = []
        for oid in dict.fromkeys(ids):
            path, observation = self.find(state, oid)
            if observation.get("game_version") != state["game_version"] or observation.get("package_name") != state["package_name"]:
                raise GamectlError("CONDITIONS_MISMATCH", "观测版本或应用与会话不符")
            viewed = any(a.get("observation_id") == oid and a.get("image_viewed") is True
                         for a in read_events(path.parent / "annotations.jsonl"))
            if not viewed or not observation.get("screenshot_path"):
                raise GamectlError("IMAGE_NOT_VIEWED", "证据观测尚未看图标注")
            evidence.extend([self.sessions.reference(path), observation["screenshot_path"]])
        return self.evidence(state, list(dict.fromkeys(evidence)))

    def annotate(self, sid, oid, data):
        with self.sessions.locked(sid, record_only=True) as state:
            return self._annotate(state, oid, data)

    def close_action(self, sid, aid, *, user_approved=False, authorization="", reason=""):
        if user_approved is not True or not isinstance(authorization, str) or not authorization.strip():
            raise GamectlError("AUTHORIZATION_REQUIRED", "必须取得用户明确授权并提供授权说明")
        if not isinstance(reason, str) or not reason.strip():
            raise GamectlError("REASON_REQUIRED", "必须说明人工关闭未决动作的原因")
        with self.sessions.locked(sid, record_only=True) as state:
            if aid != state["pending_action_id"] and aid not in state["unresolved_actions"]:
                raise GamectlError("ACTION_NOT_PENDING", "仅可关闭当前会话持有的指定未决动作")
            path, action = self.find(state, aid)
            if action["verification_status"] not in {"unverified", "unknown"}:
                raise GamectlError("ALREADY_VERIFIED", "动作已有确定结果，不能人工覆盖")
            resolution = {"kind": "user_authorized_close", "result": "failure", "at": now(),
                          "session_id": sid, "actor": state.get("controller_actor", "main"),
                          "user_approved": True, "authorization": authorization.strip(), "reason": reason.strip(),
                          "previous_verification_status": action["verification_status"]}
            action["verification_status"] = "failure"
            action["resolution"] = resolution
            write_json(path, action)
            if state["pending_action_id"] == aid:
                state["pending_action_id"] = None
            state["unresolved_actions"] = [item for item in state["unresolved_actions"] if item != aid]
            self.sessions.event(state, "action_closed", action_id=aid, resolution=resolution)
            self.sessions.save(state)
            return {"action_id": aid, "verification_status": "failure", "resolution": resolution,
                    "pending_action_id": state["pending_action_id"], "unresolved_actions": state["unresolved_actions"]}

    def _annotate(self, state, oid, data):
        path, observation = self.find(state, oid)
        if data.get("image_viewed") is not True:
            raise GamectlError("IMAGE_NOT_VIEWED", "实际加载截图后才可提交 image_viewed=true")
        if not isinstance(data.get("state"), dict) or not isinstance(data.get("condition_key"), str):
            raise GamectlError("INVALID_ANNOTATION", "需要 state 对象和稳定的 condition_key")
        verification = data.get("verification")
        if verification:
            apath, action = self.find(state, verification["action_id"])
            if verification.get("result") not in {"success", "failure", "unknown"} or not verification.get("reason"):
                raise GamectlError("INVALID_VERIFICATION", "核实必须包含 success/failure/unknown 和理由")
            if observation["captured_at"] <= action["started_at"]:
                raise GamectlError("STALE_EVIDENCE", "不能用动作之前的截图核实动作结果")
            if action["verification_status"] not in {"unverified", "unknown"}:
                raise GamectlError("ALREADY_VERIFIED",
                                   "动作已核实或已人工关闭，不能重复覆盖。重新 state show，跳过旧 verification；"
                                   "本次标注未保存，需去掉旧 verification 后补交当前图标注。"
                                   "无当前未决且完成观察核对时主动 checkpoint recovery_confirmed=true 并继续，无需重复授权。"
                                   "实际反例请保存新实验，人工关闭动作不作实验依据。",
                                   details={"action_id": action["action_id"],
                                            "verification_status": action["verification_status"],
                                            "resolution_kind": action.get("resolution", {}).get("kind"),
                                            "pending_action_id": state["pending_action_id"],
                                            "unresolved_actions": state["unresolved_actions"],
                                            "recovery_required": state["recovery_required"]})
            action["verification_status"] = verification["result"]
            action["verification"] = {**verification, "observation_id": oid, "at": now(),
                                      "evidence": [observation["screenshot_path"]]}
            write_json(apath, action)
            blocked = verification.get("blocked_reason")
            key = action["failure_key"]
            if verification["result"] == "failure" and not blocked:
                state["failure_streak"] = {key: state["failure_streak"].get(key, 0) + 1}
            elif verification["result"] == "success":
                state["failure_streak"] = {}
            if verification["result"] != "unknown":
                if state["pending_action_id"] == action["action_id"]:
                    state["pending_action_id"] = None
                state["unresolved_actions"] = [a for a in state["unresolved_actions"] if a != action["action_id"]]
            if blocked:
                state["blocked_reason"] = blocked
            self.sessions.event(state, "verification", **action["verification"])
        annotation = {"annotation_id": new_id("annotation"), "at": now(), "observation_id": oid,
                      "screenshot_path": observation["screenshot_path"], **data}
        append_json(path.parent / "annotations.jsonl", annotation)
        if oid == state["observation_id"]:
            state["state_estimate"] = {**data["state"], "condition_key": data["condition_key"],
                                       "observation_id": oid, "observed_at": observation["captured_at"],
                                       "evidence": [observation["screenshot_path"]],
                                       "uncertainties": data.get("uncertainties", [])}
            if data.get("strategy_update"):
                state["failure_streak"] = {}
                self.sessions.event(state, "strategy_updated", reason=data["strategy_update"], observation_id=oid)
        self.sessions.event(state, "annotation", annotation_id=annotation["annotation_id"], observation_id=oid)
        self.sessions.save(state)
        return annotation

    def checkpoint(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            allowed = {"active_task", "blocked_reason", "knowledge_used", "human_adaptation", "recovery_confirmed"}
            if set(data) - allowed:
                raise GamectlError("INVALID_CHECKPOINT", "检查点只可更新目标、阻碍、知识引用、人工适配和恢复确认")
            task = {**state["active_task"], **data.get("active_task", {})}
            if task.get("result") not in {None, "success", "failure", "unknown"}:
                raise GamectlError("INVALID_TASK_RESULT", "目标结果应为 success/failure/unknown/null")
            if task.get("evidence"):
                task["evidence"] = self.evidence(state, task["evidence"])
            blocked = data.get("blocked_reason")
            if blocked and blocked.get("evidence"):
                self.evidence(state, blocked["evidence"])
            if any(Path(item).is_absolute() for item in data.get("knowledge_used", [])):
                raise GamectlError("RELATIVE_PATH_REQUIRED", "知识引用使用相对项目根目录的路径")
            if task.get("result") in {"success", "failure"}:
                if not task.get("completion_criteria"):
                    raise GamectlError("CRITERIA_REQUIRED", "必须记录完成条件")
                task["evidence"] = self.evidence(state, task.get("evidence"))
                if task["result"] == "success" and (state["pending_action_id"] or state["unresolved_actions"]):
                    raise GamectlError("PENDING_ACTION", "未决动作未核实，不能宣布目标完成")
            if data.get("recovery_confirmed"):
                self.sessions.check(state)
                if not state["state_estimate"] or state["unresolved_actions"]:
                    raise GamectlError("RECOVERY_UNVERIFIED", "恢复前必须看图标注并核实未决动作")
                state["recovery_required"] = False
            state["active_task"] = task
            for field in ("blocked_reason", "knowledge_used", "human_adaptation"):
                if field in data:
                    state[field] = data[field]
            self.sessions.event(state, "checkpoint", changes=data)
            self.sessions.save(state)
            return state

    def experiment(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            for key in ("hypothesis", "conditions", "before_observation_id", "after_observation_id", "action_id", "result", "reason"):
                if key not in data:
                    raise GamectlError("INVALID_EXPERIMENT", f"缺少 {key}")
            if data["result"] not in {"supported", "refuted", "inconclusive"}:
                raise GamectlError("INVALID_EXPERIMENT", "实验结果必须为 supported/refuted/inconclusive")
            before_path, before = self.find(state, data["before_observation_id"])
            after_path, after = self.find(state, data["after_observation_id"])
            action_path, action = self.find(state, data["action_id"])
            if action.get("resolution", {}).get("kind") == "user_authorized_close":
                raise GamectlError("INVALID_EXPERIMENT", "人工关闭的动作不能作为游戏机制实验依据")
            if before.get("game_version") != state["game_version"] or after.get("game_version") != state["game_version"]:
                raise GamectlError("VERSION_MISMATCH", "旧版本观测不能被登记为当前版本实验")
            if action["before_observation_id"] != data["before_observation_id"] or after["captured_at"] <= action["started_at"]:
                raise GamectlError("INVALID_EXPERIMENT", "实验动作与前后观测不匹配")
            record = {**data, "experiment_id": new_id("experiment"), "at": now(), "session_id": sid,
                      "game_id": state["game_id"], "game_version": state["game_version"],
                      "evidence": [self.sessions.reference(p) for p in (before_path, action_path, after_path)] + [
                                   before["screenshot_path"], after["screenshot_path"]]}
            self.evidence(state, record["evidence"])
            append_json(self.sessions.root / "games" / state["game_id"] / "experiments" / "records.jsonl", record)
            return record

    def knowledge(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            kid = identifier(data["id"])
            status = data.get("status")
            if status not in {"hypothesis", "probable", "confirmed", "rejected"} or not data.get("statement") or not isinstance(data.get("applicable_conditions"), dict):
                raise GamectlError("INVALID_KNOWLEDGE", "需要陈述、适用条件和有效可信度")
            game = self.sessions.root / "games" / state["game_id"]
            experiments = {e["experiment_id"]: e for e in read_events(game / "experiments" / "records.jsonl")}
            ids = list(dict.fromkeys(data.get("experiments", [])))
            if any(eid not in experiments for eid in ids):
                raise GamectlError("INVALID_EVIDENCE", "存在未找到的实验")
            rows = [experiments[eid] for eid in ids]
            supported = {e["action_id"] for e in rows if e["result"] == "supported"}
            refuted = [e for e in rows if e["result"] == "refuted"]
            if status == "confirmed" and (len(supported) < 2 or refuted or data.get("unresolved_conflicts")):
                raise GamectlError("UNCONFIRMED_KNOWLEDGE", "confirmed 需要至少两次独立动作验证且无未解决反例")
            if status == "probable" and not supported:
                raise GamectlError("EVIDENCE_REQUIRED", "probable 需要直接实验支持")
            if status == "rejected" and not refuted:
                raise GamectlError("EVIDENCE_REQUIRED", "rejected 需要反例实验")
            if any(e["game_version"] != state["game_version"] or e["conditions"] != data["applicable_conditions"] for e in rows):
                raise GamectlError("CONDITIONS_MISMATCH", "知识与实验必须具有相同版本及适用条件")
            directory = game / "knowledge"
            path = directory / f"{kid}.json"
            previous = read_json(path) if path.exists() else None
            if previous and status == "confirmed":
                previous_counterexamples = any(experiments.get(eid, {}).get("result") == "refuted"
                                               for eid in previous.get("experiments", []))
                has_conflict = previous.get("unresolved_conflicts") or previous.get("status") == "rejected" or previous_counterexamples
                if has_conflict and (not data.get("conflict_resolution") or not set(ids) - set(previous.get("experiments", []))):
                    raise GamectlError("UNRESOLVED_CONFLICT", "既有反例需保留解决说明并补充新实验，不能删掉引用绕过重新验证")
            evidence = list(dict.fromkeys(p for row in rows for p in row["evidence"]))
            if evidence:
                self.evidence(state, evidence)
            record = {**data, "game_id": state["game_id"], "game_version": state["game_version"],
                      "experiments": ids, "verified_count": len(supported), "evidence": evidence,
                      "updated_at": now(), "revision": previous["revision"] + 1 if previous else 1}
            if previous:
                append_json(directory / "history.jsonl", previous)
            write_json(path, record)
            entries = [read_json(p) for p in sorted(directory.glob("*.json"))]
            (directory / "INDEX.md").write_text("# 游戏知识索引\n\n" + "\n".join(
                f"- [{e['id']}]({e['id']}.json) — {e['status']}：{e['statement']}" for e in entries) + "\n", encoding="utf-8")
            return record
