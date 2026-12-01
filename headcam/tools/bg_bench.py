#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""虚拟背景性能检测：测这台电脑的人像抠像帧率，并给出推荐参数。

运行: headcam\\背景性能检测.bat  或  python headcam\\tools\\bg_bench.py
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
if os.path.isdir(os.path.join(HERE, "pylibs")):
    sys.path.insert(0, os.path.join(HERE, "pylibs"))

try:
    import cv2  # noqa: F401
except ImportError:
    print("缺少 OpenCV，请先运行 headcam\\install.bat")
    sys.exit(1)

from bgseg import BgSegmenter, model_path  # noqa: E402


def cpu_name():
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.kernel32.GetEnvironmentVariableW(
            "PROCESSOR_IDENTIFIER", buf, 256)
        return buf.value
    except Exception:  # noqa: BLE001
        return ""


def main():
    path = model_path(HERE)
    if not os.path.exists(path):
        print("模型文件不存在:", path)
        print("请先运行 headcam\\install.bat 或确认 models/ 目录完整。")
        return 1
    print("CPU:", cpu_name() or "unknown", "| 逻辑线程:", os.cpu_count())
    print("模型:", os.path.basename(path),
          "| %.1f MB" % (os.path.getsize(path) / 1e6))
    print()
    results = {}
    for size in (256, 384, 512):
        seg = BgSegmenter(path, input_size=size)
        if not seg.available():
            print("加载失败:", seg.error)
            return 1
        frame = (np.random.rand(480, 480, 3) * 255).astype(np.uint8)
        for _ in range(2):
            seg.segment(frame)
        ts = []
        for _ in range(8):
            t0 = time.perf_counter()
            seg.segment(frame)
            ts.append((time.perf_counter() - t0) * 1000)
        avg = sum(ts) / len(ts)
        fps = 1000.0 / avg
        results[size] = fps
        print("  输入 %dx%d: %6.1f ms/帧  ≈ %4.1f fps" % (size, size, avg, fps))
    print()
    best = None
    for size in (512, 384, 256):
        if results.get(size, 0) >= 15:
            best = size
            break
    if best is None:
        best = 256
    print("推荐参数: 抠像分辨率 = %d" % best)
    if results.get(256, 0) < 12:
        print("  警告: 帧率偏低（CPU 负载过高）。建议先关闭其他占用 CPU 的程序；"
              "背景更新会变慢，但人像画面本身仍保持摄像头帧率。")
    else:
        print("  提示: 建议先用「背景虚化」模式试播——它对轻微穿帮最不敏感。")
    print("  修改方法: 圆形窗口右键 → 虚拟背景 → 抠像分辨率。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
