---
name: game-session-recovery
description: 从本地游戏检查点恢复中断或新会话目标，重新观察并核实未决动作。
---

显式读取 manifest、knowledge/INDEX.md、skills/INDEX.md、state/current_session.json。已有 GAMECTL_SESSION 时沿用该会话；recovery_checkpoint 保存上一轮状态。格式见 [CLI 约定](../../../docs/gamectl.md)。

读取目标、已完成步骤和阻碍；用 `state show` 获取当前会话的 pending_action_id、unresolved_actions、recovery_required。recovery_checkpoint 是历史快照，不能用其中的旧未决列表覆盖当前状态。
先确认设备与游戏，observe 后实际看图并 annotate。必要时先 app launch，再观察游戏；启动不代表旧消耗动作已核实。
仅对当前 pending_action_id 与 unresolved_actions 的去重集合提交 verification：success/failure 可解除未决，unknown 保留，禁止重放。每次核实或用户授权关闭后重新读取当前状态；已有 resolution.kind=user_authorized_close 的动作已关闭，不再提交 verification，也不要求用户重复授权。
遇到 ALREADY_VERIFIED 时重新 `state show` 并读取动作记录，确认当前待处理集合；已关闭或已核实动作不再覆盖。若刚才的 annotate 因此被整体拒绝，去掉该旧动作的 verification 后重新提交当前图的 annotation。这个错误本身不是停止或请求用户介入的理由。
重新核对任务、资源、计时和版本；历史状态不是当前事实。当当前 pending_action_id=null、unresolved_actions=[]、当前图已实际看过并标注、检查点已核对且会话仍有效时，若 recovery_required=true，主动 checkpoint `{"recovery_confirmed":true}`；无需用户再次确认。成功后直接继续原目标，不等待用户告知下一步；recovery_required=false 则无需重复确认。
仍有未决动作时继续有界观察与证据核实；确无可行核实路径且需要人工关闭时，才请求用户授权 `action close`，不得自行授权。遇到超时、取消、设备或角色归属错误时遵循对应恢复限制，不用新会话绕过预算。
继续原目标或用户新目标，checkpoint 新 completion_criteria、completed_steps、result=null、evidence=[]。仍受阻且无相关可执行任务时保存并结束。
恢复完成只是继续执行的起点，不是汇报后等待用户的终点。恢复指引丢失时优先加载游戏已有任务追踪/任务详情知识；预算内存在可行步骤就继续调用工具。仅需短暂进度说明时说明后继续。run 监督器提前退出后的接续沿用原 session 与 deadline，不新建执行预算；先核对未决动作再继续，不能重放旧消耗。真正受阻时按 CLI 约定保存带证据且无相关可行任务的阻碍。

地图恢复用 `map list/show` 核对版本和实例；不能将旧实例节点位置写为当前事实。`skill list` 查看候选和启用指针，只有当前版本、适用条件和依赖修订仍匹配的流程才复用。若当前会话 controller_actor 已交接其他执行者，按 [协作约定](../../../docs/agents.md) 取得归还，不新建会话绕过控制权与时限。

验收：不携带旧聊天，从文件恢复并完成另一个使用已学机制的任务。回归：动作后进程中断，恢复不能重复消耗；连接错误不得声称恢复成功。[案例](../../../docs/acceptance.md)。
