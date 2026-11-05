# Codex-first Mobile Game Agent

让 Codex 从 Android 游戏实际画面学习机制，通过本地 Python CLI 操作设备，保存证据与知识，并在新会话中复用。项目目标和已确认边界见 [plan.md](plan.md)。

当前提供设备连接、应用控制、截图与可选 UI Tree、单设备独占、持久会话预算、可取消输入、检查点、知识实验与基础评估。游戏语义由 Codex 看图判断。运行环境为 macOS / Linux（使用 POSIX 文件锁和进程组），Python 3.14.2、ADB、Pillow；不依赖 MCP。截图默认等比缩小至短边不超过 768，使用 JPEG 质量 90，只保存压缩图。使用压缩图坐标操作时加 `--coordinate-space screenshot` 自动换算；默认仍使用原始设备坐标。

2026-11-05 后续实现增加了地图/战斗 Skill（通用 Skill 共九个）、拓扑地图与路径建议、任务/覆盖/资源/战斗采样、技能候选与回归记录、通用 Skill 提案、离线知识审计、知识对照报告、三种辅助角色和控制权交接。**本轮按要求暂不验证，新增实现及受影响的旧功能均未重新运行测试。** [扩展流程](docs/extended-workflows.md) 和 [协作约定](docs/agents.md) 给出实际调用格式；[实施状态](docs/implementation-report.md#后续规划实现本轮未验证) 区分历史验收与当前代码。

开发期间的临时游戏项目及其本地运行数据已清理，仓库不预置已接入游戏。使用前按下述步骤创建自己的游戏项目；文档中的历史验收记录不表示当前仍保留对应游戏与原始证据。

## 使用

```sh
source "/Users/zhui/Work/p/Codex-workspace/py3venv/bin/activate"
python3 -m pip install -e "/Users/zhui/Work/p/autogame"
python3 "/Users/zhui/Work/p/autogame/tools/gamectl/gamectl.py" devices
python3 "/Users/zhui/Work/p/autogame/tools/gamectl/gamectl.py" status --device "<ADB_SERIAL>"
```

首次接入：`game init --game ID --name 名称`，然后 `game configure --game ID --device SERIAL --package PACKAGE`，工具从设备核实包名与版本，不预填玩法知识。示例中的 `<GAME_ID>`、`<ADB_SERIAL>` 需替换为新建游戏 ID 和实际设备标识。

运行带独立限时监督的全新游戏会话：

```sh
source "/Users/zhui/Work/p/Codex-workspace/py3venv/bin/activate"
python3 "/Users/zhui/Work/p/autogame/tools/gamectl/gamectl.py" run \
  --game "<GAME_ID>" --device "<ADB_SERIAL>" \
  --goal "读取已有知识，自主完成当前另一个普通游戏任务，并保留完成证据"
```

该入口需要可用且已登录的 Codex CLI；使用现有模型配置、workspace-write 沙箱，保留用户审批机制。它不绕过沙箱，不继承旧聊天。外部停止入口为 `--session SESSION session stop`，会取消该轮 Agent 及控制动作。进度写入该会话 `agent.jsonl`、`agent.stderr.log` 与 `events.jsonl`；读取已有文件，不另起一次游戏运行查询进度。

App 手动控制可用 `session start` 后逐命令操作。该模式不能宣称 App 模型思考已具备独立强制截止。完整命令、JSON 输入和结果含义见 [CLI 文档](docs/gamectl.md)。

## 验证

以下为后续用户要求验证时的入口，本轮没有执行；还需做 Skill/Schema/角色配置检查和适用的设备验收。

```sh
source "/Users/zhui/Work/p/Codex-workspace/py3venv/bin/activate"
python3 -m unittest discover -s "/Users/zhui/Work/p/autogame/tests" -v
```

[验收案例](docs/acceptance.md)区分自动化核心检查和真实游戏场景。实际实施证据与未覆盖项目记录在 [实施报告](docs/implementation-report.md)。

代码、规范、实验摘要和整理后的知识纳入 Git；截图、逐操作轨迹、当前状态、运行评估默认忽略。知识引用的截图保存在本地 traces 中，不能清理仍被引用的文件；跨机器复用时一并复制对应证据。项目不自动清空游戏、移动存档或提交 Git。
