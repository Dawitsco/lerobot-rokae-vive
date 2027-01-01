[English](../vive_tracker_setup.md) | **简体中文**

# 使用 libsurvive 配置 Vive 跟踪器

本项目通过子进程启动 `bin/survive-cli`，读取其 POSE 数据流。
不使用 Pico 客户端，也不依赖 libsurvive 的 Python 绑定。
对应后端源码固定在 `third_party/libsurvive` 子模块中，并保留其上游许可证。

## 构建与 USB 权限（Ubuntu/Debian）

在仓库根目录执行：

```bash
sudo apt update
sudo apt install build-essential cmake zlib1g-dev libx11-dev libusb-1.0-0-dev \
  freeglut3-dev liblapacke-dev libopenblas-dev libatlas-base-dev coreutils procps
git submodule update --init --recursive
./scripts/setup/build_libsurvive.sh
sudo cp third_party/libsurvive/useful_files/81-vive.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger
```

安装规则后重新插拔接收器。不要以 root 身份运行录制程序。
使用 libsurvive 前关闭 SteamVR 和其他占用跟踪器的程序。
按照设备支持的配对流程，将各跟踪器与接收器配对；设备配对和基站标定是两件不同的事。

## 标定与识别跟踪器

打开基站电源，并确保基站能看到跟踪器：

```bash
cd third_party/libsurvive
./bin/survive-cli
```

让跟踪器在基站可见范围内保持静止，等待标定收敛。
固定版本的上游文档将标定文件位置记为 `$XDG_CONFIG_HOME/libsurvive/config.json`
（通常在 `~/.config/libsurvive` 下）；部分驱动模式使用其他文件。
这些文件与实际房间有关，不应提交到公开仓库。
移动基站后，执行 `./bin/survive-cli --force-calibrate` 重新标定。
控制机器人前先检查跟踪质量和单位；明显不合理的距离通常是标定/跟踪问题，
不能通过随意修改米制缩放系数来掩盖。

启动连接检查或录制前，先停止手动运行的 CLI。本项目会自行启动 CLI，
并拒绝与另一个正在运行的 `survive-cli` 同时占用接收器。
返回主仓库根目录后执行：

```bash
conda activate rokae-vive
source scripts/env.sh
./scripts/check_connections.sh --mode wm0 --duration 10
```

没有运行机器人服务端时会出现机器人超时诊断，但跟踪器仍需要有效位姿才能完成启动。
`known devices: []` 表示尚未收到可识别的新鲜位姿。
请先检查 USB、配对、基站可见性和标定，再考虑增加超时时间。

执行 `source scripts/env.sh` 时，`LIBSURVIVE_DIR` 默认指向本仓库的 `third_party/libsurvive`。
若要使用其他已构建的源码目录，请先设置环境变量：

```bash
export LIBSURVIVE_DIR=/path/to/libsurvive
source scripts/env.sh
```

`teleop.libsurvive_dir` 的优先级高于该环境变量。
该目录必须包含可执行的 `bin/survive-cli`。
适配器会传入标准输出录制参数、检查进程状态，并拒绝过期或格式错误的位姿。

## 跟踪器映射与运动

- `mode: wm0`：由 WM0 控制一个机器人。
- `mode: wm1`：由 WM1 控制一个机器人。
- `mode: both`：默认 WM1 控制左臂，WM0 控制右臂；可根据实际设备标识修改
  `left_arm_token` 和 `right_arm_token`。

配对或重新连接后应检查设备映射。WM 标识不是相机序列号那样的固定序列号配置。
单臂/双臂的机器人类型必须与模式一致。
跟踪器位置单位为米，四元数顺序为 `wxyz`。
`R_tracker_world` 使用以度为单位的外旋 xyz 欧拉角，描述跟踪坐标系到机器人世界坐标系的旋转。
`xyz_scale_factor`、`rot_scale_factor`、速度限制和滤波设置位于 `config_vive_tracker.py`。
采集参考位姿并不等同于完成坐标轴方向标定。

笛卡尔跟踪器动作经过 `SolveArmProcessor` 转换为关节位置命令，夹爪命令被省略。
公开示例显式设置 `initialization.enabled: false`，每次建立新参考时从机器人当前位姿开始跟随。
不要以为删除 initialization 配置与禁用它等价：省略配置会保留上游的回合重置流程。

如需回到指定 home，请先将**所有**占位 home 位姿替换为经过测量和验证的实际值，
再在本地配置中启用初始化。单臂模式使用 `home_poses.single_arm`；
双臂使用 `left_arm` 和 `right_arm`。位姿以各自机器人基坐标系中的毫米/度表示，进入 IK 前转换。
到达 home 并稳定后，按绿色提示保持跟踪器静止，以采集参考位姿。
超时或 IK 失败会中止录制。此回位过程不包含碰撞规划。

停止按键见[录制指南](recording.md)；硬件支持和标定细节见
[libsurvive 上游文档（英文）](../../third_party/libsurvive/README.md)。
独立的 HIL-SERL 人工干预服务仍是后续计划，目前本软件包接入 LeRobot 录制流水线。

[返回中文首页](../../README.zh-CN.md)
