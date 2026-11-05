# gamectl 调用与文件约定

所有示例中的 `gamectl` 均代表先加载指定虚拟环境，再执行 `python3 "/Users/zhui/Work/p/autogame/tools/gamectl/gamectl.py"`。全局参数放在子命令前；每次控制显式提供 `--session ID`。参数错误、设备错误和业务拒绝以非零退出码及单行 JSON 返回，帮助文本除外。

## 命令

| 范围 | 命令 |
|---|---|
| 接入 | `devices`、`connect --device SERIAL`、`status --device SERIAL`、`packages --device SERIAL` |
| 游戏 | `game init --game ID --name NAME`；`game configure --game ID --device SERIAL --package PACKAGE` |
| 会话 | `session start --game ID --device SERIAL --goal TEXT [--limits-file /abs/limits.json]`；`session status`、`session end`、`session stop` |
| 应用 | `app current`、`app launch [--package PACKAGE] [--observe]`、`app stop` |
| 输入 | `tap --x X --y Y [--observe]`；`swipe --from-x X --from-y Y --to-x X --to-y Y --duration-ms MS [--observe]`；`long-press --x X --y Y --duration-ms MS [--observe]`；`key --key BACK [--observe]` |
| 观察 | `observe [--ui-tree]`；`observation annotate --observation ID --input-file /abs/annotation.json` |
| 等待 | `wait --duration-ms MS --condition STABLE_KEY`，同一等待条件不得换 key 重置计数 |
| 状态 | `state show`；`session checkpoint --input-file /abs/checkpoint.json`；`trace tail --limit 20` |
| 学习 | `experiment record --input-file /abs/experiment.json`；`knowledge record --input-file /abs/knowledge.json` |
| 评估 | `evaluate` |
| 扩展 | `map record/list/show/route`、`metric record/list`、`skill candidate/validate/activate/list`、`knowledge audit`、`proposal record/show/decide/apply`、`compare` |
| 游戏与交接 | `game list`；`session handoff --from-actor ACTOR --to-actor ACTOR --reason TEXT` |
| 入口 | `run --game ID --device SERIAL --goal TEXT [--limits-file /abs/limits.json] [--model MODEL]` |

扩展命令的字段与状态转换见 [扩展流程](extended-workflows.md)，角色与控制权见 [协作约定](agents.md)。新增接口本轮未验证。尚未实现 OCR、持续触摸、多指、自由移动定位、流式复合动作。`--observe` 立即采集动作后截图；游戏动画尚未完成时再次观察，不因中间帧而重复操作。

## 输出与证据

`command_status=completed/error` 表示 CLI 是否完成规定工作；`action_status=succeeded/failed/unknown/not_started` 表示输入结果；`verification_status=unverified/success/failure/unknown` 表示看图后的游戏验证。
动作成功而截图失败时 action_status 仍为 succeeded，退出码非零，pending 保留。操作前写 intent 和检查点，输入成功后立即保存部分结果，异常退出也能追查。
截图只保存压缩 JPEG：LANCZOS 等比缩小，默认短边不超过 768，不放大小图；JPEG 质量 90、4:4:4 色度采样。全局参数 `--screenshot-short-edge 640` 可调整短边上限，对 observe、动作后的 --observe 和 run 内的新会话调用均适用。本地压缩不会减少 ADB 原图传输量，也不清理历史截图。

截图保存绝对路径、原始尺寸 width/height、实际图像尺寸 screenshot_width/screenshot_height、方向和采集时间。screenshot_to_native.scale_x/scale_y 表示图像坐标乘以该比例后得到设备坐标。默认输入和 coordinates 元数据仍使用原始设备像素；tap/long-press/swipe 可加 `--coordinate-space screenshot`，由控制器按最近截图换算、四舍五入为设备整数坐标，动作 parameters 记录换算后的原始坐标。UI Tree 坐标仍为原始设备坐标，不应使用截图坐标模式。`calibration=unverified` 是元数据默认值；尺寸换算不代表设备已经实测校准，当前设备实测校准结论保存在 profile，不能据此推断其他设备也校准完成。
UI Tree 单独时间戳，不保证与截图同帧。未知语义保持 null；state show 返回最近估计，不读取游戏内部状态。

