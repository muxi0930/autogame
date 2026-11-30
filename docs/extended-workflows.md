# 扩展工具与流程

2026-11-05：以下接口已写入代码，本轮按用户要求未运行任何验证。示例中的 ID、文字和数值仅解释格式，不是《梦幻魔法屋》的已知事实。沿用 [gamectl 调用规则](gamectl.md)，所有输入 JSON 使用相对项目根目录的路径。核心仍只依赖 Python 标准库和 ADB。

## 地图与路径

命令：`map record --input-file PATH`、`map list`、`map show --map ID [--instance ID]`、`map route --map ID --start NODE --goal NODE [--instance ID] [--allow-probable]`。

```json
{
  "map_id": "observed-map",
  "name": "实际观察到的地图",
  "scope": "instance",
  "instance_id": "observed-instance",
  "coordinate_system": "topological",
  "expected_revision": 0,
  "known_total_regions": null,
  "nodes": [
    {"id": "entry", "type": "region", "explored": true, "position": null, "observation_ids": ["observation-BEFORE"]},
    {"id": "next", "type": "region", "explored": true, "position": null, "observation_ids": ["observation-AFTER"]}
  ],
  "connections": [
    {"from": "entry", "to": "next", "status": "probable", "bidirectional": false,
     "observation_ids": ["observation-BEFORE", "observation-AFTER"], "experiments": []}
  ]
}
```

固定结构用 scope=structure、instance_id=null；结构和实例分别存入 `knowledge/maps/MAP/structure.json` 与 `instance-INSTANCE.json`，不可混写实例事实。实例身份未知时可使用 `unknown-SESSION` 隔离；它不表示已识别实例。

record 提交完整快照；更新需给最新 expected_revision，旧修订保存在同目录 history.jsonl。节点 type 可用 region、entrance、exit、obstacle、npc、quest、landmark。explored=null 表示尚无法确认。位置可为 null；topological 不接受位置值，estimated/world 位置需 position_basis 说明来源和不确定性。输入点击始终使用新截图的原始像素，路由不生成坐标。

连接状态 unknown/hypothesis 不作为可走路径；probable 有已看图观测；confirmed 还需至少两个独立动作的 supported 实验、相同版本和 applicable_conditions，无 unresolved_conflicts。条件明确 map_id/from/to，实例路径另含 instance_id；blocked 或既有反例改为 confirmed 时需 conflict_resolution 和新实验。双向只在明确观察并验证返回方向后声明；路径算法默认仅用 confirmed，可显式允许 probable 供探索。

known_total_regions 为 null 时只计算已知区域内的估计覆盖；填总量必须同时给 total_observation_ids，不能把目前发现的节点数当总量。地图报告仅汇总本会话更新的图，不把旧会话地图冒充本轮探索成果。

## 评估采样

`metric record --input-file PATH` 追加测量修订；`metric list` 返回各 kind/id 的最新记录。所有记录含 observation_ids，必须属于当前游戏、版本、应用且已有看图标注。相同事实更新原 id 与 expected_revision，不通过新 id 重复计数。

| kind | 除 id、observation_ids 外的字段 | 含义 |
|---|---|---|
| task | description、completion_criteria、result、可选 blocked_reason | 一个计划游戏任务；result 为 null/success/failure/unknown |
| resource | resource、unit、acquired、spent、started_at、ended_at、duration_seconds | 同一种资源在一个明确、不重叠时间段的获取量与消耗量 |
| combat | result、deaths；可选 enemy、phase、difficulty、notes | 一个遭遇；结果 victory/defeat/escaped/unknown，死亡数未知用 null |
| coverage | domain、known、explored、total | domain=screens/regions；已探索 ID 属于已知 ID；总体数量未知用 null |

资源时间带时区且与 duration_seconds 一致。同一资源/单位的区间重叠时汇总 acquired/spent/efficiency 为 null，并标 overlapping_intervals；保留原样本供修订。不能从净余额变化直接推算 gross acquired/spent。死亡数按遭遇计数，未覆盖遭遇不能填零。

evaluate 保留原控制/游戏成功率与调用统计，追加计划任务完成率、完成时长、覆盖、死亡和资源效率。没有 task 采样时使用当前执行目标作为一个任务，存在 task 采样时以这些明确计划任务为分母。所有已计划任务都要登记，包括未知和未完成项。completion_time_seconds 是本轮首次提交目标 success 检查点相对会话开始的时间，不是精确游戏内部时间；同轮不要悄悄替换为另一个执行目标。

## 专属技能候选

`skill candidate --input-file PATH` 示例：

