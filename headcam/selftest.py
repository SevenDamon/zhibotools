# -*- coding: utf-8 -*-
"""HeadCam 处理管线自测：不需要摄像头，用合成数据验证圆形蒙版与头部跟踪。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.path.isdir(os.path.join(HERE, "pylibs")):
    sys.path.insert(0, os.path.join(HERE, "pylibs"))

import numpy as np  # noqa: E402
import cv2  # noqa: E402

from headcam import make_circle_bgra, HeadTracker, FaceDetector  # noqa: E402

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


_LENA = os.path.join(HERE, "_lena_test.jpg")


def _fetch_lena():
    import urllib.request
    if not os.path.exists(_LENA):
        url = ("https://raw.githubusercontent.com/opencv/opencv/4.x/"
               "samples/data/lena.jpg")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r, open(_LENA, "wb") as f:
            f.write(r.read())
    return cv2.imread(_LENA)


def test_make_circle():
    print("[1] make_circle_bgra")
    bgr = np.random.randint(0, 255, (300, 400, 3), dtype=np.uint8)
    out = make_circle_bgra(bgr, 256)
    check("输出尺寸 256x256x4", out.shape == (256, 256, 4))
    check("BGRA 通道数", out.shape[2] == 4)
    center_alpha = int(out[128, 128, 3])
    corner_alpha = int(out[0, 0, 3])
    check("圆心不透明", center_alpha > 250)
    check("角落透明", corner_alpha < 10)
    # 中心颜色应与原图对应区域接近（非全黑/全绿）
    check("中心有图像内容", int(out[128, 128, 0]) + int(out[128, 128, 1]) + int(out[128, 128, 2]) > 30)


def test_tracker():
    print("[2] HeadTracker 头部跟踪")
    tr = HeadTracker(expand=1.7, smooth=0.3, dead_zone=4.0)
    frame_shape = (480, 640, 3)
    # 脸在 (100,100,120,120) → 中心 (160,145.6)，裁剪边长约 204
    x0, y0, s = tr.update((100, 100, 120, 120), frame_shape)
    check("首次检测产生有效裁剪", s > 100 and s < 300)
    check("裁剪在画面内", x0 >= 0 and y0 >= 0 and x0 + s <= 640 and y0 + s <= 480)
    # 脸右移 → 裁剪应跟随
    for _ in range(40):
        x0, y0, s = tr.update((300, 100, 120, 120), frame_shape)
    cx = x0 + s / 2
    check("跟踪平滑跟随到新位置", abs(cx - 360) < 40)
    # 死区: 与当前中心偏差小于死区的检测(检测框微抖)不应持续移动中心
    cx_before = tr.cx
    for _ in range(10):
        tr.update((300, 100, 120, 120), frame_shape)  # 与跟随目标相同
    check("相同检测不持续移动(防抖)", abs(tr.cx - cx_before) < 2.0)
    # 短暂漏检(<=lost_threshold)不应拉远/移动
    s_before, cx_before = tr.s, tr.cx
    for _ in range(5):
        x0, y0, s = tr.update(None, frame_shape)
    check("短暂漏检视野不变化", abs(tr.s - s_before) < 0.5)
    check("短暂漏检中心不移动", abs(tr.cx - cx_before) < 0.5)
    # 持续跟丢 → 视野逐步扩大(拉远)但不越界
    prev_s = tr.s
    for _ in range(15):
        x0, y0, s = tr.update(None, frame_shape)
    check("持续跟丢后视野扩大(拉远)", s > prev_s)
    check("拉远仍不越界", x0 >= 0 and x0 + s <= 640 and y0 >= 0 and y0 + s <= 480)


def test_detector_loads():
    print("[3] FaceDetector 加载")
    det = FaceDetector()
    check(f"检测器后端可用: {det.backend}", det.backend != "none")
    if det.backend != "none":
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        r = det.detect(frame)
        check("空画面不误报(返回 None)", r is None)


def test_real_face_detection():
    print("[4] 真实人脸检测（YuNet）")
    det = FaceDetector()
    if det.backend != "yunet":
        print("  [SKIP] 非 YuNet 后端，跳过")
        return
    try:
        img = _fetch_lena()
    except Exception as e:  # noqa: BLE001
        print(f"  [SKIP] 无法下载测试图片: {e}")
        return
    face = det.detect(img)
    check(f"检测到真实人脸: {face}", face is not None)
    if face is not None:
        x, y, w, h = face
        check("人脸框覆盖画面中部(头部区域)", x < img.shape[1] / 2 < x + w and y < img.shape[0] / 2 < y + h)


def test_manual_mode():
    print("[5] 手动取景模式（关闭自动捕捉）")
    from PySide6.QtCore import QCoreApplication
    _app = QCoreApplication.instance() or QCoreApplication([])
    from headcam import CameraThread
    cfg = {"size": 260, "mirror": False, "auto_track": False,
           "expand": 1.7, "smooth": 0.3, "dead_zone": 4.0}
    worker = CameraThread(cfg)
    worker.stop()
    # 首次手动帧：从画面中心起步，取景约 90% 画面
    x0, y0, s = worker._manual_crop((480, 640, 3))
    check("手动取景居中", abs(x0 + s / 2 - 320) < 2 and abs(y0 + s / 2 - 240) < 2)
    check("手动初始取景≈90%画面", abs(s - 432) < 2)
    cx0 = worker._manual["cx"]
    worker.pan_manual_win(100, 0)   # 窗口内拖动 100px
    check("拖动后取景右移", worker._manual["cx"] > cx0 + 100)
    s0 = worker._manual["s"]
    worker.zoom_manual(1.5)
    check("滚轮放大取景", s0 < worker._manual["s"] <= 480)
    # 关闭自动时不该依赖人脸检测；切回自动应无缝衔接
    check("手动模式下 tracker 不主导取景", worker.auto_enabled() is False)
    worker.set_auto(True)
    check("切回自动后从手动位置起步", abs(worker.tracker.cx - worker._manual["cx"]) < 0.01)
    worker.set_auto(False)


def test_quality():
    print("[6] 画质处理（锐化 + 高分辨率检测换算）")
    bgr = np.random.randint(0, 255, (300, 400, 3), dtype=np.uint8)
    a = make_circle_bgra(bgr, 256, sharpen=False)
    b = make_circle_bgra(bgr, 256, sharpen=True)
    check("锐化输出正常", b.shape == (256, 256, 4))
    check("锐化改变画面内容", int(np.abs(a.astype(int) - b.astype(int)).sum()) > 0)

    from PySide6.QtCore import QCoreApplication
    _app = QCoreApplication.instance() or QCoreApplication([])
    from headcam import CameraThread
    worker = CameraThread({"size": 260, "mirror": False, "auto_track": True,
                           "expand": 1.7, "smooth": 0.3, "dead_zone": 4.0})
    worker.stop()
    try:
        img = _fetch_lena()
    except Exception as e:  # noqa: BLE001
        print(f"  [SKIP] 无法下载测试图片: {e}")
        return
    if img is not None:
        big = cv2.resize(img, (1024, 1024), interpolation=cv2.INTER_LINEAR)
        face = worker._detect(big)
        check(f"大画面检测+坐标换算: {face is not None}", face is not None)
        if face is not None:
            x, y, fw, fh = face
            check("换算坐标在大图范围内",
                  0 <= x <= 1024 and 0 <= y <= 1024 and x + fw <= 1024 and y + fh <= 1024)
            check("换算后头部覆盖画面中部", x < 512 < x + fw and y < 512 < y + fh)


def test_default_size():
    print("[7] 默认画面大小 160")
    from headcam import DEFAULT_CONFIG, load_config, CONFIG_PATH
    check("默认 size = 160", DEFAULT_CONFIG["size"] == 160)
    # v1 旧配置（size=260）→ 迁移到 160
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            f.write('{"size": 260}')
        cfg = load_config()
        check("旧配置迁移到 160", cfg["size"] == 160)
        os.remove(CONFIG_PATH)
    except OSError:
        pass


def test_default_position():
    print("[8] 默认位置：屏幕右下角")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEventLoop, QTimer
    from headcam import CircleWindow, load_config, CONFIG_PATH
    app = QApplication.instance() or QApplication([])
    win = CircleWindow(load_config(), demo=True)

    def spin(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    spin(500)
    geo = QApplication.primaryScreen().availableGeometry()
    expect_x = geo.right() - win.width() - 24
    expect_y = geo.bottom() - win.height() - 24
    check("窗口默认在右下角",
          abs(win.x() - expect_x) <= 1 and abs(win.y() - expect_y) <= 1)
    win.close()
    try:
        os.remove(CONFIG_PATH)
    except OSError:
        pass


def test_bgseg():
    print("[9] 虚拟背景（MODNet 抠像 + 时间平滑 + 合成）")
    from bgseg import (BgSegmenter, composite, cover_resize, load_image,
                       make_bg, model_path, solidify_alpha)
    path = model_path(HERE)
    check("抠像模型文件存在", os.path.exists(path))
    seg = BgSegmenter(path, input_size=256)
    if not seg.available():
        print("  [SKIP] 抠像器不可用:", seg.error)
        return
    frame = np.zeros((480, 480, 3), np.uint8)
    frame[100:380, 140:340] = (60, 160, 220)   # 模拟人脸区域
    frame[:120, :] = (200, 120, 40)            # 背景
    a = seg.segment(frame)
    check("segment 返回正确尺寸", a is not None and a.shape == (256, 256))
    check("alpha 在 0~1 范围",
          a is not None and 0.0 <= float(a.min()) and float(a.max()) <= 1.0)
    full = seg.current_alpha(480, 480)
    check("current_alpha 缩放到目标尺寸",
          full is not None and full.shape == (480, 480))
    a2 = seg.segment(frame.copy())
    if a2 is not None:
        diff = float(np.abs(a2 - a).mean())
        check("时间平滑生效（帧间差小）", diff < 0.5)
    # 合成数学：alpha=1 保留人像，alpha=0 显示背景
    crop = np.full((64, 64, 3), 100, np.uint8)
    comp1 = composite(crop, np.ones((64, 64), np.float32), "solid",
                      color=(10, 20, 30), feather=0)
    check("alpha=1 时人像完全保留", int(comp1[0, 0, 0]) == 100)
    comp0 = composite(crop, np.zeros((64, 64), np.float32), "solid",
                      color=(10, 20, 30), feather=0)
    check("alpha=0 时显示纯色背景（BGR）",
          tuple(int(v) for v in comp0[0, 0]) == (30, 20, 10))
    # 背景虚化：输出不应是全黑/空白
    blur = make_bg(crop, "blur", blur_strength=1.0)
    check("背景虚化输出正常", blur.shape == crop.shape
          and float(blur.astype(int).sum()) > 0)
    # 图片铺满缩放
    img = np.zeros((100, 200, 3), np.uint8)
    img[:] = (0, 128, 255)
    cov = cover_resize(img, 64, 64)
    check("图片铺满缩放尺寸正确", cov.shape == (64, 64, 3))
    # 中文路径读图（Windows 下 cv2.imread 会失败，必须 imdecode）
    import tempfile
    cn_dir = tempfile.mkdtemp(prefix="测试背景_")
    cn_path = os.path.join(cn_dir, "背景图.jpg")
    ok, enc = cv2.imencode(".jpg", img)
    if ok:
        enc.tofile(cn_path)
        loaded = load_image(cn_path)
        check("中文路径图片可读取", loaded is not None
              and loaded.shape[2] == 3)
    check("内置背景图存在", all(
        os.path.exists(os.path.join(HERE, "backgrounds", f))
        for _, f in (("书房背景", "study.png"), ("客厅背景", "living.png"))))
    # 防半透明：遮罩内部孔洞（异常光照下模型低值）要填实
    hole = np.zeros((64, 64), np.float32)
    hole[16:48, 16:48] = 0.95
    hole[24:40, 24:40] = 0.10          # 人像内部的低值空洞
    fixed = solidify_alpha(hole)
    check("遮罩内部孔洞被填实", float(fixed[32, 32]) > 0.9)
    check("遮罩外部保持透明", float(fixed[2, 2]) == 0.0)
    # 自适应平滑：更新慢时自动放松（防遮罩滞后产生虚影）
    from bgseg import adaptive_ema
    fast = adaptive_ema(0.05)
    slow = adaptive_ema(0.40)
    check("更新快时平滑较高", fast >= slow and 0.15 <= slow <= 0.85)
    check("更新慢时平滑降低", slow < 0.5)


def test_bg_menu():
    print("[10] 虚拟背景菜单/配置持久化")
    from PySide6.QtWidgets import QApplication
    from headcam import CircleWindow, load_config, CONFIG_PATH
    app = QApplication.instance() or QApplication([])
    win = CircleWindow(load_config(), demo=True)
    win.set_bg_mode("blur")
    check("切换到背景虚化", win.cfg.get("bg_mode") == "blur")
    win.set_bg_mode("solid", color=(1, 2, 3))
    check("切换到纯色并记录颜色", win.cfg.get("bg_mode") == "solid"
          and win.cfg.get("bg_color") == [1, 2, 3])
    win.set_bg_mode("off")
    check("关闭虚拟背景", win.cfg.get("bg_mode") == "off")
    win.close()
    try:
        os.remove(CONFIG_PATH)
    except OSError:
        pass


if __name__ == "__main__":
    print("=" * 40)
    print("HeadCam 自测")
    print("=" * 40)
    from PySide6.QtWidgets import QApplication
    _app = QApplication([])   # 先建 GUI 应用，所有 Qt 测试共用（避免重复创建崩溃）
    test_make_circle()
    test_tracker()
    test_detector_loads()
    test_real_face_detection()
    test_manual_mode()
    test_quality()
    test_default_size()
    test_default_position()
    test_bgseg()
    test_bg_menu()
    try:
        os.remove(_LENA)
    except OSError:
        pass
    print("=" * 40)
    print(f"结果: {PASS} 通过, {FAIL} 失败")
    sys.exit(1 if FAIL else 0)
