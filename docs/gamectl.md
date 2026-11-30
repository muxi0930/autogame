# gamectl 调用与文件约定

所有示例均从项目根目录执行；`gamectl` 代表先 `source ".venv/bin/activate"`，再执行 `python3 "tools/gamectl/gamectl.py"`。全局参数放在子命令前；每次控制显式提供 `--session ID`。CLI 输入文件、输出文件、截图、证据与知识引用统一相对项目根目录（传入 `--root` 时相对该目录），Markdown 链接相对文档位置。输入 JSON 文件和证据不接受绝对路径。参数错误、设备错误和业务拒绝以非零退出码及单行 JSON 返回，帮助文本除外。
临时标注与检查点输入优先使用 `step --input-json` 或 `client.mjs`，不在项目根目录写临时 JSON。需要输入文件时放在 `games/ID/traces/SESSION/inputs/`；启动前的固定限额配置可放在 `config/`。输入草稿不等于正式记录，是否落盘以统一控制器返回和轨迹为准。

## 命令

| 范围 | 命令 |
|---|---|
| 接入 | `devices`、`connect --device SERIAL`、`status --device SERIAL`、`packages --device SERIAL` |
| 游戏 | `game init --game ID --name NAME`；`game configure --game ID --device SERIAL --package PACKAGE` |
| 会话 | `session start --game ID --device SERIAL --goal TEXT [--limits-file inputs/limits.json]`；`session status`、`session end`、`session stop` |
| 应用 | `app current`、`app launch [--package PACKAGE] [--observe]`、`app stop` |
| 输入 | `tap --x X --y Y [--observe]`；`swipe --from-x X --from-y Y --to-x X --to-y Y --duration-ms MS [--observe]`；`long-press --x X --y Y --duration-ms MS [--observe]`；`pinch --center-x X --center-y Y --start-distance D1 --end-distance D2 --duration-ms MS [--observe]`；`key --key BACK [--observe]` |
| 观察 | `observe [--ui-tree]`；`observation annotate --observation ID --input-file inputs/annotation.json` |
| 人工恢复 | `action close --action ID --user-approved --authorization TEXT --reason TEXT` |
| 单步 | `step --input-json JSON` 或 `step --input-file inputs/step.json`，合并核实、单个输入、等待与截图 |
| 等待 | `wait [--duration-ms MS] --condition STABLE_KEY`，默认500ms，同一等待条件不得换 key 重置计数 |
| 状态 | `state show`；`session checkpoint --input-file inputs/checkpoint.json`；`trace tail --limit 20` |
| 学习 | `experiment record --input-file inputs/experiment.json`；`knowledge record --input-file inputs/knowledge.json` |
| 评估 | `evaluate` |
| 扩展 | `map record/list/show/route`、`metric record/list`、`skill candidate/validate/activate/list`、`knowledge audit`、`proposal record/show/decide/apply`、`compare` |
| 游戏与交接 | `game list`；`session handoff --from-actor ACTOR --to-actor ACTOR --reason TEXT` |
| 入口 | `run --game ID --device SERIAL --goal TEXT [--limits-file inputs/limits.json] [--model MODEL]` |

tap、long-press、swipe、pinch 均必须附加 `--coordinate-space native` 或 `--coordinate-space screenshot`；不再默认坐标空间。key 与应用命令不需要该参数。

扩展命令的字段与状态转换见 [扩展流程](extended-workflows.md)，角色与控制权见 [协作约定](agents.md)，验证边界见 [验收案例](acceptance.md)。step 的模拟回归与真实设备验收分别报告。双指输入仅提供水平缩放 pinch；尚未实现 OCR、持续触摸、任意多指轨迹、自由移动定位、流式复合动作。`--observe` 立即采集动作后截图；游戏动画尚未完成时再次观察，不因中间帧而重复操作。

## 快速单步与内联截图

普通操作优先 `step`，在同一设备锁内依次登记最近已看图的 annotation、执行一个输入、等待500ms并截图。完整证据继续落盘，返回精简元数据供下一次决策。原有独立命令保留。

`step {}`：无截图时采集首张图；已有图时直接复用，不访问设备、不等待。复用图是历史观测，不代表游戏仍停在该画面；新会话恢复、已知页面变化或动画未结束时用 `{"refresh":true}` 等待并重新采集。动作后图清晰时直接核实，不额外 observe。

