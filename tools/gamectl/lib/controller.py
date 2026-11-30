"""Serialized observations and actions with durable intent-before-input logs."""
import json
import time

from .adb import Adb
from .common import GamectlError, new_id, now, read_json, write_json
from .session import Sessions
from .images import compress_screenshot
from . import pinch


def action_title(value):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise GamectlError("INVALID_TITLE", "动作标题必须为非空字符串；未提供时保持未记录")
    return value.strip()


class Controller:
    def __init__(self, root, *, adb="adb", runtime=None, screenshot_short_edge=360):
        if screenshot_short_edge <= 0:
            raise GamectlError("INVALID_ARGUMENTS", "截图短边必须大于零")
        self.sessions = Sessions(root, runtime)
        self.adb_binary = adb
        self.screenshot_short_edge = screenshot_short_edge

    def transport(self, state):
        return Adb(self.adb_binary, state["device_id"], check=lambda: self.sessions.check(state),
                   timeout=state["limits"]["command_timeout_seconds"])

    def observation(self, state, *, ui_tree=False):
        adb = self.transport(state)
        started = now()
        package = adb.current_package()
        rotation = adb.rotation()
        data, width, height = adb.screenshot()
        captured = now()
        data, image_width, image_height = compress_screenshot(data, self.screenshot_short_edge)
        oid = new_id("observation")
        directory = self.sessions.trace_dir(state)
        path = directory / f"{oid}.jpg"
        path.write_bytes(data)
        result = {"observation_id": oid, "screenshot_path": self.sessions.reference(path), "started_at": started,
                  "captured_at": captured, "device_id": state["device_id"],
                  "package_name": package, "game_version": state["game_version"],
                  "width": width, "height": height, "rotation": rotation,
                  "screenshot_width": image_width, "screenshot_height": image_height,
                  "screenshot_format": "jpeg", "screenshot_quality": 90,
                  "screenshot_to_native": {"scale_x": width / image_width, "scale_y": height / image_height},
                  "orientation": "landscape" if width > height else "portrait",
                  "coordinates": {"space": "native_screenshot_pixels", "scale_x": 1, "scale_y": 1,
                                  "offset_x": 0, "offset_y": 0, "calibration": "unverified"},
                  "ui_tree": None, "auxiliary_error": None}
        # Save the image evidence before requesting optional, separately timed UI data.
        write_json(directory / f"{oid}.json", result)
        state["observation_id"] = oid
        state["state_estimate"] = None
        self.sessions.event(state, "observation", **result)
        self.sessions.save(state)
        if ui_tree:
            try:
                remote = f"/data/local/tmp/gamectl-{state['session_id']}.xml"
                adb.shell("uiautomator", "dump", remote)
                tree = adb.shell("cat", remote)
                if "<hierarchy" not in tree:
                    raise GamectlError("UI_TREE_UNAVAILABLE", "无有效无障碍树")
                tree_path = directory / f"{oid}.xml"
                tree_path.write_text(tree, encoding="utf-8")
                result["ui_tree"] = {"path": self.sessions.reference(tree_path), "captured_at": now(), "semantic_quality": "unknown"}
            except GamectlError as exc:
                result["auxiliary_error"] = exc.as_dict()
            write_json(directory / f"{oid}.json", result)
        return result

    def observe(self, sid, *, ui_tree=False):
        with self.sessions.locked(sid) as state:
            return self.observation(state, ui_tree=ui_tree)

    def wait(self, sid, duration_ms, condition):
        with self.sessions.locked(sid) as state:
            return self._wait(state, duration_ms, condition)

    def _wait(self, state, duration_ms, condition):
        if duration_ms <= 0:
            raise GamectlError("INVALID_DURATION", "等待时长必须大于零")
        seconds = duration_ms / 1000
        total = state["wait_totals"].get(condition, 0)
        if total + seconds > state["limits"]["wait_threshold_seconds"]:
            state["blocked_reason"] = {"kind": "waiting", "condition": condition,
                                       "waited_seconds": total, "requested_seconds": seconds}
            self.sessions.save(state)
            raise GamectlError("WAIT_LIMIT", "同一条件累计等待超限；转向相关任务或保存检查点结束")
        # Reserve before waiting; a killed process cannot reset the allowance.
        state["wait_totals"][condition] = total + seconds
        self.sessions.event(state, "wait_started", condition=condition, duration_ms=duration_ms)
        self.sessions.save(state)
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end:
                self.sessions.check(state)
                time.sleep(min(0.05, max(0, end - time.monotonic())))
        except GamectlError as exc:
            self._mark_stop(state, exc)
            self.sessions.event(state, "wait_interrupted", error=exc.as_dict())
            self.sessions.save(state)
            raise
        self.sessions.event(state, "wait_completed", condition=condition, duration_ms=duration_ms)
        return {"waited_ms": duration_ms, "condition": condition, "cumulative_seconds": total + seconds}

    def _mark_stop(self, state, exc):
        if exc.code in {"STOPPED", "DEADLINE"}:
            state["status"] = "stopped" if exc.code == "STOPPED" else "expired"
            state["blocked_reason"] = {"kind": "user_stop" if exc.code == "STOPPED" else "segment_timeout"}

    def action(self, sid, kind, parameters, *, observe=False, coordinate_space=None, title=None):
        with self.sessions.locked(sid) as state:
            return self._action(state, kind, parameters, observe=observe, coordinate_space=coordinate_space, title=title)

    def _action(self, state, kind, parameters, *, observe=False, coordinate_space=None,
                settle_ms=None, wait_condition=None, title=None):
        title = action_title(title)
        sid = state["session_id"]
        adb = self.transport(state)
        if (state["pending_action_id"] or state["unresolved_actions"]) and kind != "app_launch":
            raise GamectlError("PENDING_ACTION", "存在未核实动作；先观察并提交核实结果，不能盲目重放")
        if state["recovery_required"] and kind != "app_launch":
            raise GamectlError("RECOVERY_REQUIRED", "先观察并核对检查点，再确认恢复")
        coordinate_action = kind in {"tap", "long_press", "swipe", "pinch"}
        if coordinate_action and coordinate_space not in {"native", "screenshot"}:
            raise GamectlError("COORDINATE_SPACE_REQUIRED", "坐标动作必须显式指定 native 或 screenshot 坐标空间")
        input_parameters = parameters
        last = None
        if state["observation_id"]:
            last = read_json(self.sessions.trace_dir(state) / f"{state['observation_id']}.json")
        if kind not in {"app_launch", "app_stop"}:
            if not last or not state["state_estimate"]:
                raise GamectlError("OBSERVATION_REQUIRED", "先观察、实际看图并标注当前页面")
            actual = adb.current_package()
            if actual != state["package_name"] or last["package_name"] != actual:
                raise GamectlError("WRONG_APP", "当前前台应用不是会话指定游戏；先确认应用")
            rotation = adb.rotation()
            if rotation != last["rotation"]:
                raise GamectlError("ORIENTATION_CHANGED", "设备方向已变化；重新观察后再使用坐标")
        if kind in {"tap", "long_press", "swipe"}:
            parameters = dict(parameters)
            if coordinate_space == "screenshot":
                image_width = last.get("screenshot_width", last["width"])
                image_height = last.get("screenshot_height", last["height"])
                fields = [("x", "y")] if kind != "swipe" else [("from_x", "from_y"), ("to_x", "to_y")]
                for x_key, y_key in fields:
                    x, y = parameters[x_key], parameters[y_key]
                    if not (0 <= x < image_width and 0 <= y < image_height):
                        raise GamectlError("COORDINATES_OUTSIDE", "输入坐标超出最近压缩截图范围")
                    parameters[x_key] = min(last["width"] - 1, round(x * last["width"] / image_width))
                    parameters[y_key] = min(last["height"] - 1, round(y * last["height"] / image_height))
            points = [(parameters["x"], parameters["y"])] if kind != "swipe" else [
                (parameters["from_x"], parameters["from_y"]), (parameters["to_x"], parameters["to_y"])]
            if any(not (0 <= x < last["width"] and 0 <= y < last["height"]) for x, y in points):
                raise GamectlError("COORDINATES_OUTSIDE", "输入坐标超出最近原始截图范围")
        if kind == "pinch":
            parameters = pinch.normalize(parameters, last, coordinate_space)
        duration = parameters.get("duration_ms", 0)
        if kind in {"swipe", "long_press", "pinch"} and not 0 < duration <= state["limits"]["max_input_duration_ms"]:
            raise GamectlError("INVALID_DURATION", "输入时长必须在会话最大持续时间内")
        condition = (state["state_estimate"] or {}).get("condition_key", "unknown")
        failure_key = json.dumps([kind, parameters, condition], sort_keys=True, ensure_ascii=False)
        if state["failure_streak"].get(failure_key, 0) >= state["limits"]["same_action_failure_threshold"]:
            raise GamectlError("REPLAN_REQUIRED", "相同条件操作连续失败已达阈值；重新观察并记录策略调整")
        aid = new_id("action")
        result = {"session_id": sid, "action_id": aid, "action": kind, "title": title, "parameters": parameters,
                  "before_observation_id": state["observation_id"], "observation_id": None,
                  "action_status": "not_started", "verification_status": "unverified",
                  "started_at": now(), "failure_key": failure_key, "error": None}
        if coordinate_action:
            result.update(input_coordinate_space=coordinate_space, input_parameters=dict(input_parameters))
        if state["pending_action_id"]:
            state["unresolved_actions"].append(state["pending_action_id"])
        state["pending_action_id"] = aid
        self.sessions.event(state, "action_started", **{k: v for k, v in result.items() if k != "session_id"})
        self.sessions.save(state)
        path = self.sessions.trace_dir(state) / f"{aid}.json"
        write_json(path, result)
        start = time.monotonic()
        try:
            if kind == "tap":
                adb.shell("input", "tap", parameters["x"], parameters["y"])
            elif kind in {"swipe", "long_press"}:
                if kind == "long_press":
                    x1 = x2 = parameters["x"]
                    y1 = y2 = parameters["y"]
                else:
                    x1, y1, x2, y2 = (parameters[k] for k in ("from_x", "from_y", "to_x", "to_y"))
                adb.shell("input", "swipe", x1, y1, x2, y2, duration)
            elif kind == "pinch":
                pinch.execute(adb, parameters, aid)
            elif kind == "key":
                adb.shell("input", "keyevent", parameters["key"])
            elif kind == "app_launch":
                adb.launch(state["package_name"])
            elif kind == "app_stop":
                adb.shell("am", "force-stop", state["package_name"])
            else:
                raise GamectlError("UNKNOWN_ACTION", kind)
            result["action_status"] = "succeeded"
            # Persist the control outcome even if the next screenshot hangs or the process dies.
            write_json(path, result)
            self.sessions.event(state, "input_completed", action_id=aid, action_status="succeeded")
            if observe:
                if settle_ms is not None:
                    result.update(self._wait(state, settle_ms, wait_condition))
                observation = self.observation(state)
                result.update({key: value for key, value in observation.items() if key != "started_at"})
            result["command_status"] = "completed"
        except GamectlError as exc:
            if result["action_status"] != "succeeded":
                result["action_status"] = "unknown" if exc.dispatched else "failed"
            result["command_status"] = "error"
            result["error"] = exc.as_dict()
            self._mark_stop(state, exc)
            if kind in {"swipe", "long_press"} and result["action_status"] == "unknown":
                # ADB client cancellation doesn't prove Android released its touch.
                result["touch_release"] = self._release_touch(state, parameters)
            if kind == "pinch" and result["action_status"] == "unknown":
                result["touch_release"] = self._release_pinch(state, aid)
            if result["action_status"] == "failed":
                state["pending_action_id"] = None
        except KeyboardInterrupt:
            result.update(command_status="error", action_status="unknown",
                          error={"code": "INTERRUPTED", "message": "操作被中断"})
            self.sessions.stop(sid)
            state["status"] = "stopped"
            if kind == "pinch":
                result["touch_release"] = self._release_pinch(state, aid)
        finally:
            result["finished_at"] = now()
            result["duration_ms"] = round((time.monotonic() - start) * 1000, 3)
            write_json(path, result)
            self.sessions.event(state, "action_finished", **{k: v for k, v in result.items() if k != "session_id"})
            self.sessions.save(state)
        return result

    def step(self, sid, data):
        from .step import perform_step
        return perform_step(self, sid, data)

    def _release_touch(self, state, parameters):
        # Cleanup is the only permitted input after cancellation; never resume gameplay.
        try:
            Adb(self.adb_binary, state["device_id"], timeout=1).shell(
                "input", "motionevent", "UP", parameters.get("to_x", parameters.get("x", 0)),
                parameters.get("to_y", parameters.get("y", 0)))
            return "requested_unverified"
        except GamectlError:
            return "unknown"

    def _release_pinch(self, state, action_id):
        try:
            return pinch.cancel(Adb(self.adb_binary, state["device_id"], timeout=2), action_id)
        except GamectlError:
            return "unknown"
