---
name: game-exploration
description: 根据 Android 游戏真实截图探索与当前目标有关的页面、交互对象与返回路径。
---

沿用当前 gamectl 会话，读取游戏知识与技能索引。命令和输入格式见 [CLI 约定](../../../docs/gamectl.md)。

需要持久保存页面覆盖时使用 `metric record` 的 coverage 记录：known、explored 和有证据的 total；未知 total 保持 null。区域连接与导航转 game-map-exploration，实际战斗转 game-combat；不为补齐指标打开无关入口。具体格式见 [扩展流程](../../../docs/extended-workflows.md)。

先 observe、实际加载图片并 annotate。记录可见文字、页面、交互区域、未知项和证据。围绕当前普通任务探索，避免为补齐页面清单而点击无关入口。
新交互先提出假设，选择最小单变量操作。输入后观察、看图并核实对应 action_id；动画中间帧不足以证明失败，可再次观察，不能盲目重放。
关键步骤 checkpoint；资源不足和长计时等待单独记录。真实付费、充值、存档重置及账号绑定不用于实验。

验收：陌生页面上找到一个与目标有关的可观察交互，记录前后证据；无法识别时保持未知。回归：方向变化需重新观察；无 UI Tree 仍能探索。[案例](../../../docs/acceptance.md)。
