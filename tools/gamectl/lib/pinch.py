"""A bounded horizontal two-pointer gesture, dispatched only by Controller."""
from pathlib import Path

from .common import GamectlError


FIELDS = {"center_x", "center_y", "start_distance", "end_distance", "duration_ms"}
HELPER = Path(__file__).resolve().parents[1] / "android" / "pinch.jar"
REMOTE_HELPER = "/data/local/tmp/gamectl-pinch.jar"
MAIN = "org.gamectl.Pinch"


def normalize(parameters, observation, coordinate_space):
    if (not isinstance(parameters, dict) or set(parameters) != FIELDS or
            any(type(value) is not int for value in parameters.values())):
        raise GamectlError("INVALID_ARGUMENTS", "pinch 需要整数中心坐标、起止指距和 duration_ms")
    if coordinate_space not in {"native", "screenshot"}:
        raise GamectlError("INVALID_ARGUMENTS", "坐标空间必须为 native 或 screenshot")
    result = dict(parameters)
    if result["start_distance"] <= 0 or result["end_distance"] <= 0:
        raise GamectlError("INVALID_ARGUMENTS", "双指间距必须大于零")
    if result["start_distance"] == result["end_distance"]:
        raise GamectlError("INVALID_ARGUMENTS", "起止指距必须不同")
    width, height = observation["width"], observation["height"]
    if coordinate_space == "screenshot":
        width = observation.get("screenshot_width", width)
        height = observation.get("screenshot_height", height)
    half = max(result["start_distance"], result["end_distance"]) / 2
    if not (0 <= result["center_x"] - half and result["center_x"] + half < width and
            0 <= result["center_y"] < height):
        raise GamectlError("COORDINATES_OUTSIDE", "双指轨迹超出最近截图范围")
    if coordinate_space == "screenshot":
        for field in ("center_x", "start_distance", "end_distance"):
            result[field] = round(result[field] * observation["width"] / width)
        result["center_y"] = min(observation["height"] - 1,
                                 round(result["center_y"] * observation["height"] / height))
    half = max(result["start_distance"], result["end_distance"]) / 2
    if not 0 <= result["center_x"] - half < result["center_x"] + half < observation["width"]:
        raise GamectlError("COORDINATES_OUTSIDE", "换算后的双指轨迹超出原始截图范围")
    return result


def token(action_id):
    return f"/data/local/tmp/gamectl-pinch-{action_id}"


def execute(adb, parameters, action_id):
    if not HELPER.is_file():
        raise GamectlError("PINCH_HELPER_MISSING", "缺少 android/pinch.jar；先运行 build_pinch.py")
    # Always transfer the bundled helper: a stale device copy must not run new parameters.
    try:
        adb.run("push", str(HELPER), REMOTE_HELPER)
    except GamectlError as exc:
        exc.dispatched = False  # Deployment cannot inject a touch.
        raise
    output = adb.shell(f"CLASSPATH={REMOTE_HELPER}", "app_process", "/system/bin", MAIN,
                       "pinch", token(action_id), *(parameters[key] for key in (
                           "center_x", "center_y", "start_distance", "end_distance", "duration_ms")))
    if output != "PINCH_OK":
        raise GamectlError("PINCH_FAILED", output or "双指手势未返回成功标记", dispatched=True)


def cancel(adb, action_id):
    output = adb.shell(f"CLASSPATH={REMOTE_HELPER}", "app_process", "/system/bin", MAIN,
                       "cancel", token(action_id))
    return "release_injected" if output == "PINCH_RELEASED" else "requested_unverified"
