#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构建单文件 EXE（由 build_test_exe.bat 以 ASCII 方式调用）。

把 PyInstaller 参数放在 Python 里传，避免 cmd 批处理解析 UTF-8 中文
（EXE 名称含中文）时被吃字导致构建失败。
"""
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_PY = os.path.join(ROOT, "headcam", ".venv", "Scripts", "python.exe")
PYLIBS = os.path.join(ROOT, "headcam", "pylibs")
EXE_NAME = "直播工具箱_测试版"


def run(cmd, **kwargs):
    print(">", " ".join(cmd))
    return subprocess.call(cmd, cwd=ROOT, **kwargs)


def main():
    py = VENV_PY if os.path.exists(VENV_PY) else sys.executable
    if importlib.util.find_spec("PyInstaller") is None:
        print("[build] 安装 PyInstaller ...")
        if run([py, "-m", "ensurepip", "--upgrade"]) != 0:
            print("[ERROR] ensurepip 失败")
            return 1
        if run([py, "-m", "pip", "install", "pyinstaller"]) != 0:
            print("[ERROR] 安装 PyInstaller 失败")
            return 1
    env = dict(os.environ, PYTHONPATH=PYLIBS)
    cmd = [
        py, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", EXE_NAME,
        "--paths", PYLIBS,
        # 虚拟背景人像抠像：onnxruntime + MODNet 模型
        "--collect-all", "onnxruntime",
        "--add-data", os.path.join(ROOT, "assets") + ";assets",
        "--add-data", os.path.join(ROOT, "headcam", "models") + ";headcam/models",
        "--add-data", os.path.join(ROOT, "headcam", "backgrounds") + ";headcam/backgrounds",
        "--add-data", os.path.join(
            ROOT, "headcam", "face_detection_yunet_2023mar.onnx") + ";headcam",
        os.path.join(ROOT, "launcher.py"),
    ]
    rc = run(cmd, env=env)
    if rc == 0:
        print(f"[build] 完成: dist\\{EXE_NAME}.exe")
    else:
        print("[build] 失败，退出码:", rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
