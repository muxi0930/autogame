"""One viewed decision, one input, one settled image; no blind action batches."""
from .common import GamectlError, read_json
from .records import Records
from .controller import action_title


def perform_step(controller, sid, data):
    if not isinstance(data, dict):
        raise GamectlError("INVALID_STEP", "step 输入必须为对象")
    action = data.get("action")
    refresh = data.get("refresh", False)
    wait_ms = data.get("wait_ms", 500)
    reason = data.get("wait_reason")
    if type(refresh) is not bool or type(wait_ms) is not int or wait_ms <= 0:
        raise GamectlError("INVALID_STEP", "refresh 必须为布尔值；wait_ms 必须为正整数，默认 500")
    if wait_ms > 500 and (not isinstance(reason, str) or not reason.strip()):
        raise GamectlError("WAIT_REASON_REQUIRED", "超过 500ms 的等待必须说明实际动画或加载依据")
    if action is not None:
        fields = {"tap": {"x", "y"}, "long_press": {"x", "y", "duration_ms"},
                  "swipe": {"from_x", "from_y", "to_x", "to_y", "duration_ms"},
                  "pinch": {"center_x", "center_y", "start_distance", "end_distance", "duration_ms"},
                  "key": {"key"}}
        if (not isinstance(action, dict) or action.get("kind") not in fields or
                not isinstance(action.get("parameters"), dict) or
                set(action["parameters"]) != fields[action["kind"]]):
            raise GamectlError("INVALID_STEP", "action 需要单个合法输入 kind 及对应 parameters")
        parameters = action["parameters"]
        action_title(action.get("title"))
        if action["kind"] == "key":
            if parameters["key"] not in {"BACK", "HOME", "ENTER", "MENU", "APP_SWITCH"}:
                raise GamectlError("INVALID_STEP", "不支持的按键")
        elif any(type(value) is not int for value in parameters.values()):
            raise GamectlError("INVALID_STEP", "坐标和输入时长必须为整数")
        if action["kind"] != "key" and action.get("coordinate_space") not in {"native", "screenshot"}:
            raise GamectlError("COORDINATE_SPACE_REQUIRED", "坐标动作必须显式指定 native 或 screenshot 坐标空间")
    sessions = controller.sessions
    # Hold one device lock throughout annotation -> input -> wait -> capture.
    with sessions.locked(sid, record_only=True) as state:
        if "annotation" in data:
            if data.get("observation_id") != state["observation_id"] or not state["observation_id"]:
                raise GamectlError("STALE_OBSERVATION", "step 必须使用最近实际看过的 observation_id")
            if not isinstance(data["annotation"], dict):
                raise GamectlError("INVALID_STEP", "annotation 必须为对象")
            Records(sessions)._annotate(state, data["observation_id"], data["annotation"])
        condition = data.get("condition", (state["state_estimate"] or {}).get("condition_key", "screen-response"))
        if not isinstance(condition, str) or not condition.strip():
            raise GamectlError("INVALID_STEP", "condition 必须为稳定的非空字符串")
        if reason:
            sessions.event(state, "settle_reason", reason=reason, duration_ms=wait_ms, condition=condition)
        reused = False
        if action is not None:
            sessions.check(state)
            result = controller._action(state, action["kind"], action["parameters"], observe=True,
                                        coordinate_space=action.get("coordinate_space"),
                                        settle_ms=wait_ms, wait_condition=condition, title=action.get("title"))
        elif refresh or not state["observation_id"]:
            sessions.check(state)
            waited = controller._wait(state, wait_ms, condition) if refresh else {"waited_ms": 0}
            result = {**controller.observation(state), **waited}
        else:
            result = read_json(sessions.trace_dir(state) / f"{state['observation_id']}.json")
            result["waited_ms"] = 0
            reused = True
        # Full evidence remains on disk; return only what the next decision needs.
        keys = {"action_id", "title", "action_status", "verification_status", "observation_id", "screenshot_path",
                "width", "height", "screenshot_width", "screenshot_height", "waited_ms", "command_status", "error",
                "touch_release"}
        return {**{k: v for k, v in result.items() if k in keys}, "session_id": sid,
                "pending_action_id": state["pending_action_id"], "unresolved_actions": state["unresolved_actions"],
                "recovery_required": state["recovery_required"], "reused_observation": reused}
