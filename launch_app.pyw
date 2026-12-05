"""
RefBoard Native Desktop App (Microsoft Edge WebView2 via pywebview).
- Ensures local RefBoard server (http://127.0.0.1:8765) is running silently.
- Opens RefBoard in a true native Windows 11 WebView2 window with:
  * Dark DWM titlebar (#0a0b0f) + RefBoard.ico app icon
  * Native JS bridge (window.pywebview.api.pick_folder) with ZERO browser permission prompts
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("REFBOARD_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}/"
HEALTH_URL = f"http://127.0.0.1:{PORT}/api/health"
ICO_PATH = BASE_DIR / "RefBoard.ico"
PROFILE_DIR = BASE_DIR / "data" / "webview2_profile"


def is_server_up() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_server() -> subprocess.Popen | None:
    if is_server_up():
        return None
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else py)
    creationflags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    proc = subprocess.Popen(
        [exe, str(BASE_DIR / "server.py")],
        cwd=str(BASE_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    for _ in range(45):
        if is_server_up():
            return proc
        time.sleep(0.2)
    return proc


def _apply_windows_dark_chrome(title: str) -> None:
    """Applies Windows 11 dark titlebar (#0a0b0f) and RefBoard.ico to the native WebView2 window."""
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        hwnd = None
        for _ in range(40):
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                break
            time.sleep(0.1)
        if not hwnd:
            return
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20)
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        # DWMWA_CAPTION_COLOR (35) -> BGR for #0a0b0f = 0x000F0B0A
        caption_bgr = ctypes.c_int(0x000F0B0A)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
        # Set window icon from RefBoard.ico
        if ICO_PATH.exists():
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            hicon_big = user32.LoadImageW(None, str(ICO_PATH), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
            hicon_sm = user32.LoadImageW(None, str(ICO_PATH), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
            WM_SETICON = 0x0080
            if hicon_big:
                user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
            if hicon_sm:
                user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_sm)
    except Exception:
        pass


class RefBoardApi:
    def __init__(self) -> None:
        self.window = None

    def pick_folder(self, initial_dir: str = "") -> str:
        """Opens native Windows folder dialog starting directly inside initial_dir with ZERO browser prompts."""
        if not self.window:
            return ""
        import webview
        init = (initial_dir or "").strip()
        if not init or not Path(init).exists():
            init = str(BASE_DIR / "exports")
        res = self.window.create_file_dialog(webview.FOLDER_DIALOG, directory=init)
        if res and len(res) > 0:
            return str(res[0])
        return ""


def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RefBoard.Studio.Desktop")
    except Exception:
        pass
    ensure_server()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    import threading
    import webview

    api = RefBoardApi()
    win = webview.create_window(
        "RefBoard",
        URL,
        js_api=api,
        width=1480,
        height=920,
        min_size=(960, 640),
        background_color="#0a0b0f",
    )
    api.window = win

    def on_shown():
        threading.Thread(target=_apply_windows_dark_chrome, args=("RefBoard",), daemon=True).start()

    win.events.shown += on_shown
    webview.start(
        gui="edgechromium",
        storage_path=str(PROFILE_DIR),
        private_mode=False,
    )


if __name__ == "__main__":
    main()
