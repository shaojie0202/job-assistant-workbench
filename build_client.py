# -*- coding: utf-8 -*-
"""构建 Windows 客户端（PyInstaller onedir）。

用法：python build_client.py
产物：客户端/JobAssistant/JobAssistant.exe（同目录 data/ 为用户数据）
"""

import os
import sys
import shutil
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "客户端")
WORK = os.path.join(ROOT, "build_temp")
# 每次使用全新的 dist 目录，避免 PyInstaller 清理旧产物时触发批量删除保护
DIST_TMP = os.path.join(WORK, "dist_" + str(int(__import__("time").time())))
APP_DIR = os.path.join(DIST_TMP, "JobAssistant")


def run():
    import PyInstaller
    print("PyInstaller", PyInstaller.__version__)

    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir", "--windowed", "--name", "JobAssistant",
        "--icon", os.path.join(ROOT, "client_icon.ico"),
        "--distpath", DIST_TMP,
        "--workpath", os.path.join(WORK, "spec"),
        "--specpath", WORK,
        "--add-data", os.path.join(ROOT, "frontend") + os.pathsep + "frontend",
        "--collect-submodules", "backend",
        "--collect-all", "playwright",
        "--collect-all", "webview",
        "--collect-all", "pythonnet",
        "--collect-all", "clr_loader",
        "--collect-all", "rapidocr_onnxruntime",
        "--collect-binaries", "onnxruntime",
        "--collect-binaries", "pymupdf",
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.auto",
        "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan.on",
        "--hidden-import", "playwright.async_api",
        "--hidden-import", "PySide6.QtWebEngineWidgets",
        "--hidden-import", "PySide6.QtWebEngineCore",
        "--hidden-import", "PySide6.QtWebChannel",
        "--exclude-module", "tkinter",
        "--exclude-module", "unittest",
        "--exclude-module", "pytest",
        "--exclude-module", "matplotlib",
        os.path.join(ROOT, "client_launcher.py"),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)

    os.makedirs(OUT, exist_ok=True)
    target = os.path.join(OUT, "JobAssistant")
    shutil.copytree(APP_DIR, target, dirs_exist_ok=True)

    # 只创建空的 data 目录：不打包任何简历 / JD / 案卷 / 配置，首次运行自动建库
    os.makedirs(os.path.join(target, "data"), exist_ok=True)

    # 构建中间产物保留在 build_temp/ 便于增量重打包
    exe = os.path.join(target, "JobAssistant.exe")
    print("BUILD OK:", exe, os.path.getsize(exe), "bytes")


if __name__ == "__main__":
    run()
