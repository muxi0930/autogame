"""Evidence-backed topology; route suggestions never execute device input."""
from collections import deque

from .common import GamectlError, append_json, identifier, now, read_events, read_json, write_json
from .records import Records


class Maps:
    def __init__(self, sessions):
        self.sessions = sessions
        self.records = Records(sessions)

    def path(self, state, map_id, instance_id=None):
        name = "structure" if instance_id is None else f"instance-{identifier(instance_id)}"
        return (self.sessions.root / "games" / state["game_id"] / "knowledge" / "maps" /
                identifier(map_id) / f"{name}.json")

    def record(self, sid, data):
        with self.sessions.locked(sid, active=False) as state:
            scope = data.get("scope")
            instance = data.get("instance_id")
            if scope not in {"structure", "instance"} or (scope == "instance") != bool(instance):
                raise GamectlError("INVALID_MAP", "structure 不带实例；instance 必须有独立实例标识")
            path = self.path(state, data["map_id"], instance)
            previous = read_json(path) if path.exists() else None
            revision = previous["revision"] if previous else 0
            if data.get("expected_revision", 0) != revision:
                raise GamectlError("REVISION_CONFLICT", "地图已变化，读取最新修订后再合并")
            if data.get("coordinate_system") not in {"topological", "estimated", "world"}:
                raise GamectlError("INVALID_MAP", "地图坐标必须为 topological/estimated/world；屏幕像素另存观测")
            nodes, connections = data.get("nodes", []), data.get("connections", [])
            node_ids = [identifier(node["id"]) for node in nodes]
            if len(set(node_ids)) != len(node_ids):
                raise GamectlError("INVALID_MAP", "节点标识重复")
            experiments = {e["experiment_id"]: e for e in read_events(
                self.sessions.root / "games" / state["game_id"] / "experiments" / "records.jsonl")}
            evidence = []
            for node in nodes:
                if node.get("explored") not in {True, False, None}:
                    raise GamectlError("INVALID_MAP", "explored 应为 true/false/null")
                ids = node.get("observation_ids", [])
                if node.get("explored") is True or ids:
                    evidence.extend(self.records.observations(state, ids))
                if data["coordinate_system"] == "topological" and node.get("position") is not None:
                    raise GamectlError("INVALID_MAP", "拓扑节点不填世界坐标")
                if node.get("position") is not None and not node.get("position_basis"):
                    raise GamectlError("INVALID_MAP", "估计或世界位置需要注明来源和不确定性")
            for edge in connections:
                if edge.get("from") not in node_ids or edge.get("to") not in node_ids:
                    raise GamectlError("INVALID_MAP", "连接引用了不存在的节点")
                if edge.get("status") not in {"unknown", "hypothesis", "probable", "confirmed", "blocked"}:
                    raise GamectlError("INVALID_MAP", "连接可信度无效")
                if edge["status"] in {"probable", "confirmed", "blocked"}:
                    evidence.extend(self.records.observations(state, edge.get("observation_ids")))
                if edge["status"] == "confirmed":
                    rows = [experiments.get(eid) for eid in edge.get("experiments", [])]
                    if (not rows or any(row is None or row["game_version"] != state["game_version"] or
                                        row["conditions"] != edge.get("applicable_conditions") or
                                        row["result"] != "supported" for row in rows) or
                            len({row["action_id"] for row in rows if row}) < 2 or edge.get("unresolved_conflicts")):
                        raise GamectlError("UNCONFIRMED_MAP", "确认连接需要同条件两次独立支持且无反例")
                    if scope == "instance" and edge["applicable_conditions"].get("instance_id") != instance:
                        raise GamectlError("CONDITIONS_MISMATCH", "连接实验必须匹配地图实例")
                    if edge["applicable_conditions"].get("map_id") != data["map_id"]:
                        raise GamectlError("CONDITIONS_MISMATCH", "连接实验必须匹配地图")
                    if any(edge["applicable_conditions"].get(key) != edge[key] for key in ("from", "to")):
                        raise GamectlError("CONDITIONS_MISMATCH", "连接实验必须明确相同起点与终点")
                    prior = next((e for e in (previous or {}).get("connections", [])
                                  if e["from"] == edge["from"] and e["to"] == edge["to"]), None)
                    if prior and (prior["status"] == "blocked" or prior.get("unresolved_conflicts")):
                        if not edge.get("conflict_resolution") or not set(edge["experiments"]) - set(prior.get("experiments", [])):
                            raise GamectlError("UNRESOLVED_CONFLICT", "既有阻碍或反例需要解决说明与新的独立实验")
            total = data.get("known_total_regions")
            regions = [n for n in nodes if n.get("type") == "region"]
            if total is not None and (type(total) is not int or total < len(regions)):
                raise GamectlError("INVALID_MAP", "总区域数不得小于已知区域数")
            if total is not None:
                evidence.extend(self.records.observations(state, data.get("total_observation_ids")))
            record = {**data, "game_id": state["game_id"], "game_version": state["game_version"],
                      "session_id": sid, "revision": revision + 1, "updated_at": now(),
                      "instance_id": instance, "evidence": list(dict.fromkeys(evidence))}
            if previous:
                append_json(path.parent / "history.jsonl", previous)
            write_json(path, record)
            return {"map_path": self.sessions.reference(path), "map": record}

    def show(self, sid, map_id, instance_id=None):
        state = self.sessions.load(sid)
        record = read_json(self.path(state, map_id, instance_id))
        return {"map": record, "version_matches": record["game_version"] == state["game_version"]}

    def route(self, sid, map_id, start, goal, *, instance_id=None, allow_probable=False):
        state = self.sessions.load(sid)
        record = read_json(self.path(state, map_id, instance_id))
        if record["game_version"] != state["game_version"]:
            raise GamectlError("VERSION_MISMATCH", "地图版本变化，先重新观察并记录")
        nodes = {n["id"] for n in record["nodes"]}
        if start not in nodes or goal not in nodes:
            raise GamectlError("UNKNOWN_NODE", "起点或目标不在地图中")
        permitted = {"confirmed", "probable"} if allow_probable else {"confirmed"}
        adjacent = {node: [] for node in nodes}
        for edge in record["connections"]:
            if edge["status"] in permitted and not edge.get("unresolved_conflicts"):
                adjacent[edge["from"]].append((edge["to"], edge))
                if edge.get("bidirectional") is True:
                    adjacent[edge["to"]].append((edge["from"], edge))
        queue, visited = deque([(start, [start], [])]), {start}
        while queue:
            node, path, edges = queue.popleft()
            if node == goal:
                return {"map_id": map_id, "instance_id": instance_id, "route": path, "connections": edges,
                        "requires_current_observation": True, "executed": False}
            for target, edge in adjacent[node]:
                if target not in visited:
                    visited.add(target)
                    queue.append((target, path + [target], edges + [edge]))
        return {"map_id": map_id, "instance_id": instance_id, "route": None, "executed": False,
                "reason": "没有满足可信度条件的已知路径；不表示游戏中不存在路径"}
