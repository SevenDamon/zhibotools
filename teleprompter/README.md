# 口播提词器 (TelePrompter)

Windows 录口播视频用的桌面提词器：文字自动滚动，**录屏时本窗口对录制软件不可见**
（只有你自己看得见），位置、大小、字号、速度都可调。

![效果示意](demo/screenshot.png)

## 为什么做这个工具（调研结论）

搜索了 GitHub 现有项目，结论是**没有现成项目同时满足全部需求**，因此全新开发：

| 项目 | 自动滚动 | 录屏不可见 | 位置/大小可调 | 平台 |
| --- | --- | --- | --- | --- |
| [QPrompt](https://github.com/Cuperino/QPrompt-Teleprompter) | ✅ | ❌ | ✅ | 跨平台 |
| [Storm-Teleprompter-Plus](https://github.com/html5syt/Storm-Teleprompter-Plus) | ✅ | ❌ | ✅ | 跨平台 |
| [kivo](https://github.com/rajtilakjee/kivo) | ✅ | ❌ | ✅ | 桌面 |
| [KURO-LIANG/teleprompter](https://github.com/KURO-LIANG/teleprompter) | ✅ | ❌ | ✅ | 浏览器 |
| [Invisiwind](https://github.com/xplanthris-zz/Invisiwind) / [CaptureGuard](https://github.com/xzulab/CaptureGuard) | ❌ 非提词器 | ✅ | — | Windows |
| [MeetingCopilot](https://github.com/JWM0203/MeetingCopilot) | 部分 | ✅ | — | Windows |

> “录屏不可见”的核心技术是 Windows 的
> [`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity)
> （Win10 2004+ / Win11，OBS 28+、腾讯会议、Teams、系统录屏均遵循），
> 但现有提词器都没有实现它，隐藏类工具又不是提词器。本项目把两者合二为一。

## 功能

1. ✅ **录屏隐藏（默认开启）**：窗口对 OBS / 腾讯会议 / Teams / 系统录屏/截图不可见，
   只有你自己看得见。需要录进去时，控制条“录屏隐藏”按钮或右键菜单随时关闭。
2. ✅ **自动滚动**：播放/暂停、回开头、速度 5~240 可调（控制条 速−/速+ 或右键菜单）；
   滚动到末尾自动暂停。
3. ✅ **位置/大小可调**：左键按住任意处拖动窗口；拖四条边或四个角调整大小；字号 12~160 可调。
4. ✅ **滚轮翻阅**：鼠标滚轮可随时上下移动文稿；自动播放中使用滚轮不会暂停，
   播放会从调整后的位置继续。
5. ✅ **鼠标穿透**：顶部控制条字号旁可开启；开启后只有字幕区域会把鼠标操作
   传给下方窗口，顶部控制条始终保留、始终可点击。
6. ✅ **文字内容自动**：启动自动加载 `script.txt`（没有则显示示例文稿）；“编辑”就地改稿
   并自动保存；也可从任意 txt 打开、另存文稿。
7. 附加：窗口置顶（默认开）、**背景不透明度可调（20%~100%，默认 40%，
   可透看窗口后面的屏幕内容，文字保持清晰不透明）**、配置自动保存。

## 使用

```
run.bat                # 启动（复用 headcam 的 Python 环境，两文件夹需在同一目录）
run.bat --reset        # 重置配置
```

> **和摄像头/按键显示合并启动**：回到上一级目录运行 `run_all.bat`，
> 会同时打开圆形摄像头、口播提词器、按键显示。三者共用一个“直播工具箱”
> 托盘图标，可独立开关；关闭两个窗口后仍可从主托盘重新打开。
>
> 独立运行提词器时，右键菜单也有 **“按键显示”** 开关（可单独开启/关闭，
> 屏幕下方实时显示按下的组合键/功能键，过滤普通打字）。

录口播时的典型流程：
1. 双击 `run.bat` 启动提词器；
2. 点“编辑”粘贴你的文稿（或直接把文稿放进同目录的 `script.txt`）；
3. 拖动窗口放到屏幕合适位置（摄像头一般在屏幕上方/角落，提词器放下方或旁边）；
4. 点 ▶ 开始自动滚动，对着读即可；
5. OBS / 录屏软件里**看不到提词器窗口**，视频干净。

> 说明：录屏隐藏需要 Windows 10 2004 及以上版本（Win11 全支持）。
> 若用很老的录屏软件（旧版 DXGI 捕获）在旧版 Win10 上仍可能被录到，
> 建议升级 OBS 28+ 或 Win11。

### 控制条按钮

| 按钮 | 作用 |
| --- | --- |
| ▶ 播放 / ⏸ 暂停 | 开始/停止自动滚动 |
| 回开头 | 回到文稿开头 |
| 速− / 速+ | 减慢 / 加快滚动（按住连续调节） |
| 字− / 字+ | 缩小 / 放大字号 |
| 鼠标穿透 | 开启后字幕区域可穿透；顶部控制条始终可点击，可随时关闭 |
| 编辑 | 编辑提词文字（自动保存到 script.txt） |
| 录屏隐藏 | 开关：录制中本窗口是否可见（默认开=不可见） |

> 背景不透明度：右键菜单 → “背景不透明度”，可选 20% ~ 100%（默认 40%）。
> 透明度只作用于背景，文字始终清晰不透明——即使 40% 也能看清文稿，
> 同时能看到窗口后面的画面（如摄像头预览、编辑器）。

## 目录结构

```
teleprompter/
├── teleprompter.py       # 主程序（单文件）
├── run.bat               # 启动（复用 ..\headcam 的 Python 环境）
├── selftest.py           # 逻辑自测
├── script.txt            # 文稿（自动生成/自动保存）
├── teleprompter_config.json  # 运行配置（自动生成）
└── demo/screenshot.png   # 效果图
```

## 技术说明

- GUI：PySide6 (Qt6) 无边框悬浮窗，不抢焦点（`WA_ShowWithoutActivating`）。
- 录屏隐藏：`SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE=0x11)`，
  切换时用 `GetWindowDisplayAffinity` 回读确认；窗口置顶切换后会自动重新应用。
- 滚动：QTimer ~30fps 驱动滚动条增量推进（速度单位 px/s），到位自动暂停。

## License

MIT
