# 项目工作约定

## 定位

这是 Windows 直播工具箱：HeadCam、TelePrompter 和 KeyShow 共用一个 PySide6
进程与主托盘，也支持三个工具独立运行。

## 运行与验证

- 合并启动：`run_all.bat`；无摄像头验证：`run_all.bat --demo`。
- 单文件构建：`build_test_exe.bat`；交付物为 `dist/直播工具箱_测试版.exe`。
- Python 环境：`headcam/.venv`；依赖目录：`headcam/pylibs`。
- 虚拟背景性能检测：`headcam/背景性能检测.bat`；改抠像相关代码后运行它确认帧率档位。
- 修改组件后运行对应的 `selftest.py`；修改启动器后至少做语法、单实例、托盘和
  打包启动验证。

## 技术栈与目录

- Python 3、PySide6、OpenCV、NumPy、onnxruntime（虚拟背景推理）、Windows API（ctypes）。
- `launcher.py` 只负责生命周期、单实例和统一托盘；组件逻辑留在三个子目录。
- YuNet 模型位于 `headcam/face_detection_yunet_2023mar.onnx`。
- 虚拟背景抠像模型位于 `headcam/models/`（MODNet，Apache-2.0，见 models/NOTICE）。

## 约定

- 合并模式只能显示一个主托盘；KeyShow 的独立托盘仅用于单独运行。
- 源码运行时配置保存在组件目录；冻结 EXE 运行时配置和提词稿保存在 EXE 同目录。
- 不交付 `build/`、`__pycache__/` 和自动生成的 `.spec`。全新交付时 `dist/` 只需
  当前 EXE；运行后出现的配置和 `script.txt` 属于用户数据，不得当缓存直接删除。
- 不把 `headcam/pylibs` 当缓存删除，它是源码运行所需的绿色依赖。

## 当前状态

测试版已实现单进程、单托盘、启动器单实例和单文件 EXE，圆形摄像头新增虚拟背景
（MODNet 抠像 + 时间平滑，虚化/图片/纯色三模式）。发布前仍需在真实摄像头、
实体键盘和目标录屏软件上完成硬件验收，并考虑代码签名。
