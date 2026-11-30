# 已选 A：证据工作台

用户已选择 A，授权接入实时任务、完整轨迹浏览和后续标题记录。正式入口：

```sh
node "tools/task-monitor/server.mjs"
```

打开 [实时证据工作台](http://127.0.0.1:4173/)。使用说明见 [任务监看文档](../../docs/task-monitor.md)。

- [用户选择记录](direction-approved.md)
- [A 的原始设计快照](design-demos/dir-1.html)：采样于北京时间 2026-11-30 16:38:05，仅 3 个会话、20 个动作，供设计对照，不代表实时数据。
- [初稿评估](review.md)
- [实时版验证记录](implementation-review.md)

B/C 源模板、构建页、截图及含有它们的比较入口已按用户要求删除。`bundle.mjs` 仅构建 A 的历史设计稿，正式页面位于 `tools/task-monitor/public`，无需构建。
