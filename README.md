# Codex-first Mobile Game Agent

让 Codex 从 Android 游戏实际画面学习机制，通过本地 Python CLI 操作设备，保存证据与知识，并在新会话中复用。项目目标和已确认边界见 [plan.md](plan.md)。

当前提供设备连接、应用控制、截图与可选 UI Tree、单设备独占、持久会话预算、可取消输入、检查点、知识实验与基础评估。游戏语义由 Codex 看图判断。运行环境为 macOS / Linux（使用 POSIX 文件锁和进程组），Python 3.14.2、ADB、Pillow；不依赖 MCP。截图原图短边低于 760 像素时保留尺寸（如 640×380），达到或超过 760 时默认等比缩至短边上限 360（16:9 横屏为 640×360），均保存为 JPEG、质量 90。坐标操作必须显式指定 `--coordinate-space screenshot`（所见图片坐标，控制器自动换算）或 `native`（原始设备坐标），step 同样必须传 `coordinate_space`；Agent 看图直接提交对应像素坐标，不手算比例，动作日志保留原始参数与换算结果。

2026-11-05 后续实现增加了地图/战斗 Skill（通用 Skill 共九个）、拓扑地图与路径建议、任务/覆盖/资源/战斗采样、技能候选与回归记录、通用 Skill 提案、离线知识审计、知识对照报告、三种辅助角色和控制权交接。**本轮按要求暂不验证，新增实现及受影响的旧功能均未重新运行测试。** [扩展流程](docs/extended-workflows.md) 和 [协作约定](docs/agents.md) 给出实际调用格式；[实施状态](docs/implementation-report.md#后续规划实现本轮未验证) 区分历史验收与当前代码。

开发期间的临时游戏项目及其本地运行数据已清理，仓库不预置已接入游戏。使用前按下述步骤创建自己的游戏项目；文档中的历史验收记录不表示当前仍保留对应游戏与原始证据。

## 使用

从项目根目录执行。首次使用 Python 3.14.2 创建项目内虚拟环境：`python3 -m venv ".venv"`；之后先激活环境。

```sh
source ".venv/bin/activate"
python3 -m pip install -e "."
python3 "tools/gamectl/gamectl.py" devices
python3 "tools/gamectl/gamectl.py" status --device "<ADB_SERIAL>"
```

首次接入：`game init --game ID --name 名称`，然后 `game configure --game ID --device SERIAL --package PACKAGE`，工具从设备核实包名与版本，不预填玩法知识。示例中的 `<GAME_ID>`、`<ADB_SERIAL>` 需替换为新建游戏 ID 和实际设备标识。

运行带独立限时监督的全新游戏会话：

```sh
source ".venv/bin/activate"
python3 "tools/gamectl/gamectl.py" run \
  --game "<GAME_ID>" --device "<ADB_SERIAL>" \
  --goal "读取已有知识，自主完成当前另一个普通游戏任务，并保留完成证据"
```

该入口需要可用且已登录的 Codex CLI；使用现有模型配置、workspace-write 沙箱，保留用户审批机制。它不绕过沙箱，不继承旧聊天。外部停止入口为 `--session SESSION session stop`，会取消该轮 Agent 及控制动作。进度写入该会话 `agent.jsonl`、`agent.stderr.log` 与 `events.jsonl`；读取已有文件，不另起一次游戏运行查询进度。

App 手动控制可用 `session start` 后逐命令操作。该模式不能宣称 App 模型思考已具备独立强制截止。完整命令、JSON 输入和结果含义见 [CLI 文档](docs/gamectl.md)。

## 本地任务监看

```sh
node "tools/task-monitor/server.mjs"
```

打开 [证据工作台](http://127.0.0.1:4173/)，每秒同步当前任务、全部会话与步骤。支持前后截图、核实证据、参数、原始 JSON 和整个轨迹目录浏览。Node 原生只读服务监听 `0.0.0.0`，可通过本机局域网 IP 访问，无需安装 npm 依赖或运行 Python 后端。步骤标题优先使用游戏核实说明并实时更新；未核实时使用工作 Agent 通过 `action.title` 或 `--title` 记录的动作意图。端口、状态含义与操作说明见 [任务监看文档](docs/task-monitor.md)。

## 验证

自动化回归入口如下；fixture 只验证控制与记录规则，真实设备验收单独执行。

```sh
source ".venv/bin/activate"
python3 -m unittest discover -s "tests" -v
node --test "tests/task-monitor.test.mjs"
```

[验收案例](docs/acceptance.md)区分自动化核心检查和真实游戏场景。实际实施证据与未覆盖项目记录在 [实施报告](docs/implementation-report.md)。

## 工具与测试目录

| 位置 | 职责 |
|---|---|
| `tools/gamectl/gamectl.py` | 统一 CLI 入口 |
| `tools/gamectl/client.mjs` | 单次调用返回状态与内联截图的本地适配器 |
| `tools/task-monitor/` | Node 原生只读实时任务与轨迹工作台 |
| `tools/gamectl/lib/` | 控制、会话、证据、监督执行，以及地图、指标、技能与评估模块；由 CLI 或共享控制器调用 |
| `tools/gamectl/observe_benchmark.py` | 手动设备截图测量工具，不属于自动测试；仅显式运行时访问设备 |
| `tools/gamectl/android/`、`tools/gamectl/build_pinch.py` | 双指缩放设备端源码、预编译 DEX 与构建入口 |
| `tests/test_*.py` | 核心业务规则、边界与回归测试 |
| `tests/support.py`、`tests/fixtures/` | 测试隔离环境与 fake-adb，共用辅助代码 |

手动截图测量先查看 `python3 "tools/gamectl/observe_benchmark.py" --help`；实际运行须显式指定 `--session`，沿用该会话的设备锁和限额。临时输入优先使用 `step --input-json`；必须落盘时放入对应会话的 `inputs/`，不散落在项目根目录。

双指缩放使用 `pinch` 或 `step` 的 `kind="pinch"`，指定中心点、起止指距与持续时间；支持截图坐标换算，沿用互斥、预算、未决动作与证据流程。预编译辅助程序由控制器通过 ADB 部署运行，不安装 APK。参数、构建与取消语义见 [双指缩放](docs/gamectl.md#双指缩放)。

代码、规范、实验摘要和整理后的知识纳入 Git；截图、逐操作轨迹、当前状态、运行评估默认忽略。知识引用的截图保存在本地 traces 中，不能清理仍被引用的文件；跨机器复用时一并复制对应证据。项目不自动清空游戏、移动存档或提交 Git。
