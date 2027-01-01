[English](../recording.md) | **简体中文**

# 录制指南

先启动机器人服务端、完成跟踪器标定并确认相机视频规格。
然后在录制环境、仓库根目录中执行：

```bash
source scripts/env.sh
cp config/record/single_vive_example.yaml config/record/single_vive.local.yaml
```

编辑本地副本中的相机序列号/视频规格、跟踪器模式/坐标对齐、服务端地址和任务描述。
相机尚未就绪时，将 `robot.cameras` 设为 `{}`，并设置 `display_cameras: false`。
在测量并验证实际 home 位姿前保持初始化禁用；公开示例中的零位姿绝不能直接用于回位。

```bash
./scripts/check_connections.sh --mode wm0
./scripts/record/rokae_record.sh \
  --config_path=config/record/single_vive.local.yaml \
  --dataset.root="./datasets/vive_$(date +%Y%m%d_%H%M%S)"
```

录制会使机器人运动。禁用初始化时，会以当前位姿建立参考；在每个新回合边界重新建立参考。
夹爪控制保持禁用。机器人使用 `joint_position` 模式，因为 `SolveArmProcessor`
会把跟踪器的笛卡尔运动转换为关节目标。

`dataset.num_episodes: 0` 表示持续录制，直到用户停止；正数用于限制回合数量。
每回合时长和重置间隔仍然生效。
可以使用 `--dataset.num_episodes=1 --dataset.episode_time_s=15` 进行有时长上限的试运行。
准备/初始化完成后，录制器会用绿色显示 `START RECORDING`。

## 键盘操作

| 输入 | 作用 |
| --- | --- |
| Escape | 停止录制；如果正在初始化，则取消初始化 |
| 右方向键 | 结束当前回合或重置间隔 |
| 左方向键 | 丢弃当前回合并重新录制 |
| 终端中的 Ctrl+C | 中断并清理资源；未完成回合可能不会保存 |
| 相机预览窗口中的 Esc/q 或关闭窗口 | 在下一条动作前请求停止整个录制会话 |

全局按键需要正常工作的桌面键盘监听器。
相机窗口按键需要窗口焦点，并依赖 GUI 事件处理；阻塞式视频编码期间可能暂时无法响应。
这些软件操作不能代替硬件急停。
收到停止请求后，程序会在保存回合之前停止机器人，也会在阻塞式退出收尾之前停止机器人。
使用模拟对象的软件测试不能证明实际硬件的停止动态已通过认证。

重置间隔中，相机窗口仍然可用，退出时会关闭。
如果预览影响控制循环时序，可使用 `--display_cameras=false` 禁用。
当循环速度低于 `dataset.fps` 时会输出警告。
新录制应使用未占用的数据集目录；仅在已有数据集兼容的情况下使用 resume。

双臂操作请复制 `dual_vive_example.yaml`，配置两台机器人的地址和安装变换，
并在运行前检查两个跟踪器。双臂流水线已有离线测试覆盖，但仍需验证实际双臂硬件配置。

[返回中文首页](../../README.zh-CN.md)
