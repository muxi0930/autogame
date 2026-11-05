---
name: game-knowledge-distillation
description: 将游戏实验整理为有版本、适用条件和可信度的知识，验证专属技能并提出通用技能修改。
---

读取当前游戏实验、知识索引与有关轨迹，检查新旧证据冲突。使用 [CLI 约定](../../../docs/gamectl.md) 的 knowledge record 保存结构化条目。
可信度：hypothesis 无充分证据；probable 有直接支持但不足重复；confirmed 至少两次独立验证且无未解决反例；rejected 有反例。不能凭生成成功声明验证成功。
条目包含 id、statement、status、applicable_conditions、experiments；条件必须与实验一致。随机机制需解释条件和样本；反例保留到 unresolved_conflicts，重新验证并说明 conflict_resolution 后更新。版本变化只重新检查受影响条目。
游戏专属操作文档/脚本写到 games/ID/skills 并登记索引，记录前置条件、退出条件、证据和回归结果；输入复用 Controller。候选未验证不能替代正式流程。
通用 Skill 的运行期修改写到 games/ID/reports 的提案，包含具体 diff、理由、证据、验证结果。提交用户确认前不更改正式版本。不要为了通过验收编造改进。

使用 `knowledge audit` 生成离线证据一致性报告；它不执行游戏、不提高可信度，也不取代行为回归。发现同条件反例后保留引用，重新实验并解释冲突解决方式。

新增或修订专属流程走 `skill candidate` → 实际回归 → `skill validate` 记录结果 → `skill activate`。候选声明 required_cases、knowledge_ids、entrypoint、files、适用和退出条件；全部案例最新结果通过且依赖修订未变才启用。历史手写专属流程保持原索引，托管流程会增补 MANAGED.md 链接。不得修改候选文件后复用旧验证。

通用流程走 `proposal record` 保存候选全文、base_files、diff、理由、证据与 regressions → 提交用户 → `proposal decide` 记录真实用户消息引用 → `proposal apply`。空回归列表可以保存待验证提案，不能应用。工具中的 approval 是审计记录，不会替用户产生授权。用户要求暂不验证时，停在候选或提案阶段。格式见 [扩展流程](../../../docs/extended-workflows.md)。

验收：单次证据无法保存为 confirmed；重复独立实验可升级，反例阻止升级，历史修订保留。专属技能有实际执行证据；通用提案未确认不生效。[案例](../../../docs/acceptance.md)。
