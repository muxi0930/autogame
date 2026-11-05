---
name: game-mechanic-experiment
description: 对观察到的 Android 游戏机制提出假设、执行单变量实验并保存可追溯证据。
---

使用 [CLI 约定](../../../docs/gamectl.md) 的 experiment record；基础工具已有，不临时写 ADB。

先明确假设、版本和适用条件，记录前置 observation_id；通过当前会话执行一个最小动作，实际看图后提交 verification，再写实验。
实验包含 hypothesis、conditions、before_observation_id、after_observation_id、action_id、result（supported/refuted/inconclusive）及 reason。
动画、资源不足或观察缺失时记录 inconclusive，不把命令成功当成假设成立。一次成功最多支持 probable。重复实验必须是独立动作，不能复制同一证据凑次数；有随机性时说明条件与样本局限。

地图连接实验的 conditions 明确 map_id、from、to，实例实验另带 instance_id；战斗实验记录敌人、难度和阶段。写入语义记录前检查已有同条件反例。实验记录不是技能候选的回归记录：候选需在创建后实际执行，并按 required_cases 单独登记。

验收：支持与反驳实验均可回溯到前后截图和动作；旧图不能验证新动作。回归：缺失证据拒绝入库，同一动作复制两次不能产生 confirmed。[案例](../../../docs/acceptance.md)。
