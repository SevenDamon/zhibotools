# -*- coding: utf-8 -*-
"""按键显示工具自测：映射、过滤、组合键逻辑（含真实钩子注入测试）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.path.isdir(os.path.join(HERE, "..", "headcam", "pylibs")):
    sys.path.insert(0, os.path.join(HERE, "..", "headcam", "pylibs"))

from keyshow import (  # noqa: E402
    key_name, is_special, MOD_KEYS, SPECIAL_KEYS,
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


def test_mapping():
    print("[1] 按键名映射")
    check("Ctrl", key_name(0x11) == "Ctrl")
    check("Alt", key_name(0x12) == "Alt")
    check("Shift", key_name(0x10) == "Shift")
    check("Win", key_name(0x5B) == "Win")
    check("左Ctrl", key_name(0xA2) == "Ctrl")
    check("AltGr的Alt(0xFC)", key_name(0xFC) == "Alt")
    check("F1", key_name(0x70) == "F1")
    check("F12", key_name(0x7B) == "F12")
    check("方向键←", key_name(0x25) == "←")
    check("字母 A", key_name(0x41) == "A")
    check("数字 5", key_name(0x35) == "5")
    check("句点 .", key_name(0xBE) == ".")
    check("空格 Space", key_name(0x20) == "Space")


def test_filter():
    print("[2] 普通打字过滤（无修饰键时）")
    check("字母不显示", not is_special(0x41))
    check("数字不显示", not is_special(0x35))
    check("标点不显示", not is_special(0xBE))
    check("空格不显示", not is_special(0x20))
    check("F5 显示", is_special(0x74))
    check("Enter 显示", is_special(0x0D))
    check("Ctrl 显示", is_special(0x11))
    check("方向键显示", is_special(0x27))


def test_logic():
    print("[3] 组合键/过滤逻辑")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from keyshow import KeyShowManager

    mgr = KeyShowManager(demo=False)
    mgr._poll.stop()          # 关掉真实钩子轮询，只测逻辑
    mgr._hook.stop()
    ov = mgr.overlay

    def shown():
        return list(ov._keys)

    mgr._on_key(0x11, True)                       # Ctrl 按下
    check("Ctrl 单独显示", shown() == ["Ctrl"])
    mgr._on_key(0x43, True)                       # Ctrl + C
    check("组合键 Ctrl+C", shown() == ["Ctrl", "C"])
    mgr._on_key(0x43, False)                      # 松开 C
    mgr._on_key(0x11, False)                      # 松开 Ctrl（不清空显示）
    check("松开后保留显示", shown() == ["Ctrl", "C"])
    mgr._on_key(0x74, True)                       # F5（无修饰键）
    check("F5 显示", shown() == ["F5"])
    mgr._on_key(0x41, True)                       # 打字 'a'（应过滤）
    check("普通打字不覆盖", shown() == ["F5"])
    mgr._on_key(0x41, False)
    mgr._on_key(0x11, True)                       # 再按 Ctrl（清旧主键）
    check("新组合开始只显示 Ctrl", shown() == ["Ctrl"])
    mgr._on_key(0x10, True)                       # + Shift
    check("Ctrl+Shift", shown() == ["Ctrl", "Shift"])
    mgr._on_key(0x1B, True)                       # + Esc
    check("Ctrl+Shift+Esc", shown() == ["Ctrl", "Shift", "Esc"])
    mgr._on_key(0x11, False)
    mgr._on_key(0x10, False)
    mgr._on_key(0x12, True)                       # Alt
    mgr._on_key(0x73, True)                       # Alt+F4
    check("Alt+F4", shown() == ["Alt", "F4"])
    mgr._on_key(0x12, False)                      # 松开 Alt（显示保持）
    mgr._on_key(0x73, False)
    # 松开修饰键后组合键保持显示（不缩成单个键）
    mgr._on_key(0x11, True)                       # Ctrl
    mgr._on_key(0x5B, True)                       # + Win
    check("Ctrl+Win 同显", shown() == ["Ctrl", "Win"])
    mgr._on_key(0x5B, False)                      # 松开 Win
    mgr._on_key(0x11, False)                      # 松开 Ctrl
    check("松开后保持 Ctrl+Win", shown() == ["Ctrl", "Win"])
    # Ctrl+Alt：Windows 把 Alt 上报为 0xFC(AltGr)，必须识别
    mgr._on_key(0xA2, True)                       # Ctrl
    mgr._on_key(0xFC, True)                       # Alt(0xFC)
    check("Ctrl+Alt(0xFC) 同显", shown() == ["Ctrl", "Alt"])
    mgr._on_key(0xFC, False)
    mgr._on_key(0xA2, False)
    # 软件注入的按键（输入法自动粘贴等）不显示、不影响修饰键状态
    mgr._on_key(0x11, True, injected=True)        # 注入 Ctrl
    mgr._on_key(0x56, True, injected=True)        # 注入 V
    mgr._on_key(0x56, False, injected=True)
    mgr._on_key(0x11, False, injected=True)
    check("注入 Ctrl+V 不显示", shown() == ["Ctrl", "Alt"])
    check("注入不污染修饰键状态", mgr._mods == set())
    mgr._on_key(0x74, True)                       # 用户 F5
    check("注入后用户按键正常", shown() == ["F5"])
    # 某些联想键盘/热键驱动会把左 Ctrl+左 Alt 中的 Alt 标成 injected。
    # 已有真实修饰键时必须接纳该注入修饰键，但仍过滤随后的注入普通键。
    mgr._on_key(0xA2, True)                       # 物理左 Ctrl
    mgr._on_key(0xFC, True, injected=True, scan=0x38)
    check("OEM 注入 Alt 与物理 Ctrl 同显", shown() == ["Ctrl", "Alt"])
    check("OEM 注入 Alt 进入修饰键状态", mgr._mods == {0x11, 0x12})
    mgr._on_key(0x56, True, injected=True)        # 注入普通键仍不显示
    check("组合中注入普通键仍过滤", shown() == ["Ctrl", "Alt"])
    mgr._on_key(0xFC, False, injected=True, scan=0x38)
    mgr._on_key(0xA2, False)
    check("OEM 注入 Alt 松开后状态清理", mgr._mods == set())
    mgr.shutdown()


def test_plus_render():
    print("[4] 组合键加号渲染")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFontMetrics
    app = QApplication.instance() or QApplication([])
    from keyshow import KeyOverlay

    ov = KeyOverlay()
    ov.show_keys(["Ctrl"])
    w1 = ov.width()
    ov.show_keys(["Ctrl", "C"])
    w2 = ov.width()
    check("组合键显示更宽(含加号)", w2 > w1 + 30)
    fm = QFontMetrics(ov.font())
    expected = (12 + sum(fm.horizontalAdvance(k) + 22 for k in ("Ctrl", "C"))
                + fm.horizontalAdvance("+") + 14)
    check("左右各保留 6px 背景边缘", w2 == expected)
    img = ov.grab().toImage()
    check("渲染不崩溃", not img.isNull())
    ov.hide()


def test_overlay_move_lock():
    print("[5] 浮层移动与锁定")
    import json
    from PySide6.QtWidgets import QApplication, QWidget
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from keyshow import KeyShowManager

    app = QApplication.instance() or QApplication([])
    mgr = KeyShowManager(demo=False)
    mgr._poll.stop()
    mgr._hook.stop()
    ov = mgr.overlay
    ov.show_keys(["F5"])

    def send(target, typ, local, button, buttons):
        gp = target.mapToGlobal(local)
        QApplication.sendEvent(target, QMouseEvent(
            typ, QPointF(local), QPointF(gp), button, buttons,
            Qt.KeyboardModifier.NoModifier))

    # 默认锁定：点击穿透 + 拖动无效
    check("默认锁定", ov.is_locked())
    check("锁定时鼠标穿透",
          bool(ov.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)))
    geo0 = ov.geometry()
    send(ov, QEvent.MouseButtonPress, QPoint(10, 10),
         Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    send(ov, QEvent.MouseMove, QPoint(60, 40),
         Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    send(ov, QEvent.MouseButtonRelease, QPoint(60, 40),
         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    check("锁定时拖动无效", ov.geometry() == geo0)

    # 解锁 → 可拖动到任意位置
    mgr._set_locked(False)
    check("解锁后不穿透",
          not ov.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
    send(ov, QEvent.MouseButtonPress, QPoint(10, 10),
         Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    send(ov, QEvent.MouseMove, QPoint(110, 90),
         Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    send(ov, QEvent.MouseButtonRelease, QPoint(110, 90),
         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    moved = (ov.x() - geo0.x(), ov.y() - geo0.y())
    check("解锁后拖动生效", moved == (100, 80))

    # 位置已记忆：再次 show_keys 不回到底部中央
    x_before = ov.x()
    ov.show_keys(["Ctrl", "C"])
    check("再次显示保持自定义位置", ov.x() == x_before)

    # 配置已保存，可恢复
    cfg_path = os.path.join(HERE, "keyshow_config.json")
    check("配置已保存", os.path.exists(cfg_path))
    with open(cfg_path, "r", encoding="utf-8") as f:
        saved = json.load(f)
    check("保存了位置", saved["x"] == ov.x() and saved["y"] == ov.y())
    check("保存了锁定状态", saved["locked"] is False)

    # 显示时长设置
    mgr._set_hold_ms(5000)
    check("显示时长可调", ov.hold_ms() == 5000)

    mgr.shutdown()                # 先释放单实例互斥锁
    mgr2 = KeyShowManager(demo=False)      # 重新创建 → 恢复位置/锁定
    mgr2._poll.stop()
    mgr2._hook.stop()
    check("恢复上次位置", (mgr2.overlay.x(), mgr2.overlay.y()) == (ov.x(), ov.y()))
    check("恢复锁定状态", not mgr2.overlay.is_locked())
    check("恢复显示时长", mgr2.overlay.hold_ms() == 5000)
    mgr2._set_locked(True)
    mgr2.shutdown()

    # 单实例：互斥锁防止重复启动（两个按键显示叠加）
    s1 = KeyShowManager(demo=False)
    s2 = KeyShowManager(demo=False)
    check("第二个实例被拒绝", not getattr(s2, "_ok", True))
    s1.shutdown()
    s3 = KeyShowManager(demo=False)
    s3._poll.stop()
    s3._hook.stop()
    check("退出后可再启动", getattr(s3, "_ok", False))
    s3.shutdown()
    try:
        os.remove(cfg_path)
    except OSError:
        pass


def test_hook():
    print("[4] 真实键盘钩子（SendInput 注入）")
    import ctypes
    import time
    from ctypes import wintypes as wt
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from keyshow import KeyboardHook

    hook = KeyboardHook()
    hook.start()
    time.sleep(0.3)

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", _U)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    KEYEVENTF_KEYUP = 0x0002

    def send(vk, up=False):
        inp = INPUT()
        inp.type = 1
        inp.u.ki.wVk = vk
        inp.u.ki.dwFlags = KEYEVENTF_KEYUP if up else 0
        return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    if not send(0x11):       # 环境限制（沙箱/无桌面会话）时跳过注入测试
        print("  [SKIP] SendInput 被环境拒绝，跳过真实注入测试")
        hook.stop()
        return
    # 清掉探测用的 Ctrl 事件，避免干扰断言
    time.sleep(0.1)
    while not hook.queue.empty():
        hook.queue.get_nowait()

    send(0x11)               # Ctrl down
    send(0x43)                     # C down
    send(0x43, True)               # C up
    send(0x11, True)               # Ctrl up
    send(0x74)                     # F5 down
    send(0x74, True)               # F5 up

    got = []
    deadline = time.time() + 3
    while time.time() < deadline and len(got) < 6:
        try:
            got.append(hook.queue.get_nowait())
        except Exception:  # noqa: BLE001
            time.sleep(0.02)
    check("钩子收到按键事件", len(got) >= 6)
    ctrl_down = any(key_name(vk) == "Ctrl" and down for vk, down, _, _, _, _ in got)
    ctrl_up = any(key_name(vk) == "Ctrl" and not down for vk, down, _, _, _, _ in got)
    check("收到 Ctrl 按下", ctrl_down)
    check("收到 C 按下", any(vk == 0x43 and down for vk, down, _, _, _, _ in got))
    check("收到 F5 按下", any(vk == 0x74 and down for vk, down, _, _, _, _ in got))
    check("收到松开事件", ctrl_up and any(vk == 0x43 and not down for vk, down, _, _, _, _ in got))
    # SendInput 注入的按键应带 injected 标志（供上层过滤输入法自动按键）
    check("注入事件带 injected 标志",
          all(inj for vk, down, inj, _, _, _ in got if down))
    hook.stop()


def test_scan_mods():
    print("[6] 扫描码识别修饰键 + 状态不常驻（Ctrl/Alt 卡住回归）")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from keyshow import KeyShowManager

    mgr = KeyShowManager(demo=False)
    mgr._poll.stop()
    mgr._hook.stop()
    ov = mgr.overlay
    # 1) 未知 vkCode + Alt 扫描码(0x38) → 识别为 Alt
    mgr._on_key(0x11, True)
    mgr._on_key(0xFFFF, True, scan=0x38)
    check("扫描码识别为 Alt", ov._keys == ["Ctrl", "Alt"])
    mgr._on_key(0xFFFF, False, scan=0x38)
    mgr._on_key(0x11, False)
    check("松开后状态清空", mgr._mods == set())
    # 2) 修饰键统一为基础键码（避免集合重复）
    mgr._on_key(0xA2, True)
    mgr._on_key(0xFC, True)
    check("修饰键归一化", mgr._mods == {0x11, 0x12})
    mgr._on_key(0xFC, False)
    mgr._on_key(0xA2, False)
    # 3) 未知键在组合键时兜底显示（不静默丢弃）
    mgr._on_key(0x11, True)
    mgr._on_key(0xFFFF, True, scan=0)
    check("未知键组合兜底显示", ov._keys == ["Ctrl", "?"])
    mgr._on_key(0xFFFF, False, scan=0)
    mgr._on_key(0x11, False)
    # 4) 回归：ALTDOWN 标志不能把 Alt 写进持久状态（Win11 联想实机
    #    出现过 Alt 一直常驻，根因是异步键态/ALTDOWN 补写修饰键状态）
    mgr._on_key(0xFFFF, True, scan=0, altdown=True)
    check("ALTDOWN 不产生常驻 Alt", mgr._mods == set())
    mgr._on_key(0xFFFF, False, scan=0)
    mgr._on_key(0x11, True)                       # 普通 Ctrl+C 组合
    mgr._on_key(0x43, True)
    mgr._on_key(0x43, False)
    mgr._on_key(0x11, False)
    check("组合键松开后状态清空", mgr._mods == set())
    # 5) 手动重置按钮
    mgr._on_key(0xA2, True)
    mgr._on_key(0xFC, True)
    mgr.reset_mods()
    check("重置按键状态清空修饰键", mgr._mods == set() and not ov.isVisible())
    mgr._on_key(0xA2, False)
    mgr._on_key(0xFC, False)
    mgr.shutdown()


if __name__ == "__main__":
    print("=" * 40)
    print("按键显示工具自测")
    print("=" * 40)
    test_mapping()
    test_filter()
    test_logic()
    test_plus_render()
    test_overlay_move_lock()
    test_scan_mods()
    test_hook()
    print("=" * 40)
    print(f"结果: {PASS} 通过, {FAIL} 失败")
    sys.exit(1 if FAIL else 0)
