"""Offline knowledge consistency reports, not fresh gameplay verification."""
from .common import GamectlError, new_id, now, read_events, read_json, write_json
from .records import Records


def audit_knowledge(sessions, sid):
    with sessions.locked(sid, active=False) as state:
        game = sessions.root / "games" / state["game_id"]
        records = Records(sessions)
        experiments = {row["experiment_id"]: row for row in read_events(game / "experiments" / "records.jsonl")}
        entries = []
        for path in sorted((game / "knowledge").glob("*.json")):
            knowledge = read_json(path)
            issues = []
            ids = knowledge.get("experiments", [])
            rows = [experiments[eid] for eid in ids if eid in experiments]
            if len(rows) != len(ids):
                issues.append("missing_experiment")
            if knowledge.get("game_id") != state["game_id"]:
                issues.append("wrong_game")
            if knowledge.get("game_version") != state["game_version"]:
                issues.append("version_changed")
            if any(row["conditions"] != knowledge.get("applicable_conditions") or
                   row["game_version"] != knowledge.get("game_version") for row in rows):
                issues.append("conditions_mismatch")
            try:
                if knowledge.get("evidence"):
                    records.evidence(state, knowledge["evidence"])
                for row in rows:
                    records.evidence(state, row["evidence"])
            except GamectlError:
                issues.append("missing_evidence")
            supports = {row["action_id"] for row in rows if row["result"] == "supported"}
            counterexamples = [row["experiment_id"] for row in experiments.values()
                               if row["result"] == "refuted" and row["game_version"] == knowledge.get("game_version") and
                               row["conditions"] == knowledge.get("applicable_conditions") and
                               (row["experiment_id"] in ids or row.get("hypothesis") in {r.get("hypothesis") for r in rows})]
            if knowledge["status"] == "confirmed" and (len(supports) < 2 or knowledge.get("unresolved_conflicts")):
                issues.append("confirmation_requirement_not_met")
            if knowledge["status"] in {"confirmed", "probable"} and counterexamples:
                issues.append("counterexample_requires_review")
            if knowledge["status"] == "probable" and not supports:
                issues.append("missing_direct_support")
            entries.append({"id": knowledge["id"], "revision": knowledge["revision"], "issues": issues,
                            "counterexamples": counterexamples, "result": "needs_review" if issues else "consistent"})
        report = {"report_id": new_id("regression"), "game_id": state["game_id"], "at": now(),
                  "kind": "offline_evidence_consistency", "gameplay_verified": False,
                  "entries": entries, "needs_review": sum(bool(e["issues"]) for e in entries)}
        path = game / "reports" / f"{report['report_id']}.json"
        write_json(path, report)
        return {"report_path": sessions.reference(path), "report": report}
