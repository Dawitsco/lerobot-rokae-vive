[English](../installation.md) | **简体中文**

# 安装指南

## 环境安排

目标平台为 Linux 桌面系统；已验证的软件接口基于 LeRobot 0.4.4。
录制端使用 Python 3.11，当前 Rokae 原生 SDK 服务端二进制使用 Python 3.10。
两个进程通过 ZMQ 通信。HIL-SERL 使用独立环境，不是本仓库的依赖。
六轴 xCore IK 的计算进程也需要兼容的 SDK；本文中的 Python 3.11 纯客户端方案
面向使用 Pink/Pinocchio IK 的七轴机器人。

先安装 Git、Git LFS、patch、编译工具，以及 Vive 指南列出的 libsurvive 依赖。
然后递归克隆仓库并创建录制环境：

```bash
git clone --recurse-submodules https://github.com/Dawitsco/lerobot-rokae-vive.git
cd lerobot-rokae-vive
conda env create -f environment.yml
conda activate rokae-vive
./scripts/setup/install.sh
source scripts/env.sh
```

安装器校验 `dependencies.lock.json` 中的提交版本，以可重复执行的方式应用补丁，
从子模块安装 LeRobot、解析录制依赖，并以可编辑模式安装三个集成软件包和 wrapper。
这些步骤成功后，会将[内置 URDF 和网格资源](robot_models.md)复制到 wrapper 的模型目录。
安装仅作用于当前 conda 环境，不会把软件安装到其他环境中。
安装器不会构建 libsurvive、安装 USB 规则、安装 Orbbec SDK wheel 或启动硬件；
这些步骤请按对应指南完成。

只有在共享依赖安装完成后，本地插件安装才使用 `--no-deps`。
相机 SDK 需要单独安装。LeRobot 的插件发现机制依赖可编辑安装生成的软件包元数据，
仅设置 `PYTHONPATH` 不会创建它扫描 `lerobot_camera_*` 插件所需的分发元数据。

启动脚本优先导入本仓库中的 LeRobot 和集成源码。不要在正运行旧版硬件项目的终端中
切换到这个源码环境。如需借用已有 `dexjoco-dc` 环境进行检查，可先激活该环境，再执行
`source scripts/env.sh`；这只改变当前终端的导入路径。
不要仅为查看此副本就把本地可编辑软件包重新安装进正在使用的环境。
新建独立的 `rokae-vive` 环境可以隔离安装。

## 依赖补丁

- `lerobot-record.patch`：添加机器人/遥操作处理流水线、初始化、无限回合录制、停止处理和相机预览。
- `rokae-client-python311.patch`：允许在 Python 3.11 中安装 wrapper 的客户端及七轴运动学代码。
  它不会更改或重新编译 Python 3.10 原生服务端 SDK。

```bash
python scripts/setup/apply_patches.py --check
python scripts/setup/apply_patches.py
```

`--check` 可检查未修改的固定版本源码，也接受已正确应用补丁的源码；不带此参数时会应用缺失的补丁。
若提交版本不匹配或本地修改造成冲突，检查会失败且不会应用补丁。
设置完成后，子模块显示本地修改属于正常情况；修改以主仓库中的补丁文件保存，
而不是通过创建尚未发布的依赖提交保存。不要使用 `git submodule update --force`。

`dependencies.lock.json` 固定源码提交；`environment.yml` 和 requirements 是安装说明，
并非覆盖全部平台依赖的完整锁文件。`tested_versions.json` 记录了原工作环境中部分软件版本，供对照使用。
如需 GPU 训练，请选择与工作站匹配的 PyTorch/CUDA 版本；本次打包验证并未验证全新 CUDA 环境。

完成 [Vive](vive_tracker_setup.md)、[相机](orbbec_setup.md)及[机器人](rokae_setup.md)设置后，
运行 `./scripts/test_offline.sh`。

[返回中文首页](../../README.zh-CN.md)
