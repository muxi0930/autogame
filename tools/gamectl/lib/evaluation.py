"""Trace-derived measurements; missing gameplay evidence stays unknown."""
from collections import Counter
from datetime import datetime
import math

from .common import new_id, now, read_events, read_json, write_json
from .metrics import summarize_measurements


def fraction(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def distribution(values):
    if not values:
        return {"samples": 0, "min_ms": None, "median_ms": None, "p95_ms": None, "max_ms": None}
    values = sorted(values)
    return {"samples": len(values), "min_ms": values[0], "median_ms": values[len(values) // 2],
            "p95_ms": values[math.ceil(len(values) * 0.95) - 1], "max_ms": values[-1]}


def evaluate(sessions, sid):
    with sessions.locked(sid, active=False) as state:
        directory = sessions.trace_dir(state)
        actions = sorted((read_json(path) for path in directory.glob("action-*.json")), key=lambda a: a["started_at"])
        events = read_events(directory / "events.jsonl")
        assessed = [a for a in actions if a.get("resolution", {}).get("kind") != "user_authorized_close"]
        results = [a["verification_status"] for a in assessed]
        unresolved = sum(value in {"unknown", "unverified"} for value in results)
        blocked = [a for a in assessed if a.get("verification", {}).get("blocked_reason")]
        failures = Counter()
        previous_failure = None
        repeated_failures = 0
        failed_actions = 0
        for action in actions:
            if action.get("resolution", {}).get("kind") == "user_authorized_close":
                failures["user_authorized_close"] += 1
                previous_failure = None
                continue
            verification = action.get("verification", {})
            if verification.get("blocked_reason"):
                failures[verification["blocked_reason"].get("kind", "blocked")] += 1
            elif action.get("error"):
                failures[action["error"]["code"]] += 1
            elif action["verification_status"] == "failure":
                failures["game_expectation_not_met"] += 1
            if action["verification_status"] == "failure" and not verification.get("blocked_reason"):
                failed_actions += 1
                repeated_failures += int(previous_failure == action["failure_key"])
                previous_failure = action["failure_key"]
            elif action["verification_status"] == "success":
                previous_failure = None
        annotations = read_events(directory / "annotations.jsonl")
        screens = sorted({a.get("state", {}).get("current_screen") for a in annotations
                          if isinstance(a.get("state", {}).get("current_screen"), str)})
        observed = {e["observation_id"]: e for e in events if e["event"] == "observation"}
        cycles = []
        for a in assessed:
            verification = a.get("verification")
            before = observed.get(a.get("before_observation_id"))
            if verification and before:
                cycles.append((datetime.fromisoformat(verification["at"]) -
                               datetime.fromisoformat(before["started_at"])).total_seconds() * 1000)
        runner_events = read_events(directory / "agent.jsonl")
        usage = [e["usage"] for e in runner_events if isinstance(e, dict) and e.get("usage")]
        tool_events = Counter(e.get("item", {}).get("type") for e in runner_events
                              if e.get("type") == "item.completed" and e.get("item", {}).get("type") in
                              {"command_execution", "mcp_tool_call", "web_search"})
        runner_path = directory / "runner.json"
        runner = read_json(runner_path) if runner_path.exists() else None
        measurements = summarize_measurements(directory)
        tasks = measurements["tasks"] or ([state["active_task"]] if state["active_task"]["description"] else [])
        completed_tasks = sum(t.get("result") == "success" for t in tasks)
        maps = []
        map_directory = sessions.root / "games" / state["game_id"] / "knowledge" / "maps"
        for path in sorted(map_directory.glob("*/*.json")):
            record = read_json(path)
            if record.get("session_id") != sid or record.get("game_version") != state["game_version"]:
                continue
            regions = [n for n in record["nodes"] if n.get("type") == "region"]
            explored = sum(n.get("explored") is True for n in regions)
            total = record.get("known_total_regions")
            maps.append({"map_id": record["map_id"], "instance_id": record["instance_id"],
                         "known_regions": len(regions), "explored_regions": explored,
                         "unknown_regions": sum(n.get("explored") is None for n in regions),
                         "total_regions": total, "estimated": total is None,
                         "coverage": fraction(explored, total if total is not None else len(regions)),
                         "evidence": record["evidence"]})
        screen_samples = [r for r in measurements["coverage"] if r["domain"] == "screens"]
        screen_coverage = max(screen_samples, key=lambda r: r["recorded_at"]) if screen_samples else None
        report = {"evaluation_id": new_id("evaluation"), "at": now(), "session_id": sid,
                  "game_id": state["game_id"], "task": state["active_task"],
                  "blocked_reason": state["blocked_reason"], "knowledge_used": state["knowledge_used"],
                  "human_adaptation": state["human_adaptation"],
                  "task_success_rate": fraction(completed_tasks, len(tasks)),
                  "task_unknown_count": sum(t.get("result") in {None, "unknown"} for t in tasks),
                  "planned_tasks": tasks,
                  "control_success_rate": fraction(sum(a["action_status"] == "succeeded" for a in actions), len(actions)),
                  "game_success_rate": fraction(results.count("success"), len(assessed)),
                  "invalid_operation_rate": fraction(sum(a["verification_status"] == "failure" and a not in blocked for a in assessed), len(assessed)),
                  "user_closed_actions": len(actions) - len(assessed),
                  "unverified_or_unknown_actions": unresolved,
                  "control_unknown_actions": sum(a["action_status"] in {"unknown", "not_started"} for a in actions),
                  "blocked_actions": len(blocked), "annotations": len(annotations),
                  "failure_categories": dict(failures),
                  "repeated_failure_rate": fraction(repeated_failures, failed_actions),
                  "exploration": {"observed_screens": screens,
                                  "known_total": screen_coverage.get("total") if screen_coverage else None,
                                  "coverage_rate": (len(screen_coverage["explored"]) / screen_coverage["total"]
                                                    if screen_coverage and screen_coverage.get("total") else None),
                                  "measurements": measurements["coverage"]},
                  "command_latency": distribution([a["duration_ms"] for a in actions if "duration_ms" in a]),
                  "observed_control_cycle_latency": distribution(cycles),
                  "cycle_definition": "前置截图采集开始到实际看图后提交动作核实，包含本地读图、模型判断和中间操作耗时",
                  "model_usage": usage or None,
                  "controller_input_calls": sum(e["event"] == "action_started" for e in events),
                  "agent_tool_events": dict(tool_events) if runner_events else None,
                  "agent_tool_events_scope": "仅 codex exec --json 暴露的已完成工具事件；不代表所有图像或内部工具调用",
                  "session_elapsed_seconds": (datetime.fromisoformat(state.get("ended_at") or now()) -
                                               datetime.fromisoformat(state["started_at"])).total_seconds(),
                  "agent_elapsed_seconds": runner["elapsed_seconds"] if runner else None,
                  "map_coverage": maps or None, "combat": measurements["combat"] or "not_covered",
                  "resource_efficiency": measurements["resource_efficiency"],
                  "completion_time_seconds": ((datetime.fromisoformat(next(e["at"] for e in events
                      if e["event"] == "checkpoint" and e.get("changes", {}).get("active_task", {}).get("result") == "success")) -
                      datetime.fromisoformat(state["started_at"])).total_seconds()
                      if state["active_task"]["result"] == "success" and any(e["event"] == "checkpoint" and
                      e.get("changes", {}).get("active_task", {}).get("result") == "success" for e in events) else None),
                  "strict_knowledge_comparison": "not_performed"}
        report_path = sessions.root / "games" / state["game_id"] / "evaluations" / f"{report['evaluation_id']}.json"
        write_json(report_path, report)
        markdown = report_path.with_suffix(".md")
        markdown.write_text(
            f"# 游戏评估 {sid}\n\n目标：{state['active_task']['description']}\n\n"
            f"结果：{state['active_task']['result'] or '未完成'}\n\n"
            f"控制成功：{report['control_success_rate']['numerator']} / {len(actions)}；"
            f"游戏验证成功：{results.count('success')} / {len(assessed)}；未知或未验证：{unresolved}；"
            f"人工授权关闭：{report['user_closed_actions']}（不计入游戏验证与无效操作率）。\n\n"
            f"受阻原因：{state['blocked_reason']}\n\n"
            f"知识引用：{state['knowledge_used']}\n\n"
            f"完成证据：{state['active_task'].get('evidence', [])}\n\n"
            f"任务完成：{completed_tasks} / {len(tasks)}；未知任务：{report['task_unknown_count']}。\n\n"
            f"地图覆盖：{report['map_coverage']}\n\n战斗记录：{report['combat']}\n\n"
            f"资源效率：{report['resource_efficiency']}\n\n"
            f"重复失败：{report['repeated_failure_rate']}；失败分类：{dict(failures)}\n\n"
            f"控制循环耗时：{report['observed_control_cycle_latency']}\n\n"
            "无采样指标使用 null；地图未知总量时仅估计已知区域覆盖；严格知识对照需单独生成报告。\n\n"
            f"完整统计见 [{report_path.name}]({report_path.name})。\n", encoding="utf-8")
        return {"report_path": sessions.reference(report_path), "markdown_path": sessions.reference(markdown), "report": report}
