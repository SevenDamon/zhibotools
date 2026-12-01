# -*- coding: utf-8 -*-
"""Download wheels from PyPI and unpack them into headcam/pylibs (bypasses pip,
whose temp-file handling is broken on this machine)."""
import json
import os
import sys
import sysconfig
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHEELS_DIR = os.path.join(ROOT, "wheels")
LIBS_DIR = os.path.join(ROOT, "pylibs")

PACKAGES = [
    ("numpy", None),                     # latest cp314 win_amd64
    ("opencv-contrib-python", "5.0.0.93"),
    ("PySide6", "6.11.1"),
    ("PySide6-Essentials", "6.11.1"),
    ("PySide6-Addons", "6.11.1"),
    ("shiboken6", "6.11.1"),
    ("onnxruntime", None),               # 虚拟背景人像抠像推理
]

UA = {"User-Agent": "dsh-fetch/1.0"}


def get_json(url, tries=5):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.load(urllib.request.urlopen(req, timeout=60))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise last


def pick_wheel(data):
    """Choose a win_amd64 wheel that works on this CPython (exact > abi3 > py3)."""
    ver = sys.version_info
    free_threaded = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))
    tag = f"cp{ver.major}{ver.minor}"
    best = None  # (rank, filename, url)
    for f in data["urls"]:
        fn = f["filename"]
        if "win_amd64" not in fn:
            continue
        if f"-{tag}t-" in fn and not free_threaded:
            continue  # free-threaded build, incompatible with this runtime
        rank = None
        if f"-{tag}-" in fn:
            rank = 0
        elif "-abi3-" in fn:
            rank = 1
        elif "-py3-none-" in fn or "-py2.py3-none-" in fn:
            rank = 2
        if rank is None:
            continue
        if best is None or rank < best[0]:
            best = (rank, fn, f["url"])
    return (best[1], best[2]) if best else (None, None)


def download(url, dest, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
                while True:
                    chunk = r.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
            if os.path.getsize(dest) > 0:
                return True
        except Exception as e:  # noqa: BLE001
            print(f"  retry {i + 1}: {e}")
            time.sleep(2 * (i + 1))
    return False


def fetch_model():
    """下载 YuNet 人脸检测 ONNX 模型（约 230KB）。"""
    dest = os.path.join(ROOT, "face_detection_yunet_2023mar.onnx")
    if os.path.exists(dest) and os.path.getsize(dest) > 100000:
        print("[model] 已存在", dest)
        return
    url = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
           "face_detection_yunet/face_detection_yunet_2023mar.onnx")
    print("[model] 下载 YuNet 模型 ...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        f.write(r.read())
    print("[model] 完成:", os.path.getsize(dest), "bytes")


def fetch_bg_model():
    """下载虚拟背景用的 MODNet 抠像模型（约 25MB，Apache-2.0）。
    仓库里通常已自带；缺失时（例如单独分发源码压缩包）自动补下载。"""
    dest = os.path.join(ROOT, "models",
                        "modnet_photographic_portrait_matting.onnx")
    if os.path.exists(dest) and os.path.getsize(dest) > 10_000_000:
        print("[model] 虚拟背景模型已存在", dest)
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    url = ("https://github.com/Zeyi-Lin/HivisionIDPhotos/releases/download/"
           "pretrained-model/modnet_photographic_portrait_matting.onnx")
    print("[model] 下载虚拟背景抠像模型（约 25MB）...")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
    print("[model] 完成:", os.path.getsize(dest), "bytes")


def main():
    os.makedirs(WHEELS_DIR, exist_ok=True)
    os.makedirs(LIBS_DIR, exist_ok=True)
    fetch_model()
    fetch_bg_model()
    for pkg, ver in PACKAGES:
        tag = ver or "latest"
        print(f"[{pkg} {tag}]")
        try:
            data = get_json(f"https://pypi.org/pypi/{pkg}/{ver}/json" if ver else f"https://pypi.org/pypi/{pkg}/json")
        except Exception as e:  # noqa: BLE001
            print(f"  ERROR json: {e}")
            sys.exit(1)
        fn, url = pick_wheel(data)
        if not fn:
            print(f"  ERROR: no win_amd64 wheel for {pkg}")
            sys.exit(1)
        dest = os.path.join(WHEELS_DIR, fn)
        if not os.path.exists(dest):
            print(f"  downloading {fn}")
            if not download(url, dest):
                print(f"  ERROR download failed for {fn}")
                sys.exit(1)
        else:
            print(f"  already have {fn}")
        try:
            with zipfile.ZipFile(dest) as z:
                z.extractall(LIBS_DIR)
            print(f"  unpacked ok")
        except Exception as e:  # noqa: BLE001
            print(f"  ERROR unpack: {e}")
            sys.exit(1)
    print("DONE")


if __name__ == "__main__":
    main()
