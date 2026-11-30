# 截图压缩后点击准确性排查

日期：2026-11-06（Asia/Shanghai）。问题：默认截图降至 640×360 后，工作 Agent 有输入成功但未达到预期交互的情况；用户未提供某一条确定的错误触点。本次先只读诊断，随后经用户“采纳建议，记录排查日志”授权实施坐标空间显式声明与输入审计。

## 已核实的事实

压缩实现只等比缩放并编码为 JPEG，不裁剪或旋转。控制器在 screenshot 模式使用实际保存图像尺寸计算：

```text
native_x = min(native_width - 1, round(input_x * native_width / screenshot_width))
native_y = min(native_height - 1, round(input_y * native_height / screenshot_height))
```

初次排查时设备画面为 1920×1080，保存图像为 640×360，两个比例均为 3。整数截图坐标乘 3 没有额外取整误差；输入前会比较最近观测与当前设备方向，变化时拒绝继续操作。

本次诊断用临时 fixture 实际执行 Controller → fake-adb（未接触真实设备），验证压缩文件尺寸和最终发送坐标：

| 原始画面 | 压缩画面 | 截图坐标 | 发送设备坐标 | 结果 |
|---|---|---|---|---|
| 1920×1080 | 640×360 | (0,0) | (0,0) | 通过 |
| 1920×1080 | 640×360 | (320,180) | (960,540) | 通过 |
| 1920×1080 | 640×360 | (639,359) | (1917,1077) | 通过 |
| 1080×1920 | 360×640 | (180,320) | (540,960) | 通过 |
| 1080×1920 | 360×640 | (359,639) | (1077,1917) | 通过 |
| 1001×503 | 716×360 | (358,180) | (500,252) | 通过 |
| 1001×503 | 716×360 | (715,359) | (1000,502) | 通过 |

审阅以下四个会话在诊断时已保存的 224 条 tap：191 条核实 success、32 条 failure、1 条未核实。全部截图为 640×360、原图为 1920×1080、rotation=1，全部设备坐标落在 3 像素网格上。没有发现明显的系统性漏乘、重复缩放或轴交换证据；网格特征不能证明调用方选择的目标或坐标空间一定正确。

- `session-6f6fcc57551a4873`：30 条 tap。
- `session-ec1b1ac691824989`：87 条 tap（另有非 tap 动作，不纳入本统计）。
- `session-64175d1e3d2d447d`：39 条 tap。
- `session-1fc20515de58455a`：68 条 tap。

## 失败样例及解释边界

`action-3781dd3c0b0d4d5d` 的核实原文为“第二次点击摄影机仍只移动角色，无拍照”。设备输入 (945,525) 反算截图位置为 (315,175)。从 [动作前截图](../../games/dream-magic-house/traces/session-ec1b1ac691824989/observation-fb3b6df007a245ee.jpg) 目测，相机主体约在 (320,195)，选点位于主体上方附近。该位置是视觉估计，不是已校准的交互热区，不能据此确定游戏内部命中框。

`action-d3b395920b864e2b` 的核实为“点击室友本体只让角色走到床边，未出现交互气泡”。输入 (960,810) 对应截图 (320,270)；[动作前截图](../../games/dream-magic-house/traces/session-6f6fcc57551a4873/observation-ed4eef9e1df74254.jpg) 中角色与前景栏杆重叠。此记录支持继续排查选点、遮挡及交互前置条件，不能单凭未出现气泡判定坐标换算有误。

压缩后选点偏差会按比例放大：当前截图每偏 5 像素，设备位置偏 15 像素。真实设备注入触点是否与预期位置逐像素重合，本次没有重新校准，也未在工作 Agent 活动期间发送设备输入。

## 可复现的接口隐患

修改前，CLI、step 与 Controller.action 的坐标空间默认为 native。以压缩图点 (320,180) 为输入，若漏传 screenshot，实际会发送设备 (320,180)，而显式声明 screenshot 时发送 (960,540)。该差异已通过真实控制器调用链与 fake-adb 复现。

历史动作只保存换算后的 parameters，没有保留调用方原始参数和空间，无法从这些记录确定是否发生过上述误用。故不能将此接口隐患认定为全部 32 次失败的根因。

