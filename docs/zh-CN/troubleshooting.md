[English](../troubleshooting.md) | **简体中文**

# 常见问题

| 现象 | 检查方法 |
| --- | --- |
| 依赖目录为空 | 执行 `git submodule update --init --recursive` |
| 源码版本错误或补丁冲突 | 核对 `dependencies.lock.json`；解决前先保留本地修改 |
| 不识别 `display_cameras` | 激活正确环境，执行 `source scripts/env.sh` 并应用补丁 |
| 不识别 `orbbec` 相机类型 | 以可编辑模式安装相机软件包；仅设置 PYTHONPATH 不够 |
| SDK 导入失败 | 官方 pyorbbecsdk2 wheel 必须匹配 Python、系统和架构 |
| 无相机预览窗口 | 检查桌面显示与支持 GUI 的 cv2；无桌面时禁用预览 |
| 相机视频规格不受支持 | 对准确的序列号运行 `--profiles`；不要默认支持 640x480@30 |
| `known devices: []` 或跟踪位姿过期 | 检查配对、USB 规则、基站可见性、标定与 CLI 输出 |
| `Another survive-cli process` | 录制前停止手动 CLI 或其他占用跟踪器的程序 |
| 机器人信息读取超时 | 检查服务端是否运行，IPC/TCP 地址和端口是否一致 |
| 缺少 `AR5-5_08R-W4C5C7-ZY2` URDF | 执行 `python scripts/setup/install_robot_models.py`；其他型号见[模型指南](robot_models.md) |
| 原生 SDK ABI 错误 | 服务端二进制使用 Python 3.10，请使用服务端环境，而非录制端 Python 3.11 |
| 运动方向错误或距离异常 | 检查坐标系、标定、`R_tracker_world`、工具偏移和单位 |
| 重置时机器人意外运动 | 显式禁用初始化以跳过旧版服务端重置；不要省略该配置 |
| 循环速度慢 | 检查相机 FPS/USB 带宽、视频编码负载、预览开销和控制频率 |

连接检查不能替代对坐标系对齐和实际运动的验证。
更改跟踪器配对、基站位置、机器人安装方式、TCP 或模型文件后，需要重新检查映射和坐标对齐。
具体命令请参阅相应设置指南。

[返回中文首页](../../README.zh-CN.md)
