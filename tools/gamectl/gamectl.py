#!/usr/bin/env python3
"""Run directly or install the optional gamectl console entry point."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.gamectl.lib.adb import Adb
from tools.gamectl.lib.common import GamectlError, file_lock, identifier, now, read_events, read_json, write_json
from tools.gamectl.lib.controller import Controller
from tools.gamectl.lib.evaluation import evaluate
from tools.gamectl.lib.records import Records
from tools.gamectl.lib.runner import run_codex
from tools.gamectl.lib.maps import Maps
from tools.gamectl.lib.metrics import latest_measurements, record_measurement
from tools.gamectl.lib.skills import SkillLifecycle
from tools.gamectl.lib.proposals import Proposals
from tools.gamectl.lib.regression import audit_knowledge
from tools.gamectl.lib.comparison import compare_sessions


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise GamectlError("INVALID_ARGUMENTS", message)


def parser():
    p = Parser(description="本地 Android 游戏控制器；命令输出 JSON，图像需实际加载")
    p.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    p.add_argument("--adb", default=os.environ.get("GAMECTL_ADB", "adb"))
    p.add_argument("--runtime-dir", help="测试隔离使用；实际控制任务必须共享默认目录")
    p.add_argument("--session")
    p.add_argument("--screenshot-short-edge", type=int,
                   default=int(os.environ.get("GAMECTL_SCREENSHOT_SHORT_EDGE", "360")),
                   help="原图短边低于760时不缩放；否则短边上限默认360（16:9横屏640×360），不放大")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("devices")
    for name in ("connect", "status", "packages"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--device", required=True)
    game = sub.add_parser("game").add_subparsers(dest="operation", required=True)
    game.add_parser("list")
    init = game.add_parser("init")
    init.add_argument("--game", required=True)
    init.add_argument("--name", required=True)
    configure = game.add_parser("configure")
    for arg in ("game", "device", "package"):
        configure.add_argument(f"--{arg}", required=True)
    session = sub.add_parser("session").add_subparsers(dest="operation", required=True)
    start = session.add_parser("start")
    for arg in ("game", "device"):
        start.add_argument(f"--{arg}", required=True)
    start.add_argument("--goal")
    start.add_argument("--limits-file")
    for name in ("status", "end", "stop"):
        session.add_parser(name)
    session.add_parser("checkpoint").add_argument("--input-file", required=True)
    handoff = session.add_parser("handoff")
    for arg in ("from-actor", "to-actor", "reason"):
        handoff.add_argument(f"--{arg}", required=True)
    app = sub.add_parser("app").add_subparsers(dest="operation", required=True)
    launch = app.add_parser("launch")
    launch.add_argument("--package")
    launch.add_argument("--observe", action="store_true")
    launch.add_argument("--title", help="简短中文动作标题，输入前写入轨迹")
    app.add_parser("current")
    app.add_parser("stop").add_argument("--title", help="简短中文动作标题")
    for name in ("tap", "long-press", "swipe", "pinch", "key"):
        cmd = sub.add_parser(name)
        fields = {"tap": ["x", "y"], "long-press": ["x", "y", "duration-ms"],
                  "swipe": ["from-x", "from-y", "to-x", "to-y", "duration-ms"],
                  "pinch": ["center-x", "center-y", "start-distance", "end-distance", "duration-ms"],
                  "key": []}[name]
        for field in fields:
            cmd.add_argument(f"--{field}", type=int, required=True)
        if name == "key":
            cmd.add_argument("--key", choices=["BACK", "HOME", "ENTER", "MENU", "APP_SWITCH"], required=True)
        else:
            cmd.add_argument("--coordinate-space", choices=["native", "screenshot"], required=True,
                             help="必须明确选择：native 为设备坐标；screenshot 为最近压缩图坐标并自动换算")
        cmd.add_argument("--observe", action="store_true")
        cmd.add_argument("--title", help="简短中文动作标题，输入前写入轨迹")
    wait = sub.add_parser("wait")
    wait.add_argument("--duration-ms", default=500, type=int, help="默认 500ms；只在可见加载/动画未结束时追加等待")
    wait.add_argument("--condition", required=True, help="同一等待条件使用同一稳定标识")
    sub.add_parser("observe").add_argument("--ui-tree", action="store_true")
    step = sub.add_parser("step", help="核实上一图、执行单个输入、默认等待500ms并返回下一图；无动作时复用已有图")
    source = step.add_mutually_exclusive_group(required=True)
    source.add_argument("--input-file")
    source.add_argument("--input-json", help="直接传入 JSON 对象，避免临时标注文件")
    annotation = sub.add_parser("observation").add_subparsers(dest="operation", required=True).add_parser("annotate")
    annotation.add_argument("--observation", required=True)
    annotation.add_argument("--input-file", required=True)
    close = sub.add_parser("action").add_subparsers(dest="operation", required=True).add_parser(
        "close", help="仅经用户明确授权，将指定未决动作按失败关闭；不代表画面验证失败")
    close.add_argument("--action", required=True)
    close.add_argument("--user-approved", action="store_true")
    close.add_argument("--authorization", required=True, help="用户明确授权的原文或说明")
    close.add_argument("--reason", required=True)
    sub.add_parser("state").add_subparsers(dest="operation", required=True).add_parser("show")
    tail = sub.add_parser("trace").add_subparsers(dest="operation", required=True).add_parser("tail")
    tail.add_argument("--limit", type=int, default=20)
    for name in ("experiment", "knowledge"):
        operations = sub.add_parser(name).add_subparsers(dest="operation", required=True)
        operations.add_parser("record").add_argument("--input-file", required=True)
        if name == "knowledge":
            operations.add_parser("audit")
    mapping = sub.add_parser("map").add_subparsers(dest="operation", required=True)
    mapping.add_parser("record").add_argument("--input-file", required=True)
    mapping.add_parser("list")
    for name in ("show", "route"):
        cmd = mapping.add_parser(name)
        cmd.add_argument("--map", required=True)
        cmd.add_argument("--instance")
        if name == "route":
            cmd.add_argument("--start", required=True)
            cmd.add_argument("--goal", required=True)
            cmd.add_argument("--allow-probable", action="store_true")
    measurements = sub.add_parser("metric").add_subparsers(dest="operation", required=True)
    measurements.add_parser("record").add_argument("--input-file", required=True)
    measurements.add_parser("list")
    skills = sub.add_parser("skill").add_subparsers(dest="operation", required=True)
    skills.add_parser("candidate").add_argument("--input-file", required=True)
    skills.add_parser("list")
    for name in ("validate", "activate"):
        cmd = skills.add_parser(name)
        cmd.add_argument("--candidate", required=True)
        if name == "validate":
            cmd.add_argument("--input-file", required=True)
    proposals = sub.add_parser("proposal").add_subparsers(dest="operation", required=True)
    proposals.add_parser("record").add_argument("--input-file", required=True)
    for name in ("show", "decide", "apply"):
        cmd = proposals.add_parser(name)
        cmd.add_argument("--proposal", required=True)
        if name == "decide":
            cmd.add_argument("--input-file", required=True)
    sub.add_parser("compare").add_argument("--input-file", required=True)
    sub.add_parser("evaluate")
    run = sub.add_parser("run", help="用独立墙钟监督器启动全新 Codex CLI 游戏会话")
    for arg in ("game", "device", "goal"):
        run.add_argument(f"--{arg}", required=True)
    run.add_argument("--limits-file")
    run.add_argument("--codex", default="codex")
    run.add_argument("--model")
    return p


def input_file(path, root):
    if Path(path).is_absolute():
        raise GamectlError("RELATIVE_PATH_REQUIRED", "输入 JSON 使用相对项目根目录的路径")
    data = read_json(Path(root) / path)
    if not isinstance(data, dict):
        raise GamectlError("INVALID_INPUT", "输入 JSON 必须为对象")
    return data


def configure_game(controller, args):
    sessions = controller.sessions
    directory = sessions.root / "games" / identifier(args.game)
    path = directory / "manifest.json"
    if args.operation == "init":
        if path.exists():
            raise GamectlError("GAME_EXISTS", "游戏已经初始化，不覆盖现有记录")
        manifest = {"schema_version": 1, "game_id": args.game, "name": args.name, "platform": "android",
                    "package_name": None, "game_version": None, "device_id": None, "control_mode": "adb",
                    "knowledge_version": 1, "created_at": now()}
        write_json(path, manifest)
        (directory / "profile.md").write_text(f"# {args.name}\n\n尚无经设备验证的玩法知识。\n", encoding="utf-8")
        for name, title in (("knowledge", "游戏知识"), ("skills", "游戏专属技能")):
            (directory / name).mkdir(parents=True, exist_ok=True)
            (directory / name / "INDEX.md").write_text(f"# {title}索引\n\n暂无已验证条目。\n", encoding="utf-8")
        return manifest
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+", args.package):
        raise GamectlError("INVALID_PACKAGE", "无效 Android 包名")
    with file_lock(sessions.runtime / "registry.lock", blocking=True):
        with file_lock(sessions.device_lock(args.device)):
            current = directory / "state" / "current_session.json"
            if current.exists():
                old = read_json(current)
                try:
                    sessions.check(old)
                except GamectlError as exc:
                    if exc.code not in {"STOPPED", "DEADLINE", "SESSION_ENDED", "NOT_OWNER"}:
                        raise
                else:
                    raise GamectlError("GAME_OWNED", "结束当前会话后才能更改设备配置")
            manifest = read_json(path)
            adb = Adb(args.adb, args.device)
            adb.ensure_connected()
            version = adb.package_version(args.package)
            manifest.update(package_name=args.package, device_id=args.device, game_version=version, verified_at=now())
            write_json(path, manifest)
            return manifest


def dispatch(args):
    controller = Controller(args.root, adb=args.adb, runtime=args.runtime_dir,
                            screenshot_short_edge=args.screenshot_short_edge)
    sessions = controller.sessions
    command = args.command
    expected = os.environ.get("GAMECTL_SESSION")
    if expected and ((command == "run" or (command == "game" and args.operation != "list")) or (command == "session" and args.operation == "start") or
                     (args.session and args.session != expected)):
        raise GamectlError("RUNNER_SESSION", "监督会话中不能新建、切换或重置执行预算")
    if command == "devices":
        return {"devices": Adb(args.adb).devices()}
    if command in {"connect", "status", "packages"}:
        adb = Adb(args.adb, args.device)
        if command == "connect":
            output = Adb(args.adb).run("connect", args.device).decode().strip()
            adb.ensure_connected()
            return {"device_id": args.device, "output": output}
        adb.ensure_connected()
        if command == "packages":
            return {"packages": adb.shell("pm", "list", "packages", "-3").splitlines()}
        return {"device_id": args.device, "state": "device", "package_name": adb.current_package(), "rotation": adb.rotation()}
    if command == "game":
        if args.operation == "list":
            return {"games": [read_json(path) for path in sorted((sessions.root / "games").glob("*/manifest.json"))]}
        return configure_game(controller, args)
    if command == "run" or (command == "session" and args.operation == "start"):
        adb = Adb(args.adb, args.device)
        adb.ensure_connected()
        manifest = read_json(sessions.root / "games" / identifier(args.game) / "manifest.json")
        if manifest.get("package_name") and adb.package_version(manifest["package_name"]) != manifest["game_version"]:
            raise GamectlError("VERSION_CHANGED", "游戏版本变化，先 configure 核实并重新验证受影响知识")
        limits = input_file(args.limits_file, sessions.root) if args.limits_file else None
        if command == "run":
            return run_codex(controller, args.game, args.device, args.goal, limits=limits, codex=args.codex, model=args.model)
        return sessions.start(args.game, args.device, limits=limits, goal=args.goal)
    if not args.session:
        raise GamectlError("SESSION_REQUIRED", "请显式指定 --session")
    sid = args.session
    records = Records(sessions)
    if command in {"state", "trace"} or (command == "session" and args.operation == "status"):
        state = sessions.load(sid)
        if command == "trace":
            if args.limit <= 0:
                raise GamectlError("INVALID_LIMIT", "limit 必须大于零")
            return {"events": read_events(sessions.trace_dir(state) / "events.jsonl")[-args.limit:]}
        return state
    if command == "session":
        if args.operation == "stop":
            return sessions.stop(sid)
        if args.operation == "end":
            return sessions.end(sid)
        if args.operation == "handoff":
            return sessions.handoff(sid, args.from_actor, args.to_actor, args.reason)
        return records.checkpoint(sid, input_file(args.input_file, sessions.root))
    if command == "observe":
        return controller.observe(sid, ui_tree=args.ui_tree)
    if command == "step":
        data = json.loads(args.input_json) if args.input_json is not None else input_file(args.input_file, sessions.root)
        return controller.step(sid, data)
    if command == "observation":
        return records.annotate(sid, args.observation, input_file(args.input_file, sessions.root))
    if command == "action":
        return records.close_action(sid, args.action, user_approved=args.user_approved,
                                    authorization=args.authorization, reason=args.reason)
    if command == "wait":
        return controller.wait(sid, args.duration_ms, args.condition)
    if command in {"tap", "swipe", "long-press", "pinch", "key"}:
        names = {"tap": ["x", "y"], "swipe": ["from_x", "from_y", "to_x", "to_y", "duration_ms"],
                 "long-press": ["x", "y", "duration_ms"],
                 "pinch": ["center_x", "center_y", "start_distance", "end_distance", "duration_ms"],
                 "key": ["key"]}[command]
        return controller.action(sid, command.replace("-", "_"), {name: getattr(args, name) for name in names},
                                 observe=args.observe, coordinate_space=getattr(args, "coordinate_space", None), title=args.title)
    if command == "app":
        if args.operation == "current":
            with sessions.locked(sid) as state:
                return {"package_name": controller.transport(state).current_package()}
        if args.operation == "launch" and args.package and args.package != sessions.load(sid)["package_name"]:
            raise GamectlError("WRONG_PACKAGE", "启动包必须与会话绑定包一致")
        return controller.action(sid, f"app_{args.operation}", {}, observe=getattr(args, "observe", False), title=args.title)
    if command in {"experiment", "knowledge"}:
        if args.operation == "audit":
            return audit_knowledge(sessions, sid)
        return getattr(records, command)(sid, input_file(args.input_file, sessions.root))
    if command == "map":
        maps = Maps(sessions)
        if args.operation == "record":
            return maps.record(sid, input_file(args.input_file, sessions.root))
        if args.operation == "list":
            state = sessions.load(sid)
            directory = sessions.root / "games" / state["game_id"] / "knowledge" / "maps"
            return {"maps": [read_json(path) for path in sorted(directory.glob("*/*.json"))]}
        if args.operation == "show":
            return maps.show(sid, args.map, args.instance)
        return maps.route(sid, args.map, args.start, args.goal, instance_id=args.instance, allow_probable=args.allow_probable)
    if command == "metric":
        if args.operation == "record":
            return record_measurement(sessions, sid, input_file(args.input_file, sessions.root))
        return {"measurements": latest_measurements(sessions.trace_dir(sessions.load(sid)))}
    if command == "skill":
        lifecycle = SkillLifecycle(sessions)
        if args.operation == "candidate":
            return lifecycle.candidate(sid, input_file(args.input_file, sessions.root))
        if args.operation == "validate":
            return lifecycle.validate(sid, args.candidate, input_file(args.input_file, sessions.root))
        if args.operation == "activate":
            return lifecycle.activate(sid, args.candidate)
        directory = lifecycle.directory(sessions.load(sid))
        return {"active": read_json(directory / "active.json") if (directory / "active.json").exists() else {},
                "candidates": [read_json(path) for path in sorted(directory.glob("candidates/*/candidate.json"))]}
    if command == "proposal":
        proposals = Proposals(sessions)
        if args.operation == "record":
            return proposals.record(sid, input_file(args.input_file, sessions.root))
        if args.operation == "decide":
            return proposals.decide(sid, args.proposal, input_file(args.input_file, sessions.root))
        if args.operation == "apply":
            return proposals.apply(sid, args.proposal)
        return read_json(proposals.directory(sessions.load(sid)) / f"{identifier(args.proposal)}.json")
    if command == "compare":
        return compare_sessions(sessions, sid, input_file(args.input_file, sessions.root))
    if command == "evaluate":
        return evaluate(sessions, sid)
    raise GamectlError("UNKNOWN_COMMAND", command)


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        result = dispatch(args)
        result.setdefault("command_status", "completed")
    except GamectlError as exc:
        result = {"command_status": "error", "error": exc.as_dict()}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        result = {"command_status": "error", "error": {"code": "INVALID_DATA", "message": str(exc)}}
    except KeyboardInterrupt:
        result = {"command_status": "error", "error": {"code": "INTERRUPTED", "message": "命令被中断"}}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)
    if result["command_status"] == "error":
        return 1
    if args.command == "run" and result.get("reason") not in {"completed", "blocked"}:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
