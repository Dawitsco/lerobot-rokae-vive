[English](../orbbec_setup.md) | **简体中文**

# Orbbec RGB 相机设置

需要两个组件：以可编辑模式安装的 `lerobot_camera_orbbec` 插件，以及厂商 SDK。
已知可用的 SDK 分发包为 **pyorbbecsdk2 2.1.4**，Python 导入名为 `pyorbbecsdk`。
请从 [Orbbec Python SDK 官方发行版](https://github.com/orbbec/pyorbbecsdk/releases)
选择匹配 Linux、CPU 架构和 Python 3.11 的 wheel。
不要将名称相近的旧版 `pyorbbecsdk` 分发包与 SDK v2 混淆。

在录制环境中执行：

```bash
python -m pip install /path/to/the/matching/pyorbbecsdk2-2.1.4-wheel.whl
python -c 'import pyorbbecsdk; import importlib.metadata as m; print(m.version("pyorbbecsdk2"))'
```

请将示例 wheel 路径替换为实际下载文件名。
安装脚本不会自动下载任意版本的 SDK，也不会重新分发 wheel。
按官方 SDK 说明安装厂商 udev 规则；若提示 USB 权限不足，请安装规则后重新连接相机。
还需确认该 SDK v2 版本支持你的相机型号和固件。

## 设备发现与准确的视频规格

```bash
source scripts/env.sh
python -m lerobot_camera_orbbec.check_camera
python -m lerobot_camera_orbbec.check_camera --serial-number YOUR_SERIAL --profiles
python -m lerobot_camera_orbbec.check_camera --serial-number YOUR_SERIAL --stream --duration 10
```

在 Git 忽略的本地 YAML 中设置每台相机的 `serial_number`、`width`、`height` 和 `fps`。
`wrist_1`、`wrist_2`、`external` 必须分别填写不同的真实序列号。
`AUTO` 只会在所指定的分辨率/帧率下选择支持的像素格式，不会悄悄缩放图像。
只有检测到恰好一台相机时才允许省略 `serial_number`。
本插件不录制深度。多个相机独立读取，不进行硬件同步；USB 带宽和相机支持的规格会限制实际录制帧率。

## 桌面预览

LeRobot 默认依赖无图形界面的 headless OpenCV。
若要在专用录制环境中显示 OpenCV 窗口，请在所有软件包安装完成后，
只保留**一个**支持 GUI 的 OpenCV 分发包（这些 wheel 使用同一个 `cv2` 导入名）：

```bash
python -m pip uninstall -y opencv-python-headless opencv-python
python -m pip install 'opencv-python==4.12.0.88'
python -c 'import cv2; print(cv2.getBuildInformation())'
```

这是针对桌面预览进行的替换，因此 `pip check` 可能报告缺少 LeRobot 指定的 headless 分发包。
不要同时安装两个 wheel 来消除这一元数据提示。
无桌面录制应保留 LeRobot 默认的 headless 依赖，并设置 `display_cameras: false`。
后续重新安装依赖时可能再次装入 headless wheel，届时需要重新检查 GUI 支持。
预览需要正常可用的本地桌面显示会话。

`display_cameras: true` 会在录制收到第一批图像时，为各个观测相机打开一个窗口。
RGB 到 BGR 的转换仅用于显示。按 Esc/q 或关闭窗口会请求停止录制。
`display_data` 单独控制 Rerun 可视化。
独立诊断程序还支持 `--preview` 和 `--save-frame /tmp/orbbec.png`。
本页中的诊断命令不会启动机器人运动。

[返回中文首页](../../README.zh-CN.md)
