#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
直播工具箱 —— 合并启动器
=========================
同时启动多个工具，各自独立开关：
  * 圆形头部摄像头（HeadCam）：headcam\\headcam.py
  * 口播提词器（TelePrompter）：teleprompter\\teleprompter.py
  * 按键显示（KeyShow）：keyshow\\keyshow.py

各组件互不干扰：
  * 右键各自菜单可“关闭本窗口”（只关自己，其它继续用）
  * 菜单里可随时“打开/关闭”其它组件
  * “退出全部”才完全退出程序

用法:
    python launcher.py             # 同时打开摄像头 + 提词器 + 按键显示
    python launcher.py --developer-demo  # 仅源码调试：模拟摄像头/按键
    python launcher.py --camera 1  # 指定摄像头编号
    python launcher.py --reset     # 重置配置
    python launcher.py --safe      # 兼容模式：关闭高 DPI 缩放/硬件渲染，
                                   # 并生成 运行环境.txt（排查花屏用）
    python launcher.py --no-cam --no-keyshow  # 只开部分组件（排查用）
"""
import os
import sys
import ctypes
import datetime
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(HERE, "assets")
WRITE_DIR = (os.path.dirname(sys.executable)
             if getattr(sys, "frozen", False) else HERE)
LOG_PATH = os.path.join(WRITE_DIR, "launcher_error.log")


def _report_exception(exc_type, exc, tb):
    """记录 pythonw 看不到的异常，并给用户一个可见提示。"""
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}]\n")
            traceback.print_exception(exc_type, exc, tb, file=f)
    except Exception:  # noqa: BLE001
        pass
    try:
        ctypes.windll.user32.MessageBoxW(
            None,
            f"直播工具箱启动或运行失败：\n{exc}\n\n详细信息：{LOG_PATH}",
            "直播工具箱错误", 0x10)
    except Exception:  # noqa: BLE001
        pass


sys.excepthook = _report_exception

sys.path.insert(0, HERE)          # 使 headcam / teleprompter 可作为包导入

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QFont, QPixmap  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QMenu, QPushButton, QStyle, QSystemTrayIcon,
                               QVBoxLayout)  # noqa: E402

import headcam.headcam as cam_mod        # noqa: E402
import teleprompter.teleprompter as tp_mod  # noqa: E402
import keyshow.keyshow as ks_mod         # noqa: E402


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_wchar_p]
_kernel32.CreateMutexW.restype = ctypes.c_void_p
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = ctypes.c_int
_ERROR_ALREADY_EXISTS = 183
_LAUNCHER_MUTEX = "Local\\Shexiangtou_LiveToolbox_Singleton_v1"


def _acquire_singleton():
    """返回启动器互斥锁；已有实例时返回 None。"""
    handle = _kernel32.CreateMutexW(None, False, _LAUNCHER_MUTEX)
    if handle and ctypes.get_last_error() != _ERROR_ALREADY_EXISTS:
        return handle
    if handle:
        _kernel32.CloseHandle(handle)
    return None


class AboutDialog(QDialog):
    """作者介绍与联系二维码；Qt.Tool 避免产生第二个任务栏图标。"""

    AUTHOR_INTRO = "我是躬行者，全网统一昵称科学老师学AI，AI赋能教育领航探索者"

    def __init__(self):
        super().__init__()
        self.setWindowTitle("关于作者")
        self.setWindowFlags(self.windowFlags()
                            | Qt.WindowType.Tool
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(520, 440)
        self.setStyleSheet("""
            QDialog { background: #f5f5f7; color: #202124; }
            QLabel#qrCard {
                background: white;
                border: 1px solid #dedee3;
                border-radius: 12px;
                padding: 10px;
            }
            QPushButton {
                background: #386fd6; color: white; border: none;
                border-radius: 7px; padding: 7px 24px;
            }
            QPushButton:hover { background: #2d5fbd; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(10)

        title = QLabel("关于作者")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont("Microsoft YaHei", 20, QFont.Weight.Bold))
        root.addWidget(title)

        intro = QLabel(self.AUTHOR_INTRO)
        intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        intro.setWordWrap(True)
        intro.setFont(QFont("Microsoft YaHei", 11))
        root.addWidget(intro)

        qr_row = QHBoxLayout()
        qr_row.setSpacing(24)
        qr_row.addLayout(self._qr_block(
            os.path.join(ASSETS_DIR, "author_wechat.png"), "微信"))
        qr_row.addLayout(self._qr_block(
            os.path.join(ASSETS_DIR, "official_account.jpg"), "微信公众号"))
        root.addLayout(qr_row)

        hint = QLabel("使用微信扫一扫，欢迎交流与关注")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setStyleSheet("color: #6d6d73;")
        root.addWidget(hint)

        close_btn = QPushButton("关闭")
        close_btn.setFixedWidth(96)
        close_btn.clicked.connect(self.close)
        root.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    @staticmethod
    def _qr_block(path, caption):
        block = QVBoxLayout()
        block.setSpacing(6)
        image = QLabel()
        image.setObjectName("qrCard")
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image.setFixedSize(204, 204)
        pixmap = QPixmap(path)
        if pixmap.isNull():
            image.setText("二维码资源缺失")
        else:
            image.setPixmap(pixmap.scaled(
                180, 180, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        label = QLabel(caption)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFont(QFont("Microsoft YaHei", 11, QFont.Weight.Bold))
        block.addWidget(image)
        block.addWidget(label)
        return block


class ToolController:
    """统一管理三个工具和常驻主托盘。"""

    def __init__(self, demo=False, camera_index=None):
        self.demo = bool(demo)
        self.camera_index = camera_index
        self.cam = None
        self.tp = None
        self.keyshow = None
        self._about_dialog = None
        self._quitting = False
        self._build_tray()

    # ---------------- 工具箱主托盘 ----------------
    def _build_tray(self):
        icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon)
        self.tray.setToolTip("直播工具箱")
        menu = QMenu()
        self.act_cam = QAction("圆形摄像头", menu)
        self.act_cam.setCheckable(True)
        self.act_cam.triggered.connect(self.toggle_cam)
        menu.addAction(self.act_cam)
        self.act_tp = QAction("口播提词器", menu)
        self.act_tp.setCheckable(True)
        self.act_tp.triggered.connect(self.toggle_tp)
        menu.addAction(self.act_tp)
        self.act_keyshow = QAction("按键显示", menu)
        self.act_keyshow.setCheckable(True)
        self.act_keyshow.triggered.connect(self.toggle_keyshow)
        menu.addAction(self.act_keyshow)

        self.tp_menu = menu.addMenu("提词器设置")
        self.act_tp_through = QAction("鼠标穿透", self.tp_menu)
        self.act_tp_through.setCheckable(True)
        self.act_tp_through.triggered.connect(self._set_tp_click_through)
        self.tp_menu.addAction(self.act_tp_through)

        self.keyshow_menu = menu.addMenu("按键显示设置")
        self.act_keyshow_paused = QAction("暂停显示", self.keyshow_menu)
        self.act_keyshow_paused.setCheckable(True)
        self.act_keyshow_paused.triggered.connect(self._set_keyshow_paused)
        self.keyshow_menu.addAction(self.act_keyshow_paused)
        act_keyshow_reset = QAction("重置按键状态", self.keyshow_menu)
        act_keyshow_reset.triggered.connect(self._reset_keyshow_mods)
        self.keyshow_menu.addAction(act_keyshow_reset)
        self.act_keyshow_locked = QAction("锁定显示位置", self.keyshow_menu)
        self.act_keyshow_locked.setCheckable(True)
        self.act_keyshow_locked.triggered.connect(self._set_keyshow_locked)
        self.keyshow_menu.addAction(self.act_keyshow_locked)
        hold_menu = self.keyshow_menu.addMenu("显示时长")
        self._hold_actions = []
        for ms in (2000, 3000, 5000, 10000):
            action = QAction(f"{ms // 1000} 秒", hold_menu)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, value=ms: self._set_keyshow_hold_ms(value))
            hold_menu.addAction(action)
            self._hold_actions.append((ms, action))
        menu.addSeparator()
        act_about = QAction("关于作者…", menu)
        act_about.triggered.connect(self.show_about)
        menu.addAction(act_about)
        act_quit = QAction("退出全部", menu)
        act_quit.triggered.connect(self.quit_all)
        menu.addAction(act_quit)
        menu.aboutToShow.connect(self._sync_tray_actions)
        self.tray.setContextMenu(menu)
        self.tray.show()
        # 保留菜单对象的 Python 引用，避免被提前回收。
        self._tray_menu = menu

    def show_about(self, _checked=False):
        if self._about_dialog is None:
            self._about_dialog = AboutDialog()
        self._about_dialog.show()
        self._about_dialog.raise_()
        self._about_dialog.activateWindow()

    def _sync_tray_actions(self):
        self.act_cam.setChecked(self.cam is not None and self.cam.isVisible())
        self.act_tp.setChecked(self.tp is not None and self.tp.isVisible())
        self.act_keyshow.setChecked(self.keyshow is not None)
        tp_available = self.tp is not None and self.tp.isVisible()
        self.tp_menu.setEnabled(tp_available)
        if tp_available:
            self.act_tp_through.setChecked(self.tp._click_through)
        available = self.keyshow is not None
        self.keyshow_menu.setEnabled(available)
        if available:
            self.act_keyshow_paused.setChecked(not self.keyshow._enabled)
            self.act_keyshow_locked.setChecked(self.keyshow.overlay.is_locked())
            hold_ms = self.keyshow.overlay.hold_ms()
            for ms, action in self._hold_actions:
                action.setChecked(ms == hold_ms)

    # ---------------- 摄像头窗口 ----------------
    def open_cam(self):
        if self.cam is not None and self.cam.isVisible():
            return
        cfg = cam_mod.load_config()
        if self.camera_index is not None:
            cfg["camera_index"] = self.camera_index
        self.cam = cam_mod.CircleWindow(cfg, demo=self.demo)
        self.cam.tools = self
        self._sync_tray_actions()

    def close_cam(self):
        if self.cam is not None:
            self.cam.close()
        self._sync_tray_actions()

    def toggle_cam(self, _checked=False):
        if self.cam is not None and self.cam.isVisible():
            self.cam.close()
        else:
            self.open_cam()
        self._sync_tray_actions()

    # ---------------- 提词器窗口 ----------------
    def open_tp(self):
        if self.tp is not None and self.tp.isVisible():
            return
        self.tp = tp_mod.TeleprompterWindow(tp_mod.load_config())
        self.tp.tools = self
        self._sync_tray_actions()

    def close_tp(self):
        if self.tp is not None:
            self.tp.close()
        self._sync_tray_actions()

    def toggle_tp(self, _checked=False):
        if self.tp is not None and self.tp.isVisible():
            self.tp.close()
        else:
            self.open_tp()
        self._sync_tray_actions()

    def _set_tp_click_through(self, on):
        if self.tp is not None:
            self.tp.set_click_through(on)
        self._sync_tray_actions()

    # ---------------- 按键显示 ----------------
    def open_keyshow(self):
        if self.keyshow is not None:
            return
        # 合并模式只使用工具箱主托盘；KeyShow 单独运行时仍显示自己的 K 图标。
        m = ks_mod.KeyShowManager(demo=self.demo, show_tray=False)
        if not getattr(m, "_ok", False):
            # 已有按键显示实例在运行（如单独启动过 keyshow）→ 不重复启动
            return
        self.keyshow = m
        # 合并模式下：托盘“退出”/Ctrl+Alt+Q 只关闭按键显示，不影响其它窗口
        self.keyshow.quit_requested.connect(self.close_keyshow)
        self._sync_tray_actions()

    def close_keyshow(self):
        if self.keyshow is not None:
            self.keyshow.shutdown()
            self.keyshow = None
        self._sync_tray_actions()

    def toggle_keyshow(self, _checked=False):
        if self.keyshow is not None:
            self.close_keyshow()
        else:
            self.open_keyshow()
        self._sync_tray_actions()

    def _set_keyshow_paused(self, paused):
        if self.keyshow is not None and paused == self.keyshow._enabled:
            self.keyshow.toggle_enabled()
        self._sync_tray_actions()

    def _reset_keyshow_mods(self):
        if self.keyshow is not None:
            self.keyshow.reset_mods()
        self._sync_tray_actions()

    def _set_keyshow_locked(self, locked):
        if self.keyshow is not None:
            self.keyshow.overlay.set_locked(locked)
            self.keyshow._save_config()
        self._sync_tray_actions()

    def _set_keyshow_hold_ms(self, ms):
        if self.keyshow is not None:
            self.keyshow.overlay.set_hold_ms(ms)
            self.keyshow._save_config()
        self._sync_tray_actions()

    # ---------------- 全部退出 ----------------
    def quit_all(self, _checked=False):
        if self._quitting:
            return
        self._quitting = True
        self.close_keyshow()
        if self.cam is not None:
            self.cam.close()
        if self.tp is not None:
            self.tp.close()
        self.tray.hide()
        QApplication.instance().quit()


