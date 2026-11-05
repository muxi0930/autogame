---
name: game-map-exploration
description: 根据 Android 游戏观测记录区域、入口、障碍、NPC 和地图连接，并为当前目标查询有证据的拓扑路径。
---

用于当前目标确实涉及区域探索或导航时。读取 manifest、知识与专属技能索引、当前检查点，再读 [地图与记录格式](../../../docs/extended-workflows.md)。所有观察和输入沿用当前 gamectl 会话。

1. observe、实际看图并 annotate；从画面确认地图名称、所在节点和可见出口。未知位置保持 null，不把旧地图或模型常识当成当前事实。
2. `map list` / `map show` 查已有记录。固定结构使用 scope=structure；活动、随机地图、当前局的障碍和 NPC 使用 scope=instance 与独立 instance_id。无法确认是否同一实例时，新建本会话实例标识，禁止套用旧实例位置。
3. 优先记录拓扑节点，类型按画面使用 region/entrance/exit/obstacle/npc/quest/landmark。节点附 observation_ids、explored、position；屏幕点击坐标留在观测中，不能当作世界坐标。
4. 每次只探索当前任务有关的一条连接；进入或返回后实际看图核实。记录连接方向、阻碍、适用条件与证据；一次直接支持为 probable，两次同版本、同条件独立实验且无反例才 confirmed。
5. `map record` 提交完整地图及 expected_revision。遇到 REVISION_CONFLICT 读取最新图后合并，保留其他节点、未知出口及反例；不能删除冲突记录来升级可信度。
6. `map route --map ID --start NODE --goal NODE [--instance ID]` 只建议路径。需要探索 probable 路径时显式加 --allow-probable。逐边重新定位、执行、看图和 checkpoint；不能把返回的节点列表直接转为盲点坐标序列。
7. 已知区域数不等于总区域数。只有游戏内证据给出总量才填 known_total_regions；未知时报告已知区域内的估计覆盖率。资源或计时阻碍按 gameplay 分段处理。

自由移动配准、连续触摸和实时导航尚未提供；遇到此类必要能力，保存证据与具体需求后报告。不要为了展示地图能力制造路线、节点或当前游戏机制。

验证待后续执行：实例隔离、单向边、未知总量、旧版本路径拒绝、独立实验确认门槛及真实路径往返；本 Skill 的存在不代表这些验收已通过。