输入示例（annotation 只能在实际看过该图之后提交）：

```json
{
  "observation_id": "observation-LAST",
  "annotation": {
    "image_viewed": true,
    "state": {"current_screen": "实际看到的页面"},
    "condition_key": "task-panel",
    "verification": {"action_id": "action-LAST", "result": "success", "reason": "实际变化"}
  },
  "action": {"kind": "tap", "title": "查看任务进度", "parameters": {"x": 320, "y": 180}, "coordinate_space": "screenshot"}
}
```

首图没有前一动作时省略 verification；仅收尾时省略 action。action 支持 tap、long_press、swipe、pinch、key，parameters 与对应独立命令一致。坐标类 action 必须显式传 `coordinate_space="native"` 或 `"screenshot"`；Controller.action 直接调用也相同。漏传或值无效时 step/Controller 返回 `COORDINATE_SPACE_REQUIRED`，不发送输入；step 在保存 annotation 前拒绝。独立 CLI 漏传由参数解析返回 `INVALID_ARGUMENTS`。annotation 必须关联当前最近 observation_id；unknown 核实保留未决并阻止下一输入。部分失败仍保留已执行输入，不自动重试。

action 或 refresh 后默认 `wait_ms=500`；仅有实际加载/动画依据时增大，并提供 `wait_reason`。默认 condition 沿用已标注的 condition_key，可显式提供稳定 condition；所有等待复用原累计限额与取消检查，不能换 key 绕过。等待时间不是整个工具调用的耗时承诺。

动作标题通过 `action.title` 提供；独立 tap、long-press、swipe、pinch、key、app launch/stop 使用 `--title "收集木板"`，直接调用使用 `Controller.action(..., title="收集木板")`。标题可选，提供时必须是非空字符串；工作 Agent 应每次填写简短中文意图。标题在输入前写入动作 JSON 与 action_started，完成/失败事件继续保留，step 精简返回也包含 title。标题不代表执行成功。旧记录不补写，省略标题保存 null。网页展示标题优先使用游戏核实说明，核实后自动更新；没有核实说明时使用动作意图标题或动作类型。原始动作 title 保留输入前的意图，不被展示标题覆盖。只读网页启动与浏览说明见 [任务监看](task-monitor.md)。

支持 node_repl 的入口使用本地适配器，一次工具调用直接显示 JPEG，省去单独 view_image：

```javascript
var {createGameClient} = await import("./tools/gamectl/client.mjs");
var game = createGameClient({session: "session-ID"}); // 默认项目内 .venv，可传入其他相对路径
var last = await game.step({}, nodeRepl); // 首图，或复用已保存的图；需要新图时传 {refresh:true}
```

下一次看图决策后，在同一工具调用中 `last = await game.step({...}, nodeRepl)`，传入上面的 annotation 与 action。适配器先加载项目内虚拟环境，通过 gamectl CLI 执行，输出精简 JSON 和本地图像；内部按当前项目位置解析截图路径，不自行发送 ADB 输入，不自动声明看图或核实成功。图片已实际显示时无需再次 view_image。不支持内联图的入口按当前项目根目录解析 screenshot_path，再实际加载图片后标注。

## 输出与证据

`command_status=completed/error` 表示 CLI 是否完成规定工作；`action_status=succeeded/failed/unknown/not_started` 表示输入结果；`verification_status=unverified/success/failure/unknown` 表示看图后的游戏验证。
动作成功而截图失败时 action_status 仍为 succeeded，退出码非零，pending 保留。操作前写 intent 和检查点，输入成功后立即保存部分结果，异常退出也能追查。
截图只保存 JPEG，质量 90、4:4:4 色度采样。**原始截图短边低于 760 像素时不缩放**，例如 640×380、380×640、1280×720 均保留原始尺寸，截图与设备坐标为 1:1。短边达到或超过 760 时使用 LANCZOS 等比缩小，默认目标短边上限 360（16:9 横屏为 640×360），不放大。全局参数 `--screenshot-short-edge 360` 只调整需要缩放时的目标短边上限，不能覆盖低分辨率保留规则；对 observe、动作后的 --observe 和 run 内的新会话调用均适用。本地编码不会减少 ADB 原图传输量，也不清理历史截图。

