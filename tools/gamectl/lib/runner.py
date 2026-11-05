"""A process deadline around one fresh Codex execution, not an agent framework."""
import os
from pathlib import Path
import subprocess
import time

from .common import GamectlError, now, terminate_group, write_json


def supervise(sessions, state, argv, *, prompt=None, env=None):
    sid = state["session_id"]
    directory = sessions.trace_dir(state)
    sessions.check(state)
    started = time.monotonic()
    process = None
    reason = "completed"
    returncode = None
    try:
        with (directory / "agent.jsonl").open("wb") as output, (directory / "agent.stderr.log").open("wb") as error:
            process = subprocess.Popen(argv, cwd=sessions.root, env=env, start_new_session=True,
                                       stdin=subprocess.PIPE if prompt is not None else subprocess.DEVNULL,
                                       stdout=output, stderr=error)
            if prompt is not None:
                process.stdin.write(prompt.encode())
                process.stdin.close()
            while True:
                try:
                    sessions.check(state)
                except GamectlError as exc:
                    reason = exc.code.lower()
                    sessions.stop(sid, "segment_timeout" if exc.code == "DEADLINE" else reason)
                    terminate_group(process)
                    break
                if process.poll() is not None:
                    reason = "completed" if process.returncode == 0 else "agent_failed"
                    break
                time.sleep(0.05)
            returncode = process.wait()
    except (KeyboardInterrupt, OSError) as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "launch_failed"
        sessions.stop(sid, reason)
        if process:
            terminate_group(process)
            returncode = process.returncode
    finally:
        # Stop detached controller processes as well as the Agent process group.
        if reason == "completed":
            try:
                sessions.end(sid)
            except GamectlError as exc:
                if exc.code != "BUSY":
                    raise
        sessions.stop(sid, "runner_finished" if reason == "completed" else reason)
        record = {"session_id": sid, "reason": reason, "agent_returncode": returncode,
                  "command_status": "completed" if reason == "completed" else "error",
                  "error": None if reason == "completed" else {"code": reason.upper(), "message": f"Codex 执行结束原因: {reason}"},
                  "elapsed_seconds": time.monotonic() - started, "finished_at": now(),
                  "deadline_at": state["deadline_at"], "agent_events": str(directory / "agent.jsonl"),
                  "agent_stderr": str(directory / "agent.stderr.log")}
        write_json(directory / "runner.json", record)
    return record


def run_codex(controller, game, device, goal, *, limits=None, codex="codex", model=None):
    sessions = controller.sessions
    state = sessions.start(game, device, limits=limits, goal=goal)
    sid = state["session_id"]
    entry = sessions.root / "tools" / "gamectl" / "gamectl.py"
    prompt = f"""执行游戏目标：{goal}
这是全新会话，只能通过项目持久化文件及实际观测恢复知识，不读取旧聊天。
已创建执行会话 {sid}，game_id={game}，设备={device}；不要新建或延长会话。
截止时间 {state['deadline_at']}，执行入口会独立取消超时进程。
先读取 AGENTS.md、.agents/skills/game-session-recovery/SKILL.md（首次运行可用 game-bootstrap）、
games/{game}/manifest.json、knowledge/INDEX.md、skills/INDEX.md、state/current_session.json。
统一入口为 {entry}，每个命令显式加 --session {sid}。执行 Python 前加载项目约定的虚拟环境。
每次 observe 后实际调用本地图像读取工具，再提交 observation annotate。
截图为压缩 JPEG，width/height 是原始设备尺寸，screenshot_width/screenshot_height 是图像尺寸。
使用压缩图坐标时 tap/long-press/swipe 必须加 --coordinate-space screenshot，由控制器换算。
不得查外部游戏攻略、预设游戏规则、真实付费或重置存档。
这是已授权的游戏任务执行；游戏内已有资源可按目标需要使用。
关键动作、任务完成及阻碍实时保存检查点。资源不足或长等待无可行相关任务时保存并结束。
输出引用知识、实际完成证据、未完成原因及下一步；不得把工具成功当成任务完成。
"""
    argv = [codex, "exec", "--json", "--sandbox", "workspace-write", "--add-dir", str(sessions.runtime),
            "-C", str(sessions.root)]
    if model:
        argv += ["--model", model]
    argv.append("-")
    env = {**os.environ, "GAMECTL_RUNTIME_DIR": str(sessions.runtime), "GAMECTL_SESSION": sid,
           "GAMECTL_ADB": controller.adb_binary,
           "GAMECTL_SCREENSHOT_SHORT_EDGE": str(controller.screenshot_short_edge)}
    return supervise(sessions, state, argv, prompt=prompt, env=env)
