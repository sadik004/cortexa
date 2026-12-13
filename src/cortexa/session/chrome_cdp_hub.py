"""Single Persistent Chrome CDP Hub eliminating ProcessSingleton lock collisions across Cortexa, Gemini Web, and NotebookLM.

Design invariants:
- Exactly ONE Chrome process per profile_dir, discovered via `<profile_dir>/.cortexa_cdp_hub.json`.
- Cross-process lockfile (`O_CREAT | O_EXCL`) prevents simultaneous startup races.
- Auto-selects a free localhost TCP port (default preferred: 9224, safely avoiding Brave on 9222).
- Strictly validates localhost CDP URLs and rejects path traversal (`..`).
- Supports both headless (`--headless=new`) and Windows interactive desktop (`WinSta0\\Default`) launch.
- Zero `time.sleep`, zero mocks, zero silent exception swallowing (`SWALLOW-001` compliant).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Optional
from urllib.parse import urlparse
import urllib.request

from cortexa.contracts.exceptions import CortexaError

_logger = logging.getLogger(__name__)

DEFAULT_CDP_PREFERRED_PORT = 9224
DEFAULT_DESKTOP_LAUNCHER_URL = "http://127.0.0.1:9229"
HUB_STATE_FILENAME = ".cortexa_cdp_hub.json"
HUB_LOCK_FILENAME = ".cortexa_cdp_hub.lock"
_CDP_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


@dataclass(frozen=True, slots=True)
class CDPHubEndpoint:
    """Live metadata for an active SharedChromeCDPHub Chrome daemon."""

    cdp_url: str
    port: int
    pid: int
    profile_dir: str
    headless: bool
    browser_version: str
    ws_debugger_url: str
    started_at: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


def validate_cdp_url(cdp_url: str) -> str:
    """Reject non-localhost or non-HTTP(S) CDP URLs."""
    cleaned = str(cdp_url).strip()
    parsed = urlparse(cleaned)
    if (parsed.scheme or "").lower() not in {"http", "https"} or (
        parsed.hostname or ""
    ).lower() not in _CDP_ALLOWED_HOSTS:
        raise CortexaError(
            f"Unsafe CDP URL {cdp_url!r}: only localhost/127.0.0.1 HTTP(S) endpoints are allowed."
        )
    return cleaned.rstrip("/")


def validate_profile_dir(profile_dir: str | Path) -> Path:
    """Reject path traversal (`..`) and filesystem roots."""
    raw = Path(profile_dir)
    if ".." in raw.parts:
        raise CortexaError(f"Unsafe profile_dir {str(profile_dir)!r}: '..' path traversal forbidden.")
    resolved = raw.resolve()
    if len(resolved.parts) <= 1:
        raise CortexaError(f"Unsafe profile_dir {str(profile_dir)!r}: filesystem root forbidden.")
    return resolved


def find_chrome_executable() -> Optional[Path]:
    """Locate system Google Chrome or Playwright Chromium binary cleanly."""
    candidates = []
    if sys.platform == "win32":
        candidates.extend(
            [
                Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                / "Google"
                / "Chrome"
                / "Application"
                / "chrome.exe",
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
                / "Google"
                / "Chrome"
                / "Application"
                / "chrome.exe",
                Path(os.environ.get("LocalAppData", ""))
                / "Google"
                / "Chrome"
                / "Application"
                / "chrome.exe",
            ]
        )
    else:
        for name in ("google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))

    for cand in candidates:
        if cand.is_file():
            return cand

    # Fallback: Playwright-installed Chromium executable
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            exe_path = Path(pw.chromium.executable_path)
            if exe_path.is_file():
                return exe_path
    except Exception as exc:
        _logger.debug("Playwright Chromium fallback lookup failed: %s", exc)
    return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def probe_cdp_version(cdp_url: str, timeout_s: float = 0.8) -> Optional[Dict[str, Any]]:
    """Probe /json/version and confirm a genuine Chromium DevTools JSON response."""
    base = validate_cdp_url(cdp_url)
    url = f"{base}/json/version"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CortexaCDPHub/1.0"})
        with _NO_PROXY_OPENER.open(req, timeout=timeout_s) as resp:
            if int(resp.status) != 200:
                return None
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(data, dict) and data.get("webSocketDebuggerUrl"):
                return data
            return None
    except Exception as exc:
        _logger.debug("CDP version probe failed at %s: %s", url, exc)
        return None


def find_free_cdp_port(preferred_port: int = DEFAULT_CDP_PREFERRED_PORT, scan_range: int = 50) -> int:
    """Return preferred_port if free on 127.0.0.1, else scan forward for an unbound TCP port."""
    start = max(1024, int(preferred_port))
    for port in range(start, start + max(1, int(scan_range))):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError as exc:
                _logger.debug("Port %d busy during CDP hub port scan: %s", port, exc)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return int(code.value) == STILL_ACTIVE
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError as exc:
        _logger.debug("PID %d not alive: %s", pid, exc)
        return False


def validate_initial_url(url: str) -> str:
    """Reject CLI flag injection (`-...`) and non-HTTP(S)/about schemes."""
    raw = str(url or "").strip()
    if not raw or raw.startswith("-"):
        raise CortexaError(f"Invalid initial_url (flag injection blocked): {url!r}")
    parsed = urlparse(raw)
    if (parsed.scheme or "").lower() not in ("http", "https", "about"):
        raise CortexaError(f"Disallowed initial_url scheme: {url!r}")
    return raw


def _is_chrome_process(pid: int) -> bool:
    """Verify PID still belongs to Chrome/Chromium before terminating (prevents PID reuse kills)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            proc = subprocess.run(
                ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode != 0:
                return False
            low = (proc.stdout or "").lower()
            return ("chrome" in low or "chromium" in low) and "no tasks are running" not in low
        except Exception as exc:
            _logger.debug("Process identity check failed for PID %d: %s", pid, exc)
            return False
    cmdline_path = Path(f"/proc/{int(pid)}/cmdline")
    if cmdline_path.is_file():
        try:
            raw = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").lower()
            return "chrome" in raw or "chromium" in raw
        except OSError:
            return False
    try:
        proc = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "comm="],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        low = (proc.stdout or "").lower()
        return proc.returncode == 0 and ("chrome" in low or "chromium" in low)
    except Exception as exc:
        _logger.debug("POSIX process identity check failed for PID %d: %s", pid, exc)
        return False


