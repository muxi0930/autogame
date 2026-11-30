---
name: game-gameplay
description: 使用本地自学知识在 Android 游戏中完成当前具体目标，验证结果并处理资源与等待阻碍。
---

读取 manifest、知识索引和专属技能索引，按目标加载条目，将实际引用记录到 knowledge_used。新会话或 recovery_required=true 时先按 [会话恢复流程](../game-session-recovery/SKILL.md) 恢复并看图；无当前未决动作且完成观察核对后主动确认恢复并继续，不请求用户代办。调用格式见 [CLI 约定](../../../docs/gamectl.md)。

目标明确且已授权后，按工具返回与实际画面连续推进原目标；阶段性分析、checkpoint、进度消息和完成子任务后继续调用工具，不等用户回复或询问是否继续。仅简短报告关键进展、策略变化和阻碍，不持续叙述思考。用户查询状态后继续原目标，除非明确停止或替换。
无目标或追踪丢失时先加载游戏已有任务追踪/任务详情知识，核对画面并恢复指引；不把暂时找不到目标、未知页面或一次失败当作结束理由。无依据时通过观察与有界探索找路径，不臆造入口。

先 checkpoint 执行目标、游戏任务、completion_criteria 和步骤，再选择动作。每个动作后实际看图并 annotate verification；pending 动作必须核实，不能因整体错误而重放。
普通操作优先使用 `step` 合并已看截图的 annotation、下一单个输入、默认500ms等待和下一张截图。用 [CLI 约定](../../../docs/gamectl.md) 中的 `client.mjs` 在一次本地图像工具调用中显示截图；内联图实际显示后不重复 view_image，已有清晰动作后图不重复 observe。超过500ms需实际加载/动画依据；动画未结束才 `refresh=true` 追加观察。返回 unknown 不得推进下一输入。
已有资源包括稀缺货币可按目标使用；不得真实付费或充值。资源不足时记录可见缺口与补充条件。有相关可做任务则转向，否则 checkpoint 并结束。
等待使用固定 condition 名，累计最多会话阈值。不能更换名字或重开 session 绕过预算。同条件连续失败三次，重新观察并记录 strategy_update 后再尝试；无可行路径则结束本轮。
成功需要完成条件和实际截图证据；分段结束、超时、资源不足不是任务成功。结束前 evaluate，保存已完成步骤、阻碍和下次继续条件。
仅在目标完成、用户停止、预算到期，或经必要恢复/重规划仍受阻且无相关可做任务时结束。受阻 checkpoint 的 blocked_reason 保存 kind、details（含已尝试路径及继续条件）、evidence、no_feasible_tasks=true，字段约定见 CLI 文档。run 监督下先保存结果和证据，由监督器结束会话，不自行 session end/stop。unknown 时继续有界观察核实；无可行核实路径才按阻碍结束，不重复输入。

多个计划游戏任务分别用 `metric record` 的 task 记录稳定 id、完成条件、result 和观测证据；同一任务更新 expected_revision，不重复新增来增加完成数。执行目标仍保存在 checkpoint。地图路径调用 game-map-exploration；实际战斗调用 game-combat。资源效率按不重叠时间段分别记录 acquired/spent，未知的获取量不能用净余额增长替代，见 [扩展流程](../../../docs/extended-workflows.md)。

验收：按证据完成一个普通任务；资源不足与长等待保留 result=null。回归：截图失败保留已执行事实，不重复资源消耗。[案例](../../../docs/acceptance.md)。
