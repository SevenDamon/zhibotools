# 直播工具箱

Windows 桌面直播辅助工具箱，把三个组件统一在一个进程和一个系统托盘中：

- **圆形摄像头**：圆形透明浮窗、手动取景或 YuNet 人脸跟踪。
- **口播提词器**：自动滚动、滚轮翻阅、字幕区鼠标穿透、录屏隐藏、文稿自动保存。
- **按键显示**：显示特殊键和组合键，过滤普通打字。
- **关于作者**：作者简介、微信和微信公众号二维码。

## 推荐使用：测试版 EXE

从 [GitHub Releases](https://github.com/SevenDamon/zhibotools/releases) 下载
`xiaotools-v0.1.0-test.exe`。程序只显示一个“直播工具箱”托盘图标，
右键可分别打开或关闭三个组件、调整按键显示设置或退出全部。
主托盘的“关于作者…”可查看作者介绍与两个联系二维码。

单文件首次启动需要解压内置运行库，可能等待数秒。测试版未进行代码签名，Windows
可能提示未知发布者。配置文件、提词稿和错误日志会保存在 EXE 同目录。

## 源码运行

```bat
headcam\install.bat       rem 首次安装依赖
run_all.bat               rem 启动三个组件
run_all.bat --demo        rem 无摄像头演示
run_all.bat --camera 1    rem 指定摄像头编号
run_all.bat --reset       rem 重置三个组件的配置
```

三个子目录中的 `run.bat` 仍可单独运行对应工具。KeyShow 单独运行时显示自己的
“K”托盘图标；通过 `run_all.bat` 或 EXE 合并运行时不会创建第二个托盘图标。

## 构建测试版

运行 `build_test_exe.bat`，产物写入 `dist/直播工具箱_测试版.exe`。构建脚本会在
缺失时安装 PyInstaller，并把 Qt、OpenCV、NumPy 和 YuNet 模型打入单文件。

## 目录

```text
launcher.py             合并启动器、单实例和主托盘
run_all.bat             源码合并启动入口
build_test_exe.bat      单文件 EXE 构建入口
headcam/                圆形摄像头及共用 Python 依赖
teleprompter/           提词器
keyshow/                按键显示
dist/                   可交付测试版 EXE
```

各组件的详细操作见对应目录下的 `README.md`。