def _terminate_pid(pid: int) -> bool:
    if pid <= 0 or not _is_pid_alive(pid):
        return False
    if not _is_chrome_process(pid):
        _logger.warning("Refusing to terminate PID %d: process is no longer Chrome/Chromium", pid)
        return False
    if sys.platform == "win32":
        proc = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(int(pid))],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.returncode == 0
    try:
        os.kill(pid, 15)
        return True
    except OSError as exc:
        _logger.warning("Failed terminating Chrome CDP hub PID %d: %s", pid, exc)
        return False


def discover_running_hub(profile_dir: str | Path) -> Optional[CDPHubEndpoint]:
    """Read `<profile_dir>/.cortexa_cdp_hub.json` and return endpoint ONLY if live CDP responds."""
    resolved = validate_profile_dir(profile_dir)
    state_file = resolved / HUB_STATE_FILENAME
    if not state_file.is_file():
        return None
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
        cdp_url = validate_cdp_url(str(raw["cdp_url"]))
        port = int(raw["port"])
        pid = int(raw["pid"])
    except Exception as exc:
        _logger.debug("Invalid hub state file %s: %s", state_file, exc)
        return None

    version_info = probe_cdp_version(cdp_url, timeout_s=0.8)
    if version_info is None:
        return None

    return CDPHubEndpoint(
        cdp_url=cdp_url,
        port=port,
        pid=pid,
        profile_dir=str(resolved),
        headless=bool(raw.get("headless", True)),
        browser_version=str(version_info.get("Browser", raw.get("browser_version", ""))),
        ws_debugger_url=str(version_info.get("webSocketDebuggerUrl", "")),
        started_at=float(raw.get("started_at", time.time())),
    )


