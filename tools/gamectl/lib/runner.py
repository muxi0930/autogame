"""One persistent deadline for fresh, file-restored Codex executions."""
import json
import os
from pathlib import Path
import subprocess
import time

from .common import GamectlError, now, read_events, terminate_group, write_json
from .records import Records


def terminal_reason(sessions, state):
    task = state["active_task"]
    records = Records(sessions)
    if task.get("result") in {"success", "failure"} and task.get("completion_criteria"):
        try:
            records.evidence(state, task.get("evidence"))
        except GamectlError:
            pass
        else:
            if task["result"] == "failure":
                return "task_failed"
            if not state["pending_action_id"] and not state["unresolved_actions"]:
                return "completed"
    blocked = state.get("blocked_reason")
    allowed = {"resource_shortage", "waiting", "unresolved_action", "capability",
               "connection", "no_viable_path", "authorization_required"}
    if (isinstance(blocked, dict) and blocked.get("kind") in allowed and
            blocked.get("details") and blocked.get("no_feasible_tasks") is True):
        try:
            records.evidence(state, blocked.get("evidence"))
        except GamectlError:
            pass
        else:
            return "blocked"
    return None


def progress_key(sessions, state):
    events = read_events(sessions.trace_dir(state) / "events.jsonl")
    return json.dumps([state["active_task"], state["pending_action_id"], state["unresolved_actions"],
                       sum(e["event"] in {"action_started", "verification"} for e in events)], sort_keys=True)


def supervise(sessions, state, argv, *, prompt=None, env=None):
    sid = state["session_id"]
    directory = sessions.trace_dir(state)
    sessions.check(state)
    started = time.monotonic()
    process = None
    reason = "completed"
    returncode = None
    attempts = 0
    stalled_exits = 0
    previous_progress = progress_key(sessions, state)
    next_prompt = prompt
    try:
        with (directory / "agent.jsonl").open("ab") as output, (directory / "agent.stderr.log").open("ab") as error:
            while True:
                sessions.check(sessions.load(sid))
                attempts += 1
                process = subprocess.Popen(argv, cwd=sessions.root, env=env, start_new_session=True,
                                           stdin=subprocess.PIPE if next_prompt is not None else subprocess.DEVNULL,
                                           stdout=output, stderr=error)
                if next_prompt is not None:
                    process.stdin.write(next_prompt.encode())
                    process.stdin.close()
                while True:
                    if process.poll() is not None:
                        reason = "completed" if process.returncode == 0 else "agent_failed"
                        break
                    try:
                        sessions.check(state)
                    except GamectlError as exc:
                        reason = exc.code.lower()
                        sessions.stop(sid, "segment_timeout" if exc.code == "DEADLINE" else reason)
                        try:
                            terminate_group(process)
                        except PermissionError:
                            # macOS can reject killpg if the child exits between
                            # the stop check and signalling its process group.
                            if process.poll() is None:
                                raise
                        break
                    time.sleep(0.05)
                returncode = process.wait()
                # A process may exit immediately after writing a stop marker.
                # Respect cancellation without signalling an already-reaped PID.
                if reason in {"completed", "agent_failed"}:
                    try:
                        sessions.check(state)
                    except GamectlError as exc:
                        reason = exc.code.lower()
                if reason != "completed":
                    break
                current = sessions.load(sid)
                reason = terminal_reason(sessions, current)
                if reason:
                    break
                progress = progress_key(sessions, current)
                stalled_exits = stalled_exits + 1 if progress == previous_progress else 0
                previous_progress = progress
                if stalled_exits >= 3:
                    reason = "agent_stalled"
                    break
                try:
                    sessions.check(current)
                except GamectlError as exc:
                    reason = "premature_exit" if exc.code == "SESSION_ENDED" else exc.code.lower()
                    break
                sessions.event(current, "agent_continuation", previous_attempt=attempts,
                               stalled_exits=stalled_exits, deadline_at=current["deadline_at"])
                next_prompt = (prompt or "") + f"""
上一次执行提前结束，持久化目标尚未完成，也未记录合格停止条件。继续执行原目标。
沿用会话 {sid} 和原截止时间 {state['deadline_at']}；不得新建会话或延长预算。
从文件和实际观测恢复，先核实未决动作；不要重复输入。丢失指引时加载游戏专属任务追踪规则。
恢复按 .agents/skills/game-session-recovery/SKILL.md：以当前 state show 为准，跳过已关闭动作；无当前未决且完成看图标注与检查点核对后主动 checkpoint recovery_confirmed=true 并继续，无需用户代办。
阶段性说明、保存检查点和完成子任务后继续调用工具，不等用户催促。
只有原目标完成，或按 docs/gamectl.md 保存带证据且无相关可行任务的阻碍时才结束。
"""
    except GamectlError as exc:
        reason = exc.code.lower()
    except (KeyboardInterrupt, OSError) as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else "launch_failed"
        sessions.stop(sid, reason)
        if process:
            terminate_group(process)
            returncode = process.returncode
    finally:
        # Stop detached controller processes as well as the Agent process group.
        if reason in {"completed", "blocked"}:
            try:
                sessions.end(sid)
            except GamectlError as exc:
                if exc.code != "BUSY":
                    raise
        sessions.stop(sid, "runner_finished" if reason in {"completed", "blocked"} else reason)
        final_state = sessions.load(sid)
        accepted = reason in {"completed", "blocked"}
        record = {"session_id": sid, "reason": reason, "agent_returncode": returncode,
                  "agent_attempts": attempts, "task_result": final_state["active_task"]["result"],
                  "blocked_reason": final_state["blocked_reason"],
                  "pending_action_id": final_state["pending_action_id"],
                  "command_status": "completed" if accepted else "error",
                  "error": None if accepted else {"code": reason.upper(), "message": f"Codex 执行结束原因: {reason}"},
                  "elapsed_seconds": time.monotonic() - started, "finished_at": now(),
                  "deadline_at": state["deadline_at"], "agent_events": sessions.reference(directory / "agent.jsonl"),
                  "agent_stderr": sessions.reference(directory / "agent.stderr.log")}
        write_json(directory / "runner.json", record)
    return record


