[English](../rokae_setup.md) | **简体中文**

# Rokae 服务端与机器人模型

服务端负责硬件访问，录制进程通过 ZMQ 接口与其通信。
请在不同终端、不同环境中启动这两个进程。固定版本 wrapper 所包含或引用的厂商 SDK
使用 Python 3.10，录制环境使用 Python 3.11。

## 服务端环境

在主仓库根目录执行：

```bash
conda env create -f environment-server.yml
conda activate rokae-server
python -m pip install -e ./rokae_python_wrapper
git -C rokae_python_wrapper lfs install --local
git -C rokae_python_wrapper lfs pull
```

原生 SDK 依赖、实时运行配置和网络设置请参照 wrapper 的 README。
如果无法通过 Git LFS 获取所需二进制，请向 Rokae 获取与操作系统、CPU 架构及 Python ABI
匹配的 xCoreSDK 二进制和相关库。不要把 cp310 二进制重命名为 cp311。
客户端的软件包元数据补丁不会改变服务端的 Python 3.10 要求。

在**主仓库**中复制并编辑服务端示例：

```bash
cp config/server/single.example.yaml config/server/single.local.yaml
```

设置 `robot_ip`、`host_ip`、`joint_num`、实测负载/工具变换、合适的 CPU 亲和性、
关节耦合参数，以及以**度**为单位、已经验证的 `reset_joint_pos`。
示例地址和零关节角仅是占位值，不能作为实际机器人配置直接使用。
`end_effector.type: none` 禁用夹爪控制。同一主机上的进程可以使用 IPC（默认端口 5556）；
跨主机通信需要让 wrapper 与客户端的 TCP 地址保持一致。IPC 路径不能跨机器使用。

从主仓库根目录启动时，请传入绝对配置路径，因为 wrapper 启动脚本会切换工作目录：

```bash
./rokae_python_wrapper/scripts/rokae_run.sh --config "$PWD/config/server/single.local.yaml"
```

双机器人设置可基于 wrapper 的 `config/server/dual.example.yaml` 创建被 Git 忽略的本地副本，
并让两端地址与 `config/record/dual_vive_example.yaml` 保持一致。

## 模型与坐标约定

七轴 IK 需要与机器人实际报告型号一致的 URDF。
主仓库已包含 `AR5-5_08R-W4C5C7-ZY2` 及其原始描述包和网格，安装时会自动配置。
已有环境可执行 `python scripts/setup/install_robot_models.py`。
有关型号查询验证、其他 Rokae URDF 的导入、可选网格包以及将新模型纳入后续安装，
请参阅[机器人模型安装指南](robot_models.md)。

机器人笛卡尔反馈采用机器人基坐标系：xyz 单位为**米**，外旋 xyz 欧拉角单位为**弧度**。
配置中的 home 位姿采用 xyz **毫米**和外旋 xyz 欧拉角**度**，进入 IK 前会进行单位转换。
跟踪器四元数顺序为 `wxyz`；遥操作旋转动作使用以弧度表示的旋转向量。

机器人的安装姿态会影响世界坐标系到基坐标系的变换以及跟踪器坐标对齐。
应保持厂商 URDF 的关节几何不变，通过坐标变换配置对齐方向；
不要为了反转跟踪器运动方向而随意旋转 URDF 关节轴。
服务端的工具定义必须与采集 home 位姿时使用的定义一致。

## 只读连接检查

在录制环境、主仓库根目录中执行：

```bash
source scripts/env.sh
./scripts/check_connections.sh --mode wm0 --robot-address ipc:///tmp/rokae_server_5556
```

检查程序输出跟踪器位姿、机器人信息、关节状态及笛卡尔状态。
机器人服务端启动成功不代表跟踪器已有位姿：libsurvive 仍需要 USB 访问权限、配对、标定和基站可见性。
连接检查不会发送机器人运动命令，录制则会发送。首次验证坐标对齐时应使用受控的小幅运动，
并确保可以立即使用硬件急停。

[返回中文首页](../../README.zh-CN.md)
