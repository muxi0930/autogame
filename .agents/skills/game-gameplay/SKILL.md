---
name: game-gameplay
description: 使用本地自学知识在 Android 游戏中完成当前具体目标，验证结果并处理资源与等待阻碍。
---

读取 manifest、知识索引和专属技能索引，按目标加载条目，将实际引用记录到 knowledge_used。新会话先恢复并看图。调用格式见 [CLI 约定](../../../docs/gamectl.md)。

先 checkpoint 执行目标、游戏任务、completion_criteria 和步骤，再选择动作。每个动作后实际看图并 annotate verification；pending 动作必须核实，不能因整体错误而重放。
已有资源包括稀缺货币可按目标使用；不得真实付费或充值。资源不足时记录可见缺口与补充条件。有相关可做任务则转向，否则 checkpoint 并结束。
等待使用固定 condition 名，累计最多会话阈值。不能更换名字或重开 session 绕过预算。同条件连续失败三次，重新观察并记录 strategy_update 后再尝试；无可行路径则结束本轮。
成功需要完成条件和实际截图证据；分段结束、超时、资源不足不是任务成功。结束前 evaluate，保存已完成步骤、阻碍和下次继续条件。

多个计划游戏任务分别用 `metric record` 的 task 记录稳定 id、完成条件、result 和观测证据；同一任务更新 expected_revision，不重复新增来增加完成数。执行目标仍保存在 checkpoint。地图路径调用 game-map-exploration；实际战斗调用 game-combat。资源效率按不重叠时间段分别记录 acquired/spent，未知的获取量不能用净余额增长替代，见 [扩展流程](../../../docs/extended-workflows.md)。

验收：按证据完成一个普通任务；资源不足与长等待保留 result=null。回归：截图失败保留已执行事实，不重复资源消耗。[案例](../../../docs/acceptance.md)。
