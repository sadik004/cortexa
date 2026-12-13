import ctypes, json, os, subprocess, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT, CDP_PORT = "127.0.0.1", 9229, 9224
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
PROFILE_DIR = r"E:\aci-gate\chrome-profile"
DETACHED_FLAGS = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | getattr(subprocess, "DETACHED_PROCESS", 0x08)
ALLOWED_HOSTS = frozenset({f"127.0.0.1:{PORT}", f"localhost:{PORT}"})
_LAUNCH_LOCK = threading.Lock()
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def focus_chrome_window() -> bool:
    """Bring existing Chrome window visibly to the foreground on Windows."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        found = [False]
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if "Chrome" in buf.value or "Google" in buf.value or "Ads Manager" in buf.value:
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
                found[0] = True
                return False
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return found[0]
    except OSError:
        return False


def find_chrome_executable() -> str | None:
    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("LocalAppData", ""),
    ]
    candidates = [os.path.join(r, "Google", "Chrome", "Application", "chrome.exe") for r in roots if r]
    return next((p for p in candidates if os.path.isfile(p)), None)


def is_cdp_alive() -> bool:
    try:
        with _NO_PROXY_OPENER.open(f"{CDP_URL}/json/version", timeout=1.0) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class LauncherHandler(BaseHTTPRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.request.settimeout(5.0)

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _is_authorized_request(self, *, require_custom_header: bool) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in ALLOWED_HOSTS:
            self._send_json(403, {"error": "forbidden_host"})
            return False
        if self.headers.get("Origin") is not None:
            self._send_json(403, {"error": "forbidden_origin"})
            return False
        if require_custom_header and (self.headers.get("X-Cortexa-Launcher") or "").strip() != "1":
            self._send_json(403, {"error": "missing_launcher_header"})
            return False
        return True

    def do_GET(self) -> None:
        if not self._is_authorized_request(require_custom_header=False):
            return
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "cdp_url": CDP_URL})
        else:
            self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self._is_authorized_request(require_custom_header=True):
            return
        if self.path != "/launch-chrome":
            self._send_json(404, {"error": "not_found"})
            return
        with _LAUNCH_LOCK:
            if is_cdp_alive():
                focused = focus_chrome_window()
                self._send_json(200, {"status": "ALREADY_RUNNING", "cdp_url": CDP_URL, "focused": focused})
                return
            chrome_exe = find_chrome_executable()
            if not chrome_exe:
                self._send_json(500, {"status": "ERROR", "error": "chrome_executable_not_found"})
                return
            try:
                os.makedirs(PROFILE_DIR, exist_ok=True)
                cmd = [
                    chrome_exe,
                    f"--remote-debugging-port={CDP_PORT}",
                    f"--user-data-dir={PROFILE_DIR}",
                    "--start-maximized",
                    "--no-first-run",
                    "--no-default-browser-check",
                ]
                si = None
                if os.name == "nt":
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    si.wShowWindow = 3  # SW_MAXIMIZE
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    startupinfo=si,
                    creationflags=DETACHED_FLAGS,
                    close_fds=True,
                )
                self._send_json(200, {"status": "LAUNCHED", "cdp_url": CDP_URL, "pid": proc.pid})
            except OSError as exc:
                self._send_json(500, {"status": "ERROR", "error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:
        return


class _LauncherHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False
    timeout = 5.0


if __name__ == "__main__":
    _LauncherHTTPServer((HOST, PORT), LauncherHandler).serve_forever()