## annotate 输入

实际用 view_image 加载截图后提交（工具无法证明模型真的看图，image_viewed 是审计声明）：

```json
{
  "image_viewed": true,
  "condition_key": "same-screen-and-relevant-state",
  "state": {"current_screen": "实际观察的页面", "inventory": null},
  "uncertainties": ["尚未观察背包"],
  "verification": {"action_id": "action-ID", "result": "success", "reason": "实际变化"}
}
```

没有待验证动作时省略 verification。资源不足/计时受阻可在 verification 中记录 `blocked_reason: {"kind":"resource_shortage","details":"实际缺口"}`，不计作无效失败。unknown 不解除未决动作。若连续失败达到阈值，用新观察重新评估后附 `strategy_update` 说明策略变化。

## checkpoint 输入

```json
{
  "active_task": {
    "description": "用户目标与选定游戏任务",
    "completion_criteria": "预先约定的可观察结果",
    "completed_steps": [],
    "result": null,
    "evidence": []
  },
  "blocked_reason": null,
  "knowledge_used": ["knowledge/mechanic-id.json"],
  "human_adaptation": []
}
```

任务完成时 result=success，evidence 指向该游戏下实际文件；不得将结束本轮当作目标成功。恢复先观察并核实 pending / unresolved，再提交 `{"recovery_confirmed":true}`。仅此字段可解除恢复门槛；预算、设备归属等不可通过 checkpoint 改写。

## 实验和知识

实验字段：hypothesis（陈述）、conditions（对象）、before_observation_id、after_observation_id、action_id、result（supported/refuted/inconclusive）、reason。记录器核对观测顺序，补充版本、实验 ID 和证据路径。conditions 要精确描述可复用范围，不用不相关的时间戳使重复验证永远无法匹配。

知识字段：id、statement、status（hypothesis/probable/confirmed/rejected）、applicable_conditions、experiments（实验 ID 列表）。confirmed 需要同条件和版本下至少两个独立动作支持，无反例和 unresolved_conflicts；随机机制仍需模型审慎解释。工具检查证据与核心门槛，不替代模型的实验设计和冲突分析。
更新保存历史修订，重建知识索引。发现冲突先保留反例，降级并补充 unresolved_conflicts；解决后记录 conflict_resolution 及新的实验。游戏专属技能按索引显式加载，候选验证记录见 `games/ID/skills/`。

## 限额、锁与停止

limits-file 可覆盖 segment_timeout_seconds=1800、wait_threshold_seconds=60、same_action_failure_threshold=3、command_timeout_seconds=15、max_input_duration_ms=5000。输入持续时间初值为保守配置，支持范围以设备实测为准。
同一机器同一用户所有项目共享 `/tmp/gamectl-<uid>` 设备锁和归属，CLI 退出不释放会话所有权。停止标记不等待动作锁；活动 ADB 进程每 50ms 检查，取消只作用于本轮进程。
取消长按/滑动后尝试 `input motionevent UP`，但 Android 端触点释放若无法实测确认仍标 unknown/requested_unverified。当前后端不承诺持续触摸或多指取消能力。
`run` 通过独立进程监督 Codex CLI，以同一 deadline 在模型未调用工具时仍可取消。`session start` 本身只提供设备截止。进程权限、文件规则和技能只读描述不构成额外 OS 隔离。

## 存储

`traces/SESSION/session.json` 为本轮完整状态，`state/current_session.json` 为最近会话副本；PNG、观测 JSON、动作 JSON、追加 events/annotations、Agent JSONL 一并放在本轮目录。原始事件不覆盖；检查点原子替换。末尾被中断的不完整 JSONL 可忽略，中间损坏报错。
实验和知识需随引用证据保留，不自动垃圾回收。Git 默认忽略高频状态与截图；不要只复制知识而丢失证据。新的设备/游戏版本须重新观察并验证受影响条目。

Codex CLI 参数依据本机 `codex-cli 0.166.0` 的 `exec --help` 核实；新会话与 JSONL 用法参考[官方非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode)。
