[English](../robot_models.md) | **简体中文**

# 安装 Rokae URDF 模型

## 内置 AR5-5_08R-W4C5C7-ZY2

Vive 遥操作中使用的机器人模型现在保存在主仓库中：

```text
assets/robot_models/rokae_urdf/
├── AR5-5_08R-W4C5C7-ZY2.urdf              # Wrapper-ready entry
├── AR5-5_08R-W4C5C7-ZY2.md               # Model provenance
└── AR5-5_0.8R-W4C5C7-ZY2_description/    # Original package + eight meshes
```

`./scripts/setup/install.sh` 会在所有 Python 软件包安装成功后，将模型复制作为最后一步。
源模型保留在主仓库中，因此其他用户递归克隆仓库后也能获得这些文件。安装目标目录为：

```text
rokae_python_wrapper/src/rokae_python_wrapper/rokae_kinematics/rokae_urdf/
```

已有安装可以只安装模型，无需重新安装 Python 软件包，也不会启动硬件。在仓库根目录执行：

```bash
python scripts/setup/install_robot_models.py --dry-run
python scripts/setup/install_robot_models.py
```

目标文件完全相同时会跳过；若发现内容不同的文件，程序会在复制任何模型文件前停止。
请先备份本地文件，并与仓库中的模型比较后再解决冲突；没有自动覆盖选项。
如果 wrapper 子模块尚未初始化，会报告错误，需先运行 `git submodule update --init --recursive`。

wrapper 会自动匹配 `robotInfo.type` 报告的型号。
`AR5-5_0.8R-W4C5C7-ZY2` 与 `AR5-5_08R-W4C5C7-ZY2` 会解析到同一模型入口。
下面的命令可在不连接机器人的情况下验证查找结果：

```bash
source scripts/env.sh
python - <<'CHECK'
from rokae_python_wrapper.rokae_kinematics.urdf_presets import resolve_arm_kinematics
print(resolve_arm_kinematics('AR5-5_08R-W4C5C7-ZY2'))
CHECK
```

网格仍使用 `package://` 路径。可视化工具应将 wrapper 的 `rokae_urdf` 目录设为包搜索根目录。
已安装的 ROS 描述包目录名必须保留其 `package.xml` 声明的名称。
Pink IK 本身仅需要运动学 URDF，无需 ROS 或网格加载。
模型安装不会选择机器人网络地址、启用回位、修改关节几何或改变工具/安装变换。

## 在本地导入其他 Rokae 型号

1. 从 Rokae 获取与实际机械臂匹配的模型，并确认准确的 `robotInfo.type` 和关节数。
   仅型号名称相近是不够的。
2. 使用已经展开的 `.urdf` 文件。若厂商提供 xacro，请先通过厂商/ROS 工具展开；本导入器不展开 xacro。
3. 使用机器人实际报告的型号导入：

```bash
python scripts/setup/import_urdf.py /path/to/model.urdf \
  --model YOUR_ROBOT_MODEL --dry-run
python scripts/setup/import_urdf.py /path/to/model.urdf \
  --model YOUR_ROBOT_MODEL
```

如果还需要完整网格和描述包，可以一起安装：

```bash
python scripts/setup/import_urdf.py /path/to/description/urdf/model.urdf \
  --model YOUR_ROBOT_MODEL --package-dir /path/to/description
```

`--package-dir` 指向的目录必须包含原始 `package.xml` 和引用的资源。
目录会以 `package.xml` 声明的包名复制，保留相对网格路径。
只复制指定包；外部 `package://` 引用需要另外提供相应包。
不接受源文件中的符号链接，请提供包含实际普通文件的完整目录，并移除构建输出和无关数据。

导入器会删除目标型号文件名中的点号，以匹配 wrapper 的查找规则。
没有型号前缀的 `flan_link` 会规范化为 `<model>_flan_link`，同时更新关节中的 link 引用。
若原模型已具有唯一的 `*_tcp` 或 `*_flan_link`，则保留原定义。
wrapper 优先选择 `*_tcp`；有歧义的末端名称会被拒绝。
采用其他命名方式时，需要由用户正确识别并命名实际要使用的末端。
导入器不会修改关节轴、限位、惯性或数值变换。

单独导入和内置模型安装均可重复执行，且不会覆盖内容不同的目标文件。
URDF 解析和模型查找属于软件检查；控制机器人前仍需核对关节顺序、正运动学、工具定义和物理坐标系。
采集的 home 位姿也必须与该设置一致。

## 将其他模型纳入后续仓库安装

仅在本地导入的文件位于 wrapper 子模块目录中，不会随主仓库提交传播给其他用户。
如需内置新模型，请将上述步骤生成的规范化入口文件复制到 `assets/robot_models/rokae_urdf/`。
如果需要网格，将已安装的描述包目录一并复制到入口旁边。
保留厂商声明并添加来源说明，只分发你有权分发的文件。
应提交主仓库中的模型源文件，而不是 wrapper 中生成的安装副本。

内置安装器会发现资源目录顶层所有 `.urdf` 文件，并复制完整的整理后目录树。
新增模型无需修改 Python 代码或 wrapper 的固定提交。可以执行：

```bash
python scripts/setup/install_robot_models.py --dry-run
./scripts/test_offline.sh
```

wrapper 子模块可能因安装了未跟踪的模型而显示有修改；这不意味着要更新它的提交引用。
将模型源文件的修改保存在 `assets/robot_models` 中，再提交并推送主仓库的修改。

[返回中文首页](../../README.zh-CN.md)
