# 辅助 Agent 与设备交接

项目提供 `.codex/agents/game-explorer.toml`、`game-analyst.toml`、`game-evaluator.toml`。角色模型按项目约定为 `gpt-6.1-sol`、xhigh。只有用户要求或适用指令明确授权委派时才启动，配置存在不等于自动并行。

采用独立 TOML 的 name、description、developer_instructions 和模型配置，格式来源为 [OpenAI 官方 Subagents 文档](https://learn.chatgpt.com/docs/agent-configuration/subagents)。自定义角色继承父会话权限；Analyst/Evaluator 的只读是协作约定，不宣称独立 OS 沙箱。本轮没有加载或运行这些角色进行验证。

Analyst 只读已保存图片、轨迹、实验与知识，输出冲突和候选建议。Evaluator 只读已生成报告与实际截图，独立核对完成证据和统计；不得运行会生成文件的 evaluate/audit。两者不操作设备、不落盘，主 Agent 审核合并结果。

Explorer 获得明确控制权后才调用统一工具。交接示例（gamectl 仍代表先加载虚拟环境的统一 Python 入口）：

```sh
gamectl --session SESSION session handoff --from-actor main --to-actor explorer-1 --reason "探索指定区域并保存证据"
GAMECTL_ACTOR=explorer-1 gamectl --session SESSION observe
GAMECTL_ACTOR=explorer-1 gamectl --session SESSION session handoff --from-actor explorer-1 --to-actor main --reason "探索结束，已保存检查点"
```

交接要求当前执行者、有效预算、无未决动作。设备仍由同一个 session 持有，原 deadline、等待累计、失败记录和设备锁都不改变；主 Agent 在交回前不得操作。GAMECTL_ACTOR 是协作身份声明，不是防恶意冒用的凭据。独占文件锁始终串行化实际操作。

派发时传明确 actor、session、game_id、设备、目标范围和必须归还的对象。子 Agent 不得新建会话、改 runtime-dir 或重置预算。结束前看图核实、checkpoint，再归还。进程崩溃或结果未知时主 Agent 可执行 session stop；按原未决恢复规则由新的已授权执行段重新观察，不能假装无未决动作而交接。

同一知识或 Skill 文件由主 Agent 统一写入。地图/采样用 expected_revision，专属候选以 base_candidate_id 和依赖修订避免覆盖，通用提案应用时检查基线。并发文件分析不等于并发设备控制。

后续待验证：角色发现、角色输出、交接期间旧执行者被拒绝、无预算重置、未决交接拒绝、停止和恢复。不要仅凭提示词或配置文件存在宣称协作验收通过。
