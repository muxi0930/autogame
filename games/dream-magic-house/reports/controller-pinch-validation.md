# 控制器双指缩放验收

日期：2026-11-06（Asia/Shanghai）。实现入口为 `gamectl pinch` 和 `step` 的 `kind="pinch"`；参数与构建步骤见 [CLI 文档](../../../docs/gamectl.md#双指缩放)。

## 自动化验证

Python 3.14.2，`python3 -m unittest discover -s "tests" -v`：90 项通过，其中新增 `test_pinch.py` 9 项，覆盖截图与原始坐标、水平指距、轨迹范围、时长、双向 step、未决阻断、辅助程序缺失/上传失败、输入失败/取消和截图部分失败。单文件 138 行。

使用本机已有 JDK 与 Android SDK 构建 `tools/gamectl/android/pinch.jar`；生成的 DEX 随 Python 包分发，运行时不需要本机编译工具。设备端使用系统输入接口注入双指 MotionEvent，参考 [AOSP 输入命令实现](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java)；使用 shell 身份，无需安装 APK。

## 设备与游戏验证

- 设备：`127.0.0.1:16384`，Android API 32。
- 游戏：梦幻魔法屋，包名 `com.photonfox.g001`，版本 `2.89.0`。
- 会话：`session-e3737bb56df64c60`；设备原始画面 1920×1080，保存截图 640×360。
- 场景：家园菜园，无弹窗；未探索或操作左上 GM 组件。

| 动作 | 截图坐标参数 | 控制结果 | 游戏结果 |
|---|---|---|---|
| 张开放大 | 中心 (370,160)，两指间距 100→240，600ms | succeeded | 土地、水池可见增大，HUD大小不变 |
| 合拢缩小 | 中心 (370,160)，两指间距 240→100，600ms | succeeded | 地图明显缩小，完整围栏、桥梁和更多生产设施进入视野 |

中心换算为原始设备 (1110,480)，指距分别为 300 和 720 像素。两次动作均经看图后核实为 success；资源栏显示保持体力 2075、金币 913596、宝石 19794。会话完成后已结束，pending_action_id=null，unresolved_actions=[]。当前画面停留在缩小后的家园菜园；两次反向手势不承诺恢复相同倍率，因游戏本身可能有缩放上限。

证据：

- [初始截图](../traces/session-e3737bb56df64c60/observation-92f7d4afd4644d11.jpg)
- [放大动作](../traces/session-e3737bb56df64c60/action-4da5c7e8ff474554.json)、[放大后截图](../traces/session-e3737bb56df64c60/observation-78f5428bb93a4185.jpg)
- [缩小动作](../traces/session-e3737bb56df64c60/action-67a0b6f63f644ea5.json)、[缩小后截图](../traces/session-e3737bb56df64c60/observation-a268e9e584fd41b5.jpg)
- 实验：`experiment-c6283554d1414203`、`experiment-bf1e3c455c9e411c`，保存在 [实验记录](../experiments/records.jsonl)。
- [游戏知识](../knowledge/ui-garden-pinch.json)：probable，各方向仅实测一次。
- [会话评估](../evaluations/evaluation-fbadd04676554176.md)：控制成功 2/2，游戏验证成功 2/2，无未决动作。

## 验证边界

这次验证覆盖家园菜园，世界地图页仍未实测，保持原知识的 hypothesis；不推广至其他游戏或 Android 版本。取消、超时后的清理流程只完成 fixture 验证，没有在真实设备上注入取消故障。控制器将释放确认记作 `touch_release=release_injected`，未确认记作 requested_unverified/unknown，取消动作仍保留 unknown，须重新观察核实。

本机内联图像适配器的执行环境无法连接 ADB 守护进程；设备验收使用同一 `gamectl step` 入口和本地图像查看工具完成，没有切换输入通道或设备锁。
