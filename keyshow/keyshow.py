#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按键显示工具 (KeyShow)
=======================
在屏幕下方实时显示按下的按键（组合键、功能键、方向键等）：

  * 组合键显示：Ctrl + C、Alt + F4、Win + D、Ctrl + Shift + Esc 等，按下立刻显示
  * 特殊键单独按下也显示：Ctrl、Alt、Shift、Win、F1~F12、方向键、Enter、Tab 等
  * 【过滤普通打字】字母/数字/标点/空格单独按下时不显示（避免暴露打字内容）
  * 显示 3 秒后自动淡出；有新按键直接覆盖旧显示
  * 全局监听（Windows 低级键盘钩子），不需要焦点、不抢输入、不拦截按键

用法:
    python keyshow.py          # 启动
    python keyshow.py --demo   # 演示模式（自动模拟组合键，无真实按键也能看效果）
    python keyshow.py --quit   # 退出已运行的实例（仅演示模式需要？见下）

退出方式：
  * 系统托盘图标 → 右键 → 退出
  * 或按 Ctrl + Alt + Q 直接退出
"""
import ctypes
import os
import queue
import sys
import threading
from ctypes import wintypes

try:
    from PySide6.QtCore import (QEvent, QObject, QPoint, QPropertyAnimation,
                                QRectF, Qt, QTimer, Signal)
    from PySide6.QtGui import (QColor, QFont, QFontMetrics, QGuiApplication,
                               QIcon, QPainter, QPen, QPixmap)
    from PySide6.QtWidgets import (QApplication, QMenu, QSystemTrayIcon, QWidget)
except ImportError:  # pylint: disable=wrong-import-position
    QApplication = None

APP_NAME = "按键显示"
HERE = os.path.dirname(os.path.abspath(__file__))
WRITE_DIR = (os.path.dirname(sys.executable)
             if getattr(sys, "frozen", False) else HERE)
CONFIG_PATH = os.path.join(WRITE_DIR, "keyshow_config.json")

# --------------------------------------------------------------------------
# 按键名映射
# --------------------------------------------------------------------------
# 注意：Windows 会把修饰键上报为左右变体（如左Ctrl=0xA2、右Ctrl=0xA3），都要识别；
# 0xFC 是 Ctrl+Alt 组合（AltGr）时 Windows 对 Alt 的特殊上报键码，也必须识别
MOD_KEYS = {
    0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x5B: "Win", 0x5C: "Win",
    0xA0: "Shift", 0xA1: "Shift",           # 左/右 Shift
    0xA2: "Ctrl", 0xA3: "Ctrl",             # 左/右 Ctrl
    0xA4: "Alt", 0xA5: "Alt",               # 左/右 Alt
    0xFC: "Alt",                            # Ctrl+Alt(AltGr) 时 Alt 的上报键码
}
# 显示顺序：Ctrl → Shift → Alt → Win（含左右变体）
MOD_ORDER = (0x11, 0xA2, 0xA3, 0x10, 0xA0, 0xA1,
             0x12, 0xA4, 0xA5, 0xFC, 0x5B, 0x5C)

SPECIAL_KEYS = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x1B: "Esc",
    0x2C: "PrtSc", 0x2D: "Insert", 0x2E: "Delete",
    0x24: "Home", 0x23: "End", 0x21: "PgUp", 0x22: "PgDn",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓",
    0x14: "Caps", 0x90: "NumLock", 0x91: "ScrollLock", 0x13: "Pause",
    0x5D: "Menu",
}
for _i in range(1, 25):                       # F1 ~ F24
    SPECIAL_KEYS[0x6F + _i] = f"F{_i}"

OEM_CHARS = {
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
    0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'", 0xE2: "\\",
}


def key_name(vk):
    """vkCode → 显示名。无法显示的普通键返回 None。"""
    if vk in MOD_KEYS:
        return MOD_KEYS[vk]
    if vk == 0x20:                       # 空格：仅在组合键时显示
        return "Space"
    if vk in SPECIAL_KEYS:
        return SPECIAL_KEYS[vk]
    if 0x30 <= vk <= 0x39:               # 0-9
        return chr(vk - 0x30 + ord("0"))
    if 0x41 <= vk <= 0x5A:               # A-Z
        return chr(vk - 0x41 + ord("A"))
    if 0x60 <= vk <= 0x69:               # 数字小键盘
        return chr(vk - 0x60 + ord("0"))
    if vk in OEM_CHARS:
        return OEM_CHARS[vk]
    return None


def is_special(vk):
    """无修饰键时也要显示的“特殊键”（打字键不在此列）。"""
    if vk in MOD_KEYS:
        return True
    if vk in SPECIAL_KEYS:
        return True
    return False


# --------------------------------------------------------------------------
# 全局键盘钩子（低级钩子，无需管理员权限）
# --------------------------------------------------------------------------
WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
LLKHF_UP = 0x80
LLKHF_EXTENDED = 0x01
LLKHF_ALTDOWN = 0x20
LLKHF_LOWER_IL_INJECTED = 0x02   # 低完整性级别注入
LLKHF_INJECTED = 0x10            # SendInput/keybd_event 等软件注入

# 修饰键扫描码（物理键层面识别，免疫 vkCode 差异——例如 Ctrl+左Alt 时
# Windows 会把 Alt 上报成奇怪的键码，但扫描码始终是 0x38）
SCAN_MODS = {
    0x38: "Alt",
    0x1D: "Ctrl",
    0x2A: "Shift", 0x36: "Shift",
    0x5B: "Win", 0x5C: "Win",
}


def mod_from_scan(scan, extended):
    """扫描码 → 修饰键名（右 Alt/Win 等带扩展标志，左键不带）。"""
    name = SCAN_MODS.get(scan)
    if name == "Alt" and extended:
        return "Alt"
    return name


# 修饰键统一用基础键码（避免左右变体/0xFC 等造成集合重复，
# 也让“修饰键数量增长”的检测可靠）
BASE_VK = {"Ctrl": 0x11, "Shift": 0x10, "Alt": 0x12, "Win": 0x5B}


def resolve_mod_vk(vk, scan, extended):
    """把事件解析为修饰键的基础键码；不是修饰键返回 None。
    识别顺序：虚拟键码 → 事件扫描码 → vk 反查扫描码（布局无关）→ 无。"""
    n = key_name(vk)
    if n in BASE_VK:
        return BASE_VK[n]
    m = mod_from_scan(scan, extended)
    if m:
        return BASE_VK[m]
    try:
        sc = _user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
        if sc:
            m2 = SCAN_MODS.get(sc)
            if m2:
                return BASE_VK[m2]
    except Exception:  # noqa: BLE001
        pass
    return None


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p)]


HOOKPROC = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_int,
                            wintypes.WPARAM, wintypes.LPARAM)

_user32 = ctypes.WinDLL("user32", use_last_error=True)

# 显式声明参数/返回类型，避免 64 位指针被截断
_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC,
                                      ctypes.c_void_p, wintypes.DWORD]
_user32.SetWindowsHookExW.restype = ctypes.c_void_p
_user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                   wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype = ctypes.c_long
_user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
_user32.UnhookWindowsHookEx.restype = ctypes.c_int
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
_user32.PostThreadMessageW.restype = ctypes.c_int
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
_user32.MapVirtualKeyW.restype = ctypes.c_uint

MAPVK_VK_TO_VSC = 0

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                   wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = ctypes.c_void_p
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL

_ASYNC_DOWN = 0x8000
_ERROR_ALREADY_EXISTS = 183
_SINGLETON_MUTEX = "Local\\KeyShow_Singleton_v1"


def _acquire_singleton():
    """获取单实例互斥锁。返回 (handle, 是否首次获取)。
    已有一个按键显示实例在运行时返回 (None, False)，避免重复启动。"""
    h = _kernel32.CreateMutexW(None, False, _SINGLETON_MUTEX)
    if h and _kernel32.GetLastError() != _ERROR_ALREADY_EXISTS:
        return h, True
    if h:
        _kernel32.CloseHandle(h)
    return None, False


class KeyboardHook:
    """低级键盘钩子：把 (vkCode, is_down, injected) 放入队列。
    injected=True 表示该按键由软件注入（如输入法自动粘贴 Ctrl+V），
    供上层过滤——不是用户真实按下的键。"""

    def __init__(self, q=None):
        self.queue = q if q is not None else queue.Queue()
        self._proc = HOOKPROC(self._callback)
        self._hhook = None
        self._tid = None
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        if self._tid is not None:
            _user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None

    def _run(self):
        self._tid = threading.get_ident()
        # 低级键盘钩子：hMod 传 NULL 即可（本进程内回调，跨平台兼容性最好）
        self._hhook = _user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._proc, None, 0)
        msg = wintypes.MSG()
        while True:
            r = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r == 0:
                break
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))
        if self._hhook:
            _user32.UnhookWindowsHookEx(self._hhook)
            self._hhook = None

    def _callback(self, nCode, wParam, lParam):
        if nCode == HC_ACTION:
            kbd = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            is_up = bool(kbd.flags & LLKHF_UP) or wParam in (WM_KEYUP, WM_SYSKEYUP)
            injected = bool(kbd.flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED))
            try:
                self.queue.put((int(kbd.vkCode), not is_up, injected,
                                int(kbd.scanCode),
                                bool(kbd.flags & LLKHF_EXTENDED),
                                bool(kbd.flags & LLKHF_ALTDOWN)))
            except Exception:  # noqa: BLE001
                pass
        return _user32.CallNextHookEx(None, nCode, wParam, lParam)


# --------------------------------------------------------------------------
# 显示浮层（屏幕下方，键帽样式）
# --------------------------------------------------------------------------
class KeyOverlay(QWidget):
    """按键显示浮层：半透明圆角底 + 键帽。

    位置：
      * 默认屏幕底部中央；首次显示时定位一次
      * 解锁后可拖动到任意位置，位置自动记忆；锁定时固定不动（点击穿透）
    """
    moved = Signal()          # 拖动结束（位置变化）后发出
    menu_requested = Signal(object)   # 右键请求设置菜单（全局坐标）

    def __init__(self):
        super().__init__()
        flags = (Qt.WindowType.FramelessWindowHint
                 | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("KeyShowOverlay")
        self.setFont(QFont("Microsoft YaHei", 15, QFont.Weight.Bold))
        self._keys = []
        self._anim = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._hold_ms = 3000
        self._locked = True
        self._pos_set = False     # 是否已确定过位置（首次定位/恢复位置后）
        self._drag = None
        self.hide()

    def set_hold_ms(self, ms):
        self._hold_ms = max(1000, int(ms))
        if self._timer.isActive():
            self._timer.start(self._hold_ms)

    def hold_ms(self):
        return self._hold_ms

    # ---------------- 锁定 / 移动 ----------------
    def set_locked(self, locked):
        """锁定：固定位置且点击穿透；解锁：可拖动到任意位置。"""
        self._locked = bool(locked)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                          self._locked)
        if self._locked:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor)

    def is_locked(self):
        return self._locked

    def mousePressEvent(self, event):  # noqa: N802
        if not self._locked and event.button() == Qt.MouseButton.LeftButton:
            self._drag = (event.globalPosition().toPoint()
                          - self.frameGeometry().topLeft())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if (not self._locked and self._drag is not None
                and (event.buttons() & Qt.MouseButton.LeftButton)):
            self.move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._drag is not None:
            self._drag = None
            self._pos_set = True
            self.moved.emit()
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        # 未锁定时右键显示框可直接打开设置菜单（锁定时为点击穿透，用托盘）
        if not self._locked:
            self.menu_requested.emit(event.globalPos())
            event.accept()

    def show_keys(self, keys):
        """显示一组按键（键帽序列），到时后淡出；重复调用直接覆盖。"""
        self._keys = list(keys)
        self._resize_to_content()
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        self._timer.start(self._hold_ms)

    def _resize_to_content(self):
        fm = QFontMetrics(self.font())
        cap_h = fm.height() + 14
        # 绘制从 x=6 开始；两个键帽之间是前一键帽后的 6px，
        # 再加 “+” 两侧各 4px。最后额外留 6px，使左右背景边缘对称。
        cap_widths = [fm.horizontalAdvance(k) + 22 for k in self._keys]
        between_w = fm.horizontalAdvance("+") + 14
        total = 12 + sum(cap_widths)
        if len(cap_widths) > 1:
            total += (len(cap_widths) - 1) * between_w
        self.setFixedSize(max(60, total), cap_h + 12)
        if not self._pos_set:
            # 仅在首次（或未恢复过位置）时定位到屏幕底部中央；
            # 用户拖动过后保持自定义位置
            geo = QGuiApplication.primaryScreen().availableGeometry()
            self.move(geo.center().x() - self.width() // 2,
                      geo.bottom() - self.height() - 24)
            self._pos_set = True

    def _fade_out(self):
        if self._anim is not None:
            return
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(250)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.hide)
        self._anim.start()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 15, 17, 165))
        painter.drawRoundedRect(self.rect(), 10, 10)
        fm = QFontMetrics(self.font())
        cap_h = self.height() - 12
        x = 6
        for i, k in enumerate(self._keys):
            if i > 0:
                # 组合键之间画 “+”
                pw = fm.horizontalAdvance("+")
                x += 4
                painter.setPen(QColor(205, 205, 210, 235))
                painter.drawText(QRectF(x, 6, pw, cap_h),
                                 Qt.AlignmentFlag.AlignCenter, "+")
                x += pw + 4
            w = fm.horizontalAdvance(k) + 22
            painter.setPen(QPen(QColor(150, 150, 155, 220), 1))
            painter.setBrush(QColor(238, 238, 240, 235))
            painter.drawRoundedRect(QRectF(x, 6, w, cap_h), 6, 6)
            painter.setPen(QColor(35, 35, 40))
            painter.drawText(QRectF(x, 6, w, cap_h),
                             Qt.AlignmentFlag.AlignCenter, k)
            x += w + 6
        painter.end()


# --------------------------------------------------------------------------
# 管理器（钩子 → 过滤 → 浮层，含托盘）
# --------------------------------------------------------------------------
class KeyShowManager(QObject):
    quit_requested = Signal()

    def __init__(self, demo=False, parent=None, show_tray=True):
        super().__init__(parent)
        # 单实例：已有按键显示在运行时不重复启动
        self._mutex, self._ok = _acquire_singleton()
        if not self._ok:
            self.overlay = None
            self.tray = None
            self._demo = demo
            return
        self._demo = demo
        self._show_tray = bool(show_tray)
        self._enabled = True
        self._sync_async = True      # 以 GetAsyncKeyState 真实键态同步修饰键（测试可关闭）
        self._mods = set()
        self._last_key = None
        self._combo = False
        self._cfg = self._load_config()
        self.overlay = KeyOverlay()
        # 恢复上次位置与锁定状态
        if self._cfg.get("x") is not None and self._cfg.get("y") is not None:
            self.overlay.move(int(self._cfg["x"]), int(self._cfg["y"]))
            self.overlay._pos_set = True
        self.overlay.set_locked(bool(self._cfg.get("locked", True)))
        self.overlay.set_hold_ms(int(self._cfg.get("hold_ms", 3000)))
        self.overlay.moved.connect(self._save_config)
        self.overlay.menu_requested.connect(self._show_overlay_menu)
        self.tray = None
        self.act_toggle = None
        self.act_lock = None
        if self._show_tray:
            self._build_tray()
        if demo:
            self._demo_i = 0
            self._demo_timer = QTimer(self)
            self._demo_timer.setInterval(1600)
            self._demo_timer.timeout.connect(self._demo_tick)
            self._demo_timer.start()
            self._demo_tick()
        else:
            self._queue = queue.Queue()
            self._hook = KeyboardHook(self._queue)
            self._hook.start()
            self._poll = QTimer(self)
            self._poll.setInterval(20)
            self._poll.timeout.connect(self._poll_queue)
            self._poll.start()
        # （不再弹出启动托盘气泡，避免每次启动都打扰）

    # ---------------- 配置（位置/锁定/时长） ----------------
    @staticmethod
    def _load_config():
        cfg = {"x": None, "y": None, "locked": True, "hold_ms": 3000}
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                import json
                saved = json.load(f)
            if isinstance(saved, dict):
                cfg.update({k: v for k, v in saved.items() if k in cfg})
        except Exception:  # noqa: BLE001
            pass
        return cfg

    def _save_config(self):
        pos = self.overlay.pos()
        self._cfg["x"] = int(pos.x())
        self._cfg["y"] = int(pos.y())
        self._cfg["locked"] = self.overlay.is_locked()
        self._cfg["hold_ms"] = self.overlay.hold_ms()
        try:
            import json
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self._cfg, f, ensure_ascii=False, indent=2)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 显示框右键菜单 ----------------
    def _show_overlay_menu(self, gpos):
        menu = QMenu()
        act_lock = menu.addAction("锁定位置（固定不动）")
        act_lock.setCheckable(True)
        act_lock.setChecked(self.overlay.is_locked())
        act_lock.toggled.connect(self._set_locked)
        act_toggle = menu.addAction("暂停显示" if self._enabled else "恢复显示")
        act_toggle.triggered.connect(self.toggle_enabled)
        hold_menu = menu.addMenu(f"显示时长（当前 {int(self.overlay.hold_ms() / 1000)} 秒）")
        for ms in (2000, 3000, 5000, 10000):
            act = hold_menu.addAction(f"{ms // 1000} 秒")
            act.setCheckable(True)
            act.setChecked(self.overlay.hold_ms() == ms)
            act.triggered.connect(lambda _=False, m=ms: self._set_hold_ms(m))
        menu.addSeparator()
        act_quit = menu.addAction("退出")
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.exec(gpos)

    def _set_hold_ms(self, ms):
        self.overlay.set_hold_ms(ms)
        self._save_config()

    # ---------------- 托盘 ----------------
    def _build_tray(self):
        icon = self._make_icon()
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("按键显示工具（右键菜单）")
        menu = QMenu()
        self.act_toggle = menu.addAction("暂停显示")
        self.act_toggle.triggered.connect(self.toggle_enabled)
        self.act_lock = menu.addAction("锁定位置")
        self.act_lock.setCheckable(True)
        self.act_lock.setChecked(self.overlay.is_locked())
        self.act_lock.toggled.connect(self._set_locked)
        hold_menu = menu.addMenu("显示时长")
        for ms in (2000, 3000, 5000, 10000):
            act = hold_menu.addAction(f"{ms // 1000} 秒")
            act.setCheckable(True)
            act.setChecked(self.overlay.hold_ms() == ms)
            act.triggered.connect(lambda _=False, m=ms: self._set_hold_ms(m))
        menu.addSeparator()
        act_quit = menu.addAction("退出")
        act_quit.triggered.connect(self.quit_requested.emit)
        self.tray.setContextMenu(menu)
        self.tray.show()

    def _set_locked(self, locked):
        self.overlay.set_locked(locked)
        self._save_config()

    @staticmethod
    def _make_icon():
        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(56, 116, 214))
        p.drawRoundedRect(2, 2, 28, 28, 7, 7)
        p.setPen(QColor(255, 255, 255))
        f = QFont("Microsoft YaHei", 15, QFont.Weight.Bold)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "K")
        p.end()
        return QIcon(pm)

    def toggle_enabled(self):
        self._enabled = not self._enabled
        if self.act_toggle is not None:
            self.act_toggle.setText("恢复显示" if not self._enabled else "暂停显示")
        if not self._enabled:
            self._mods.clear()
            self._last_key = None
            self._combo = False
            self.overlay.hide()
        return self._enabled

    # ---------------- 事件处理 ----------------
    def _poll_queue(self):
        # 周期同步真实按键状态（AsyncKeyState）：即使钩子事件的键码/扫描码
        # 都无法识别 Alt，只要系统键态里有 Alt 就能显示出来
        if self._sync_async:
            self._sync_mods_from_async()
        try:
            while True:
                vk, down, injected, scan, ext, altdown = self._queue.get_nowait()
                self._on_key(vk, down, injected, scan, ext, altdown)
        except queue.Empty:
            pass

    def _sync_mods_from_async(self):
        """以真实按键状态补充修饰键（只增不删）：
        Ctrl+Alt 时 Windows 的键态里没有 Alt，若用键态“同步删除”会把
        刚识别的 Alt 抹掉，导致组合键间歇性丢失。删除只依赖松开事件。"""
        grown = self._mods_from_async() - self._mods
        if grown:
            self._mods |= grown
            self._last_key = None      # 检测到新修饰键 → 新组合开始
            self._combo = False
            self._update_display()

    def _mods_from_async(self):
        """用 GetAsyncKeyState 读取真实按键状态（物理键为准，免疫左右键/AltGr
        等键码差异——例如 Ctrl 按住时左 Alt 会被 Windows 上报成 0xFC）。"""
        m = set()
        if (_user32.GetAsyncKeyState(0x11) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA2) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA3) & _ASYNC_DOWN):
            m.add(0x11)
        if (_user32.GetAsyncKeyState(0x10) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA0) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA1) & _ASYNC_DOWN):
            m.add(0x10)
        if (_user32.GetAsyncKeyState(0x12) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA4) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xA5) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0xFC) & _ASYNC_DOWN):
            m.add(0x12)
        if (_user32.GetAsyncKeyState(0x5B) & _ASYNC_DOWN
                or _user32.GetAsyncKeyState(0x5C) & _ASYNC_DOWN):
            m.add(0x5B)
        return m

    def _on_key(self, vk, down, injected=False, scan=0, extended=False,
                altdown=False):
        if not self._enabled:
            return
        if self._sync_async:
            self._sync_mods_from_async()
        # 先解析修饰键，再决定是否过滤注入事件。部分笔记本键盘/热键驱动
        # 会把特定的物理组合（已发现左 Ctrl + 左 Alt）重写成带
        # LLKHF_INJECTED 标志的 Alt 事件。过去在这里无条件 return，导致后面的
        # 键码、扫描码和 ALTDOWN 三层识别全部失效。
        mod_vk = resolve_mod_vk(vk, scan, extended)
        if injected:
            # 普通注入键仍全部过滤（例如输入法自动 Ctrl+V 的 V）。注入的
            # 修饰键仅在已有另一个物理/已确认修饰键时接纳，这既兼容 OEM
            # 键盘驱动，又不会让常见的自动粘贴凭空显示一个 Ctrl。
            if mod_vk is None or (down and not self._mods):
                return
        # 物理状态层：只要 Alt 物理上按着，其后事件都带 ALTDOWN 标志
        alt_added = False
        if altdown and 0x12 not in self._mods:
            self._mods.add(0x12)
            self._last_key = None
            self._combo = False
            self._update_display()
            alt_added = True
        # 修饰键识别：键码 → 扫描码 → vk 反查扫描码，统一为基础键码
        # Ctrl+Alt+Q 退出（按名称匹配）
        if (down and vk == ord("Q")
                and {key_name(m) for m in self._mods} == {"Ctrl", "Alt"}):
            self.quit_requested.emit()
        if mod_vk is not None:
            if down:
                self._mods.add(mod_vk)
                self._last_key = None      # 新组合开始，清掉旧主键
                self._combo = False
                self._update_display()
            else:
                self._mods.discard(mod_vk)
                # 松开修饰键不刷新显示：组合键保持到超时，不缩成单个键
            return
        if not down:
            return
        name = key_name(vk)
        if name is None:
            # 未识别按键：若正按着修饰键，也按组合键显示（兜底，不静默丢弃）。
            # 但若 Alt 正是由本事件的 ALTDOWN 标志刚识别出来的，则本事件
            # 很可能就是 Alt 本身，不额外显示 “?”
            if self._mods and not alt_added:
                name = "?"
            else:
                return                     # 普通未知键：过滤
        if self._mods:
            self._last_key = name          # 组合键：修饰键 + 该键
            self._combo = True
        else:
            if not is_special(vk):
                return                     # 普通打字键：过滤，不显示
            self._last_key = name          # 特殊键单独按下也显示
            self._combo = False
        self._update_display()

    def _update_display(self):
        parts = []
        for m in MOD_ORDER:
            if m in self._mods:
                n = key_name(m)
                if n and n not in parts:
                    parts.append(n)
        if self._last_key and (self._mods or not self._combo):
            parts.append(self._last_key)
        if parts:
            self.overlay.show_keys(parts)

    def _demo_tick(self):
        steps = [
            ({"Ctrl"}, None),
            ({"Ctrl"}, "C"),
            (set(), "F5"),
            ({"Alt"}, "Tab"),
            ({"Win"}, "D"),
            ({"Ctrl", "Shift"}, "Esc"),
        ]
        mods, key = steps[self._demo_i % len(steps)]
        self._demo_i += 1
        self._mods = set(mods)
        self._last_key = key
        self._combo = key is not None
        self._update_display()

    def shutdown(self):
        if not self._ok:
            return
        if not self._demo:
            self._poll.stop()
            self._hook.stop()
        self.overlay.hide()
        self._save_config()
        # 释放单实例互斥锁
        if self._mutex:
            try:
                _kernel32.CloseHandle(self._mutex)
            except Exception:  # noqa: BLE001
                pass
            self._mutex = None


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def main():
    demo = "--demo" in sys.argv[1:]
    if QApplication is None:
        print("缺少依赖 PySide6。请先运行 headcam\\install.bat。")
        sys.exit(1)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)   # 常驻托盘
    mgr = KeyShowManager(demo=demo)
    if not mgr._ok:
        print("[按键显示] 已有实例在运行，本次不重复启动。")
        sys.exit(0)
    mgr.quit_requested.connect(app.quit)
    app.aboutToQuit.connect(mgr.shutdown)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