截图保存相对项目根目录的路径、原始尺寸 width/height、实际图像尺寸 screenshot_width/screenshot_height、方向和采集时间。screenshot_to_native.scale_x/scale_y 表示图像坐标乘以该比例后得到设备坐标。coordinates 元数据描述原始设备像素；输入必须明确选择 native 或 screenshot。截图模式按最近截图的宽高分别换算、取整为设备坐标，不裁剪画面，也不额外旋转。UI Tree 坐标仍为原始设备坐标，应显式使用 native。`calibration=unverified` 是元数据默认值；尺寸换算不代表设备已经实测校准，当前设备实测校准结论保存在 profile，不能据此推断其他设备也校准完成。
UI Tree 单独时间戳，不保证与截图同帧。未知语义保持 null；state show 返回最近估计，不读取游戏内部状态。

看图动作统一提交最近实际看到的图片像素坐标，指定 screenshot；即使无需缩放也沿用此模式，由控制器自动进行 1:1 映射。Agent 不自行把坐标乘以比例。修改模拟器分辨率或截图规则后先采集、查看并标注新图，再使用新图坐标；已有历史图片不会因规则更新而改变。

坐标类动作文件及 events.jsonl 中的 action_started/action_finished 在原有 `parameters`（实际发送的设备参数）、`before_observation_id` 之外，同时保存 `input_coordinate_space`（调用方选择）和 `input_parameters`（未经换算的原始参数）。这些字段在输入前写入，输入或后续截图失败时仍保留；step 的精简返回不重复附带完整审计字段，使用 action_id 读取对应动作文件。历史动作不补写或猜测原始坐标。排查背景和范围见 [坐标换算排查日志](diagnostics/2026-11-06-coordinate-mapping.md)。

## 双指缩放

`pinch` 围绕 `(center_x, center_y)` 沿水平方向对称移动两根手指。`start_distance`、`end_distance` 是两指之间的完整距离；结束指距更大表示张开，更小表示合拢，游戏是否改变缩放须看图核实。所有参数为整数，指距为正且不能相等，两根手指全程必须在截图内，持续时间沿用 `max_input_duration_ms`。截图坐标模式同时换算中心点及两个指距；指距使用水平缩放系数。

```sh
gamectl --session SESSION pinch --center-x 320 --center-y 180 \
  --start-distance 100 --end-distance 240 --duration-ms 500 \
  --coordinate-space screenshot --observe
```

`step` 的 action 示例（其余 annotation 字段与上文相同）：

```json
{"kind":"pinch","parameters":{"center_x":320,"center_y":180,"start_distance":100,"end_distance":240,"duration_ms":500},"coordinate_space":"screenshot"}
```

设备端程序源码和预编译 DEX 分别为 `tools/gamectl/android/Pinch.java`、`pinch.jar`。每次 pinch 由控制器在设备锁内上传同目录的 JAR 至 `/data/local/tmp/gamectl-pinch.jar`，以 ADB shell 的 `app_process` 调用系统输入接口，不安装 APK、不需要 root；运行时不需要本机 JDK/SDK。需要 Android 8.0/API 26 或更新版本，具体系统是否允许注入以设备验收为准。缺少本地 JAR 或上传失败不算已发送触控；已开始注入而失败则保留 unknown 和未决动作。

修改 Java 后用已有 JDK 与 Android SDK 重建（工具路径由本机环境提供，不自动下载）：

```sh
source ".venv/bin/activate"
python3 "tools/gamectl/build_pinch.py" --javac "<JDK>/bin/javac" --java "<JDK>/bin/java" \
  --android-jar "<SDK>/platforms/android-35/android.jar" --d8-jar "<SDK>/build-tools/<VERSION>/lib/d8.jar"
```

设备端按顺序注入 DOWN、POINTER_DOWN、双指 MOVE、POINTER_UP、UP；异常时尝试 CANCEL。取消或超时后控制器向本动作专属标记发送取消请求，手势循环检查后注入 CANCEL。`touch_release=release_injected` 表示设备端确认已注入释放事件（CANCEL，或取消请求到达前已完成的 UP），`requested_unverified`/`unknown` 表示尚无确认，均不替代画面验证；取消仍保留动作 unknown，不自动重试。硬杀进程或设备断连无法保证即时释放。

## annotate 输入

实际用 view_image 或本地图像工具内联显示并看过截图后提交（工具无法证明模型真的看图，image_viewed 是审计声明）：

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