def run_codex(controller, game, device, goal, *, limits=None, codex="codex", model=None):
    sessions = controller.sessions
    state = sessions.start(game, device, limits=limits, goal=goal)
    sid = state["session_id"]
    entry = Path("tools/gamectl/gamectl.py")
    prompt = f"""执行游戏目标：{goal}
这是全新会话，只能通过项目持久化文件及实际观测恢复知识，不读取旧聊天。
已创建执行会话 {sid}，game_id={game}，设备={device}；不要新建或延长会话。
截止时间 {state['deadline_at']}，执行入口会独立取消超时进程。
先读取 AGENTS.md、.agents/skills/game-session-recovery/SKILL.md（首次运行可用 game-bootstrap）、
games/{game}/manifest.json、knowledge/INDEX.md、skills/INDEX.md、state/current_session.json。
恢复以当前 state show 的 pending_action_id、unresolved_actions、recovery_required 为准，不从 recovery_checkpoint 历史快照重新引入旧动作。
人工授权关闭的动作不再 verification；遇 ALREADY_VERIFIED 重新读状态，去掉旧 verification 后补交当前图标注。
无当前未决、已完成看图标注与检查点核对且会话有效时，主动 checkpoint recovery_confirmed=true 后继续目标，不要求用户再次授权或代办。
统一入口为 {entry}，每个命令显式加 --session {sid}。执行 Python 前加载项目约定的虚拟环境。
普通动作优先使用 step 合并上一图标注核实、下一单个输入、默认500ms等待和截图。
每次动作提供简短中文意图标题：step 的 action.title；独立动作命令使用 --title。标题在输入前保存，不把尚未核实的结果写成成功；客户端工具 title 不能代替轨迹标题。
有 node_repl 时使用 tools/gamectl/client.mjs 的 createGameClient（显式传 session，默认虚拟环境为项目内 .venv），
通过 client.step(request, nodeRepl) 在同一次调用中显示截图；格式与示例见 docs/gamectl.md。
必须实际看到图后才提交 image_viewed=true；内联已显示的图无需再调用 view_image。
动作后已有清晰截图时直接核实复用，不再 observe；只有动画未结束、页面变化或恢复时刷新。
首次等待500ms，超过500ms须说明实际加载/动画依据，不用3秒作为习惯默认值。
截图为压缩 JPEG，width/height 是原始设备尺寸，screenshot_width/screenshot_height 是图像尺寸。
原图短边低于760像素时只编码JPEG，不缩放；例如640×380原样保存，截图与设备坐标1:1。
tap/long-press/swipe/pinch 必须明确坐标空间：看压缩图使用 --coordinate-space screenshot，原始设备坐标使用 native；step 的 action 同样必须传 coordinate_space，漏传会被拒绝。
看图动作直接提交最近所见图片的像素坐标并选择screenshot；坐标换算由控制器处理，不自行乘比例再提交。
不得查外部游戏攻略、预设游戏规则、真实付费或重置存档。
这是已授权的游戏任务执行；游戏内已有资源可按目标需要使用。
目标明确后在预算内连续执行；看图决策、阶段汇报、checkpoint、完成子任务都不是停止条件。
只简短报告关键进展、策略改变或阻碍，不持续叙述思考过程；发出进度后继续调用工具，不等待用户回复。
无目标或追踪丢失时先加载知识索引中已有的任务面板/任务详情/恢复指引规则，核对实际画面后恢复推进。
未知页面先观察；连续失败先重规划；未决动作先核实。有相关可行下一步时不要询问用户是否继续。
用户中途询问状态时简短回答后继续原目标，除非用户明确停止或替换目标。
仅在原目标有证据完成、用户停止、预算到期，或实际受阻且无相关可行任务时结束。
受阻退出前按 docs/gamectl.md 保存 blocked_reason 的 kind、details、evidence、no_feasible_tasks=true。
正常结束先保存目标结果或阻碍与证据；由监督器结束会话，不自行 session end/stop。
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