```json
{
  "skill_id": "observed-interaction",
  "reason": "实际轨迹显示可复用的操作流程",
  "applicable_conditions": {"scene": "已观察场景"},
  "exit_conditions": ["目标已完成", "出现未知页面", "资源不足"],
  "knowledge_ids": ["existing-knowledge-id"],
  "required_cases": ["ordinary-target", "second-target"],
  "observation_ids": ["observation-ID"],
  "entrypoint": "SKILL.md",
  "files": {"SKILL.md": "完整候选操作流程文本；输入复用 gamectl 或 Controller。\n"}
}
```

文件写到 `skills/candidates/CANDIDATE/files/`，候选 JSON 保存完整文本、前一启用指针和依赖知识修订。候选本身不修改现有正式流程。脚本同样放入 files 映射，禁止新增独立 ADB 通道。

真正运行候选后，`skill validate --candidate ID --input-file PATH` 登记：

```json
{
  "case": "ordinary-target",
  "result": "pass",
  "reason": "实际执行步骤及目标变化",
  "applicable_conditions": {"scene": "已观察场景"},
  "observation_ids": ["observation-VERIFICATION"],
  "action_ids": ["action-ID"]
}
```

result 可为 pass/fail/unknown。通过记录必须有候选创建后的真实动作、控制与游戏验证成功、对应核实观测。工具只核对证据与条件，执行者仍须证明实际使用候选及案例相关性，不能拿无关动作充数。候选文件变化会拒绝沿用回归；应创建新候选。

`skill activate --candidate ID` 要求全部 required_cases 最新结果通过，依赖知识仍在相同修订/版本、为 probable/confirmed、无冲突。激活仅更新 active.json 和 MANAGED.md，INDEX.md 保留历史手写流程并链接托管索引。若其他候选已先启用，返回 REVISION_CONFLICT。`skill list` 输出活动指针和所有候选；每次调用仍需核对版本、条件和知识依赖，不能永久信任历史验证。

## 知识回归与通用提案

`knowledge audit` 写出 `reports/regression-ID.json`：核对证据路径、实验条件、版本、独立支持次数和同假设反例。结果仅为 offline_evidence_consistency，gameplay_verified=false；不运行游戏、不改知识等级。需要重新执行的案例由 Agent 根据报告设计，执行后保存实验和技能回归。

`proposal record --input-file PATH` 接收 skill_name、reason、evidence、files、regressions。files 是指定 `.agents/skills/NAME/` 下的相对路径到完整文本映射，不包含删除。regressions 为 `{case,result,evidence}` 列表，未验证用空列表。输出 proposal JSON 和可审阅 .diff，保存基线全文。通用 Skill 和配套脚本一起提案，禁止只改脚本绕过确认。

`proposal show --proposal ID` 读取差异和证据；用户明确确认该具体提案后，`proposal decide --proposal ID --input-file PATH` 记录 `{decision:"approved",user_reference:"实际用户消息引用",reason:"确认范围"}`；拒绝用 rejected。不得自行生成用户批准；该字段为审计声明，并非技术授权凭据。

`proposal apply --proposal ID` 仅应用已批准且全部相关回归通过的提案。应用前比对基线，冲突需新提案；逐文件原子替换并记录 applying/applied。中途中断后可对同一 approved/applying 提案重试，已经与候选一致的文件不会被当成基线冲突。应用不是多文件原子事务，中断期间不要运行该 Skill。当前用户授权的是开发实现，运行期学习提案仍遵循此流程。

## 知识效果对照

`compare --input-file PATH` 接收 baseline_session_id、knowledge_session_id、initial_observations（baseline/knowledge 两个 observation ID）和 initial_conditions（baseline/knowledge 两份对象，各含 progress/resources/scene/difficulty）。不适用的难度填明确的字符串说明，无法判断则 null。

两组需为同游戏、版本、包名、设备、目标与完成条件，起点观测来自对应会话且早于第一个玩法输入（应用启动/停止不作为玩法输入）；基线 knowledge_used 为空，知识组非空且引用可读取，两者没有人工游戏适配。条件缺失、不同或未知会在报告中说明不可比。工具不重置游戏、不启动对照任务，单对结果只作描述，不自动证明因果收益；全新 Codex 聊天隔离需另外保留 runner/rollout 证据。

## 多游戏与类型差异

`game list` 列出已有清单。新游戏用独立 ID init/configure，复用同一工具与九个通用 Skill，按其实际观测产生知识、地图、专属流程和评估。证据解析限制在当前游戏目录，不跨游戏迁移机制。第二款游戏尚未接入时，不能宣称 Phase 6 实机通过。

不同类型的专用流程以实际证据为前提：当前提供地图与战斗通用流程；遇到新的重复类型需求，再提出有适用条件、对照证据与回归案例的 Skill。OCR、局部识别、自由移动定位、持续触摸和多指后端仍按需扩展。
