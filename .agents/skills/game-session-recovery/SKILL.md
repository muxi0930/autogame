---
name: game-session-recovery
description: 从本地游戏检查点恢复中断或新会话目标，重新观察并核实未决动作。
---

显式读取 manifest、knowledge/INDEX.md、skills/INDEX.md、state/current_session.json。已有 GAMECTL_SESSION 时沿用该会话；recovery_checkpoint 保存上一轮状态。格式见 [CLI 约定](../../../docs/gamectl.md)。

读取目标、已完成步骤、阻碍、pending_action_id 和 unresolved_actions。先确认设备与游戏，observe 后实际看图并 annotate。必要时先 app launch，再观察游戏；启动不代表旧消耗动作已核实。
对未决动作逐一用新 observation 提交 verification：success/failure 可解除未决，unknown 保留并汇报，禁止重放。
重新核对任务、资源、计时和版本；历史状态不是当前事实。未决动作已核实且新状态已标注后，checkpoint `{"recovery_confirmed":true}`。
继续原目标或用户新目标，checkpoint 新 completion_criteria、completed_steps、result=null、evidence=[]。仍受阻且无相关可执行任务时保存并结束。

地图恢复用 `map list/show` 核对版本和实例；不能将旧实例节点位置写为当前事实。`skill list` 查看候选和启用指针，只有当前版本、适用条件和依赖修订仍匹配的流程才复用。若当前会话 controller_actor 已交接其他执行者，按 [协作约定](../../../docs/agents.md) 取得归还，不新建会话绕过控制权与时限。

验收：不携带旧聊天，从文件恢复并完成另一个使用已学机制的任务。回归：动作后进程中断，恢复不能重复消耗；连接错误不得声称恢复成功。[案例](../../../docs/acceptance.md)。
