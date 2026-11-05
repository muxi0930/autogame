---
name: game-bootstrap
description: 初始化或接入本项目的 Android 游戏探索任务，核实设备、应用、观察与知识索引。
---

读取 AGENTS.md 和 [CLI 约定](../../../docs/gamectl.md)。已有会话（包括 GAMECTL_SESSION）直接沿用，不重新创建预算。

1. `devices`、`status --device SERIAL` 核实设备与前台包名；未知包名可用 `packages`，不得靠名称猜包。
2. 首次用 `game init` 建立清单，`game configure` 核实版本。仅初始化配置、索引与状态，不重新生成基础执行器。
3. 显式读取游戏 manifest、profile、knowledge/INDEX.md、skills/INDEX.md。已有检查点时转 game-session-recovery。
4. 没有会话才 `session start`。应用不在前台才 app launch。严格墙钟任务由上层 `run` 入口启动。
5. `observe` 后用本地图像工具实际看图，再 annotate 页面、可见任务与未知项。UI Tree 无内部元素时使用截图。
6. 选择当前可执行普通任务，先保存 completion_criteria，再操作。输出当前观察、会话及下一步。

多游戏接入先 `game list` 核对 game_id 与包名。第二款游戏沿用基础工具，独立 init/configure、索引和状态；不得复制第一款游戏的规则或把空清单视作完成接入。当前任务允许的感知和输入后端未变，发现必要的新能力再记录需求。辅助角色仅在用户要求或适用指令明确授权委派时使用，流程见 [协作约定](../../../docs/agents.md)。

验收：初始化已安装游戏，保存看图后的检查点；断连应返回错误；再次接入不得覆盖知识。[设备案例](../../../docs/acceptance.md)。