会话到期、停止或结束后，仍可实际读取已保存的截图并提交 annotate，核实未决动作，再 checkpoint 保存进展与阻碍、evaluate 和结束本轮；这些收尾操作不延长预算，也不允许继续 observe、等待或设备输入。标注仍校验设备归属与 controller_actor；设备已交给新会话时，旧会话不得再修改核实结果，应由新会话先 observe、看图并核实继承的 unresolved_actions。证据不足时记录 unknown，保留未决动作，不能为收尾虚报成功。后续用户要求继续游戏时，从新一轮恢复，而不是继续使用过期会话；受 run 监督的执行进程不得自行重开会话绕过预算。

## 用户授权关闭未决动作

当历史证据无法确认动作结果，且未决动作阻止进一步恢复时，只有收到用户明确授权才可执行：

```sh
gamectl --session SESSION action close --action ACTION --user-approved --authorization '用户授权原文或说明' --reason '证据不足且阻塞后续恢复'
```

一次仅关闭当前会话持有的指定 pending / unresolved 动作。命令将其按 failure 关闭，另存 `resolution.kind=user_authorized_close`、授权说明、原因、执行角色、时间与先前核实状态；保留原始输入及已有 verification，并在当前会话追加 action_closed 事件。不代表已从画面确认游戏失败，不计连续失败、游戏验证率或无效操作率，不可作为游戏机制实验依据。授权参数是调用者的声明，工具不能验证聊天授权真实性，Agent 不得自行授权。

与 annotate 收尾相同，允许会话到期后处理记录，但仍检查设备归属和 controller_actor，不执行设备输入、不延长预算、不自动解除 recovery_required。若设备已由新会话接管，应在新会话处理继承动作。关闭后，有效会话仍须按正常流程观察、标注并 checkpoint 确认恢复；过期会话不能继续游戏。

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

### Agent 主动完成恢复

恢复判断以当前 `state show` 为准：仅处理当前 pending_action_id 与 unresolved_actions 的去重集合，recovery_checkpoint 中的旧列表只是历史快照。用户授权关闭后动作已完成处理，不再 verification，也不要求再次授权。

`ALREADY_VERIFIED` 表示不能覆盖已有结果，不是新的人工授权阻碍。Agent 应重新读取当前状态和动作记录；被拒绝的 annotate 未保存，去掉旧 verification 后补交当前已看图的 annotation。当当前 pending_action_id=null、unresolved_actions=[]、当前图已实际看过并标注、检查点已核对且会话有效时，若 recovery_required=true，Agent 应自行调用 `session checkpoint` 提交 `{"recovery_confirmed":true}`，成功后继续原目标，不等待用户代办。已为 false 时无需重复确认。

仍有未决时继续证据核实；无可行核实路径而需人工关闭时才请求明确授权。时限、停止、设备归属及 controller_actor 限制照常适用。具体流程见 [会话恢复 Skill](../.agents/skills/game-session-recovery/SKILL.md)。

## 实验和知识

实验字段：hypothesis（陈述）、conditions（对象）、before_observation_id、after_observation_id、action_id、result（supported/refuted/inconclusive）、reason。记录器核对观测顺序，补充版本、实验 ID 和证据路径。conditions 要精确描述可复用范围，不用不相关的时间戳使重复验证永远无法匹配。

知识字段：id、statement、status（hypothesis/probable/confirmed/rejected）、applicable_conditions、experiments（实验 ID 列表）。confirmed 需要同条件和版本下至少两个独立动作支持，无反例和 unresolved_conflicts；随机机制仍需模型审慎解释。工具检查证据与核心门槛，不替代模型的实验设计和冲突分析。
更新保存历史修订，重建知识索引。发现冲突先保留反例，降级并补充 unresolved_conflicts；解决后记录 conflict_resolution 及新的实验。游戏专属技能按索引显式加载，候选验证记录见 `games/ID/skills/`。

## 限额、锁与停止

