#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
口播提词器 (TelePrompter)
=========================
Windows 录口播视频用的桌面提词器：
  * 自动滚动文稿，速度可调，播放/暂停
  * 【录屏隐藏】默认开启：本窗口对 OBS / 腾讯会议 / Teams / 系统录屏 不可见
    （SetWindowDisplayAffinity, Win10 2004+/Win11），你自己看得见，录进去看不见
  * 位置随意拖动、大小随意调整（拖右下角/边缘）、字号可调
  * 文字就地编辑 / 从 txt 加载 / 自动保存到 script.txt
  * 配置自动保存到 teleprompter_config.json

用法:
    python teleprompter.py            # 正常启动
    python teleprompter.py --reset    # 重置保存的配置
"""
import ctypes
import json
import os
import sys

try:
    from PySide6.QtCore import QEvent, Qt, QTimer, QPoint
    from PySide6.QtGui import (QAction, QColor, QFont, QGuiApplication, QPainter,
                               QCursor)
    from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog,
                                   QHBoxLayout, QLabel, QLayout, QMenu, QPlainTextEdit,
                                   QPushButton, QTextEdit, QVBoxLayout, QWidget)
except ImportError:  # pylint: disable=wrong-import-position
    QApplication = None

APP_NAME = "口播提词器"
HERE = os.path.dirname(os.path.abspath(__file__))
WRITE_DIR = (os.path.dirname(sys.executable)
             if getattr(sys, "frozen", False) else HERE)
CONFIG_PATH = os.path.join(WRITE_DIR, "teleprompter_config.json")
SCRIPT_PATH = os.path.join(WRITE_DIR, "script.txt")

# 可选组件：按键显示（与本工具同目录的 keyshow/ 文件夹）
_PARENT = os.path.dirname(HERE)
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)
try:
    import keyshow.keyshow as _keyshow_mod  # pylint: disable=wrong-import-position
except Exception:  # noqa: BLE001
    _keyshow_mod = None

# SetWindowDisplayAffinity 取值（winuser.h）
WDA_NONE = 0x0
WDA_EXCLUDEFROMCAPTURE = 0x11      # Win10 2004+：对屏幕捕获/录屏不可见
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

MIN_W, MIN_H = 320, 200
SPEED_MIN, SPEED_MAX, SPEED_STEP = 5, 240, 10
FONT_MIN, FONT_MAX, FONT_STEP = 12, 160, 4

DEFAULT_TEXT = (
    "欢迎来到我的频道！\n\n"
    "在这里粘贴你的口播文稿，\n"
    "开启自动滚动后，文字会按设定速度向上滚动。\n\n"
    "你可以：\n"
    "  · 播放/暂停：控制条上的 ▶ / ⏸ 按钮\n"
    "  · 调速：速− / 速+ 按钮\n"
    "  · 改字号：字− / 字+ 按钮\n"
    "  · 改文字：点“编辑”，或直接修改 script.txt\n"
    "  · 移动/缩放：按住窗口任意处拖动位置，拖右下角调整大小\n\n"
    "【录屏隐藏】默认开启：\n"
    "OBS / 腾讯会议 / Teams / 系统录屏 都录不到这个窗口，\n"
    "只有你自己看得见。需要录进去时，点控制条上的“录屏隐藏”关闭即可。\n"
)

DEFAULT_CONFIG = {
    "cfg_version": 2,
    "x": None, "y": None, "w": 760, "h": 460,
    "font_size": 44,
    "speed": 40,
    "playing": False,
    "exclude": True,     # 录屏隐藏
    "topmost": True,
    "opacity": 0.4,      # 背景不透明度（默认 40%，可看到窗口后面的屏幕内容；文字保持清晰）
}


# --------------------------------------------------------------------------
# 配置
# --------------------------------------------------------------------------
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            cfg.update({k: v for k, v in saved.items() if k in DEFAULT_CONFIG})
            # v1 → v2：透明度新默认 40%（旧配置里可能是 100%）
            if int(saved.get("cfg_version", 1)) < 2:
                cfg["opacity"] = 0.4
    except Exception:  # noqa: BLE001
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


def load_script():
    try:
        with open(SCRIPT_PATH, "r", encoding="utf-8") as f:
            txt = f.read()
        if txt.strip():
            return txt
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_TEXT


def save_script(text):
    try:
        with open(SCRIPT_PATH, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# 录屏隐藏（SetWindowDisplayAffinity）
# --------------------------------------------------------------------------
def set_capture_excluded(hwnd, exclude):
    """把窗口设为对屏幕录制/截图不可见（或恢复可见）。hwnd 为 int 窗口句柄。"""
    if not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        value = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
        return bool(user32.SetWindowDisplayAffinity(hwnd, value))
    except Exception:  # noqa: BLE001
        return False


def get_capture_excluded(hwnd):
    """查询窗口当前是否处于录屏隐藏状态。"""
    if not hwnd:
        return False
    try:
        affinity = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(affinity))
        return affinity.value == WDA_EXCLUDEFROMCAPTURE
    except Exception:  # noqa: BLE001
        return False


def set_mouse_passthrough(hwnd, enabled):
    """用 Windows 扩展样式切换真正的跨进程鼠标穿透。"""
    if not hwnd or sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        get_style = user32.GetWindowLongPtrW
        set_style = user32.SetWindowLongPtrW
        set_pos = user32.SetWindowPos
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_style.restype = ctypes.c_ssize_t
        set_pos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            ctypes.c_uint]
        set_pos.restype = ctypes.c_bool
        style = get_style(hwnd, GWL_EXSTYLE)
        wanted = ((style | WS_EX_TRANSPARENT) if enabled
                  else (style & ~WS_EX_TRANSPARENT))
        if wanted != style:
            ctypes.set_last_error(0)
            previous = set_style(hwnd, GWL_EXSTYLE, wanted)
            if previous == 0 and ctypes.get_last_error() != 0:
                return False
            set_pos(
                hwnd, None, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER
                | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        return get_mouse_passthrough(hwnd) == bool(enabled)
    except Exception:  # noqa: BLE001
        return False


def get_mouse_passthrough(hwnd):
    """查询窗口是否设置了 WS_EX_TRANSPARENT。"""
    if not hwnd or sys.platform != "win32":
        return False
    try:
        get_style = ctypes.windll.user32.GetWindowLongPtrW
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        return bool(get_style(hwnd, GWL_EXSTYLE) & WS_EX_TRANSPARENT)
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------
# 编辑文稿对话框
# --------------------------------------------------------------------------
class TextEditDialog(QDialog):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑提词内容")
        self.setMinimumSize(560, 360)
        lay = QVBoxLayout(self)
        self.edit = QPlainTextEdit()
        self.edit.setPlainText(text)
        self.edit.setFont(QFont("Microsoft YaHei", 12))
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_cancel = QPushButton("取消")
        btn_ok = QPushButton("保存")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        row.addWidget(btn_cancel)
        row.addWidget(btn_ok)
        lay.addLayout(row)

    @staticmethod
    def run(parent, text):
        dlg = TextEditDialog(text, parent)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return True, dlg.edit.toPlainText()
        return False, text


# --------------------------------------------------------------------------
# 主窗口
# --------------------------------------------------------------------------
class TeleprompterWindow(QWidget):
    def __init__(self, config):
        super().__init__()
        self.cfg = config
        self._playing = bool(config.get("playing", False))
        self._speed = int(config.get("speed", 40))
        self._font_size = int(config.get("font_size", 44))
        self._exclude = bool(config.get("exclude", True))
        # 穿透是临时交互状态，故意不持久化，避免下次独立启动后完全点不到窗口。
        self._click_through = False
        self._drag = None
        self._resize = None          # (mode, start_global, start_geo)
        self._mouse_grabber = None
        self._scroll_frac = 0.0
        self._keyshow = None         # 可选组件：按键显示

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.cfg.get("topmost", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # 透明背景：只有背景半透明（可看穿到后面屏幕），文字保持清晰不透明
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(APP_NAME)

        self._build_ui()
        # 深色半透明背景（不透明度可调），否则默认白色调色板会让白字看不见
        self.setObjectName("TPWindow")
        self._apply_opacity()
        # 统一鼠标交互：过滤整个窗口（含 QTextEdit 视口等子控件）的鼠标事件。
        # 否则子控件会把按下事件吃掉，边缘拖拽缩放 / 拖动窗口都会失效。
        self.installEventFilter(self)
        self.bar.installEventFilter(self)
        self.lbl_speed.installEventFilter(self)
        self.lbl_font.installEventFilter(self)
        # 开启鼠标跟踪：悬停移动事件也要能收到，才能在贴边时切换缩放光标
        self.setMouseTracking(True)
        self.text.setMouseTracking(True)
        self.bar.setMouseTracking(True)
        self.setMinimumSize(MIN_W, MIN_H)
        w = max(MIN_W, int(config.get("w", 760)))
        h = max(MIN_H, int(config.get("h", 460)))
        self.resize(w, h)
        if config.get("x") is not None and config.get("y") is not None:
            self.move(int(config["x"]), int(config["y"]))
        else:
            self._center_on_screen()

        self.text.setPlainText(load_script())
        self._apply_font()
        self._update_speed_label()
        self._update_play_button()

        self._timer = QTimer(self)
        self._timer.setInterval(33)          # ~30fps 滚动
        self._timer.timeout.connect(self._scroll_tick)

        self.show()
        self._sync_bar_geometry()
        self.bar.show()
        self.bar.raise_()
        # 显示后立即应用“录屏隐藏”（窗口句柄此时才有效）
        self._apply_affinity()
        if self._playing:
            self._timer.start()

    # ---------------- UI ----------------
    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar_flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.cfg.get("topmost", True):
            bar_flags |= Qt.WindowType.WindowStaysOnTopHint
        # 控制条是独立的原生工具窗口。这样字幕主体可以整体使用
        # WS_EX_TRANSPARENT 穿透，控制条仍能正常接收鼠标。
        bar = QWidget(self, bar_flags)
        bar.setFixedHeight(34)
        bar.setObjectName("TPBar")
        bar.setWindowTitle(f"{APP_NAME}控制条")
        bar.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.bar = bar
        blay = QHBoxLayout(bar)
        # 独立顶栏必须严格跟随字幕窗口宽度；窄窗口允许末端按钮被裁切，
        # 不能让布局的最小建议宽度把顶栏撑出字幕区域。
        blay.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        blay.setContentsMargins(6, 2, 6, 2)
        blay.setSpacing(4)

        self.btn_play = self._bar_btn("▶ 播放", "播放/暂停自动滚动")
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_top = self._bar_btn("回开头", "回到文稿开头")
        self.btn_top.clicked.connect(self.scroll_top)
        self.btn_slow = self._bar_btn("速−", "减慢滚动速度")
        self.btn_slow.setAutoRepeat(True)
        self.btn_slow.clicked.connect(lambda: self.change_speed(-SPEED_STEP))
        self.lbl_speed = QLabel("速度 40")
        self.lbl_speed.setStyleSheet("color:#ddd; padding:0 4px;")
        self.btn_fast = self._bar_btn("速+", "加快滚动速度")
        self.btn_fast.setAutoRepeat(True)
        self.btn_fast.clicked.connect(lambda: self.change_speed(SPEED_STEP))
        self.btn_fminus = self._bar_btn("字−", "减小字号")
        self.btn_fminus.setAutoRepeat(True)
        self.btn_fminus.clicked.connect(lambda: self.change_font(-FONT_STEP))
        self.lbl_font = QLabel("44")
        self.lbl_font.setStyleSheet("color:#ddd; padding:0 4px;")
        self.btn_fplus = self._bar_btn("字+", "增大字号")
        self.btn_fplus.setAutoRepeat(True)
        self.btn_fplus.clicked.connect(lambda: self.change_font(FONT_STEP))
        self.btn_through = self._bar_btn("鼠标穿透", "开启后鼠标会点击到提词器下方的窗口")
        self.btn_through.setCheckable(True)
        self.btn_through.clicked.connect(self.set_click_through)
        self.btn_edit = self._bar_btn("编辑", "编辑提词文字")
        self.btn_edit.clicked.connect(self.edit_text)
        self.btn_excl = self._bar_btn("录屏隐藏", "开关：录屏时是否隐藏本窗口")
        self.btn_excl.setCheckable(True)
        self.btn_excl.setChecked(self._exclude)
        self.btn_excl.clicked.connect(self.toggle_exclude)

        blay.addWidget(self.btn_play)
        blay.addWidget(self.btn_top)
        blay.addSpacing(6)
        blay.addWidget(self.btn_slow)
        blay.addWidget(self.lbl_speed)
        blay.addWidget(self.btn_fast)
        blay.addSpacing(6)
        blay.addWidget(self.btn_fminus)
        blay.addWidget(self.lbl_font)
        blay.addWidget(self.btn_fplus)
        blay.addWidget(self.btn_through)
        blay.addStretch(1)
        blay.addWidget(self.btn_edit)
        blay.addWidget(self.btn_excl)
        lay.addSpacing(bar.height())

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.text.setStyleSheet(
            "QTextEdit { background: transparent; border: none;"
            " color: #f5f5f5; padding: 14px 18px; }"
            "QTextEdit QAbstractScrollArea::viewport { background: transparent; }")
        # 视口对鼠标透明：普通模式下由窗口统一处理拖动、缩放和滚轮。
        self.text.viewport().setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.text, 1)

    def _apply_opacity(self):
        """按 cfg['opacity']（0.05~1.0）设置背景不透明度：只影响背景，
        文字与按钮保持不透明可读。背景在 paintEvent 中绘制。"""
        a = max(13, min(255, int(round(255 * float(self.cfg["opacity"])))))
        bar_a = min(255, a + 90)   # 控制条稍不透明一点，按钮更清楚
        self.setStyleSheet(
            f"QWidget#TPBar {{ background: rgba(20,20,22,{bar_a}); }}"
            "QPushButton { background: rgba(52,54,58,235); color:#eee;"
            " border:1px solid #3c3f44; border-radius:4px; padding:2px 8px;"
            " font-size:12px; }"
            "QPushButton:hover { background: rgba(72,76,82,240); }"
            "QPushButton:pressed { background: rgba(40,42,46,240); }"
            "QPushButton:checked { background: rgba(24,110,190,235); }"
            "QPushButton:checked:hover { background: rgba(30,125,210,240); }")
        self.update()

    def paintEvent(self, event):  # noqa: N802
        """绘制半透明深色背景（透明度见 cfg['opacity']），文字层保持不透明。"""
        painter = QPainter(self)
        a = max(13, min(255, int(round(255 * float(self.cfg["opacity"])))))
        painter.fillRect(self.rect(), QColor(20, 20, 22, a))
        painter.end()
        super().paintEvent(event)

    def _bar_btn(self, label, tip):
        b = QPushButton(label)
        b.setFixedHeight(26)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    # ---------------- 滚动 ----------------
    def toggle_play(self):
        self._playing = not self._playing
        self._update_play_button()
        if self._playing:
            self._scroll_frac = 0.0
            self._timer.start()
        else:
            self._timer.stop()

    def scroll_top(self):
        self.text.verticalScrollBar().setValue(0)

    def _scroll_tick(self):
        sb = self.text.verticalScrollBar()
        if sb.maximum() <= 0:
            return
        self._scroll_frac += self._speed / 30.0
        step = int(self._scroll_frac)
        if step:
            self._scroll_frac -= step
            sb.setValue(sb.value() + step)
        if sb.value() >= sb.maximum():
            self._playing = False
            self._timer.stop()
            self._update_play_button()

    def change_speed(self, delta):
        self._speed = max(SPEED_MIN, min(SPEED_MAX, self._speed + delta))
        self.cfg["speed"] = self._speed
        self._update_speed_label()
        save_config(self.cfg)

    def change_font(self, delta):
        self._font_size = max(FONT_MIN, min(FONT_MAX, self._font_size + delta))
        self.cfg["font_size"] = self._font_size
        self._apply_font()
        self.lbl_font.setText(str(self._font_size))
        save_config(self.cfg)

    def _apply_font(self):
        self.text.setFont(QFont("Microsoft YaHei", self._font_size))

    def _update_speed_label(self):
        self.lbl_speed.setText(f"速度 {self._speed}")

    def _update_play_button(self):
        self.btn_play.setText("⏸ 暂停" if self._playing else "▶ 播放")
        self.btn_play.setStyleSheet(
            "QPushButton { background: rgba(24,110,190,235); color:#fff;"
            " border:1px solid #2a7fd0; border-radius:4px; padding:2px 8px;"
            " font-size:12px; }"
            "QPushButton:hover { background: rgba(30,125,210,240); }"
            "QPushButton:pressed { background: rgba(18,90,160,240); }"
            "QPushButton:checked { background: rgba(24,110,190,235); }")

    # ---------------- 鼠标穿透 ----------------
    def set_click_through(self, on):
        """只让字幕区域忽略鼠标输入；顶部控制条始终可以操作。"""
        on = bool(on)
        ok = set_mouse_passthrough(int(self.winId()), on)
        # 开启失败时保持可操作状态，避免按钮显示已开启但实际没有穿透。
        self._click_through = on if ok else False
        self.btn_through.blockSignals(True)
        self.btn_through.setChecked(self._click_through)
        self.btn_through.blockSignals(False)
        self.bar.raise_()

    # ---------------- 文字 ----------------
    def edit_text(self):
        ok, txt = TextEditDialog.run(self, self.text.toPlainText())
        if ok:
            self.text.setPlainText(txt)
            save_script(txt)
            self.scroll_top()

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "打开文本文件", HERE, "文本文件 (*.txt);;所有文件 (*)")
        if path:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.text.setPlainText(f.read())
                self.scroll_top()
            except Exception as e:  # noqa: BLE001
                print(f"打开失败: {e}")

    def save_file(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存文稿", os.path.join(HERE, "script.txt"), "文本文件 (*.txt)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self.text.toPlainText())
            except Exception as e:  # noqa: BLE001
                print(f"保存失败: {e}")

    # ---------------- 录屏隐藏 ----------------
    def _apply_affinity(self):
        ok = set_capture_excluded(int(self.winId()), self._exclude)
        bar_ok = set_capture_excluded(int(self.bar.winId()), self._exclude)
        self.btn_excl.setChecked(self._exclude)
        if not (ok and bar_ok):
            self.btn_excl.setToolTip(
                "录屏隐藏不可用：需要 Windows 10 2004 及以上版本")

    def toggle_exclude(self):
        self._exclude = not self._exclude
        self.cfg["exclude"] = self._exclude
        self._apply_affinity()
        save_config(self.cfg)

    # ---------------- 窗口 ----------------
    def set_topmost(self, on):
        self.cfg["topmost"] = bool(on)
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        bar_flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.cfg["topmost"]:
            flags |= Qt.WindowType.WindowStaysOnTopHint
            bar_flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.bar.setWindowFlags(bar_flags)
        self.show()
        self._sync_bar_geometry()
        self.bar.show()
        self.bar.raise_()
        if self._click_through:
            set_mouse_passthrough(int(self.winId()), True)
        self._apply_affinity()      # 重建窗口后重新应用录屏隐藏
        save_config(self.cfg)

    def set_opacity(self, v):
        self.cfg["opacity"] = max(0.05, min(1.0, float(v)))
        self._apply_opacity()
        save_config(self.cfg)

    def _sync_bar_geometry(self):
        """让独立控制条始终贴在字幕窗口顶部。"""
        if hasattr(self, "bar"):
            self.bar.setGeometry(self.x(), self.y(), self.width(), self.bar.height())

    def moveEvent(self, event):  # noqa: N802
        self._sync_bar_geometry()
        super().moveEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        self._sync_bar_geometry()
        super().resizeEvent(event)

    def _center_on_screen(self):
        scr = QGuiApplication.primaryScreen()
        if scr:
            geo = scr.availableGeometry()
            self.move(geo.center().x() - self.width() // 2,
                      geo.center().y() - self.height() // 2)

    def _hit_test(self, pos):
        """判断位置属于哪个缩放区：四角 tl/tr/bl/br、四边 l/r/t/b，中间返回 None。"""
        r = self.rect()
        m = 8
        left = pos.x() < m
        right = pos.x() >= r.width() - m
        top = pos.y() < m
        bottom = pos.y() >= r.height() - m
        mode = ""
        if left:
            mode += "l"
        elif right:
            mode += "r"
        if top:
            mode += "t"
        elif bottom:
            mode += "b"
        return mode or None

    def _resize_cursor(self, mode):
        l, r, t, b = "l" in mode, "r" in mode, "t" in mode, "b" in mode
        if (l and t) or (r and b):
            return Qt.CursorShape.SizeFDiagCursor
        if (l and b) or (r and t):
            return Qt.CursorShape.SizeBDiagCursor
        if l or r:
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.SizeVerCursor

    def _do_resize(self, gpos):
        """按当前缩放模式与全局鼠标位置更新窗口几何。"""
        mode, sg, sgeo = self._resize
        dx = gpos.x() - sg.x()
        dy = gpos.y() - sg.y()
        x, y, w, h = sgeo.x(), sgeo.y(), sgeo.width(), sgeo.height()
        if "l" in mode:
            nw = max(MIN_W, sgeo.width() - dx)
            x = sgeo.x() + (sgeo.width() - nw)
            w = nw
        elif "r" in mode:
            w = max(MIN_W, sgeo.width() + dx)
        if "t" in mode:
            nh = max(MIN_H, sgeo.height() - dy)
            y = sgeo.y() + (sgeo.height() - nh)
            h = nh
        elif "b" in mode:
            h = max(MIN_H, sgeo.height() + dy)
        self.setGeometry(x, y, w, h)

    def eventFilter(self, obj, event):  # noqa: N802
        """窗口级统一鼠标处理（对子控件事件同样生效）：
        四边/四角拖拽缩放、空白处拖动窗口、右键菜单、滚轮翻阅。"""
        etype = event.type()
        if isinstance(obj, QPushButton):
            # 按钮自己处理点击，不参与拖动/缩放
            return super().eventFilter(obj, event)

        if etype == QEvent.Type.MouseButtonPress:
            gpos = event.globalPosition().toPoint()
            if event.button() == Qt.MouseButton.LeftButton:
                mode = self._hit_test(self.mapFromGlobal(gpos))
                if mode:
                    self._resize = (mode, gpos, self.geometry())
                else:
                    self._drag = gpos - self.frameGeometry().topLeft()
                # 抓取鼠标：拖动/缩放时即使移出窗口也能持续收到移动事件
                self._mouse_grabber = (
                    self.bar if (obj is self.bar or self.bar.isAncestorOf(obj))
                    else self)
                self._mouse_grabber.grabMouse()
                return True      # 吞掉，避免子控件（文本视口）也响应
            if event.button() == Qt.MouseButton.RightButton:
                self._show_menu(gpos)
                return True
        elif etype == QEvent.Type.MouseMove:
            gpos = event.globalPosition().toPoint()
            if self._resize:
                self._do_resize(gpos)
                return True
            if self._drag is not None and (event.buttons() & Qt.MouseButton.LeftButton):
                self.move(gpos - self._drag)
                return True
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                # 悬停：贴边/贴角时切换缩放光标，让用户知道可以拖拽
                mode = self._hit_test(self.mapFromGlobal(gpos))
                if mode:
                    cur = self._resize_cursor(mode)
                else:
                    cur = Qt.CursorShape.ArrowCursor
                self.setCursor(cur)
                self.text.viewport().setCursor(cur)
                self.bar.setCursor(cur)
        elif etype == QEvent.Type.MouseButtonRelease:
            self._drag = None
            self._resize = None
            if self._mouse_grabber is not None:
                self._mouse_grabber.releaseMouse()
                self._mouse_grabber = None
            self._persist()
            return False         # 松开事件让子控件正常处理（如按钮）
        elif etype == QEvent.Type.Wheel:
            # 文稿视口对鼠标透明，必须在窗口层直接滚动；播放状态与速度保持不变。
            sb = self.text.verticalScrollBar()
            pixel_y = event.pixelDelta().y()
            if pixel_y:
                delta = -pixel_y
            else:
                notches = event.angleDelta().y() / 120.0
                delta = int(round(-notches * max(48, self._font_size * 2)))
            if delta:
                sb.setValue(sb.value() + delta)
                self._scroll_frac = 0.0
                event.accept()
                return True
            return False
        return super().eventFilter(obj, event)

    # ---------------- 菜单 ----------------
    def _show_menu(self, gpos):
        menu = QMenu(self)

        act_play = QAction("⏸ 暂停" if self._playing else "▶ 播放", self)
        act_play.triggered.connect(self.toggle_play)
        act_top = QAction("回到开头", self)
        act_top.triggered.connect(self.scroll_top)

        speed_menu = menu.addMenu(f"滚动速度（当前 {self._speed}）")
        for v in (10, 20, 30, 40, 60, 90, 120, 180):
            act = speed_menu.addAction(str(v))
            act.triggered.connect(lambda _=False, vv=v: self.change_speed(vv - self._speed))

        font_menu = menu.addMenu(f"字号（当前 {self._font_size}）")
        for v in (24, 36, 48, 64, 80, 100):
            act = font_menu.addAction(str(v))
            act.triggered.connect(lambda _=False, vv=v: self.change_font(vv - self._font_size))

        menu.addSeparator()
        act_edit = QAction("编辑文字…", self)
        act_edit.triggered.connect(self.edit_text)
        act_open = QAction("打开文本文件…", self)
        act_open.triggered.connect(self.open_file)
        act_save = QAction("保存文稿为文件…", self)
        act_save.triggered.connect(self.save_file)
        menu.addAction(act_edit)
        menu.addAction(act_open)
        menu.addAction(act_save)

        menu.addSeparator()
        act_excl = QAction("录屏隐藏（录制中不可见）", self)
        act_excl.setCheckable(True)
        act_excl.setChecked(self._exclude)
        act_excl.toggled.connect(self.toggle_exclude)

        act_through = QAction("鼠标穿透", self)
        act_through.setCheckable(True)
        act_through.setChecked(self._click_through)
        act_through.toggled.connect(self.set_click_through)

        act_topmost = QAction("窗口置顶", self)
        act_topmost.setCheckable(True)
        act_topmost.setChecked(bool(self.cfg.get("topmost", True)))
        act_topmost.toggled.connect(self.set_topmost)

        op_menu = menu.addMenu(f"背景不透明度（当前 {int(round(self.cfg['opacity'] * 100))}%）")
        for v in (20, 30, 40, 50, 60, 70, 80, 90, 100):
            act = op_menu.addAction(f"{v}%")
            act.setCheckable(True)
            act.setChecked(abs(self.cfg["opacity"] * 100 - v) < 1)
            act.triggered.connect(lambda _=False, vv=v: self.set_opacity(vv / 100.0))

        menu.addAction(act_excl)
        menu.addAction(act_through)
        menu.addAction(act_topmost)

        tools = getattr(self, "tools", None)
        # 独立运行时的可选组件：按键显示（合并启动时由 launcher 统一管理）
        if tools is None and _keyshow_mod is not None:
            act_ks = QAction("按键显示", self)
            act_ks.setCheckable(True)
            act_ks.setChecked(self._keyshow is not None)
            act_ks.toggled.connect(self._set_keyshow)
            menu.addAction(act_ks)
            if self._keyshow is not None:
                act_kl = QAction("锁定按键显示位置", self)
                act_kl.setCheckable(True)
                act_kl.setChecked(self._keyshow.overlay.is_locked())
                act_kl.toggled.connect(self._set_keyshow_locked)
                menu.addAction(act_kl)

        if tools is not None:
            menu.addSeparator()
            act_cam = QAction("打开/关闭 圆形摄像头", self)
            act_cam.triggered.connect(tools.toggle_cam)
            menu.addAction(act_cam)
            act_ks = QAction("打开/关闭 按键显示", self)
            act_ks.triggered.connect(tools.toggle_keyshow)
            menu.addAction(act_ks)

        menu.addSeparator()
        act_close = QAction("关闭提词器窗口", self)
        act_close.triggered.connect(self.close)
        menu.addAction(act_close)
        act_quit = QAction("退出全部", self)
        act_quit.triggered.connect(
            tools.quit_all if tools is not None else QApplication.instance().quit)
        menu.addAction(act_quit)

        menu.exec(gpos)

    # ---------------- 生命周期 ----------------
    def _persist(self):
        pos = self.pos()
        self.cfg["x"] = int(pos.x())
        self.cfg["y"] = int(pos.y())
        self.cfg["w"] = self.width()
        self.cfg["h"] = self.height()
        self.cfg["playing"] = self._playing
        save_config(self.cfg)

    def closeEvent(self, event):  # noqa: N802
        self._close_keyshow()
        self._timer.stop()
        self.bar.close()
        self._persist()
        save_script(self.text.toPlainText())
        super().closeEvent(event)

    # ---------------- 可选组件：按键显示 ----------------
    def _set_keyshow(self, on):
        if on:
            if self._keyshow is None and _keyshow_mod is not None:
                m = _keyshow_mod.KeyShowManager()
                if getattr(m, "_ok", False):
                    self._keyshow = m
                    # 独立运行时：按键显示托盘“退出”只关闭按键显示
                    self._keyshow.quit_requested.connect(self._close_keyshow)
                else:
                    self._show_keyshow_hint()
        else:
            self._close_keyshow()

    def _show_keyshow_hint(self):
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(
                self, "按键显示",
                "按键显示已经在运行了（可能单独启动过 keyshow，\n"
                "或已在其它窗口里开启），不会重复启动。")
        except Exception:  # noqa: BLE001
            pass

    def _close_keyshow(self):
        if self._keyshow is not None:
            self._keyshow.shutdown()
            self._keyshow = None

    def _set_keyshow_locked(self, locked):
        if self._keyshow is not None:
            self._keyshow.overlay.set_locked(locked)
            self._keyshow._save_config()


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def main():
    args = [a for a in sys.argv[1:]]
    if "--reset" in args and os.path.exists(CONFIG_PATH):
        os.remove(CONFIG_PATH)
        print("[提词器] 配置已重置")

    if QApplication is None:
        print("缺少依赖 PySide6。请先运行 headcam\\install.bat 或安装 PySide6。")
        sys.exit(1)

    cfg = load_config()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    win = TeleprompterWindow(cfg)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
