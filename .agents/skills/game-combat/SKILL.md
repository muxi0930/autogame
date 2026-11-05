---
name: game-combat
description: 仅在实际 Android 游戏目标包含战斗时，基于画面学习敌人、攻击与冷却规则，执行有界行动并记录战斗结果。
---

先确认画面确实存在战斗，不预设《梦幻魔法屋》具有战斗机制。读取当前游戏知识、专属技能和 [扩展记录格式](../../../docs/extended-workflows.md)。输入仅经 gamectl / Controller。

先保存战斗目标、完成条件、退出条件和已有资源限制。观察敌人类型、攻击方式、前摇、范围、伤害表现、技能、冷却和闪避条件；看不到的字段保持 null。将现象和机制假设分开记录。

回合制或可暂停交互可按观察→单次行动→核实推进。即时战斗开始前检查该设备输入与完整控制循环时延的已有实测是否满足当前玩法；没有证据就标为能力未知，不能用 CLI 耗时代替模型看图与决策耗时。需要持续触摸、多指或高频检测而当前后端不能满足时，checkpoint 能力阻碍并结束，不以连发点击冒充实时控制。

对陌生机制转 game-mechanic-experiment 做单变量实验。敌人、难度、阶段、角色状态与版本进入 applicable_conditions；两次不同条件的成功不能合并为 confirmed。伤害数值和冷却时间只依据实际画面或游戏文字，不凭动画猜精确数值。

成熟战术按专属技能执行，每个关键动作实际读图并 annotate verification。pending/unknown 时只观察核实。资源不足、计时等待、连续三次同条件失败按现有分段和重规划规则处理；不得自动充值、重置存档或复活付费。

战斗结算经画面确认后用 `metric record` 写 kind=combat、唯一遭遇 id、result=victory/defeat/escaped/unknown、deaths（未知为 null）和 observation_ids。死亡记录按实际发生计数，重看死亡画面不新增遭遇。对技能表现与战斗结果分别保存实验/知识；资源获取与消耗用独立 resource 采样记录。

目标完成仍需 checkpoint 完成证据，再 evaluate。未验证战斗流程只可保存为 candidate，不得启用。本轮实现未做战斗行为验收；后续按实际游戏验证输入、退出、冷却判断、死亡去重和结算判定。