limits-file 可覆盖 segment_timeout_seconds=1800、wait_threshold_seconds=60、same_action_failure_threshold=3、command_timeout_seconds=15、max_input_duration_ms=5000。输入持续时间初值为保守配置，支持范围以设备实测为准。
同一机器同一用户所有项目共享 `/tmp/gamectl-<uid>` 设备锁和归属，CLI 退出不释放会话所有权。停止标记不等待动作锁；活动 ADB 进程每 50ms 检查，取消只作用于本轮进程。
取消长按/滑动后尝试 `input motionevent UP`，但 Android 端触点释放若无法实测确认仍标 unknown/requested_unverified。pinch 使用本动作专属取消标记与设备端 CANCEL 确认，详见双指缩放；不提供任意多指或持续触摸的取消能力。
`run` 通过独立进程监督 Codex CLI，以同一 deadline 在模型未调用工具时仍可取消。`session start` 本身只提供设备截止。进程权限、文件规则和技能只读描述不构成额外 OS 隔离。

## 持续执行与退出判定

目标明确且已授权后持续执行；观察与决策、保存检查点、阶段汇报、完成子任务均不结束原目标。有相关可行步骤时直接继续工具调用；中途状态询问只需简短回答后继续，除非用户明确停止或替换目标。仅目标有证据完成、用户停止、预算到期，或经观察与必要恢复/重规划仍受阻且无相关可行任务时结束。

指引丢失时先从游戏知识索引加载任务面板、任务详情、恢复追踪等规则，再按实际画面恢复；规则未知时有界探索，不预设按钮。unknown、未知页面或一次失败本身不表示无可行路径；不能盲目重放输入，也不应直接交给用户处理。关键步骤即时记录，但不持续向用户叙述内部思考。

受阻结束前保存下列 checkpoint；details 写明实际缺口、已尝试的恢复/替代路径及继续条件，evidence 为当前游戏内可读取的真实证据文件。`no_feasible_tasks=true` 表示已检查相关可行任务，不是停止探索的捷径。

```json
{
  "blocked_reason": {
    "kind": "resource_shortage",
    "details": "根据实际画面填写缺口、已尝试路径和下次继续条件",
    "evidence": ["games/GAME_ID/traces/SESSION/observation.jpg"],
    "no_feasible_tasks": true
  }
}
```

可接受的阻碍 kind：resource_shortage、waiting、unresolved_action、capability、connection、no_viable_path、authorization_required。完成目标仍须通过 checkpoint 保存 active_task.result=success、completion_criteria 和 evidence，并核实所有未决动作。终局失败按同样证据要求保存 result=failure。

`run` 不再将 Agent 返回码0直接视为本轮完成。退出时读取持久化状态：合格成功为 reason=completed，带证据且无相关可行任务的阻碍为 reason=blocked（任务结果仍可为 null），终局失败为 task_failed。前两者 command_status=completed、CLI退出码0；终局失败和执行异常为 error、非零退出。

无合格退出条件且会话仍有效时，监督器自动启动一次全新 Codex 执行接续原目标，只传原目标、会话标识及恢复要求，不使用 resume 或旧聊天。沿用同一 gamectl session、设备归属、等待累计和原 deadline，不能借此延长预算。agent.jsonl 与 stderr 追加保存，events.jsonl 记录 agent_continuation，runner.json 返回 agent_attempts、task_result、blocked_reason 与 pending_action_id。run 下由监督器 end/stop，Agent 只保存目标结果或阻碍；擅自结束未完成会话返回 premature_exit。

连续三次提前退出均没有新增动作、核实或任务状态变化时，返回 agent_stalled 并停止本轮；不把重复汇报或仅重写检查点时间算作进展。非零进程退出、停止请求、截止或控制权失效不自动重启。这里验证的是状态与控制契约，不能仅凭阻碍声明判断真实游戏是否确实无路可走。

App 当前聊天遵循同样的持续执行规则，但 Python 监督器只能接续由 gamectl run 启动的 CLI 进程，无法自动唤起一个已经结束的 App 聊天回合。

## 存储

`traces/SESSION/session.json` 为本轮完整状态，`state/current_session.json` 为最近会话副本；PNG、观测 JSON、动作 JSON、追加 events/annotations、Agent JSONL 一并放在本轮目录。原始事件不覆盖；检查点原子替换。末尾被中断的不完整 JSONL 可忽略，中间损坏报错。
实验和知识需随引用证据保留，不自动垃圾回收。Git 默认忽略高频状态与截图；不要只复制知识而丢失证据。新的设备/游戏版本须重新观察并验证受影响条目。

Codex CLI 参数依据本机 `codex-cli 0.166.0` 的 `exec --help` 核实；新会话与 JSONL 用法参考[官方非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode)。
