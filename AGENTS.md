# 手机游戏 Agent 项目约定

使用中文沟通。执行 Python 或 pip 前加载虚拟环境：
`source "/Users/zhui/Work/p/Codex-workspace/py3venv/bin/activate"`。
当前锁定 Python 3.14.2，核心运行依赖标准库、ADB 与用于截图压缩的 Pillow。遵循最小变更；review、解释、诊断不自动修改代码。

## 游戏任务

- 首先读取对应 `games/<game_id>/manifest.json`、`knowledge/INDEX.md`、`skills/INDEX.md` 和当前检查点。游戏专属技能目录不会自动发现，必须显式读取。
- 所有手机操作调用 `tools/gamectl/gamectl.py`，或导入 `Controller`；禁止在游戏任务中另写 ADB 输入通道。
- 每轮显式绑定设备、包名与会话。设备独占锁位于 `/tmp/gamectl-<uid>`；真实任务不能更换 runtime-dir 绕过互斥。
- Observe → Understand → Plan → Execute → Verify → Record。返回截图路径后，必须用 `view_image` 或当前入口的本地图像工具实际读图，再调用 `observation annotate`。
- 输入与游戏成功分开记录。存在 pending / unresolved 动作时先核实，不重复消耗。坐标使用原始截图像素，旋转或页面变化后重新观察。
- 截图只保存压缩 JPEG，默认短边上限 768、质量 90，不放大小图。width/height 保留原始设备尺寸，screenshot_width/screenshot_height 为实际图像尺寸；使用压缩图坐标时 tap/long-press/swipe 加 --coordinate-space screenshot 自动换算，默认输入仍为原始坐标。
- 模型常识只能提出假设；不主动查外部游戏攻略。界面、规则和策略必须来自游戏画面、游戏内文字或已保存的自学证据。
- 关键步骤即时 checkpoint。默认 30 分钟，单一条件累计等待 60 秒，同条件同操作连续失败 3 次必须重新观察并记录策略调整；CLI 进程重启不重置限额。
- 资源不足、长计时等待单独报告，不计作无效操作。有相关可行任务则转向，否则保存并结束，等待用户继续。
- 可按任务与必要探索需要使用已有游戏内资源，包括稀缺货币；不真实付费、充值。删除存档、重置进度、账号绑定需单独明确授权。
- `confirmed` 要求同版本和适用条件下至少两次独立验证且没有未解决反例。历史知识不等于当前状态，未知字段保持 null。
- 游戏知识与专属技能经验证后可更新。运行期通用 Skill 变更先保存具体差异、证据和回归结果，用户确认后再应用。当前实施任务授权创建初版通用 Skill。
- 只有当前 controller_actor 控制设备；辅助角色定义在 `.codex/agents/`，只在用户或适用指令明确授权委派时启用。Explorer 显式 handoff，沿用原会话与预算；Analyst/Evaluator 只读，主 Agent 合并。详见 `docs/agents.md`。
- 新会话验收用全新 `codex exec`，不使用 resume、不传旧聊天。只传目标和控制会话标识，以文件知识恢复。

## 验证与范围

执行 `python3 -m unittest discover -s "tests" -v`。测试聚焦会话互斥、限额、取消、未决动作、知识可信度及统计；单个测试文件不超过 300 行。
设备验收和模拟测试分别报告；100 次 fixture 成功不等于真实设备或游戏任务验收。
App 当前聊天只能证明设备层限额；模型思考的独立截止使用 `gamectl run` 监督的 Codex CLI 验证。
地图/战斗流程、拓扑记录、技能候选与评估扩展已提供，尚未完成新增能力验证。无需的 OCR、自由移动定位、持续触摸、多指输入和额外调度框架不预建。读写格式见 `docs/gamectl.md` 与 `docs/extended-workflows.md`，验收案例见 `docs/acceptance.md`。用户明确要求暂不验证时不运行测试、Skill 校验或设备验收，记录延期状态。
