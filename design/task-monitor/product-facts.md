# 已核实事实

- 当前仓库没有网页前端；控制器使用 Python，已有 Node 适配器 `tools/gamectl/client.mjs`。本机 Node v24.13.0。
- Node 的原生 [HTTP](https://nodejs.org/api/http.html) 与 [文件系统](https://nodejs.org/api/fs.html) API 可以承担本地只读监看服务；不需新增 Python 网页后端。
- 会话、动作、观测、核实分别存为 JSON/JSONL，action_id 和 observation_id 是关联键。当前动作没有 title 字段。
- 参考作品：[Grafana trace view](https://grafana.com/docs/grafana/latest/visualizations/explore/trace-integration/)，官方截图已保存于 [refs/grafana-trace.png](refs/grafana-trace.png)。借鉴按行展开与时序概览，不引入远程监控系统。
- 参考作品：[Langfuse trace detail](https://langfuse.com/docs/observability/get-started)，官方页面核实存在。参考图获取状态见 directions.md。
- 设计工具的 Python Playwright 包未安装；`ref_board.py` 无法运行。使用临时 Node Playwright 配合本机 Chrome 完成截图和检查，网页运行不依赖它。
