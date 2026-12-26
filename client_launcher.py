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
import ctypes

IS_FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if IS_FROZEN else __file__))
_MUTEX_HANDLE = None


def acquire_single_instance() -> bool:
    """Windows 命名互斥锁：保证同一用户下始终只有一个客户端进程。

    安装完成自动运行、用户双击快捷方式等并发启动时，第二个实例只把已有窗口
    置前并退出，避免弹出多个窗口、同时争抢 WebView2 用户数据目录导致白屏。
    """
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        name = "Local\\JobAssistant_SingleInstance_v1"
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            focus_existing_window()
            return False
        _MUTEX_HANDLE = handle  # 保持句柄直到进程退出
        return True
    except Exception:
        return True


def focus_existing_window() -> None:
    """把已运行的客户端窗口置前。"""
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        targets = []

        def cb(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    if "智能求职工作台" in buf.value:
                        targets.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        if targets:
            user32.ShowWindow(targets[0], 9)  # SW_RESTORE
            user32.SetForegroundWindow(targets[0])
    except Exception:
        pass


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


_BRIDGE_JS = r"""
(function initBridge() {
  if (window.pywebview && window.pywebview.api && window.pywebview.api.pick_file) return;
  if (!window.QWebChannel || !window.qt || !window.qt.webChannelTransport) {
    setTimeout(initBridge, 100);
    return;
  }
  try {
    new QWebChannel(window.qt.webChannelTransport, function (channel) {
      var native = channel.objects.native;
      if (!native) return;
      function wrap(fn) {
        return function () {
          return Promise.resolve(fn()).then(function (v) { return typeof v === 'string' ? v : ''; });
        };
      }
      window.pywebview = {
        api: {
          pick_file: wrap(native.pick_file),
          pick_folder: wrap(native.pick_folder)
        }
      };
    });
  } catch (e) {}
})();
"""


def qt_window(url: str, title: str = "智能求职工作台") -> bool:
    """用 PySide6/QtWebEngine 打开原生客户端窗口（内嵌 Chromium 内核，不启动浏览器）。

    WebView2 运行时在部分 Windows 环境下会出现 0x80080005 / 白屏（连纯 HTML 都无法渲染），
    QtWebEngine 为独立内嵌内核，稳定性更好，且通过 QWebChannel 提供原生文件/目录对话框。
    """
    try:
        from PySide6.QtCore import QObject, QUrl, Slot
        from PySide6.QtGui import QCursor, QGuiApplication
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWidgets import QApplication, QFileDialog
    except Exception:
        return False

    class NativeBridge(QObject):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._view = parent

        @Slot(result=str)
        def pick_file(self) -> str:
            path, _ = QFileDialog.getOpenFileName(
                self._view, "选择要导入的文件", "",
                "支持的文件 (*.docx *.doc *.pdf *.txt *.md *.markdown *.png *.jpg *.jpeg *.webp *.bmp *.gif);;所有文件 (*.*)"
            )
            return path or ""

        @Slot(result=str)
        def pick_folder(self) -> str:
            d = QFileDialog.getExistingDirectory(self._view, "选择文件存储位置")
            return d or ""

    try:
        app = QApplication.instance() or QApplication(sys.argv)
        view = QWebEngineView()
        view.setWindowTitle(title)
        view.setMinimumSize(980, 640)
        # 多显示器环境下 Qt 可能把首个窗口放到副屏（用户看不到），这里强制居中到
        # Windows 主屏（SM_CXSCREEN/SM_CYSCREEN 对应的显示器），其次取鼠标所在屏幕。
        screen = None
        if os.name == "nt":
            pw = ctypes.windll.user32.GetSystemMetrics(0)
            ph = ctypes.windll.user32.GetSystemMetrics(1)
            for s in QGuiApplication.screens():
                g = s.geometry()
                if g.width() == pw and g.height() == ph:
                    screen = s
                    break
        if screen is None:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            w, h = min(1360, g.width() - 40), min(900, g.height() - 40)
            view.resize(w, h)
            view.move(g.left() + (g.width() - w) // 2, g.top() + (g.height() - h) // 2)
        else:
            view.resize(1360, 900)
        page = view.page()
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        # 注入 qwebchannel.js（Qt 资源），否则 window.QWebChannel 不存在
        script = QWebEngineScript()
        script.setSourceUrl(QUrl("qrc:///qtwebchannel/qwebchannel.js"))
        script.setInjectionPoint(QWebEngineScript.DocumentReady)
        script.setRunsOnSubFrames(True)
        script.setWorldId(QWebEngineScript.MainWorld)
        page.scripts().insert(script)
        channel = QWebChannel(page)
        channel.registerObject("native", NativeBridge(view))
        page.setWebChannel(channel)
        page.loadFinished.connect(lambda _ok: page.runJavaScript(_BRIDGE_JS))
        view.load(QUrl(url))
        view.show()
        app.exec()
        return True
    except Exception as e:
        _log_crash(resolve_data_dir(), "QtWebEngine window failed: " + repr(e))
        return False


def native_window(url: str, title: str = "智能求职工作台") -> bool:
    """优先打开 PySide6/QtWebEngine 原生窗口；不可用时退回 pywebview/WebView2。"""
    if qt_window(url, title):
        return True
    try:
        import webview
    except Exception:
        return False
    api = ClientApi()
    cache = os.path.join(os.environ.get("LOCALAPPDATA", APP_DIR), "JobAssistant", "webview_data")
    try:
        os.makedirs(cache, exist_ok=True)
    except Exception:
        cache = None
    start_kwargs = {"gui": "edgechromium", "private_mode": False}
    if cache:
        start_kwargs["storage_path"] = cache
    try:
        webview.create_window(title, url, js_api=api, width=1360, height=900,
                              min_size=(980, 640), background_color="#ffffff")
        webview.start(**start_kwargs)
        return True
    except Exception:
        return False


def main():
    if not acquire_single_instance():
        return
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