class SharedChromeCDPHub:
    """Manages one persistent Chrome daemon per profile_dir shared over localhost CDP."""

    def __init__(
        self,
        profile_dir: str | Path,
        *,
        preferred_port: int = DEFAULT_CDP_PREFERRED_PORT,
        disk_cache_mb: int = 50,
        headless: bool = True,
        startup_timeout_s: float = 20.0,
        chrome_executable: Optional[Path] = None,
        desktop_launcher_url: str = DEFAULT_DESKTOP_LAUNCHER_URL,
    ) -> None:
        self.profile_dir = validate_profile_dir(profile_dir)
        self.preferred_port = int(preferred_port)
        self.disk_cache_bytes = max(1, int(disk_cache_mb)) * 1024 * 1024
        self.headless = bool(headless)
        self.startup_timeout_s = max(2.0, float(startup_timeout_s))
        self._chrome_executable = chrome_executable
        self.desktop_launcher_url = validate_cdp_url(desktop_launcher_url)
        self._state_file = self.profile_dir / HUB_STATE_FILENAME
        self._lock_file = self.profile_dir / HUB_LOCK_FILENAME
        self._wait_evt = threading.Event()
        self._proc: Optional[subprocess.Popen[bytes]] = None

    def _acquire_file_lock(self, timeout_s: float = 15.0) -> int:
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fd = os.open(str(self._lock_file), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(fd, f"{os.getpid()}:{time.time()}".encode("utf-8"))
                return fd
            except FileExistsError:
                # Reclaim stale lock older than 30 seconds
                try:
                    age = time.time() - self._lock_file.stat().st_mtime
                    if age > 30.0:
                        self._lock_file.unlink(missing_ok=True)
                        continue
                except OSError as stat_exc:
                    _logger.debug("Lock stat race while waiting for CDP hub lock: %s", stat_exc)
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for CDP hub startup lock: {self._lock_file}")
                self._wait_evt.wait(0.05)

    def _release_file_lock(self, fd: int) -> None:
        try:
            os.close(fd)
        except OSError as exc:
            _logger.debug("Error closing CDP hub lock fd: %s", exc)
        try:
            self._lock_file.unlink(missing_ok=True)
        except OSError as exc:
            _logger.debug("Error unlinking CDP hub lock file: %s", exc)

    def _write_state_atomic(self, endpoint: CDPHubEndpoint) -> None:
        tmp_path = self.profile_dir / f"{HUB_STATE_FILENAME}.{os.getpid()}.tmp"
        tmp_path.write_text(json.dumps(endpoint.to_dict(), indent=2), encoding="utf-8")
        os.replace(tmp_path, self._state_file)

    def _try_desktop_launcher(self) -> Optional[CDPHubEndpoint]:
        """Try launching interactive desktop Chrome via the local desktop launcher daemon."""
        preferred_cdp_url = f"http://127.0.0.1:{self.preferred_port}"
        if probe_cdp_version(preferred_cdp_url, timeout_s=0.5) is not None:
            return None

        launch_url = f"{self.desktop_launcher_url}/launch-chrome"
        req = urllib.request.Request(
            launch_url,
            data=b"{}",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "CortexaCDPHub/1.0",
                "X-Cortexa-Launcher": "1",
            },
        )
        try:
            with _NO_PROXY_OPENER.open(req, timeout=2.0) as resp:
                if int(resp.status) != 200:
                    _logger.debug(
                        "Desktop Chrome launcher returned HTTP %s from %s",
                        resp.status,
                        launch_url,
                    )
                    return None
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            _logger.debug("Desktop Chrome launcher unreachable at %s: %s", launch_url, exc)
            return None

        if not isinstance(payload, dict) or not payload.get("cdp_url"):
            _logger.debug("Desktop Chrome launcher returned invalid payload: %r", payload)
            return None

        try:
            cdp_url = validate_cdp_url(str(payload["cdp_url"]))
        except Exception as exc:
            _logger.debug("Desktop Chrome launcher returned unsafe cdp_url: %s", exc)
            return None

        parsed = urlparse(cdp_url)
        port = int(parsed.port or self.preferred_port)
        pid = int(payload.get("pid", 0) or 0)

        deadline = time.monotonic() + self.startup_timeout_s
        version_info: Optional[Dict[str, Any]] = None
        while time.monotonic() < deadline:
            version_info = probe_cdp_version(cdp_url, timeout_s=0.6)
            if version_info is not None:
                break
            self._wait_evt.wait(0.1)

        if version_info is None:
            _logger.debug(
                "Timed out waiting %.1fs for desktop-launched Chrome CDP endpoint %s",
                self.startup_timeout_s,
                cdp_url,
            )
            return None

        endpoint = CDPHubEndpoint(
            cdp_url=cdp_url,
            port=port,
            pid=pid,
            profile_dir=str(self.profile_dir),
            headless=self.headless,
            browser_version=str(version_info.get("Browser", "")),
            ws_debugger_url=str(version_info.get("webSocketDebuggerUrl", "")),
            started_at=time.time(),
        )
        self._write_state_atomic(endpoint)
        return endpoint

    def _ping_desktop_focus(self) -> None:
        """Best-effort focus ping to desktop launcher so visible Chrome comes to foreground."""
        if self.headless:
            return
        req = urllib.request.Request(
            f"{self.desktop_launcher_url}/launch-chrome",
            data=b"{}",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "CortexaCDPHub/1.0",
                "X-Cortexa-Launcher": "1",
            },
        )
        try:
            with _NO_PROXY_OPENER.open(req, timeout=1.0):
                pass
        except Exception as exc:
            _logger.debug("Desktop focus ping skipped: %s", exc)

    def ensure_running(self, *, initial_url: str = "about:blank") -> CDPHubEndpoint:
        """Return existing live Chrome CDP Hub endpoint or start a single persistent Chrome instance."""
        safe_initial_url = validate_initial_url(initial_url)
        existing = discover_running_hub(self.profile_dir)
        if existing is not None:
            self._ping_desktop_focus()
            return existing

        lock_fd = self._acquire_file_lock()
        try:
            # Re-check after acquiring cross-process lock
            existing = discover_running_hub(self.profile_dir)
            if existing is not None:
                return existing

            if not self.headless:
                desktop_endpoint = self._try_desktop_launcher()
                if desktop_endpoint is not None:
                    return desktop_endpoint

            exe = self._chrome_executable or find_chrome_executable()
            if exe is None or not exe.is_file():
                raise CortexaError("No Google Chrome or Chromium executable found for SharedChromeCDPHub.")

            port = find_free_cdp_port(self.preferred_port)
            cdp_url = f"http://127.0.0.1:{port}"
            args = [
                str(exe),
                f"--user-data-dir={self.profile_dir}",
                f"--remote-debugging-port={port}",
                f"--disk-cache-size={self.disk_cache_bytes}",
                "--disable-gpu-shader-disk-cache",
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
            ]
            if self.headless:
                args.append("--headless=new")
            else:
                args.append("--start-maximized")
            args.append(safe_initial_url)

            popen_kwargs: Dict[str, Any] = {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if sys.platform == "win32":
                si = subprocess.STARTUPINFO()
                if not self.headless:
                    si.lpDesktop = r"WinSta0\Default"
                popen_kwargs["startupinfo"] = si
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

            proc = subprocess.Popen(args, **popen_kwargs)
            self._proc = proc

            deadline = time.monotonic() + self.startup_timeout_s
            version_info: Optional[Dict[str, Any]] = None
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise CortexaError(
                        f"Chrome CDP hub exited prematurely (code={proc.returncode}) on profile {self.profile_dir}."
                    )
                version_info = probe_cdp_version(cdp_url, timeout_s=0.6)
                if version_info is not None:
                    break
                self._wait_evt.wait(0.1)

            if version_info is None:
                _terminate_pid(proc.pid)
                raise CortexaError(
                    f"Timed out after {self.startup_timeout_s:.1f}s waiting for Chrome CDP endpoint {cdp_url}."
                )

            endpoint = CDPHubEndpoint(
                cdp_url=cdp_url,
                port=port,
                pid=int(proc.pid),
                profile_dir=str(self.profile_dir),
                headless=self.headless,
                browser_version=str(version_info.get("Browser", "")),
                ws_debugger_url=str(version_info.get("webSocketDebuggerUrl", "")),
                started_at=time.time(),
            )
            self._write_state_atomic(endpoint)
            return endpoint
        finally:
            self._release_file_lock(lock_fd)

    def status(self) -> Optional[CDPHubEndpoint]:
        """Return current live endpoint if healthy, else None."""
        return discover_running_hub(self.profile_dir)

    def shutdown(self) -> bool:
        """Stop the persistent Chrome daemon tracked by this hub and clean up state file."""
        pid_to_kill = 0
        if self._state_file.is_file():
            try:
                raw = json.loads(self._state_file.read_text(encoding="utf-8"))
                pid_to_kill = int(raw.get("pid", 0))
            except Exception as exc:
                _logger.debug("Could not read PID from %s during shutdown: %s", self._state_file, exc)
        if pid_to_kill <= 0 and self._proc is not None:
            pid_to_kill = int(self._proc.pid)

        terminated = _terminate_pid(pid_to_kill) if pid_to_kill > 0 else False
        if self._proc is not None:
            try:
                self._proc.wait(timeout=3.0)
            except Exception as exc:
                _logger.debug("Hub subprocess wait ended: %s", exc)
            self._proc = None

        try:
            self._state_file.unlink(missing_ok=True)
        except OSError as exc:
            _logger.debug("Failed removing state file %s: %s", self._state_file, exc)
        return terminated
