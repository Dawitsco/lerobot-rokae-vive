[English](README.md) | **简体中文**

# 使用 LeRobot 实现 Rokae + Vive 遥操作

本项目使用 **libsurvive** 获取 Vive 跟踪器位姿，通过笛卡尔空间到关节空间的逆运动学（IK），
配合 Orbbec RGB 相机录制 Rokae 机器人示教数据。支持 WM0、WM1 单臂操作和双臂操作。
Vive 控制流程中的夹爪命令已禁用，可选的 OpenCV 窗口用于预览各个录制相机。

本仓库包含集成软件包和公开示例配置。LeRobot、Rokae Python wrapper 和 libsurvive
均以固定提交版本的公开 Git 子模块管理。仓库已包含 `AR5-5_08R-W4C5C7-ZY2` 的 URDF
及原始网格模型包，安装时会自动复制到 wrapper。本地标定结果、相机序列号和数据集不包含在仓库中。
原有 Pico/SpaceMouse 集成作为上游组件保留；使用 Vive 不需要安装 Pico SDK。

## 安装

```bash
git clone --recurse-submodules https://github.com/Dawitsco/lerobot-rokae-vive.git
cd lerobot-rokae-vive
conda env create -f environment.yml
conda activate rokae-vive
./scripts/setup/install.sh
source scripts/env.sh
```

连接硬件前，请按以下指南完成设置：

1. [安装与环境划分](docs/zh-CN/installation.md)
2. [Rokae 服务端、SDK 与机器人模型](docs/zh-CN/rokae_setup.md)
3. [Vive 跟踪器与 libsurvive](docs/zh-CN/vive_tracker_setup.md)
4. [Orbbec 驱动与相机配置](docs/zh-CN/orbbec_setup.md)
5. [录制、预览与停止按键](docs/zh-CN/recording.md)
6. [内置 URDF 与添加其他机器人模型](docs/zh-CN/robot_models.md)

不要直接使用未经修改的示例控制机器人。请复制为 Git 忽略的 `*.local.yaml` 文件，
设置实际 IP 地址、机器人型号、负载、坐标系对齐和相机序列号。
公开示例中的初始位姿是占位值，初始化回位功能默认禁用。

## 完成设置后快速使用

在服务端的 Python 3.10 环境中，按照 [Rokae 指南](docs/zh-CN/rokae_setup.md)启动 wrapper。
随后在录制环境中执行：

```bash
conda activate rokae-vive
source scripts/env.sh
./scripts/check_connections.sh --mode wm0
./scripts/record/rokae_record.sh --config_path=config/record/single_vive.local.yaml
```

连接检查只读取跟踪器位姿和机器人信息/状态；录制过程会发送运动命令。
安装脚本不会自动启动机器人运动。

## 仓库结构

```text
lerobot/                         # pinned LeRobot 0.4.4 submodule
rokae_python_wrapper/             # pinned wrapper submodule
third_party/libsurvive/           # pinned tracking backend submodule
lerobot_teleoperator_rokae/        # Vive + shared processors; upstream teleoperators
lerobot_robot_rokae/              # ZMQ robot integration and recording hooks
lerobot_camera_orbbec/            # Orbbec RGB adapter and OpenCV preview
assets/robot_models/              # versioned URDF and original mesh package
config/                          # public single/dual-arm examples
patches/                         # reproducible dependency changes
scripts/                         # install, diagnostics, recording and tests
docs/                            # setup, troubleshooting and GitHub publication
```

验证结果：**101 项离线测试通过**，包括内置模型安装和网格加载。
运行 `./scripts/test_offline.sh` 可执行模拟 SDK、跟踪器和机器人的测试。
已验证的内容及其范围见[验证记录](docs/zh-CN/validation.md)。
计划中的 HIL-SERL Vive 人工干预服务尚未在本仓库中实现。

[GitHub 上传指南](docs/zh-CN/github_upload.md) ·
[常见问题](docs/zh-CN/troubleshooting.md) ·
[上游来源说明（英文）](UPSTREAM.md) · [许可证原文](LICENSE)
