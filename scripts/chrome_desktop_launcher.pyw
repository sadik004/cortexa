import json, os, subprocess, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT, CDP_PORT = "127.0.0.1", 9229, 9224
CDP_URL = f"http://127.0.0.1:{CDP_PORT}"
PROFILE_DIR = r"E:\aci-gate\chrome-profile"
DETACHED_FLAGS = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | getattr(subprocess, "DETACHED_PROCESS", 0x08)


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
        with urllib.request.urlopen(f"{CDP_URL}/json/version", timeout=1.0) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class LauncherHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "cdp_url": CDP_URL})
        else:
            self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/launch-chrome":
            self._send_json(404, {"error": "not_found"})
            return
        if is_cdp_alive():
            self._send_json(200, {"status": "ALREADY_RUNNING", "cdp_url": CDP_URL})
            return
        chrome_exe = find_chrome_executable()
        if not chrome_exe:
            self._send_json(500, {"status": "ERROR", "error": "chrome_executable_not_found"})
            return
        try:
            os.makedirs(PROFILE_DIR, exist_ok=True)
            cmd = [chrome_exe, f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={PROFILE_DIR}", "--no-first-run", "--no-default-browser-check"]
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=DETACHED_FLAGS, close_fds=True)
            self._send_json(200, {"status": "LAUNCHED", "cdp_url": CDP_URL, "pid": proc.pid})
        except OSError as exc:
            self._send_json(500, {"status": "ERROR", "error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer((HOST, PORT), LauncherHandler).serve_forever()
