"""Reviewable generic Skill changes; recording a proposal never applies it."""
import difflib

from .common import GamectlError, file_lock, identifier, new_id, now, read_json, write_json
from .records import Records
from .skills import bundle_files


class Proposals:
    def __init__(self, sessions):
        self.sessions = sessions

    def directory(self, state):
        return self.sessions.root / "games" / state["game_id"] / "reports" / "proposals"

    def record(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            skill = identifier(data["skill_name"])
            files = bundle_files(data)
            if not data.get("reason") or not isinstance(data.get("regressions"), list):
                raise GamectlError("INVALID_PROPOSAL", "需要原因和回归结果列表；未验证时用空列表")
            records = Records(self.sessions)
            evidence = records.evidence(state, data.get("evidence"))
            for row in data["regressions"]:
                if row.get("result") not in {"pass", "fail", "unknown"} or not row.get("case"):
                    raise GamectlError("INVALID_REGRESSION", "回归需要案例和 pass/fail/unknown")
                records.evidence(state, row.get("evidence"))
            base = self.sessions.root / ".agents" / "skills" / skill
            originals, changes = {}, []
            for name, content in files.items():
                target = base / name
                if not target.resolve().is_relative_to(base.resolve()):
                    raise GamectlError("INVALID_SKILL", "目标必须位于指定 Skill 内")
                originals[name] = target.read_text(encoding="utf-8") if target.exists() else None
                changes.extend(difflib.unified_diff((originals[name] or "").splitlines(keepends=True),
                                                   content.splitlines(keepends=True), fromfile=f"a/{skill}/{name}",
                                                   tofile=f"b/{skill}/{name}"))
            proposal = {**data, "proposal_id": new_id("proposal"), "created_at": now(), "status": "proposed",
                        "game_id": state["game_id"], "base_files": originals, "evidence": evidence,
                        "diff": "".join(changes), "approval": None}
            path = self.directory(state) / f"{proposal['proposal_id']}.json"
            write_json(path, proposal)
            path.with_suffix(".diff").write_text(proposal["diff"], encoding="utf-8")
            return {"proposal_path": self.sessions.reference(path), "proposal": proposal}

    def decide(self, sid, proposal_id, data):
        with self.sessions.locked(sid, active=False) as state:
            path = self.directory(state) / f"{identifier(proposal_id)}.json"
            proposal = read_json(path)
            if proposal["status"] != "proposed":
                raise GamectlError("INVALID_TRANSITION", "仅待审提案可记录用户决定")
            if data.get("decision") not in {"approved", "rejected"} or not data.get("user_reference") or not data.get("reason"):
                raise GamectlError("APPROVAL_REQUIRED", "必须记录用户明确决定、原始消息引用及说明；不能代用户批准")
            proposal.update(status=data["decision"], approval={**data, "at": now()})
            write_json(path, proposal)
            return proposal

    def apply(self, sid, proposal_id):
        with self.sessions.locked(sid, active=False) as state:
            with file_lock(self.sessions.root / ".skill-update.lock"):
                path = self.directory(state) / f"{identifier(proposal_id)}.json"
                proposal = read_json(path)
                if proposal["status"] not in {"approved", "applying"} or not proposal.get("approval"):
                    raise GamectlError("APPROVAL_REQUIRED", "通用 Skill 更新必须先取得用户对具体提案的明确确认")
                if not proposal["regressions"] or any(r["result"] != "pass" for r in proposal["regressions"]):
                    raise GamectlError("REGRESSION_REQUIRED", "通用 Skill 运行期更新需相关回归全部通过")
                records = Records(self.sessions)
                records.evidence(state, proposal["evidence"])
                for row in proposal["regressions"]:
                    records.evidence(state, row["evidence"])
                base = self.sessions.root / ".agents" / "skills" / proposal["skill_name"]
                for name, original in proposal["base_files"].items():
                    target = base / name
                    current = target.read_text(encoding="utf-8") if target.exists() else None
                    if current != original and not (proposal["status"] == "applying" and current == proposal["files"][name]):
                        raise GamectlError("REVISION_CONFLICT", "正式 Skill 已变化，需重新生成差异并确认")
                proposal.update(status="applying", apply_started_at=proposal.get("apply_started_at") or now())
                write_json(path, proposal)
                for name, content in proposal["files"].items():
                    target = base / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_name(f".{target.name}.{proposal_id}.tmp")
                    temporary.write_text(content, encoding="utf-8")
                    temporary.replace(target)
                proposal.update(status="applied", applied_at=now())
                write_json(path, proposal)
                return proposal
