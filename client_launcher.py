# -*- coding: utf-8 -*-
"""Windows 客户端启动器。

职责：
1. 确定用户数据目录（与程序同级的 data/，不可写时回退 %LOCALAPPDATA%），实现升级不丢数据；
2. 启动内嵌 FastAPI 服务（自动选择空闲端口，默认 8899）；
3. 以 Edge 独立应用窗口（--app）打开界面，关闭窗口即自动退出服务，不留后台进程。
"""

import os
import sys
import socket
import shutil
import tempfile
import threading
import subprocess
import webbrowser
import time

IS_FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if IS_FROZEN else __file__))


def _writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def resolve_data_dir() -> str:
    """数据目录：优先使用用户在设置页指定的自定义位置（storage.json），
    其次 exe 同级 data/，不可写则回退 %LOCALAPPDATA%\\JobAssistant\\data。"""
    if IS_FROZEN:
        meipass = getattr(sys, "_MEIPASS", APP_DIR)
        if meipass not in sys.path:
            sys.path.insert(0, meipass)
    elif APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)
    try:
        import backend.paths as _paths
        return _paths.resolve_data_dir()
    except Exception:
        pass
    if IS_FROZEN:
        local = os.path.join(APP_DIR, "data")
        if _writable(local):
            return local
        fallback = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "JobAssistant", "data")
        os.makedirs(fallback, exist_ok=True)
        return fallback
    return os.path.join(APP_DIR, "data")


_LOG_FILE = None


def _ensure_streams(data_dir: str) -> None:
    """无控制台（windowed）模式下 sys.stdout/stderr 为 None，uvicorn 导入时配置日志会调用
    isatty() 直接崩溃。这里把缺失的标准流重定向到日志文件（不可写则丢弃）。"""
    global _LOG_FILE
    if sys.stdout is not None and sys.stderr is not None and sys.stdin is not None:
        return
    stream = None
    try:
        log_dir = os.path.join(data_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        stream = open(os.path.join(log_dir, "client.log"), "a", encoding="utf-8", buffering=1)
    except Exception:
        try:
            stream = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            stream = None
    if stream is not None:
        _LOG_FILE = stream
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    if sys.stdin is None:
        try:
            sys.stdin = open(os.devnull, "r", encoding="utf-8")
        except Exception:
            pass


def _log_crash(data_dir: str, text: str) -> None:
    try:
        log_dir = os.path.join(data_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "client_error.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + text + "\n")
    except Exception:
        pass


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def pick_port() -> int:
    try:
        import requests
        r = requests.get("http://127.0.0.1:8899/api/cases", timeout=1)
        if r.status_code == 200:
            return 8899  # 已有实例在运行
    except Exception:
        pass
    for p in range(8899, 8920):
        if not _port_open(p):
            return p
    return 8899


def find_edge() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return ""


def _edge_window_alive(marker: str) -> bool:
    """以独立的 --user-data-dir 标记判断客户端窗口是否仍打开（比 Popen.wait 可靠，
    因为 Edge 首次启动的引导进程可能很快退出并转交真实浏览器进程）。"""
    try:
        import psutil
    except Exception:
        return True
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() != "msedge.exe":
                continue
            if any(marker in a for a in (p.info["cmdline"] or [])):
                return True
        except Exception:
            continue
    return False


def open_app_window(edge: str, url: str, marker: str):
    profile = tempfile.mkdtemp(prefix=marker)
    subprocess.Popen([
        edge, f"--app={url}", f"--user-data-dir={profile}",
        "--window-size=1360,900", "--no-first-run", "--no-default-browser-check",
        "--disable-features=Translate",
    ])
    return profile


def wait_window_closed(marker: str):
    # 先等窗口进程真正出现，再等待其全部退出（用户关闭窗口）
    for _ in range(100):
        if _edge_window_alive(marker):
            break
        time.sleep(0.2)
    while _edge_window_alive(marker):
        time.sleep(1.5)


class ClientApi:
    """供前端调用的原生客户端能力（原生文件夹选择对话框等）。"""

    def pick_file(self) -> str:
        """打开系统文件选择对话框，返回选中文件的完整路径；取消返回空字符串。

        由 Python 主线程直接弹出原生对话框，绕开 WebView2 内 <input type=file>
        导致的文件选择框后 JS 回调冻结问题。
        """
        try:
            import webview
            wins = getattr(webview, "windows", [])
            if not wins:
                return ""
            result = wins[0].create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=(
                    "支持的文件 (*.docx;*.doc;*.pdf;*.txt;*.md;*.markdown;*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif)",
                    "所有文件 (*.*)",
                ),
            )
            if isinstance(result, (list, tuple)):
                return str(result[0]) if result else ""
            return str(result or "")
        except Exception:
            return ""

    def pick_folder(self) -> str:
        """打开系统文件夹选择对话框；返回选中目录，取消返回空字符串。"""
        try:
            import webview
            wins = getattr(webview, "windows", [])
            if not wins:
                return ""
            result = wins[0].create_file_dialog(
                webview.FOLDER_DIALOG,
                allow_multiple=False,
            )
            if isinstance(result, (list, tuple)):
                return str(result[0]) if result else ""
            return str(result or "")
        except Exception:
            return ""


def native_window(url: str, title: str = "智能求职工作台") -> bool:
    """用 pywebview 打开原生窗口（内嵌 WebView2，不启动浏览器）。正常关闭返回 True；
    pywebview 不可用或初始化失败返回 False，由调用方走备用方案。"""
    try:
        import webview
    except Exception:
        return False
    api = ClientApi()
    try:
        webview.create_window(title, url, js_api=api, width=1360, height=900,
                              min_size=(980, 640), background_color="#ffffff")
        webview.start(gui="edgechromium")
        return True
    except Exception:
        try:
            webview.create_window(title, url, js_api=api, width=1360, height=900)
            webview.start()
            return True
        except Exception:
            return False


def main():
    if IS_FROZEN:
        meipass = getattr(sys, "_MEIPASS", APP_DIR)
        if meipass not in sys.path:
            sys.path.insert(0, meipass)
    elif APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)

    data_dir = resolve_data_dir()
    # 必须在导入 uvicorn 之前处理标准流，否则 windowed 模式启动即崩
    _ensure_streams(data_dir)
    os.environ["JOB_ASSISTANT_DATA"] = data_dir

    import uvicorn
    from backend.main import app

    port = pick_port()
    url = f"http://127.0.0.1:{port}/"

    # 若已有本程序实例，直接在本进程打开原生窗口，不重复启动服务
    if _port_open(port):
        if native_window(url):
            return
        edge = find_edge()
        if edge:
            open_app_window(edge, url, "jobassistant_win_")
        else:
            webbrowser.open(url)
        return

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                            access_log=False, log_config=None)
    server = uvicorn.Server(config)

    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(60):
        if server.started or _port_open(port):
            break
        time.sleep(0.1)

    profile = None
    try:
        if native_window(url):
            pass  # 原生窗口关闭后返回
        else:
            # 备用方案：pywebview 不可用时退回 Edge 应用窗口/系统浏览器
            edge = find_edge()
            if edge:
                marker = "jobassistant_win_"
                profile = open_app_window(edge, url, marker)
                wait_window_closed(marker)
            else:
                webbrowser.open(url)
                while True:
                    time.sleep(1)
    except KeyboardInterrupt:
        pass

    server.should_exit = True
    t.join(timeout=5)
    if profile:
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        try:
            _d = resolve_data_dir()
        except Exception:
            _d = APP_DIR
        _log_crash(_d, traceback.format_exc())
        try:
            print(traceback.format_exc())
        except Exception:
            pass
