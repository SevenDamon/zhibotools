# -*- coding: utf-8 -*-
"""提词器逻辑自测（纯逻辑部分，无需摄像头/录屏）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.path.isdir(os.path.join(HERE, "..", "headcam", "pylibs")):
    sys.path.insert(0, os.path.join(HERE, "..", "headcam", "pylibs"))

from teleprompter import (  # noqa: E402
    DEFAULT_CONFIG, load_config, save_config, load_script, save_script,
    set_capture_excluded, get_capture_excluded,
    SPEED_MIN, SPEED_MAX, FONT_MIN, FONT_MAX,
)

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL  # noqa: PLW0603
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}")


def test_config_roundtrip():
    print("[1] 配置读写")
    cfg = dict(DEFAULT_CONFIG)
    cfg["speed"] = 66
    cfg["font_size"] = 52
    cfg["exclude"] = False
    save_config(cfg)
    loaded = load_config()
    check("配置可回读", loaded["speed"] == 66 and loaded["font_size"] == 52)
    check("布尔值保留", loaded["exclude"] is False)
    check("默认键齐全", all(k in loaded for k in DEFAULT_CONFIG))
    os.remove(os.path.join(HERE, "teleprompter_config.json"))


def test_opacity_default():
    print("[2] 默认透明度 40%")
    check("默认 opacity = 0.4", abs(DEFAULT_CONFIG["opacity"] - 0.4) < 1e-9)
    # v1 旧配置（无 cfg_version）→ 强制迁移到 40%
    with open(os.path.join(HERE, "teleprompter_config.json"), "w", encoding="utf-8") as f:
        f.write('{"opacity": 1.0}')
    loaded = load_config()
    check("旧配置迁移到 40%", abs(loaded["opacity"] - 0.4) < 1e-9)
    os.remove(os.path.join(HERE, "teleprompter_config.json"))


def test_script_roundtrip():
    print("[3] 文稿读写")
    txt = "第一行\n第二行\n第三行"
    save_script(txt)
    check("文稿可回读", load_script() == txt)
    os.remove(os.path.join(HERE, "script.txt"))


def test_affinity_guard():
    print("[4] 录屏隐藏 API 容错")
    check("空句柄不崩溃", set_capture_excluded(0, True) is False)
    check("查询空句柄返回 False", get_capture_excluded(0) is False)


def test_ranges():
    print("[5] 速度/字号边界")
    check("速度下限", SPEED_MIN == 5 and SPEED_MAX == 240)
    check("字号范围", FONT_MIN <= 48 <= FONT_MAX)


def test_resize():
    print("[6] 四边/四角拖拽调整大小")
    import ctypes
    from PySide6.QtWidgets import QApplication, QWidget
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent, QWheelEvent
    from teleprompter import (TeleprompterWindow, load_config, MIN_W, MIN_H,
                              WM_NCHITTEST, HTTRANSPARENT)

    app = QApplication.instance() or QApplication([])
    win = TeleprompterWindow(load_config())
    win.resize(400, 300)
    w, h = 400, 300

    def hit(x, y):
        return win._hit_test(QPoint(x, y))

    check("左上角=角区", hit(3, 3) in ("lt", "tl"))
    check("右上角=角区", hit(w - 3, 3) in ("rt", "tr"))
    check("左下角=角区", hit(3, h - 3) in ("lb", "bl"))
    check("右下角=角区", hit(w - 3, h - 3) in ("rb", "br"))
    check("左边=边", hit(3, h // 2) == "l")
    check("右边=边", hit(w - 3, h // 2) == "r")
    check("上边=边", hit(w // 2, 3) == "t")
    check("下边=边", hit(w // 2, h - 3) == "b")
    check("中间=移动区", hit(w // 2, h // 2) is None)

    def send(target, typ, local, button, buttons):
        gp = target.mapToGlobal(local)
        ev = QMouseEvent(typ, QPointF(local), QPointF(gp),
                         button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(target, ev)   # 走真实事件分发（含事件过滤器）

    def drag(target, from_local, to_local):
        send(target, QEvent.MouseButtonPress, QPoint(*from_local),
             Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        send(target, QEvent.MouseMove, QPoint(*to_local),
             Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        send(target, QEvent.MouseButtonRelease, QPoint(*to_local),
             Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)

    txt = win.text    # 视口鼠标透明 → 真实路由事件落到 QTextEdit 层
    bar = win.bar
    geo = win.geometry()
    # 拖左边缘向左 60px（在文稿区域上按下）
    drag(txt, (3, geo.height() // 2), (3 - 60, geo.height() // 2))
    g2 = win.geometry()
    check("左边缘拖拽生效", g2.width() == geo.width() + 60 and g2.x() == geo.x() - 60)
    # 拖上边缘向上 40px（控制条现在位于顶部）
    geo = win.geometry()
    drag(bar, (geo.width() // 2, 3), (geo.width() // 2, 3 - 40))
    g3 = win.geometry()
    check("上边缘拖拽生效", g3.height() == geo.height() + 40 and g3.y() == geo.y() - 40)
    # 拖右下角向外（下边缘位于字幕区）
    geo = win.geometry()
    dx, dy = 50, 30
    drag(txt, (geo.width() - 3, txt.height() - 3),
         (geo.width() - 3 + dx, txt.height() - 3 + dy))
    g4 = win.geometry()
    check("右下角拖拽生效", g4.width() == geo.width() + dx and g4.height() == geo.height() + dy)
    # 拖到小于最小值 → 被最小值钳制
    geo = win.geometry()
    drag(txt, (geo.width() - 3, geo.height() - 3),
         (geo.width() - 3 - 500, geo.height() - 3 - 500))
    g5 = win.geometry()
    check("尺寸不低于最小值", g5.width() >= MIN_W and g5.height() >= MIN_H)

    # 悬停光标提示：贴边/贴角变缩放光标，中间是普通箭头
    win.resize(400, 300)
    W, H = win.width(), win.height()
    send(txt, QEvent.MouseMove, QPoint(3, H // 2), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
    check("左边缘悬停=水平缩放光标", win.cursor().shape() == Qt.CursorShape.SizeHorCursor)
    send(bar, QEvent.MouseMove, QPoint(3, 3), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
    check("左上角悬停=对角缩放光标", win.cursor().shape() == Qt.CursorShape.SizeFDiagCursor)
    send(txt, QEvent.MouseMove, QPoint(W // 2, H // 2), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
    check("中间悬停=普通箭头", win.cursor().shape() == Qt.CursorShape.ArrowCursor)

    # 按下时抓取鼠标，拖出窗口外仍能缩放
    send(txt, QEvent.MouseButtonPress, QPoint(3, H // 2),
         Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    check("按下后窗口抓取鼠标", QWidget.mouseGrabber() is win)
    send(win, QEvent.MouseMove, QPoint(-100, H // 2),
         Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    check("拖出窗外仍可缩放", win.width() > 400)
    send(win, QEvent.MouseButtonRelease, QPoint(-100, H // 2),
         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    check("松开后释放抓取", QWidget.mouseGrabber() is None)

    # 滚轮可在播放中手动前后调整，且不能改变播放状态或速度。
    win.text.setPlainText("\n".join(f"第 {i} 行测试文稿" for i in range(120)))
    app.processEvents()
    sb = win.text.verticalScrollBar()
    sb.setValue(sb.maximum() // 2)
    before = sb.value()
    speed_before = win._speed
    win._playing = True
    wheel_down = QWheelEvent(
        QPointF(win.width() // 2, win.height() // 2),
        QPointF(win.mapToGlobal(QPoint(win.width() // 2, win.height() // 2))),
        QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(win, wheel_down)
    check("滚轮向下移动文稿", sb.value() > before)
    check("滚轮不暂停播放", win._playing is True)
    check("滚轮不改变播放速度", win._speed == speed_before)
    after_down = sb.value()
    wheel_up = QWheelEvent(
        QPointF(win.width() // 2, win.height() // 2),
        QPointF(win.mapToGlobal(QPoint(win.width() // 2, win.height() // 2))),
        QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(win, wheel_up)
    check("滚轮向上移动文稿", sb.value() < after_down)

    # 穿透只针对字幕区域；控制条始终保留鼠标操作能力。
    win.set_click_through(True)
    check("字幕穿透状态已开启", win._click_through is True)
    check("控制条位于字幕上方", win.bar.geometry().top() < win.text.geometry().top())
    check("控制条保持鼠标响应",
          not win.bar.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
    check("窗口没有整体穿透",
          not win.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
          and not bool(win.windowFlags() & Qt.WindowType.WindowTransparentForInput))

    send_message = ctypes.windll.user32.SendMessageW
    send_message.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                             ctypes.c_size_t, ctypes.c_ssize_t]
    send_message.restype = ctypes.c_ssize_t

    def native_hit(local):
        gp = win.mapToGlobal(local)
        packed = ((gp.y() & 0xFFFF) << 16) | (gp.x() & 0xFFFF)
        return send_message(int(win.winId()), WM_NCHITTEST, 0, packed)

    check("字幕区域原生命中穿透",
          native_hit(QPoint(win.width() // 2, win.bar.height() + 30))
          == HTTRANSPARENT)
    check("顶部控制条原生命中不穿透",
          native_hit(QPoint(win.width() // 2, win.bar.height() // 2))
          != HTTRANSPARENT)
    win.set_click_through(False)
    check("关闭字幕穿透", win._click_through is False)
    check("关闭后字幕区域恢复命中",
          native_hit(QPoint(win.width() // 2, win.bar.height() + 30))
          != HTTRANSPARENT)
    win.close()


if __name__ == "__main__":
    print("=" * 40)
    print("提词器自测")
    print("=" * 40)
    test_config_roundtrip()
    test_opacity_default()
    test_script_roundtrip()
    test_affinity_guard()
    test_ranges()
    test_resize()
    print("=" * 40)
    print(f"结果: {PASS} 通过, {FAIL} 失败")
    sys.exit(1 if FAIL else 0)