def _write_env_log(app):
    """把运行环境写到 EXE（或源码）同目录，便于远程排查花屏等问题。"""
    try:
        import platform
        from PySide6.QtGui import QGuiApplication
        scr = QGuiApplication.primaryScreen()
        lines = [
            f"时间: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}",
            f"Windows: {platform.system()} {platform.release()} {platform.version()}",
            f"Python: {sys.version.split()[0]} frozen={getattr(sys, 'frozen', False)}",
            f"argv: {sys.argv}",
            f"Qt 平台: {QGuiApplication.platformName()}",
            f"屏幕: {scr.geometry().width()}x{scr.geometry().height()}"
            f" 可用区: {scr.availableGeometry().width()}x{scr.availableGeometry().height()}"
            f" 逻辑: {scr.size().width()}x{scr.size().height()}"
            f" dpr={scr.devicePixelRatio()}",
            "Qt 环境变量:",
        ]
        for key in sorted(os.environ):
            if key.startswith("QT_"):
                lines.append(f"  {key}={os.environ[key]}")
        with open(os.path.join(WRITE_DIR, "运行环境.txt"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:  # noqa: BLE001
        pass


def main():
    mutex = _acquire_singleton()
    if mutex is None:
        ctypes.windll.user32.MessageBoxW(
            None, "直播工具箱已经在运行，请查看任务栏托盘。",
            "直播工具箱", 0x40)
        return 0
    args = [a for a in sys.argv[1:]]
    # 兼容模式：关闭高 DPI 缩放和硬件渲染，用于排查花屏/显示异常。
    safe = "--safe" in args
    if safe:
        os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
        os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "0")
        os.environ.setdefault("QT_SCALE_FACTOR", "1")
        os.environ.setdefault("QT_OPENGL", "software")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
    diag = safe or "--diag" in args
    no_cam = "--no-cam" in args
    no_tp = "--no-tp" in args
    no_keyshow = "--no-keyshow" in args
    # 演示序列只供源码开发调试。普通的 --demo 参数不再生效，发布版
    # 也永远不会循环显示 Ctrl/C/Tab/Win+D 等模拟按键。
    demo = ("--developer-demo" in args
            and not getattr(sys, "frozen", False))
    camera_index = None
    for i, a in enumerate(args):
        if a == "--camera" and i + 1 < len(args):
            try:
                camera_index = int(args[i + 1])
            except ValueError:
                pass
    if "--reset" in args:
        config_paths = (
            cam_mod.CONFIG_PATH,
            tp_mod.CONFIG_PATH,
            ks_mod.CONFIG_PATH,
        )
        for path in config_paths:
            if os.path.exists(path):
                os.remove(path)
        print("[直播工具箱] 配置已重置")

    app = QApplication(sys.argv)
    app.setApplicationName("直播工具箱")
    app.setQuitOnLastWindowClosed(False)
    if diag:
        _write_env_log(app)
    ctrl = ToolController(demo=demo, camera_index=camera_index)
    if not no_cam:
        ctrl.open_cam()
    if not no_tp:
        ctrl.open_tp()
    if not no_keyshow:
        ctrl.open_keyshow()
    try:
        return app.exec()
    finally:
        ctrl.quit_all()
        _kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        _report_exception(*sys.exc_info())
        sys.exit(1)
