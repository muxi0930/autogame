"""Versioned game-specific candidates, evidence reviews, and explicit activation."""
from pathlib import Path

from .common import GamectlError, append_json, identifier, new_id, now, read_events, read_json, write_json
from .records import Records


def bundle_files(data):
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise GamectlError("INVALID_SKILL", "files 应为相对路径到完整文本的非空映射")
    for name, content in files.items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or not path.parts or path.as_posix() != name or not isinstance(content, str):
            raise GamectlError("INVALID_SKILL", "候选文件需使用无上级跳转的相对路径和文本内容")
    return files


class SkillLifecycle:
    def __init__(self, sessions):
        self.sessions = sessions
        self.records = Records(sessions)

    def directory(self, state):
        return self.sessions.root / "games" / state["game_id"] / "skills"

    def candidate(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            skill_id = identifier(data["skill_id"])
            files = bundle_files(data)
            if not isinstance(data.get("applicable_conditions"), dict) or not data.get("reason") or not data.get("exit_conditions"):
                raise GamectlError("INVALID_SKILL", "候选需要适用条件、退出条件和变更原因")
            cases = data.get("required_cases")
            if not isinstance(cases, list) or not cases or len(set(cases)) != len(cases):
                raise GamectlError("INVALID_SKILL", "required_cases 需要非空且不重复的回归案例标识")
            for case in cases:
                identifier(case)
            if data.get("entrypoint") not in files:
                raise GamectlError("INVALID_SKILL", "entrypoint 必须属于候选文件")
            game = self.sessions.root / "games" / state["game_id"]
            dependencies = {}
            for kid in data.get("knowledge_ids", []):
                knowledge = read_json(game / "knowledge" / f"{identifier(kid)}.json")
                dependencies[kid] = knowledge["revision"]
            directory = self.directory(state)
            active_path = directory / "active.json"
            active = read_json(active_path) if active_path.exists() else {}
            record = {**data, "candidate_id": new_id("candidate"), "game_id": state["game_id"],
                      "game_version": state["game_version"], "created_at": now(), "status": "candidate",
                      "knowledge_revisions": dependencies, "base_candidate_id": active.get(skill_id),
                      "evidence": self.records.observations(state, data.get("observation_ids"))}
            path = directory / "candidates" / record["candidate_id"]
            for name, content in files.items():
                target = path / "files" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            write_json(path / "candidate.json", record)
            return {"candidate_path": self.sessions.reference(path / "candidate.json"), "candidate": record}

    def validate(self, sid, candidate_id, data):
        with self.sessions.locked(sid, active=False) as state:
            directory = self.directory(state) / "candidates" / identifier(candidate_id)
            candidate = read_json(directory / "candidate.json")
            if candidate["game_version"] != state["game_version"] or data.get("applicable_conditions") != candidate["applicable_conditions"]:
                raise GamectlError("CONDITIONS_MISMATCH", "回归必须匹配候选版本和适用条件")
            if data.get("case") not in candidate["required_cases"] or data.get("result") not in {"pass", "fail", "unknown"} or not data.get("reason"):
                raise GamectlError("INVALID_REGRESSION", "需要已声明的案例、pass/fail/unknown 和原因")
            self.check_files(directory, candidate)
            evidence = self.records.observations(state, data.get("observation_ids"))
            actions = list(dict.fromkeys(data.get("action_ids", [])))
            if data["result"] == "pass" and not actions:
                raise GamectlError("EVIDENCE_REQUIRED", "技能通过需要实际执行动作")
            if data["result"] == "pass" and any(v["case"] != data["case"] and v["result"] == "pass" and
                    set(v["action_ids"]) & set(actions) for v in read_events(directory / "validations.jsonl")):
                raise GamectlError("NONINDEPENDENT_VALIDATION", "不同回归案例不能重复使用同一动作作为通过证据")
            for aid in actions:
                path, action = self.records.find(state, aid)
                if data["result"] == "pass" and (action["action_status"] != "succeeded" or action["verification_status"] != "success"):
                    raise GamectlError("UNVERIFIED_ACTION", "通过案例中的动作需要控制成功及游戏验证成功")
                if data["result"] == "pass" and action.get("verification", {}).get("observation_id") not in data["observation_ids"]:
                    raise GamectlError("INVALID_EVIDENCE", "案例必须包含动作实际核实所用的观测")
                if action["started_at"] < candidate["created_at"]:
                    raise GamectlError("STALE_EVIDENCE", "候选创建前的动作不能证明候选回归通过")
                evidence.append(self.sessions.reference(path))
            record = {**data, "validation_id": new_id("validation"), "candidate_id": candidate_id,
                      "session_id": sid, "at": now(), "evidence": evidence, "action_ids": actions}
            append_json(directory / "validations.jsonl", record)
            return record

    def check_files(self, directory, candidate):
        for name, content in candidate["files"].items():
            if (directory / "files" / name).read_text(encoding="utf-8") != content:
                raise GamectlError("CANDIDATE_CHANGED", "候选文件已被修改，创建新候选后重新回归")

    def activate(self, sid, candidate_id):
        with self.sessions.locked(sid, active=False) as state:
            directory = self.directory(state)
            path = directory / "candidates" / identifier(candidate_id)
            candidate = read_json(path / "candidate.json")
            if candidate["game_version"] != state["game_version"]:
                raise GamectlError("VERSION_MISMATCH", "候选不适用当前游戏版本")
            self.check_files(path, candidate)
            validations = {v["case"]: v for v in read_events(path / "validations.jsonl")}
            if any(validations.get(case, {}).get("result") != "pass" for case in candidate["required_cases"]):
                raise GamectlError("REGRESSION_REQUIRED", "全部所需案例最新结果通过后才能启用")
            for validation in validations.values():
                self.records.evidence(state, validation["evidence"])
            game = self.sessions.root / "games" / state["game_id"]
            for kid, revision in candidate["knowledge_revisions"].items():
                knowledge = read_json(game / "knowledge" / f"{kid}.json")
                if (knowledge["revision"] != revision or knowledge.get("game_version") != state["game_version"] or
                        knowledge["status"] not in {"probable", "confirmed"} or knowledge.get("unresolved_conflicts")):
                    raise GamectlError("KNOWLEDGE_CHANGED", "依赖知识变化或未获支持，创建新候选重新回归")
            active_path = directory / "active.json"
            active = read_json(active_path) if active_path.exists() else {}
            if active.get(candidate["skill_id"]) == candidate_id:
                return {"candidate_id": candidate_id, "status": "active", "changed": False}
            if active.get(candidate["skill_id"]) != candidate["base_candidate_id"]:
                raise GamectlError("REVISION_CONFLICT", "正式技能已更新，重新创建候选并合并")
            active[candidate["skill_id"]] = candidate_id
            write_json(active_path, active)
            append_json(directory / "history.jsonl", {"at": now(), "skill_id": candidate["skill_id"],
                        "previous": candidate["base_candidate_id"], "active": candidate_id,
                        "validation_ids": [v["validation_id"] for v in validations.values()]})
            entries = []
            for skill_id, cid in sorted(active.items()):
                selected = read_json(directory / "candidates" / cid / "candidate.json")
                entries.append(f"- [{skill_id}](candidates/{cid}/files/{selected['entrypoint']}) — "
                               f"版本 {selected['game_version']}；条件 {selected['applicable_conditions']}")
            (directory / "MANAGED.md").write_text("# 已启用技能\n\n" + "\n".join(entries) + "\n", encoding="utf-8")
            index = directory / "INDEX.md"
            content = index.read_text(encoding="utf-8") if index.exists() else "# 游戏专属技能索引\n"
            if "[已启用技能](MANAGED.md)" not in content:
                index.write_text(content + "\n[已启用技能](MANAGED.md)（版本与当前条件需逐次核实）。\n", encoding="utf-8")
            return {"candidate_id": candidate_id, "status": "active", "entrypoint": self.sessions.reference(path / "files" / candidate["entrypoint"])}
