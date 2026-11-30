"""Persistent session budgets and host-wide, cross-process device ownership."""
from contextlib import contextmanager
import copy
import hashlib
import math
import os
from pathlib import Path
import time

from .common import (GamectlError, append_json, file_lock, identifier, new_id,
                     now, read_json, stamp, write_json)


DEFAULT_LIMITS = {"segment_timeout_seconds": 1800, "wait_threshold_seconds": 60,
                  "same_action_failure_threshold": 3, "command_timeout_seconds": 15,
                  "max_input_duration_ms": 5000}


class Sessions:
    def __init__(self, root, runtime=None):
        self.root = Path(root).resolve()
        self.runtime = Path(runtime or os.environ.get("GAMECTL_RUNTIME_DIR") or
                            f"/tmp/gamectl-{os.getuid()}").resolve()

    def device_lock(self, device):
        key = hashlib.sha256(device.encode()).hexdigest()
        return self.runtime / "locks" / f"{key}.lock"

    def stop_path(self, sid):
        return self.runtime / "sessions" / f"{identifier(sid)}.stop.json"

    def load(self, sid):
        pointer = read_json(self.runtime / "sessions" / f"{identifier(sid)}.json")
        state = read_json(pointer["path"])
        if Path(pointer["path"]).resolve() != self.trace_dir(state) / "session.json":
            raise GamectlError("WRONG_PROJECT", "会话属于另一个项目")
        return state

    def reference(self, path):
        """Persist project-local references independently of the checkout location."""
        return Path(path).resolve().relative_to(self.root).as_posix()

    def trace_dir(self, state):
        return self.root / "games" / state["game_id"] / "traces" / state["session_id"]

    def save(self, state):
        state["updated_at"] = now()
        write_json(self.trace_dir(state) / "session.json", state)
        current = self.root / "games" / state["game_id"] / "state" / "current_session.json"
        if not current.exists() or read_json(current)["session_id"] == state["session_id"]:
            write_json(current, state)

    def event(self, state, kind, **fields):
        event = {"event": kind, "at": now(), "session_id": state["session_id"], **fields}
        append_json(self.trace_dir(state) / "events.jsonl", event)
        return event

    def check(self, state, *, record_only=False):
        # Saved evidence may be finalized after cancellation; device work may not.
        if not record_only:
            if self.stop_path(state["session_id"]).exists():
                raise GamectlError("STOPPED", "本轮已请求停止")
            if state["status"] != "active":
                raise GamectlError("SESSION_ENDED", "本轮已经结束")
            if time.time() >= state["deadline_epoch"]:
                raise GamectlError("DEADLINE", "本轮总时限已到")
        owner = read_json(self.runtime / "owners.json").get(state["device_id"])
        if owner != state["session_id"]:
            raise GamectlError("NOT_OWNER", "会话已失去设备控制权")

    @contextmanager
    def locked(self, sid, *, active=True, record_only=False):
        state = self.load(sid)
        with file_lock(self.device_lock(state["device_id"])):
            state = self.load(sid)
            if active:
                self.check(state, record_only=record_only)
                if state.get("controller_actor", "main") != os.environ.get("GAMECTL_ACTOR", "main"):
                    raise GamectlError("WRONG_CONTROLLER", "设备已交接其他执行者；等待显式归还控制权")
            yield state

    def start(self, game, device, *, limits=None, goal=None):
        identifier(game)
        manifest = read_json(self.root / "games" / game / "manifest.json")
        if not manifest.get("package_name") or manifest.get("device_id") != device:
            raise GamectlError("GAME_NOT_CONFIGURED", "先用 game configure 核实设备与包名")
        selected = {**DEFAULT_LIMITS, **(limits or {})}
        if set(selected) != set(DEFAULT_LIMITS):
            raise GamectlError("INVALID_LIMITS", "限额包含未知字段")
        for name, value in selected.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise GamectlError("INVALID_LIMITS", f"{name} 必须为有限正数")
        if int(selected["same_action_failure_threshold"]) != selected["same_action_failure_threshold"]:
            raise GamectlError("INVALID_LIMITS", "连续失败阈值必须为整数")
        if selected["max_input_duration_ms"] / 1000 >= selected["command_timeout_seconds"]:
            raise GamectlError("INVALID_LIMITS", "输入持续时间必须小于单命令超时")
        with file_lock(self.runtime / "registry.lock", blocking=True):
            with file_lock(self.device_lock(device)):
                owners_file = self.runtime / "owners.json"
                owners = read_json(owners_file) if owners_file.exists() else {}
                if device in owners:
                    pointer = read_json(self.runtime / "sessions" / f"{owners[device]}.json")
                    old = read_json(pointer["path"])
                    if old["status"] == "active" and time.time() < old["deadline_epoch"] and not self.stop_path(old["session_id"]).exists():
                        raise GamectlError("DEVICE_OWNED", f"设备由 {old['session_id']} 独占")
                current_path = self.root / "games" / game / "state" / "current_session.json"
                previous = read_json(current_path) if current_path.exists() else None
                if previous and previous["status"] == "active" and time.time() < previous["deadline_epoch"] and not self.stop_path(previous["session_id"]).exists():
                    raise GamectlError("GAME_OWNED", "该游戏已有活动会话")
                start = time.time()
                sid = new_id("session")
                state = {"schema_version": 1, "root": ".", "game_id": game,
                         "session_id": sid, "device_id": device, "package_name": manifest["package_name"],
                         "game_version": manifest.get("game_version"), "status": "active",
                         "started_at": stamp(start), "started_epoch": start,
                         "deadline_epoch": start + selected["segment_timeout_seconds"],
                         "limits": selected, "deadline_at": stamp(start + selected["segment_timeout_seconds"]),
                         "previous_session_id": previous["session_id"] if previous else None,
                         "observation_id": None, "state_estimate": None,
                         "active_task": {"description": goal, "completion_criteria": None,
                                         "completed_steps": [], "result": None, "evidence": []},
                         "blocked_reason": None, "pending_action_id": None,
                         "unresolved_actions": [], "wait_totals": {}, "failure_streak": {},
                         "knowledge_used": [], "human_adaptation": [], "recovery_required": bool(previous),
                         "controller_actor": os.environ.get("GAMECTL_ACTOR", "main")}
                if previous:
                    state["recovery_checkpoint"] = copy.deepcopy(previous)
                    state["recovery_checkpoint"].pop("recovery_checkpoint", None)
                    state["unresolved_actions"] = list(dict.fromkeys(previous["unresolved_actions"] +
                                                        ([previous["pending_action_id"]] if previous["pending_action_id"] else [])))
                    if not goal:
                        state["active_task"] = copy.deepcopy(previous["active_task"])
                owners[device] = sid
                write_json(self.trace_dir(state) / "session.json", state)
                write_json(self.runtime / "sessions" / f"{sid}.json", {"path": str(self.trace_dir(state) / "session.json")})
                write_json(owners_file, owners)
                write_json(current_path, state)
                self.event(state, "session_started", deadline_at=state["deadline_at"])
                return state

    def handoff(self, sid, source, target, reason):
        identifier(source)
        identifier(target)
        with self.locked(sid) as state:
            if state.get("controller_actor", "main") != source or source == target or not reason:
                raise GamectlError("INVALID_HANDOFF", "来源必须为当前执行者，并指定另一执行者及交接原因")
            if state["pending_action_id"] or state["unresolved_actions"]:
                raise GamectlError("PENDING_ACTION", "先核实未决动作，再交接控制权")
            state["controller_actor"] = target
            self.event(state, "control_handoff", source=source, target=target, reason=reason)
            self.save(state)
            return {"session_id": sid, "controller_actor": target, "deadline_at": state["deadline_at"]}

    def stop(self, sid, reason="user_stop"):
        state = self.load(sid)
        write_json(self.stop_path(sid), {"at": now(), "reason": reason})
        # This marker is independent of the device lock: an active command sees it.
        try:
            with self.locked(sid, active=False) as state:
                if state["status"] == "active":
                    state["status"] = "stopped"
                    state["blocked_reason"] = {"kind": reason}
                    self.event(state, "session_stopped", reason=reason)
                    self.save(state)
        except GamectlError as exc:
            if exc.code != "BUSY":
                raise
        return {"session_id": sid, "stop_requested": True}

    def end(self, sid):
        with self.locked(sid, active=False) as state:
            if state["status"] == "active":
                state["status"] = "ended"
                state["ended_at"] = now()
                self.event(state, "session_ended")
                self.save(state)
            return state
