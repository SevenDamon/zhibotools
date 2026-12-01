#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""虚拟背景：MODNet 人像抠像（ONNX Runtime）+ 时间平滑 + 背景合成。

模型: models/modnet_photographic_portrait_matting.onnx（Apache-2.0，
见 models/NOTICE）。设计要点：
  * 抠像按“缩小输入 + 帧间指数平滑”运行，遮罩抖动小、边缘稳定；
  * 推理可放在后台线程异步执行，主画面保持摄像头帧率；
  * 背景支持：虚化（对原画面高斯模糊）、图片、纯色。
"""
import os

import numpy as np

try:
    import cv2
except Exception:  # noqa: BLE001
    cv2 = None

MODEL_REL = os.path.join("models", "modnet_photographic_portrait_matting.onnx")


def model_path(headcam_dir):
    return os.path.join(headcam_dir, MODEL_REL)


class BgSegmenter:
    """人像抠像器。懒加载模型；不可用时 available() 为 False 并给出原因。"""

    def __init__(self, path, input_size=384, threads=0, ema=0.65,
                 solidify=True):
        self.path = path
        self.input_size = max(128, min(1024, int(input_size)))
        self.threads = max(0, int(threads))
        self.ema = max(0.0, min(0.95, float(ema)))
        self.solidify = bool(solidify)   # 防半透明：填实遮罩内部孔洞
        self.error = ""
        self._sess = None
        self._input_name = None
        self._alpha = None      # EMA 平滑后的 alpha，输入尺寸 float32 (N,N)

    def available(self):
        if self._sess is not None:
            return True
        if cv2 is None:
            self.error = "OpenCV 不可用"
            return False
        if not os.path.exists(self.path):
            self.error = f"模型文件不存在: {self.path}"
            return False
        try:
            import onnxruntime as ort
        except Exception as e:  # noqa: BLE001
            self.error = f"缺少 onnxruntime（pip install onnxruntime）：{e}"
            return False
        try:
            so = ort.SessionOptions()
            if self.threads > 0:
                so.intra_op_num_threads = self.threads
            self._sess = ort.InferenceSession(
                self.path, so, providers=["CPUExecutionProvider"])
            self._input_name = self._sess.get_inputs()[0].name
        except Exception as e:  # noqa: BLE001
            self.error = f"模型加载失败：{e}"
            self._sess = None
            return False
        return True

    @property
    def loaded(self):
        return self._sess is not None

    def reset(self):
        self._alpha = None

    def set_ema(self, v):
        self.ema = max(0.0, min(0.95, float(v)))

    def segment(self, bgr):
        """对一帧 BGR（任意尺寸）推理，更新平滑后的 alpha（输入尺寸），
        返回该 alpha 的副本（N×N float32 0~1）；失败返回 None。"""
        if not self.available():
            return None
        h, w = bgr.shape[:2]
        if h < 8 or w < 8:
            return None
        n = self.input_size
        small = cv2.resize(bgr, (n, n), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        x = (rgb.astype(np.float32) / 255.0 - 0.5) / 0.5
        x = np.transpose(x, (2, 0, 1))[None]
        try:
            out = self._sess.run(None, {self._input_name: x})[0]
        except Exception:  # noqa: BLE001
            return None
        a = np.asarray(out).reshape(n, n).astype(np.float32)
        np.clip(a, 0.0, 1.0, out=a)
        if self.solidify:
            a = solidify_alpha(a)
        if self._alpha is None or self._alpha.shape != a.shape:
            self._alpha = a.copy()
        else:
            # 时间平滑：新遮罩按 (1-ema) 权重混入，减少帧间抖动/闪烁
            self._alpha = self._alpha * self.ema + a * (1.0 - self.ema)
        return self._alpha.copy()

    def current_alpha(self, w, h):
        """取当前平滑 alpha 并缩放到 (w, h)；尚未推理时返回 None。"""
        if self._alpha is None or cv2 is None:
            return None
        return np.clip(cv2.resize(self._alpha, (w, h),
                                  interpolation=cv2.INTER_LINEAR), 0.0, 1.0)


def adaptive_ema(interval, tau=0.15):
    """按抠像更新间隔自适应平滑系数，把遮罩滞后控制在 ~tau 秒。

    更新越快（间隔越小）可以越平滑；更新慢时必须放松平滑，否则
    遮罩跟不上动作，合成画面会出现“虚影/拖尾”。
    """
    try:
        interval = max(0.02, float(interval))
    except Exception:  # noqa: BLE001
        interval = 0.1
    return max(0.15, min(0.85, 1.0 - interval / max(0.05, float(tau))))


def solidify_alpha(a, th=0.25, close_frac=0.06):
    """填洞：把人像内部的“半透明空洞”填实，避免背景从人脸透出来。

    光照异常（如红光、偏暗）时抠像模型可能在人脸内部输出低值，
    导致人像半透明、背景透出。做法：低于阈值算背景 → 闭运算补小缺口 →
    把被人像包围的封闭孔洞填满 → 用软边（高斯）融合回原遮罩，
    保证内部不透明、边缘仍是柔和过渡。a 为 float32 (N,N) 0~1。
    """
    if a is None or cv2 is None:
        return a
    n = a.shape[0]
    bin_ = (a >= th).astype(np.uint8)
    k = max(3, int(round(n * close_frac)))
    if k % 2 == 0:
        k += 1
    bin_ = cv2.morphologyEx(bin_, cv2.MORPH_CLOSE,
                            np.ones((k, k), np.uint8))
    # 从图像边界洪泛标记“外部”，剩下的反值区域就是被人像包围的孔洞
    inv = (1 - bin_).astype(np.uint8)
    flood = inv.copy()
    h, w = inv.shape
    mask = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, mask, (0, 0), 2)
    holes = (flood == 1).astype(np.uint8)
    bin_ = np.maximum(bin_, holes)
    soft = cv2.GaussianBlur(bin_.astype(np.float32), (0, 0),
                            sigmaX=max(1.0, n * 0.004))
    return np.clip(np.maximum(a, soft), 0.0, 1.0)


def load_image(path):
    """读取图片（支持中文/Unicode 路径）。

    Windows 下 cv2.imread 使用 ANSI 路径，遇到中文路径会静默失败，
    因此改用 numpy 读字节 + cv2.imdecode。失败返回 None。"""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:  # noqa: BLE001
        return None


def cover_resize(img, w, h):
    """把背景图按“铺满”缩放到 w×h（居中裁剪），返回 BGR 图。"""
    ih, iw = img.shape[:2]
    scale = max(w / float(iw), h / float(ih))
    nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0 = (nw - w) // 2
    y0 = (nh - h) // 2
    return r[y0:y0 + h, x0:x0 + w]


def make_bg(crop_bgr, mode, image=None, color=(46, 49, 56), blur_strength=1.0):
    """按模式生成背景画面（与 crop 同尺寸的 BGR）。
    mode: blur / image / solid；image 为 None 时回退到 blur。"""
    h, w = crop_bgr.shape[:2]
    if mode == "image" and image is not None:
        return cover_resize(image, w, h)
    if mode == "solid":
        bg = np.empty_like(crop_bgr)
        # 配置里的颜色是 RGB，OpenCV 画布是 BGR
        bg[:] = np.asarray(color, dtype=np.uint8)[::-1]
        return bg
    sigma = max(4.0, min(h, w) / 22.0 * max(0.2, float(blur_strength)))
    return cv2.GaussianBlur(crop_bgr, (0, 0), sigmaX=sigma, sigmaY=sigma)


def feather_alpha(alpha, strength=2.5):
    """边缘羽化：对 alpha 做轻量高斯模糊，柔化抠像边缘。"""
    if cv2 is None or strength <= 0:
        return alpha
    sigma = max(0.6, float(strength))
    return cv2.GaussianBlur(alpha, (0, 0), sigmaX=sigma, sigmaY=sigma)


def composite(crop_bgr, alpha, mode, image=None, color=(46, 49, 56),
              blur_strength=1.0, feather=2.5):
    """按 alpha 把背景叠加到人像后面，返回合成后的 BGR 图。
    alpha 尺寸必须与 crop 一致（0~1 float32）。"""
    if alpha is None:
        return crop_bgr
    h, w = crop_bgr.shape[:2]
    if alpha.shape != (h, w):
        alpha = np.clip(cv2.resize(alpha, (w, h),
                                   interpolation=cv2.INTER_LINEAR), 0, 1)
    alpha = feather_alpha(alpha, feather)
    bg = make_bg(crop_bgr, mode, image=image, color=color,
                 blur_strength=blur_strength)
    a = alpha[..., None]
    out = (crop_bgr.astype(np.float32) * a
           + bg.astype(np.float32) * (1.0 - a))
    return np.clip(out, 0, 255).astype(np.uint8)
