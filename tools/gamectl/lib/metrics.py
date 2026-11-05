"""Explicit gameplay measurements supplement device-level trace statistics."""
from collections import defaultdict
from datetime import datetime
import math

from .common import GamectlError, append_json, identifier, now, read_events
from .records import Records


def latest_measurements(directory):
    latest = {}
    for row in read_events(directory / "measurements.jsonl"):
        latest[(row["kind"], row["id"])] = row
    return list(latest.values())


def record_measurement(sessions, sid, data):
    with sessions.locked(sid, active=False) as state:
        identifier(data["id"])
        kind = data.get("kind")
        if kind not in {"task", "resource", "combat", "coverage"}:
            raise GamectlError("INVALID_MEASUREMENT", "kind 应为 task/resource/combat/coverage")
        record = {**data}
        if kind == "task":
            if not data.get("description") or not data.get("completion_criteria") or data.get("result") not in {None, "success", "failure", "unknown"}:
                raise GamectlError("INVALID_MEASUREMENT", "任务需要描述、完成条件和 result")
        elif kind == "resource":
            for key in ("acquired", "spent", "duration_seconds"):
                value = data.get(key)
                if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
                    raise GamectlError("INVALID_MEASUREMENT", f"{key} 应为有限非负数")
            if not data.get("resource") or not data.get("unit") or data["duration_seconds"] <= 0:
                raise GamectlError("INVALID_MEASUREMENT", "资源名、单位和正采样时长必填；净增量不能冒充获取量")
            start, end = datetime.fromisoformat(data["started_at"]), datetime.fromisoformat(data["ended_at"])
            if start.tzinfo is None or end.tzinfo is None or abs((end - start).total_seconds() - data["duration_seconds"]) > 0.01:
                raise GamectlError("INVALID_MEASUREMENT", "资源采样起止时间需带时区且与时长一致")
        elif kind == "combat":
            if data.get("result") not in {"victory", "defeat", "escaped", "unknown"}:
                raise GamectlError("INVALID_MEASUREMENT", "战斗结果应为 victory/defeat/escaped/unknown")
            if data.get("deaths") is not None and (type(data["deaths"]) is not int or data["deaths"] < 0):
                raise GamectlError("INVALID_MEASUREMENT", "死亡数应为非负整数或 null")
        elif kind == "coverage":
            if data.get("domain") not in {"screens", "regions"}:
                raise GamectlError("INVALID_MEASUREMENT", "覆盖范围应为 screens/regions")
            known, explored = data.get("known", []), data.get("explored", [])
            if not isinstance(known, list) or not isinstance(explored, list) or not set(explored) <= set(known):
                raise GamectlError("INVALID_MEASUREMENT", "已探索项必须属于已知项")
            total = data.get("total")
            if total is not None and (type(total) is not int or total < len(set(known))):
                raise GamectlError("INVALID_MEASUREMENT", "总数不能小于已知项数量")
            record.update(known=list(dict.fromkeys(known)), explored=list(dict.fromkeys(explored)))
        records = Records(sessions)
        record["evidence"] = records.observations(state, data.get("observation_ids"))
        previous = next((m for m in latest_measurements(sessions.trace_dir(state))
                         if m["kind"] == kind and m["id"] == data["id"]), None)
        revision = previous["revision"] if previous else 0
        if data.get("expected_revision", 0) != revision:
            raise GamectlError("REVISION_CONFLICT", "测量记录已变化，读取最新修订后再更新")
        record.update(session_id=sid, game_id=state["game_id"], game_version=state["game_version"],
                      revision=revision + 1, recorded_at=now())
        append_json(sessions.trace_dir(state) / "measurements.jsonl", record)
        return record


def summarize_measurements(directory):
    rows = latest_measurements(directory)
    tasks = [r for r in rows if r["kind"] == "task"]
    combats = [r for r in rows if r["kind"] == "combat"]
    resources = defaultdict(list)
    for row in rows:
        if row["kind"] == "resource":
            resources[(row["resource"], row["unit"])].append(row)
    efficiency = []
    for (resource, unit), samples in resources.items():
        samples.sort(key=lambda r: r["started_at"])
        overlap = any(datetime.fromisoformat(left["ended_at"]) > datetime.fromisoformat(right["started_at"])
                      for left, right in zip(samples, samples[1:]))
        duration = sum(r["duration_seconds"] for r in samples)
        acquired, spent = sum(r["acquired"] for r in samples), sum(r["spent"] for r in samples)
        efficiency.append({"resource": resource, "unit": unit, "samples": len(samples),
                           "acquired": None if overlap else acquired, "spent": None if overlap else spent,
                           "duration_seconds": None if overlap else duration,
                           "acquired_per_second": acquired / duration if duration and not overlap else None,
                           "overlapping_intervals": overlap})
    deaths = [r["deaths"] for r in combats if r.get("deaths") is not None]
    return {"tasks": tasks, "coverage": [r for r in rows if r["kind"] == "coverage"],
            "resource_efficiency": efficiency or None,
            "combat": {"encounters": len(combats), "victories": sum(r["result"] == "victory" for r in combats),
                       "unknown_results": sum(r["result"] == "unknown" for r in combats),
                       "observed_deaths": sum(deaths) if deaths else None,
                       "death_count_unknown_encounters": len(combats) - len(deaths)} if combats else None}