## 已授权实施

1. tap、long_press、swipe、pinch 必须明确指定 native 或 screenshot，CLI、step 和 Controller.action 均不再提供默认空间；key 和应用命令无需坐标空间。
2. 漏传或无效空间在发送输入前拒绝；step 在保存 annotation 前拒绝。CLI 漏传返回 INVALID_ARGUMENTS；step/Controller 返回 COORDINATE_SPACE_REQUIRED。
3. 坐标类动作在输入前记录 input_coordinate_space、input_parameters，parameters 继续表示实际设备参数。动作文件、action_started 与 action_finished 均包含审计字段，便于结合 before_observation_id 对照截图。截图失败仍保留输入信息。
4. 不补写历史记录，不凭已换算结果猜测原始输入；比例算法保持本次已经核实的行为。

新记录示意（只展示相关字段）：

```json
{
  "input_coordinate_space": "screenshot",
  "input_parameters": {"x": 320, "y": 180},
  "parameters": {"x": 960, "y": 540},
  "before_observation_id": "observation-ID"
}
```

## 回归验证

新增 `tests/test_coordinate_audit.py`：先运行已观察到失败，再实施修改并通过。验证三个入口拒绝漏传、四类坐标动作审计字段落盘、native/screenshot 的换算结果、截图部分失败时保留原始参数，以及非坐标按键仍可执行。

从项目根目录加载虚拟环境后运行：

```sh
python3 -m unittest tests.test_coordinate_audit -v
python3 -m unittest discover -s "tests" -v
```

结果：新增 6 项坐标审计测试通过；完整回归 96 项通过（42.087 秒）。另单独确认直接调用 Controller.action 真正省略 coordinate_space 时，四类坐标动作均被拒绝。测试使用 Python 3.14.2；本机项目内 `.venv` 缺失，实际加载用户指定的全局虚拟环境，未向项目配置写入个人环境路径。

本次不新增真实设备验收结论；后续若仍点错，先按 action_id 对照 input_parameters、input_coordinate_space、parameters 和动作前截图，再区分漏传、重复换算、视觉选点或游戏交互规则。

## 后续：低分辨率截图保留原始尺寸

用户将模拟器改为 640×380 后再次反馈截图尺寸不符。核实 [修改前观测](../../games/dream-magic-house/traces/session-38dd9d6343d84ca7/observation-939402e8af7244e3.json) 与 JPEG 文件：设备原始画面确为 640×380，实际保存为 606×360，因旧规则仍将 380 的短边缩到 360。此时 X/Y 换算比例分别为 640/606、380/360，审计记录中近期成功动作符合该换算；不能将全部交互失败归因于尺寸变化。

用户确认执行后，改为原始短边低于 760 像素时跳过缩放，只保留 JPEG 编码；达到或超过 760 时沿用目标短边上限规则（默认 360）。该阈值按原始截图短边判定，不依据横竖屏方向或目标短边配置。640×380、380×640、1280×720 均原样保留；短边恰为 760 仍进入缩放分支。

Agent 看图统一直接提交最近图片的像素坐标，声明 screenshot，不自行乘比例。低分辨率时控制器自动进行 1:1 映射；更新规则前的历史图片仍按各自观测元数据解释，不改写其尺寸或坐标。

新增 2 项回归测试，覆盖 759/760 阈值、横竖屏、720 短边，以及 640×380 下 tap、long_press、swipe、pinch 的原始参数与设备参数相同。完整回归 **98 项通过，40.064 秒**。

设备截图验收会话 `session-704f4922715d4720`：从 `127.0.0.1:5555` 采集的新图原始与保存尺寸均为 **640×380**，scale_x=scale_y=1。已实际查看 [新截图](../../games/dream-magic-house/traces/session-704f4922715d4720/observation-53860adc9a374508.jpg)，并核实 [观测元数据](../../games/dream-magic-house/traces/session-704f4922715d4720/observation-53860adc9a374508.json) 与 JPEG 文件尺寸一致。前台为 `com.android.settings` 的无障碍设置页，本轮只截图，没有操作设置或游戏，不作为游戏点击命中率或触点校准证明。验收会话已结束，无未决动作。
