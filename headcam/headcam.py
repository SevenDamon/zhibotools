#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HeadCam —— 圆形头部摄像头浮窗
================================
自动检测摄像头画面中的人物头部，裁剪成圆形蒙版，
以“透明悬浮圆窗”的形式显示在桌面上：
  * 自动人脸/头部检测 + 平滑跟随（只截取头部区域，可一键关闭）
  * 圆形蒙版，软边过渡
  * 鼠标左键按住拖动窗口位置，滚轮缩放窗口
  * 右键菜单可切换：自动捕捉 / 置顶 / 镜像 / 绿幕模式 / 摄像头 / 大小 / 退出
  * 配置自动保存到 headcam_config.json

用法:
    python headcam.py            # 正常运行（读取摄像头 0，默认手动取景）
    python headcam.py --demo     # 演示模式（无摄像头也能看效果）
    python headcam.py --camera 1 # 指定摄像头编号
    python headcam.py --reset    # 重置保存的配置
"""
import json
import os
import sys
import threading
import time

import numpy as np

try:
    import cv2
except ImportError:  # pylint: disable=wrong-import-position
    cv2 = None

try:
    from PySide6.QtCore import Qt, QThread, QTimer, Signal
    from PySide6.QtGui import (QAction, QColor, QFont, QGuiApplication, QImage,
                               QPainter, QPen)
    from PySide6.QtWidgets import (QApplication, QColorDialog, QFileDialog, QMenu,
                                   QWidget)
except ImportError:  # pylint: disable=wrong-import-position
    QApplication = None

# 虚拟背景：人像抠像模块（同目录 bgseg.py；EXE 中为同包模块）
try:
    from . import bgseg as _bgseg_mod
except Exception:  # noqa: BLE001
    try:
        import bgseg as _bgseg_mod
    except Exception:  # noqa: BLE001
        _bgseg_mod = None

APP_NAME = "HeadCam"
HERE = os.path.dirname(os.path.abspath(__file__))
WRITE_DIR = (os.path.dirname(sys.executable)
             if getattr(sys, "frozen", False) else HERE)
CONFIG_PATH = os.path.join(WRITE_DIR, "headcam_config.json")
YU_NET_MODEL = os.path.join(HERE, "face_detection_yunet_2023mar.onnx")
YU_NET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
              "face_detection_yunet/face_detection_yunet_2023mar.onnx")

# 可选组件：按键显示（与本工具同目录的 keyshow/ 文件夹）
_PARENT = os.path.dirname(HERE)
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)
try:
    import keyshow.keyshow as _keyshow_mod  # pylint: disable=wrong-import-position
except Exception:  # noqa: BLE001
    _keyshow_mod = None

DEFAULT_CONFIG = {
    "cfg_version": 3,
    "camera_index": 0,
    "size": 160,          # 默认画面大小（小圆窗，不挡视线）
    "x": None,
    "y": None,
    "topmost": True,
    "mirror": True,
    "green_screen": False,
    "auto_track": False,  # 自动捕捉开关：True=跟随头部；False(默认)=手动调整取景
    "sharpen": True,      # 画面锐化：补偿压缩视频放大后的发肉感
    "expand": 1.7,        # 裁剪直径 = 人脸高 × expand（越大越“松”）
    "smooth": 0.3,        # 跟踪平滑系数 0~1（越大越跟手，越小越稳）
    "dead_zone": 4.0,     # 检测位移死区（像素）：小于该值不动，消除抖动
    # 虚拟背景（人像抠像换背景）
    "bg_mode": "off",     # off / blur（虚化）/ image（图片）/ solid（纯色）
    "bg_image": "",       # 背景图片路径（mode=image 时使用）
    "bg_color": [46, 49, 56],   # 纯色背景 RGB
    "bg_input_size": 384, # 抠像模型输入分辨率：256/384/512，越低越快
    "bg_ema": 0.65,       # 遮罩时间平滑系数：越大越稳（0~0.95）
    "bg_smooth_mode": "auto",   # 画面稳定度：auto（自适应）/ stable / fast
    "bg_solidify": True,  # 防半透明：填实遮罩内部孔洞（异常光照下背景不透出）
    "bg_blur_strength": 1.0,    # 背景虚化强度
    "bg_feather": 1.8,    # 抠像边缘羽化（越小边缘越实、越不易出虚影）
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
            # v1 → v2：默认画面大小改为 160（旧配置里可能是 260）
            if int(saved.get("cfg_version", 1)) < 2:
                cfg["size"] = 160
    except Exception:  # noqa: BLE001
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# 人脸检测器（YuNet 优先，Haar 兜底）
# --------------------------------------------------------------------------
class FaceDetector:
    """检测单张 BGR 帧中最大的人脸框，返回 (x, y, w, h) 或 None。"""

    def __init__(self, model_path=YU_NET_MODEL):
        self._yunet = None
        self._haar = None
        self._haar_path = None
        self.backend = "none"
        if cv2 is None:
            return
        # 1) YuNet (DNN, 更稳)
        try:
            if not os.path.exists(model_path):
                model_path = self._try_download_model(model_path)
            det = cv2.FaceDetectorYN.create(
                model_path, "", (320, 240),
                score_threshold=0.6, nms_threshold=0.3, top_k=1,
            )
            self._yunet = det
            self.backend = "yunet"
        except Exception:  # noqa: BLE001
            self._yunet = None
        # 2) Haar 兜底
        if self._yunet is None:
            try:
                path = os.path.join(cv2.data.haarcascades,
                                    "haarcascade_frontalface_default.xml")
                self._haar_path = path
                self._haar = cv2.CascadeClassifier(path)
                self.backend = "haar"
            except Exception:  # noqa: BLE001
                self._haar = None

    @staticmethod
    def _try_download_model(dest):
        try:
            import urllib.request
            print("[HeadCam] 下载人脸检测模型 ...")
            req = urllib.request.Request(YU_NET_URL,
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
                f.write(r.read())
            return dest
        except Exception as e:  # noqa: BLE001
            print(f"[HeadCam] 模型下载失败: {e}")
            return dest

    def detect(self, bgr):
        if self._yunet is not None:
            h, w = bgr.shape[:2]
            try:
                self._yunet.setInputSize((w, h))
                _, faces = self._yunet.detect(bgr)
                if faces is not None and len(faces):
                    x, y, fw, fh = faces[0][:4]
                    return float(x), float(y), float(fw), float(fh)
            except Exception:  # noqa: BLE001
                pass
            return None
        if self._haar is not None:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            faces = self._haar.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            if len(faces):
                x, y, fw, fh = faces[0]
                return float(x), float(y), float(fw), float(fh)
        return None


# --------------------------------------------------------------------------
# 图像处理：圆形裁剪
# --------------------------------------------------------------------------
def make_circle_bgra(bgr, size, sharpen=True):
    """把一张 BGR 图缩放为 size×size 并套圆形蒙版，返回 BGRA ndarray。

    缩放插值按方向选择：放大用 LANCZOS4（更锐利），缩小用 INTER_AREA；
    可选轻度锐化补偿压缩视频放大后的发肉感。
    """
    h, w = bgr.shape[:2]
    d = min(h, w)
    x0 = (w - d) // 2
    y0 = (h - d) // 2
    square = bgr[y0:y0 + d, x0:x0 + d]
    if square.shape[0] < 4 or square.shape[1] < 4:
        square = cv2.resize(bgr, (size, size),
                            interpolation=cv2.INTER_AREA)
    else:
        interp = cv2.INTER_LANCZOS4 if d < size else cv2.INTER_AREA
        square = cv2.resize(square, (size, size), interpolation=interp)
    if sharpen:
        blurred = cv2.GaussianBlur(square, (0, 0), 2.0)
        square = cv2.addWeighted(square, 1.3, blurred, -0.3, 0)
    mask = np.zeros((size, size), dtype=np.uint8)
    cv2.circle(mask, (size // 2, size // 2), size // 2 - 1, 255, -1,
               lineType=cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=1.0)
    bgra = cv2.cvtColor(square, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = mask
    return bgra


class HeadTracker:
    """对检测框做平滑跟随 + 头部区域裁剪计算。

    防抖策略：
      * 死区：检测中心位移小于 dead_zone 像素时保持不动，消除检测框微抖；
      * 漏检容忍：连续 lost_threshold 帧未检测到才认为“跟丢”，期间位置/视野保持稳定，
        避免偶发漏检导致画面硬跳；
      * 尺寸平滑：裁剪尺寸以较小比例向目标收敛，避免“呼吸感”。
    """

    def __init__(self, expand=1.7, smooth=0.3, dead_zone=4.0, lost_threshold=10):
        self.expand = expand
        self.smooth = smooth
        self.dead_zone = dead_zone
        self.lost_threshold = lost_threshold
        self.cx = None
        self.cy = None
        self.s = None          # 当前裁剪边长
        self.missing = 0
        self._target_cx = None
        self._target_cy = None

    def update(self, face, frame_shape):
        h, w = frame_shape[:2]
        if face is not None:
            fx, fy, fw, fh = face
            cx = fx + fw / 2.0
            cy = fy + fh * 0.38          # 略高于人脸中心，把头发包进来
            target_s = max(fh * self.expand, 96.0)
            if self.cx is None:
                # 首次检测到：直接初始化
                self.cx, self.cy, self.s = cx, cy, target_s
                self._target_cx, self._target_cy = cx, cy
            else:
                # 目标门控：仅当位移超过噪声阈值时才更新跟随目标，
                # 检测框微抖不会移动目标；随后平滑始终向目标收敛。
                # 死区随画面宽度等比缩放（高分辨率下检测噪声也更大）
                dz = self.dead_zone * (w / 640.0)
                if (self._target_cx is None
                        or abs(cx - self._target_cx) > dz
                        or abs(cy - self._target_cy) > dz):
                    self._target_cx, self._target_cy = cx, cy
                dx = self._target_cx - self.cx
                dy = self._target_cy - self.cy
                speed = (abs(dx) + abs(dy)) / 2.0
                a = min(0.85, self.smooth + speed * 0.04)   # 位移越大越跟手
                self.cx += a * dx
                self.cy += a * dy
                # 尺寸缓慢收敛，避免忽大忽小
                self.s = self.s + 0.10 * (target_s - self.s)
            self.missing = 0
        else:
            self.missing += 1
            if self.cx is None:
                self.cx, self.cy = w / 2.0, h / 2.0
            if self.s is None:
                self.s = float(min(h, w))
            # 短暂漏检：保持位置与视野不动；连续跟丢后才缓慢拉远
            if self.missing > self.lost_threshold:
                self.s = min(self.s * 1.02 + 1.0, float(max(h, w)))
        s = int(round(self.s))
        s = max(48, min(s, min(h, w)))
        half = s // 2
        x0 = max(0, min(int(self.cx) - half, w - s))
        y0 = max(0, min(int(self.cy) - half, h - s))
        return x0, y0, s


# --------------------------------------------------------------------------
# 摄像头采集线程
# --------------------------------------------------------------------------
class CameraThread(QThread):
    frame_ready = Signal(object)   # BGRA ndarray (size×size×4)
    status = Signal(str)           # "ok" / "no_camera" / "demo"

    def __init__(self, config, demo=False, parent=None):
        super().__init__(parent)
        self.cfg = config
        self.demo = demo
        self._running = True
        self._lock = threading.Lock()
        self._size = int(config.get("size", 260))
        self._mirror = bool(config.get("mirror", True))
        self._green = bool(config.get("green_screen", False))
        self._auto = bool(config.get("auto_track", False))
        self._sharpen = bool(config.get("sharpen", True))
        # 手动取景参数（画面坐标系，仅 auto=False 时使用）
        self._manual = {"cx": None, "cy": None, "s": None}
        self._frame_dims = None
        self._capture_dims = None
        self.detector = FaceDetector() if cv2 is not None else None
        self.tracker = HeadTracker(config.get("expand", 1.7),
                                   config.get("smooth", 0.3),
                                   config.get("dead_zone", 4.0))
        self._cap = None
        self._camera_index = int(config.get("camera_index", 0))
        self._demo_t0 = time.time()
        # 虚拟背景：抠像器 + 后台推理线程（异步推理不阻塞画面帧率）
        self._bg = None
        self._bg_alpha = None      # 平滑后的 alpha（输入尺寸 N×N，float32）
        self._bg_lock = threading.Lock()
        self._bg_input = None      # 最新待抠像的裁切帧
        self._bg_event = threading.Event()
        self._bg_stop = threading.Event()
        self._bg_thread = None
        self._bg_img = None        # 背景图片缓存
        self._bg_img_path = ""
        self._bg_last_t = None     # 上次抠像完成时间（用于自适应平滑）

    # ---- 供 GUI 线程调用的配置写入 ----
    def set_output_size(self, v):
        with self._lock:
            self._size = max(96, min(720, int(v)))

    def set_mirror(self, v):
        with self._lock:
            self._mirror = bool(v)

    def set_camera_index(self, idx):
        with self._lock:
            self._camera_index = int(idx)

    def request_reconnect(self):
        with self._lock:
            self._cap = None

    def stop(self):
        self._running = False
        self._bg_stop.set()

    # ---- 自动捕捉 / 手动取景控制 ----
    def set_auto(self, on):
        """切换自动捕捉。关闭时以当前取景为起点进入手动模式；
        开启时从手动取景处无缝回到自动跟踪。"""
        with self._lock:
            self._auto = bool(on)
            if on and self._manual["cx"] is not None:
                self.tracker.cx = self._manual["cx"]
                self.tracker.cy = self._manual["cy"]
                self.tracker.s = self._manual["s"]
                self.tracker._target_cx = self._manual["cx"]
                self.tracker._target_cy = self._manual["cy"]
                self.tracker.missing = 0

    def auto_enabled(self):
        with self._lock:
            return self._auto

    def set_sharpen(self, on):
        with self._lock:
            self._sharpen = bool(on)

    def capture_dims(self):
        """当前实际采集分辨率 (w, h)，未采集到返回 None。"""
        return self._capture_dims

    def pan_manual_win(self, dx_win, dy_win):
        """手动模式：按窗口像素拖动量平移取景中心（内部换算为画面像素）。"""
        with self._lock:
            m = self._manual
            size = self._size
            s = m["s"]
        if s is None or size <= 0:
            return
        scale = s / float(size)
        with self._lock:
            m["cx"] = (m["cx"] or 0) + dx_win * scale
            m["cy"] = (m["cy"] or 0) + dy_win * scale

    def zoom_manual(self, factor):
        """手动模式：按系数缩放取景（>1 放大，<1 缩小），中心不变。"""
        with self._lock:
            m = self._manual
            if m["s"] is None:
                return
            dims = self._frame_dims
            max_s = min(dims) if dims else 2000.0
            m["s"] = max(96.0, min(m["s"] * factor, max_s))

    # ---- 虚拟背景 ----
    def set_bg_input_size(self, n):
        """切换抠像分辨率（256/384/512）：重建抠像器，清空缓存。"""
        n = max(128, min(1024, int(n)))
        self.cfg["bg_input_size"] = n
        with self._bg_lock:
            self._bg = None
            self._bg_alpha = None

    def set_bg_solidify(self, on):
        """防半透明开关：填实遮罩内部孔洞。"""
        self.cfg["bg_solidify"] = bool(on)
        with self._bg_lock:
            seg = self._bg
        if seg is not None:
            seg.solidify = bool(on)

    def set_bg_smooth_mode(self, mode):
        """画面稳定度：auto 自适应 / stable 固定更平滑 / fast 固定更灵敏。"""
        mode = mode if mode in ("auto", "stable", "fast") else "auto"
        self.cfg["bg_smooth_mode"] = mode
        if mode != "auto":
            with self._bg_lock:
                seg = self._bg
            if seg is not None:
                seg.set_ema(float(self.cfg.get("bg_ema", 0.5)))

    def _ensure_bg(self):
        """懒加载抠像器并启动后台推理线程（只启动一次）。"""
        if _bgseg_mod is None:
            return None
        with self._bg_lock:
            if self._bg is None:
                self._bg = _bgseg_mod.BgSegmenter(
                    _bgseg_mod.model_path(HERE),
                    input_size=int(self.cfg.get("bg_input_size", 384)),
                    solidify=bool(self.cfg.get("bg_solidify", True)))
            need_thread = (self._bg_thread is None
                           or not self._bg_thread.is_alive())
        if need_thread:
            self._bg_thread = threading.Thread(target=self._bg_worker,
                                               daemon=True)
            self._bg_thread.start()
        return self._bg

    def _bg_worker(self):
        """后台抠像线程：始终处理最新帧，推理慢了也不会拖慢画面。"""
        while not self._bg_stop.is_set():
            self._bg_event.wait(timeout=0.5)
            if self._bg_stop.is_set():
                break
            with self._bg_lock:
                crop = self._bg_input
                self._bg_input = None
                seg = self._bg
            self._bg_event.clear()
            if crop is None or seg is None:
                continue
            try:
                if not seg.loaded:
                    seg.available()     # 首次：加载模型（只会在后台线程发生）
                alpha = seg.segment(crop)
            except Exception:  # noqa: BLE001
                alpha = None
            if alpha is not None:
                with self._bg_lock:
                    self._bg_alpha = alpha
                # 自适应平滑：按实测更新间隔放宽/收紧遮罩平滑，压住滞后虚影
                now = time.time()
                if self._bg_last_t is not None:
                    interval = now - self._bg_last_t
                    if str(self.cfg.get("bg_smooth_mode", "auto")) == "auto":
                        seg.set_ema(_bgseg_mod.adaptive_ema(interval))
                self._bg_last_t = now

    def _load_bg_image(self):
        path = str(self.cfg.get("bg_image", "") or "")
        if not path or not os.path.exists(path):
            return None
        if path != self._bg_img_path or self._bg_img is None:
            # 支持中文路径：cv2.imread 在 Windows 下读不了中文路径
            self._bg_img = _bgseg_mod.load_image(path)
            self._bg_img_path = path
        return self._bg_img

    def _apply_bg(self, crop):
        """对裁剪画面套虚拟背景；未就绪时原样返回。"""
        if _bgseg_mod is None or crop is None or crop.size == 0:
            return crop
        seg = self._ensure_bg()
        if seg is None:
            return crop
        with self._bg_lock:
            self._bg_input = crop.copy()
            alpha = self._bg_alpha
        self._bg_event.set()
        # 模型首次加载/首帧推理还没完成时先显示原画面（不会阻塞画面）
        if not seg.loaded or alpha is None:
            return crop
        mode = str(self.cfg.get("bg_mode", "off"))
        img = self._load_bg_image() if mode == "image" else None
        try:
            return _bgseg_mod.composite(
                crop, alpha, mode,
                image=img,
                color=tuple(self.cfg.get("bg_color", [46, 49, 56])),
                blur_strength=float(self.cfg.get("bg_blur_strength", 1.0)),
                feather=float(self.cfg.get("bg_feather", 1.8)))
        except Exception:  # noqa: BLE001
            return crop

    def _manual_crop(self, frame_shape):
        """手动模式取景：从上次取景继续，未初始化则从当前跟踪状态/画面中心起步。"""
        h, w = frame_shape[:2]
        self._frame_dims = (h, w)
        m = self._manual
        if m["cx"] is None:
            if self.tracker.cx is not None:
                m["cx"], m["cy"], m["s"] = self.tracker.cx, self.tracker.cy, self.tracker.s
            else:
                m["cx"], m["cy"], m["s"] = w / 2.0, h / 2.0, min(h, w) * 0.9
        # 中心限制在可容纳取景框的范围内
        s = int(round(m["s"]))
        s = max(48, min(s, min(h, w)))
        half = s // 2
        m["cx"] = max(half, min(m["cx"], w - half))
        m["cy"] = max(half, min(m["cy"], h - half))
        x0 = int(m["cx"]) - half
        y0 = int(m["cy"]) - half
        return x0, y0, s

    def _open_camera(self):
        idx = self._camera_index
        # 按分辨率从高到低尝试，取摄像头支持的最高画质（iVCam 通常可达 720p/1080p）
        candidates = [(1920, 1080), (1280, 720), (960, 540), (640, 480)]
        for w, h in candidates:
            try:
                cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap = cv2.VideoCapture(idx)
                if not cap.isOpened():
                    return None
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
                cap.set(cv2.CAP_PROP_FPS, 30)
                got_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                got_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                if got_w >= 640 and got_h >= 360:
                    return cap
                cap.release()
            except Exception:  # noqa: BLE001
                continue
        return None

    def _demo_frame(self):
        """生成一张带“假头”的演示画面，返回 (bgr, face_box)。"""
        t = time.time() - self._demo_t0
        w, h = 640, 480
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        # 背景渐变（逐通道赋值，避免广播形状问题）
        yy = np.linspace(40, 120, h, dtype=np.uint8).reshape(-1, 1)
        frame[:, :, 0] = yy            # B
        frame[:, :, 1] = yy // 2 + 30  # G
        frame[:, :, 2] = 60            # R
        # 头部缓慢移动
        hx = int(w / 2 + 120 * np.sin(t * 0.6))
        hy = int(h / 2 + 60 * np.sin(t * 0.9 + 1.0))
        r = 55
        cv2.circle(frame, (hx, hy), r, (200, 170, 150), -1)     # 脸
        cv2.circle(frame, (hx, hy - r + 8), r - 6, (70, 60, 50), -1)  # 头发
        cv2.circle(frame, (hx - 22, hy - 4), 7, (20, 20, 20), -1)     # 眼睛
        cv2.circle(frame, (hx + 22, hy - 4), 7, (20, 20, 20), -1)
        face = (hx - r, hy - r, 2 * r, 2 * r)
        return frame, face

    def run(self):
        if self.demo:
            self.status.emit("demo")
        else:
            self.status.emit("no_camera")
        while self._running:
            if self.demo:
                frame, face = self._demo_frame()
                self._emit(frame, face)
                time.sleep(0.033)
                continue
            with self._lock:
                size = self._size
                mirror = self._mirror
                auto = self._auto
            if self._cap is None:
                self._cap = self._open_camera()
                if self._cap is None or not self._cap.isOpened():
                    self.status.emit("no_camera")
                    self._cap = None
                    time.sleep(1.0)
                    continue
                self.status.emit("ok")
            ok, frame = self._cap.read()
            if not ok or frame is None:
                # 摄像头被占用/断流 → 尝试重连
                try:
                    self._cap.release()
                except Exception:  # noqa: BLE001
                    pass
                self._cap = None
                self.status.emit("no_camera")
                time.sleep(1.0)
                continue
            if mirror:
                frame = cv2.flip(frame, 1)
            self._capture_dims = (frame.shape[1], frame.shape[0])
            if auto and self.detector is not None:
                face = self._detect(frame)
            else:
                face = None
            self._emit(frame, face)
            time.sleep(0.016)  # ~60fps 上限，够用且省 CPU

    def _detect(self, frame):
        """人脸检测：大画面先缩小再检测（省 CPU），检测框换算回原图坐标。"""
        h, w = frame.shape[:2]
        if w > 480:
            dw = 480
            dh = max(1, int(round(h * dw / w)))
            small = cv2.resize(frame, (dw, dh), interpolation=cv2.INTER_AREA)
        else:
            small, dw, dh = frame, w, h
        face = self.detector.detect(small) if self.detector else None
        if face is not None and small is not frame:
            x, y, fw, fh = face
            k = w / float(dw)
            face = (x * k, y * k, fw * k, fh * k)
        return face

    def _emit(self, frame, face):
        with self._lock:
            size = self._size
            auto = self._auto
            sharpen = self._sharpen
        if auto:
            x0, y0, s = self.tracker.update(face, frame.shape)
        else:
            x0, y0, s = self._manual_crop(frame.shape)
        crop = frame[y0:y0 + s, x0:x0 + s]
        if str(self.cfg.get("bg_mode", "off")) in ("blur", "image", "solid"):
            crop = self._apply_bg(crop)
        try:
            bgra = make_circle_bgra(crop, size, sharpen=sharpen)
        except Exception:  # noqa: BLE001
            bgra = np.zeros((size, size, 4), dtype=np.uint8)
        dump_dir = os.environ.get("HEADCAM_DUMP_DIR")
        if dump_dir:
            self._dump_count = getattr(self, "_dump_count", 0) + 1
            if self._dump_count % 30 == 1:
                try:
                    os.makedirs(dump_dir, exist_ok=True)
                    cv2.imwrite(os.path.join(dump_dir, f"frame_{self._dump_count:05d}.png"),
                                bgra)
                except Exception:  # noqa: BLE001
                    pass
        self.frame_ready.emit(bgra)


# --------------------------------------------------------------------------
# 圆形悬浮窗
# --------------------------------------------------------------------------
class CircleWindow(QWidget):
    def __init__(self, config, demo=False):
        super().__init__()
        self.cfg = config
        self.demo = demo
        self._size = int(config.get("size", 160))
        self._mirror = bool(config.get("mirror", True))
        self._green = bool(config.get("green_screen", False))
        self._topmost = bool(config.get("topmost", True))
        self._auto_track = bool(config.get("auto_track", True))
        self._image = None          # QImage
        self._placeholder = True
        self._drag = None           # 左键拖动(自动模式=移动窗口)
        self._pan_last = None       # 左键拖动(手动模式=移动画面)
        self._rdrag = None          # 右键拖动(移动窗口)
        self._menu_press = None     # 右键按下位置(判断菜单/拖动)
        self._probe = None          # 摄像头探测线程
        self._keyshow = None        # 可选组件：按键显示

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._topmost:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(APP_NAME)
        self.setFixedSize(self._size, self._size)

        self._worker = CameraThread(config, demo=demo)
        self._worker.frame_ready.connect(self._on_frame)
        self._worker.status.connect(self._on_status)
        self._worker.start()

        # 防抖保存位置
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._persist_position)

        if config.get("x") is not None and config.get("y") is not None:
            self.move(int(config["x"]), int(config["y"]))
        else:
            self._place_default()
        self.show()

    # ---------------- 外部控制 ----------------
    def set_topmost(self, on):
        self._topmost = bool(on)
        self.cfg["topmost"] = self._topmost
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._topmost:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()
        save_config(self.cfg)

    def set_mirror(self, on):
        self._mirror = bool(on)
        self.cfg["mirror"] = self._mirror
        self._worker.set_mirror(self._mirror)
        save_config(self.cfg)

    def set_auto_track(self, on):
        """自动捕捉总开关。关闭后进入手动取景模式：
        Ctrl+左键拖动=移动画面，滚轮=缩放画面；左键拖动始终=移动窗口。"""
        self._auto_track = bool(on)
        self.cfg["auto_track"] = self._auto_track
        self._worker.set_auto(self._auto_track)
        save_config(self.cfg)

    def set_green(self, on):
        self._green = bool(on)
        self.cfg["green_screen"] = self._green
        self.update()
        save_config(self.cfg)

    def set_sharpen(self, on):
        self.cfg["sharpen"] = bool(on)
        self._worker.set_sharpen(bool(on))
        save_config(self.cfg)

    def set_size(self, v):
        v = max(96, min(720, int(v)))
        self._size = v
        self.cfg["size"] = v
        self.setFixedSize(v, v)
        self._worker.set_output_size(v)
        self.update()
        save_config(self.cfg)

    def set_camera_index(self, idx):
        self.cfg["camera_index"] = int(idx)
        self._worker.set_camera_index(int(idx))
        self._worker.request_reconnect()
        save_config(self.cfg)

    # 跟踪灵敏度预设：值越小越稳（防抖），越大越跟手
    SMOOTH_PRESETS = {
        "稳定": {"smooth": 0.12, "dead_zone": 6.0},
        "标准": {"smooth": 0.30, "dead_zone": 4.0},
        "灵敏": {"smooth": 0.50, "dead_zone": 2.0},
    }

    def set_smooth_preset(self, name):
        p = self.SMOOTH_PRESETS.get(name)
        if not p:
            return
        self.cfg["smooth"] = p["smooth"]
        self.cfg["dead_zone"] = p["dead_zone"]
        tr = self._worker.tracker
        tr.smooth = p["smooth"]
        tr.dead_zone = p["dead_zone"]
        save_config(self.cfg)

    # ---------------- 虚拟背景 ----------------
    BG_COLOR_PRESETS = (
        ("深灰", (46, 49, 56)),
        ("浅灰", (235, 235, 235)),
        ("蓝色", (40, 80, 160)),
        ("绿色", (40, 160, 70)),
        ("白色", (250, 250, 250)),
    )
    # 内置背景图（随程序打包，AI 生成，见 backgrounds/NOTICE）
    BG_BUILTIN = (
        ("书房背景", "study.png"),
        ("客厅背景", "living.png"),
    )

    def _builtin_bg_path(self, name):
        return os.path.join(HERE, "backgrounds", name)

    def set_bg_mode(self, mode, image=None, color=None):
        """切换虚拟背景：off / blur / image / solid。"""
        mode = mode if mode in ("off", "blur", "image", "solid") else "off"
        self.cfg["bg_mode"] = mode
        if image is not None:
            self.cfg["bg_image"] = str(image)
        if color is not None:
            self.cfg["bg_color"] = [int(c) for c in color]
        save_config(self.cfg)

    def _set_bg_input_size(self, n):
        """切换抠像分辨率（256/384/512），性能不足时调低。"""
        self._worker.set_bg_input_size(n)
        save_config(self.cfg)

    def _set_bg_solidify(self, on):
        """防半透明：填实遮罩内部孔洞（异常光照下背景不透出）。"""
        self._worker.set_bg_solidify(bool(on))
        save_config(self.cfg)

    BG_SMOOTH_LABELS = {"auto": "自动", "stable": "稳定优先", "fast": "跟手优先"}

    def set_smooth_mode(self, mode):
        """画面稳定度：auto 自适应 / stable 更平滑但稍慢 / fast 更灵敏。"""
        mode = mode if mode in ("auto", "stable", "fast") else "auto"
        self.cfg["bg_smooth_mode"] = mode
        if mode == "stable":
            self.cfg["bg_ema"] = 0.70
            self.cfg["bg_feather"] = 2.5
        elif mode == "fast":
            self.cfg["bg_ema"] = 0.30
            self.cfg["bg_feather"] = 1.2
        else:
            self.cfg["bg_ema"] = 0.50
            self.cfg["bg_feather"] = 1.8
        self._worker.set_bg_smooth_mode(mode)
        save_config(self.cfg)

    def _choose_bg_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.set_bg_mode("image", image=path)

    def _choose_bg_color(self):
        cur = QColor(*self.cfg.get("bg_color", [46, 49, 56]))
        c = QColorDialog.getColor(cur, self, "选择背景颜色")
        if c.isValid():
            self.set_bg_mode("solid",
                             color=(c.red(), c.green(), c.blue()))

    def _place_default(self):
        """默认位置：屏幕右下角（直播时圆窗不挡中间画面）。"""
        scr = QGuiApplication.primaryScreen()
        if scr:
            geo = scr.availableGeometry()
            margin = 24
            self.move(geo.right() - self._size - margin,
                      geo.bottom() - self._size - margin)

    # ---------------- 信号 ----------------
    def _on_frame(self, bgra):
        h, w = bgra.shape[:2]
        img = QImage(bgra.data, w, h, bgra.strides[0],
                     QImage.Format.Format_ARGB32)
        self._image = img.copy()
        self._placeholder = False
        self.update()

    def _on_status(self, status):
        if status in ("no_camera",):
            self._placeholder = True
            self.update()

    # ---------------- 绘制 ----------------
    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._green:
            painter.fillRect(self.rect(), QColor(0, 255, 0))
        if self._image is not None and not self._placeholder:
            painter.drawImage(self.rect(), self._image)
        else:
            painter.setBrush(QColor(40, 40, 40, 200))
            painter.setPen(QPen(QColor(255, 255, 255, 160), 2))
            painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
            painter.setPen(QColor(255, 255, 255, 220))
            font = QFont("Microsoft YaHei", 9)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "未检测到摄像头\n请启动 iVCam 后\n右键菜单重新连接")

    # ---------------- 交互 ----------------
    def mousePressEvent(self, event):  # noqa: N802
        gpos = event.globalPosition().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            if not self._auto_track and ctrl:
                # 手动模式 + Ctrl：移动画面取景
                self._pan_last = gpos
            else:
                # 左键拖动 = 移动窗口（两种模式都一样）
                self._drag = gpos - self.frameGeometry().topLeft()
        elif event.button() == Qt.MouseButton.RightButton:
            # 右键：按住拖动 = 移动窗口；原地松开 = 弹出菜单
            self._rdrag = gpos - self.frameGeometry().topLeft()
            self._menu_press = gpos

    def mouseMoveEvent(self, event):  # noqa: N802
        gpos = event.globalPosition().toPoint()
        if self._rdrag is not None and (event.buttons() & Qt.MouseButton.RightButton):
            self.move(gpos - self._rdrag)
            self._save_timer.start(500)
            self._menu_press = None  # 已拖动，松开时不再弹菜单
            return
        if (event.buttons() & Qt.MouseButton.LeftButton):
            if self._drag is not None:
                self.move(gpos - self._drag)
                self._save_timer.start(500)
            elif self._pan_last is not None:
                d = gpos - self._pan_last
                self._worker.pan_manual_win(d.x(), d.y())
                self._pan_last = gpos

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self._pan_last = None
            self._persist_position()
        elif event.button() == Qt.MouseButton.RightButton:
            was_press = self._menu_press
            self._rdrag = None
            self._menu_press = None
            if was_press is not None and (event.globalPosition().toPoint() - was_press).manhattanLength() < 6:
                self._show_menu(event.globalPosition().toPoint())

    def wheelEvent(self, event):  # noqa: N802
        delta = event.angleDelta().y()
        if self._auto_track:
            step = 16 if delta > 0 else -16
            self.set_size(self._size + step)
        else:
            factor = 1.1 if delta > 0 else 1.0 / 1.1
            self._worker.zoom_manual(factor)

    def closeEvent(self, event):  # noqa: N802
        self._close_keyshow()
        self._persist_position()
        self._worker.stop()
        self._worker.wait(2000)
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

    def _persist_position(self):
        pos = self.pos()
        self.cfg["x"] = int(pos.x())
        self.cfg["y"] = int(pos.y())
        save_config(self.cfg)

    # ---------------- 右键菜单 ----------------
    def _show_menu(self, gpos):
        menu = QMenu(self)

        # 显示当前实际采集分辨率，方便确认画质来源
        dims = self._worker.capture_dims()
        if dims:
            info = QAction(f"输入画面: {dims[0]}×{dims[1]}", self)
            info.setEnabled(False)
            menu.addAction(info)
            menu.addSeparator()

        tools = getattr(self, "tools", None)

        act_auto = QAction("自动捕捉(跟随头部)", self)
        act_auto.setCheckable(True)
        act_auto.setChecked(self._auto_track)
        act_auto.toggled.connect(self.set_auto_track)

        act_top = QAction("窗口置顶", self)
        act_top.setCheckable(True)
        act_top.setChecked(self._topmost)
        act_top.toggled.connect(self.set_topmost)

        act_mirror = QAction("镜像画面", self)
        act_mirror.setCheckable(True)
        act_mirror.setChecked(self._mirror)
        act_mirror.toggled.connect(self.set_mirror)

        act_green = QAction("绿幕模式(OBS抠像)", self)
        act_green.setCheckable(True)
        act_green.setChecked(self._green)
        act_green.toggled.connect(self.set_green)

        act_sharpen = QAction("画面锐化", self)
        act_sharpen.setCheckable(True)
        act_sharpen.setChecked(bool(self.cfg.get("sharpen", True)))
        act_sharpen.toggled.connect(self.set_sharpen)

        menu.addAction(act_auto)
        menu.addAction(act_top)
        menu.addAction(act_mirror)
        menu.addAction(act_green)
        menu.addAction(act_sharpen)

        # 虚拟背景（人像抠像换背景）
        bg_mode = str(self.cfg.get("bg_mode", "off"))
        bg_menu = menu.addMenu("虚拟背景")
        act_bg_off = bg_menu.addAction("关闭")
        act_bg_off.setCheckable(True)
        act_bg_off.setChecked(bg_mode == "off")
        act_bg_off.triggered.connect(lambda _=False: self.set_bg_mode("off"))
        act_bg_blur = bg_menu.addAction("背景虚化（模糊）")
        act_bg_blur.setCheckable(True)
        act_bg_blur.setChecked(bg_mode == "blur")
        act_bg_blur.triggered.connect(lambda _=False: self.set_bg_mode("blur"))
        act_bg_img = bg_menu.addAction("选择背景图片…")
        act_bg_img.setCheckable(True)
        act_bg_img.setChecked(bg_mode == "image")
        act_bg_img.triggered.connect(self._choose_bg_image)
        builtin_menu = bg_menu.addMenu("内置背景")
        cur_bg_path = str(self.cfg.get("bg_image", "") or "")
        for label, filename in self.BG_BUILTIN:
            bpath = self._builtin_bg_path(filename)
            act = builtin_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bg_mode == "image" and cur_bg_path == bpath)
            act.triggered.connect(
                lambda _=False, bp=bpath: self.set_bg_mode("image", image=bp))
        act_bg_solid = bg_menu.addAction("防止半透明穿帮（推荐开）")
        act_bg_solid.setCheckable(True)
        act_bg_solid.setChecked(bool(self.cfg.get("bg_solidify", True)))
        act_bg_solid.toggled.connect(self._set_bg_solidify)
        color_menu = bg_menu.addMenu("纯色背景")
        cur_rgb = tuple(self.cfg.get("bg_color", [46, 49, 56]))
        for label, rgb in self.BG_COLOR_PRESETS:
            act = color_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bg_mode == "solid" and cur_rgb == rgb)
            act.triggered.connect(
                lambda _=False, rgb=rgb: self.set_bg_mode("solid", color=rgb))
        act_bg_custom = color_menu.addAction("自定义颜色…")
        act_bg_custom.triggered.connect(self._choose_bg_color)
        # 抠像分辨率（性能相关，帧率不足时调低）
        cur_n = int(self.cfg.get("bg_input_size", 384))
        perf_menu = bg_menu.addMenu(f"抠像分辨率（当前 {cur_n}）")
        for n, label in ((256, "256（最快）"), (384, "384（平衡）"),
                         (512, "512（最清晰）")):
            act = perf_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(cur_n == n)
            act.triggered.connect(
                lambda _=False, nv=n: self._set_bg_input_size(nv))
        # 画面稳定度（延迟/虚影调节）
        cur_sm = str(self.cfg.get("bg_smooth_mode", "auto"))
        smooth_menu = bg_menu.addMenu(
            "画面稳定度（当前 %s）"
            % self.BG_SMOOTH_LABELS.get(cur_sm, "自动"))
        for label, key in (("自动（推荐）", "auto"),
                           ("稳定优先（更平滑）", "stable"),
                           ("跟手优先（更灵敏）", "fast")):
            act = smooth_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(cur_sm == key)
            act.triggered.connect(
                lambda _=False, k=key: self.set_smooth_mode(k))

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

        size_menu = menu.addMenu("画面大小")
        for label, v in (("很小 (120)", 120), ("默认 (160)", 160),
                         ("中 (240)", 240), ("大 (360)", 360),
                         ("特大 (480)", 480)):
            act = size_menu.addAction(label)
            act.triggered.connect(lambda _=False, vv=v: self.set_size(vv))

        track_menu = menu.addMenu("跟踪灵敏度")
        cur_smooth = float(self.cfg.get("smooth", 0.3))
        for label, p in self.SMOOTH_PRESETS.items():
            act = track_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(p["smooth"] - cur_smooth) < 0.01)
            act.triggered.connect(
                lambda _=False, name=label: self.set_smooth_preset(name))

        cam_menu = menu.addMenu("摄像头")
        probe = QAction("扫描可用摄像头…", self)
        probe.triggered.connect(lambda: self._start_probe(cam_menu))
        cam_menu.addAction(probe)
        for i in range(8):
            act = cam_menu.addAction(f"摄像头 {i}")
            act.setCheckable(True)
            act.setChecked(int(self.cfg.get("camera_index", 0)) == i)
            act.triggered.connect(lambda _=False, ii=i: self.set_camera_index(ii))

        menu.addSeparator()
        act_re = QAction("重新连接摄像头", self)
        act_re.triggered.connect(self._worker.request_reconnect)
        menu.addAction(act_re)

        if not self._auto_track:
            hint = QAction("手动模式：Ctrl+左键拖动=移动画面，滚轮=缩放画面；左键拖动=移动窗口", self)
            hint.setEnabled(False)
            menu.addAction(hint)

        tools = getattr(self, "tools", None)
        if tools is not None:
            menu.addSeparator()
            act_tp = QAction("打开/关闭 提词器", self)
            act_tp.triggered.connect(tools.toggle_tp)
            menu.addAction(act_tp)
            act_ks = QAction("打开/关闭 按键显示", self)
            act_ks.triggered.connect(tools.toggle_keyshow)
            menu.addAction(act_ks)

        menu.addSeparator()
        act_close = QAction("关闭摄像头窗口", self)
        act_close.triggered.connect(self.close)
        menu.addAction(act_close)
        act_quit = QAction("退出全部", self)
        act_quit.triggered.connect(
            tools.quit_all if tools is not None else QApplication.instance().quit)
        menu.addAction(act_quit)

        menu.exec(gpos)

    # 异步探测可用摄像头（避免卡界面）
    def _start_probe(self, cam_menu):
        if self._probe is not None and self._probe.isRunning():
            return
        self._probe = _CameraProbeThread()
        self._probe.finished_ok.connect(
            lambda ok_list: self._update_cam_menu(cam_menu, ok_list))
        self._probe.start()

    def _update_cam_menu(self, cam_menu, ok_list):
        cam_menu.clear()
        for i in range(8):
            name = f"摄像头 {i}" + (" ✓可用" if i in ok_list else "")
            act = cam_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(int(self.cfg.get("camera_index", 0)) == i)
            act.triggered.connect(lambda _=False, ii=i: self.set_camera_index(ii))


class _CameraProbeThread(QThread):
    finished_ok = Signal(list)

    def run(self):
        ok_list = []
        if cv2 is not None:
            for i in range(8):
                try:
                    cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
                    if cap.isOpened():
                        ok, _ = cap.read()
                        if ok:
                            ok_list.append(i)
                    cap.release()
                except Exception:  # noqa: BLE001
                    pass
        self.finished_ok.emit(ok_list)


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------
def main():
    args = [a for a in sys.argv[1:]]
    if "--reset" in args and os.path.exists(CONFIG_PATH):
        os.remove(CONFIG_PATH)
        print("[HeadCam] 配置已重置")
    demo = "--demo" in args

    if QApplication is None:
        print("缺少依赖 PySide6 / opencv-python。请先运行 install.bat。")
        sys.exit(1)

    cfg = load_config()
    for i, a in enumerate(args):
        if a == "--camera" and i + 1 < len(args):
            try:
                cfg["camera_index"] = int(args[i + 1])
            except ValueError:
                pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    win = CircleWindow(cfg, demo=demo)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
