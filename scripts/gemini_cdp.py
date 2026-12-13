"""One-command CDP bridge for Web Gemini (ask / send / extract / discuss / apply).

Connects to the persistent Chrome CDP hub (default http://127.0.0.1:9224),
reuses or opens a Gemini session tab, locks the model pill (default 'Neon'),
inserts non-empty prompts via native CDP insert_text (preventing double-paste),
tracks responseCount + responseText + canvasText separately, detects Gemini
server/connection errors cleanly, and supports low-token agent workflows:

- ``discuss``: 1-turn-per-round terse discussion mode (bounded word count +
  compact stdout JSON so agents never burn turns on write/read round-trips).
- ``apply``: Zero-token direct-to-project file writer (parses ``<<<FILE: path>>>``
  blocks and writes files directly to ``--root`` with path-traversal protection,
  automatic backups, Python syntax checks, optional ``--verify-cmd``, and an
  optional zero-agent-token ``--auto-fix N`` loop directly against Web Gemini).

Exit codes:
    0 = OK
    1 = Empty / invalid input / no file blocks found
    2 = Timeout waiting for Web Gemini
    3 = Gemini server/connection error
    4 = Files applied, but syntax check or --verify-cmd failed
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from playwright.async_api import BrowserContext, Page, async_playwright

DEFAULT_CDP_URL = os.environ.get("GEMINI_CDP_URL", "http://127.0.0.1:9224")
DEFAULT_TARGET_URL = os.environ.get("GEMINI_TARGET_URL", "https://gemini.google.com/app")
DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "Neon")

_ERROR_MARKERS = (
    "sorry, something went wrong",
    "something went wrong",
    "please try your request again",
)

_FORBIDDEN_PATH_PARTS = frozenset({".git", ".gemini_cdp_backups"})
_MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".mdx", ".rst"})

_FILE_BLOCK_RE = re.compile(
    r"^[ \t]*<<<FILE:\s*(.+?)\s*>>>[ \t]*\r?\n(.*?)^[ \t]*<<<END_FILE>>>[ \t]*$",
    re.MULTILINE | re.DOTALL,
)

# Fallback: explicit header line (e.g., "File: app/main.py", "### `app/main.py`")
# immediately (or after one blank line) followed by a fenced code block.
_FALLBACK_HEADER_FENCE_RE = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}\s+|\*{1,2})?(?:(?:File|Path)\s*:\s*)?"
    r"`?([A-Za-z0-9_.\-/\\]+?\.[A-Za-z][A-Za-z0-9_+\-]*)`?\*{0,2}[ \t]*:?[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)?"
    r"[ \t]*```[A-Za-z0-9_+\-]*[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*$",
    re.DOTALL,
)

# Fallback: fenced code block with explicit path in info string (e.g., ```python:app/main.py)
_FALLBACK_INFO_FENCE_RE = re.compile(
    r"(?m)^[ \t]*```[A-Za-z0-9_+\-]*[:\s]+([A-Za-z0-9_.\-/\\]+?\.[A-Za-z][A-Za-z0-9_+\-]*)[ \t]*\r?\n"
    r"(.*?)^[ \t]*```[ \t]*$",
    re.DOTALL,
)


def _build_context_block(
    context_files: list[str],
    root: Path,
    warnings: list[str],
    max_file_chars: int = 60000,
) -> str:
    """Read local context files directly in Python so the calling agent never pays tokens for them."""
    if not context_files:
        return ""
    resolved_root = root.resolve()
    chunks: list[str] = []
    for raw in context_files:
        candidate = Path(raw)
        path = candidate.resolve() if candidate.is_absolute() else (resolved_root / candidate).resolve()
        if not path.is_file():
            warnings.append(f"context_file_not_found:{raw}")
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            warnings.append(f"context_file_read_error:{raw}:{exc}")
            continue
        if len(text) > max_file_chars:
            text = text[:max_file_chars] + "\n... [TRUNCATED]\n"
            warnings.append(f"context_file_truncated:{raw}:{max_file_chars}")
        try:
            label = path.relative_to(resolved_root).as_posix()
        except ValueError:
            label = path.name
        chunks.append(f"<<<CONTEXT_FILE: {label}>>>\n{text}\n<<<END_CONTEXT_FILE>>>")
    if not chunks:
        return ""
    return "[PROJECT CONTEXT FILES]\n" + "\n\n".join(chunks) + "\n[/PROJECT CONTEXT FILES]\n\n"


def _wrap_discuss_prompt(prompt_text: str, max_words: int = 180) -> str:
    """Enforce terse, high-signal replies during multi-round discussion."""
    return (
        "[RESPONSE CONSTRAINTS]\n"
        f"- Keep your entire reply strictly under {max_words} words.\n"
        "- Use terse bullet points: architecture decisions, exact file paths, edge cases, and blockers/questions.\n"
        "- Do NOT output full source code files in this discussion turn.\n"
        "- Skip greetings, praise, and repetition.\n"
        "[/RESPONSE CONSTRAINTS]\n\n"
        f"{prompt_text.strip()}"
    )


def _wrap_apply_prompt(prompt_text: str) -> str:
    """Instruct Web Gemini to emit machine-parseable <<<FILE: ...>>> blocks."""
    return (
        "[STRICT OUTPUT PROTOCOL - MACHINE PARSED]\n"
        "Output every file to create or update using this EXACT delimiter format:\n"
        "<<<FILE: relative/path/to/file.ext>>>\n"
        "<complete raw file contents>\n"
        "<<<END_FILE>>>\n\n"
        "Rules:\n"
        "- Paths MUST be relative to the project root (no leading slash, no '..').\n"
        "- Output the COMPLETE contents of every modified/created file (never '...' or '# unchanged').\n"
        "- Do NOT wrap <<<FILE:...>>> blocks or their contents in markdown triple backticks.\n"
        "- Keep any commentary outside file blocks to at most 2 short sentences.\n"
        "[/STRICT OUTPUT PROTOCOL]\n\n"
        f"{prompt_text.strip()}"
    )


def _strip_accidental_fence(rel_path: str, content: str, warnings: list[str]) -> str:
    """Remove accidental outer markdown code fences inside a non-markdown <<<FILE>>> block."""
    if Path(rel_path).suffix.lower() in _MARKDOWN_EXTENSIONS:
        return content
    lines = content.splitlines()
    if len(lines) >= 2 and re.match(r"^[ \t]*```[A-Za-z0-9_+\-]*[ \t]*$", lines[0]) and re.match(
        r"^[ \t]*```[ \t]*$", lines[-1]
    ):
        warnings.append(f"stripped_accidental_fence:{rel_path}")
        inner = "\n".join(lines[1:-1])
        return inner + ("\n" if content.endswith("\n") else "")
    return content


def parse_file_blocks(raw_text: str, warnings: list[str]) -> list[tuple[str, str]]:
    """Extract (relative_path, content) pairs from Web Gemini output.

    Prefers explicit ``<<<FILE: path>>> ... <<<END_FILE>>>`` blocks. Falls back to
    explicit file-labeled fenced code blocks only if no delimiter blocks are present.
    If the same path appears multiple times, the last occurrence wins and a warning is logged.
    """
    ordered_paths: list[str] = []
    by_path: dict[str, str] = {}

    def _record(path_str: str, body: str) -> None:
        cleaned_path = path_str.strip().strip("`\"'")
        if cleaned_path in by_path:
            warnings.append(f"duplicate_file_block_overridden:{cleaned_path}")
        else:
            ordered_paths.append(cleaned_path)
        by_path[cleaned_path] = body

    primary_matches = list(_FILE_BLOCK_RE.finditer(raw_text))
    if primary_matches:
        for match in primary_matches:
            rel_path = match.group(1).strip().strip("`\"'")
            body = _strip_accidental_fence(rel_path, match.group(2), warnings)
            _record(rel_path, body)
        return [(p, by_path[p]) for p in ordered_paths]

    # Fallback 1: ```lang:path/to/file.ext
    info_matches = list(_FALLBACK_INFO_FENCE_RE.finditer(raw_text))
    if info_matches:
        warnings.append("used_fallback_info_fence_parser")
        for match in info_matches:
            _record(match.group(1), match.group(2))
        return [(p, by_path[p]) for p in ordered_paths]

    # Fallback 2: explicit header line (File: path / ### path) followed by ```...```
    header_matches = list(_FALLBACK_HEADER_FENCE_RE.finditer(raw_text))
    if header_matches:
        warnings.append("used_fallback_header_fence_parser")
        for match in header_matches:
            _record(match.group(1), match.group(2))
        return [(p, by_path[p]) for p in ordered_paths]

    return []


def resolve_safe_target(root: Path, raw_rel_path: str) -> tuple[Optional[Path], Optional[str]]:
    """Resolve a relative path strictly inside ``root``, rejecting traversal or VCS overwrites."""
    cleaned = raw_rel_path.strip().strip("`\"'").replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]

    if not cleaned or "\x00" in cleaned:
        return None, "empty_or_null_path"

    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        return None, f"absolute_path_rejected:{raw_rel_path}"

    rel_obj = Path(cleaned)
    if rel_obj.is_absolute():
        return None, f"absolute_path_rejected:{raw_rel_path}"

    parts = rel_obj.parts
    if not parts or any(part == ".." for part in parts):
        return None, f"path_traversal_rejected:{raw_rel_path}"
    if any(part.lower() in _FORBIDDEN_PATH_PARTS for part in parts):
        return None, f"forbidden_directory_rejected:{raw_rel_path}"

    resolved_root = root.resolve()
    target = (resolved_root / rel_obj).resolve()
    if target == resolved_root or not target.is_relative_to(resolved_root):
        return None, f"outside_root_rejected:{raw_rel_path}"

    return target, None


def _check_python_syntax(root: Path, written_files: list[dict[str, object]]) -> list[dict[str, str]]:
    """Verify current on-disk syntax for every written Python file."""
    resolved_root = root.resolve()
    errors: list[dict[str, str]] = []
    for item in written_files:
        rel_posix = str(item["path"])
        target = resolved_root / rel_posix
        if target.suffix.lower() == ".py" and target.is_file():
            try:
                py_compile.compile(str(target), doraise=True)
            except py_compile.PyCompileError as exc:
                errors.append({"path": rel_posix, "error": str(exc)})
    return errors


def apply_file_blocks(
    blocks: list[tuple[str, str]],
    root: Path,
    warnings: list[str],
    dry_run: bool = False,
    backup: bool = True,
) -> dict[str, object]:
    """Write parsed file blocks directly to disk under ``root`` with backups and py_compile checks."""
    resolved_root = root.resolve()
    backup_root: Optional[Path] = None
    backup_stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    files_written: list[dict[str, object]] = []

    for raw_path, content in blocks:
        target, err = resolve_safe_target(resolved_root, raw_path)
        if err is not None or target is None:
            warnings.append(err or f"invalid_path:{raw_path}")
            continue

        rel_posix = target.relative_to(resolved_root).as_posix()
        existed = target.exists()
        normalized = content.replace("\r\n", "\n").replace("\r", "\n")

        if not dry_run:
            if existed and backup:
                if backup_root is None:
                    backup_root = resolved_root / ".gemini_cdp_backups" / backup_stamp
                backup_dest = backup_root / target.relative_to(resolved_root)
                backup_dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup_dest)

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(normalized, encoding="utf-8", newline="\n")

        line_count = len(normalized.splitlines())
        files_written.append(
            {
                "path": rel_posix,
                "lines": line_count,
                "bytes": len(normalized.encode("utf-8")),
                "created": not existed,
            }
        )

    syntax_errors = [] if dry_run else _check_python_syntax(resolved_root, files_written)

    return {
        "files_written": files_written,
        "backup_dir": str(backup_root) if backup_root else None,
        "syntax_errors": syntax_errors,
    }


def run_verify_command(
    command: str,
    root: Path,
    timeout_s: float = 120.0,
    tail_lines: int = 40,
) -> dict[str, object]:
    """Run a local verification command and return only a bounded tail of its output."""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(root.resolve()),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        lines = combined.splitlines()
        tail = "\n".join(lines[-tail_lines:]) if lines else ""
        return {
            "ran": True,
            "command": command,
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "tail": "" if proc.returncode == 0 else tail,
        }
    except subprocess.TimeoutExpired as exc:
        out_parts = []
        if exc.stdout:
            out_parts.append(str(exc.stdout))
        if exc.stderr:
            out_parts.append(str(exc.stderr))
        tail = "\n".join("\n".join(out_parts).splitlines()[-tail_lines:])
        return {
            "ran": True,
            "command": command,
            "exit_code": 124,
            "passed": False,
            "tail": f"Verification timed out after {timeout_s}s.\n{tail}".strip(),
        }


def _build_autofix_prompt(
    files_written: list[dict[str, object]],
    syntax_errors: list[dict[str, str]],
    verify_result: Optional[dict[str, object]],
    no_blocks_found: bool,
) -> str:
    """Build a minimal targeted error-feedback prompt for Web Gemini."""
    parts: list[str] = []
    if no_blocks_found:
        parts.append(
            "Your previous reply contained NO valid <<<FILE: path>>> ... <<<END_FILE>>> blocks. "
            "Resend ONLY the complete file blocks using the exact delimiter format."
        )
    if syntax_errors:
        err_lines = [f"- {e['path']}: {e['error']}" for e in syntax_errors]
        parts.append("Python syntax errors detected:\n" + "\n".join(err_lines))
    if verify_result and not verify_result.get("passed"):
        parts.append(
            f"Verification command failed (exit {verify_result.get('exit_code')}): "
            f"{verify_result.get('command')}\nOutput tail:\n{verify_result.get('tail')}"
        )
    if files_written:
        paths = ", ".join(str(f["path"]) for f in files_written)
        parts.append(f"Previously written files: {paths}")
    parts.append(
        "Fix ONLY the failing files and return their COMPLETE updated contents in "
        "<<<FILE: relative/path>>> ... <<<END_FILE>>> blocks."
    )
    return _wrap_apply_prompt("\n\n".join(parts))


async def _get_gemini_page(
    context: BrowserContext,
    target_url: str = DEFAULT_TARGET_URL,
    new_chat: bool = False,
) -> Page:
    """Return the pinned Gemini session tab (or fallback to any Gemini tab), else open target_url."""
    if new_chat:
        page = await context.new_page()
        fresh_url = "https://gemini.google.com/app"
        await page.goto(fresh_url, wait_until="domcontentloaded", timeout=30000)
        return page

    if target_url and target_url != "https://gemini.google.com/app":
        for p in context.pages:
            if target_url in (p.url or ""):
                await p.bring_to_front()
                return p
    for p in context.pages:
        if "gemini.google.com" in (p.url or ""):
            await p.bring_to_front()
            return p
    page = await context.new_page()
    await page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
    return page


async def _find_prompt_box(page: Page, timeout_ms: int = 15000):
    """Locate Gemini's rich-textarea / contenteditable prompt input."""
    selectors = [
        'rich-textarea div[contenteditable="true"]',
        'div[role="textbox"][contenteditable="true"]',
        'div.ql-editor[contenteditable="true"]',
        'textarea[aria-label*="prompt" i]',
    ]
    loop = asyncio.get_running_loop()
    deadline = loop.time() + (timeout_ms / 1000.0)
    while loop.time() < deadline:
        for sel in selectors:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                return loc
        await asyncio.sleep(0.25)
    raise TimeoutError("Gemini prompt input box not found or not visible.")


async def _inject_prompt(page: Page, prompt_text: str) -> None:
    """Validate non-empty prompt_text, insert cleanly via CDP insert_text, and submit."""
    if not prompt_text or not prompt_text.strip():
        raise ValueError("Prompt text must not be empty.")
    box = await _find_prompt_box(page)
    await box.click()
    await asyncio.sleep(0.15)

    await page.keyboard.press("Control+A")
    await page.keyboard.press("Backspace")
    await asyncio.sleep(0.1)

    await page.keyboard.insert_text(prompt_text)
    await asyncio.sleep(0.35)

    send_selectors = [
        'button[aria-label*="Send" i]:not([disabled])',
        'button.send-button:not([disabled])',
        'button[mattooltip*="Send" i]:not([disabled])',
    ]
    for sel in send_selectors:
        btn = page.locator(sel).first
        if await btn.count() > 0 and await btn.is_visible():
            await btn.click()
            return

    await page.keyboard.press("Enter")


async def _snapshot_response_state(page: Page) -> dict[str, object]:
    """Capture visible Canvas text, latest model-response text/count, and page title."""
    return await page.evaluate(
        """() => {
            let canvasSource = '';
            let canvasText = '';
            const canvasSelectors = [
                'immersive-editor .cm-content',
                'code-immersive-panel pre',
                'extended-response-panel .markdown',
                'immersive-panel .markdown',
            ];
            for (const sel of canvasSelectors) {
                const el = document.querySelector(sel);
                if (el && el.offsetParent !== null && el.innerText && el.innerText.trim().length > 40) {
                    canvasSource = 'canvas:' + sel;
                    canvasText = el.innerText.trim();
                    break;
                }
            }
            const responses = document.querySelectorAll('model-response, message-content.model-response-text');
            let responseText = '';
            if (responses.length > 0) {
                const last = responses[responses.length - 1];
                const md = last.querySelector('.markdown, message-content') || last;
                responseText = (md.innerText || '').trim();
            }
            return {
                title: document.title || '',
                canvasSource,
                canvasText,
                responseCount: responses.length,
                responseText,
            };
        }"""
    )


async def _is_generating(page: Page) -> bool:
    """Detect whether Gemini is actively streaming a response."""
    return await page.evaluate(
        """() => {
            const stopBtn = document.querySelector(
                'button[aria-label*="Stop" i], button[mattooltip*="Stop" i]'
            );
            if (stopBtn && stopBtn.offsetParent !== null) return true;
            const spinner = document.querySelector('mat-progress-bar, .generating, [aria-busy="true"]');
            return Boolean(spinner && spinner.offsetParent !== null);
        }"""
    )


def _select_active_output(
    snap: dict[str, object],
    prev_canvas_text: str,
) -> tuple[str, str]:
    """Choose Canvas only if it changed since before the prompt; otherwise choose latest model-response."""
    canvas_text = str(snap.get("canvasText") or "")
    if canvas_text and canvas_text != prev_canvas_text:
        return str(snap.get("canvasSource") or "canvas"), canvas_text
    return "model-response", str(snap.get("responseText") or "")


def _is_gemini_error(snap: dict[str, object], text: str) -> bool:
    title = str(snap.get("title") or "").lower()
    if "connection error" in title:
        return True
    lowered = text.strip().lower()
    return any(marker in lowered for marker in _ERROR_MARKERS) and len(lowered) < 160


async def _wait_for_response_settle(
    page: Page,
    prev_snap: dict[str, object],
    timeout_s: float = 180.0,
    settle_s: float = 2.5,
) -> dict[str, object]:
    """Wait for a new/updated response to finish streaming and stabilize."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    prev_count = int(prev_snap.get("responseCount") or 0)
    prev_resp_text = str(prev_snap.get("responseText") or "")
    prev_canvas_text = str(prev_snap.get("canvasText") or "")

    last_text = ""
    stable_since: Optional[float] = None
    saw_new = False

    while (loop.time() - start) < timeout_s:
        generating = await _is_generating(page)
        snap = await _snapshot_response_state(page)
        cur_count = int(snap.get("responseCount") or 0)
        cur_resp_text = str(snap.get("responseText") or "")
        cur_canvas_text = str(snap.get("canvasText") or "")

        if (
            cur_count > prev_count
            or (cur_resp_text and cur_resp_text != prev_resp_text)
            or (cur_canvas_text and cur_canvas_text != prev_canvas_text)
        ):
            saw_new = True

        source, cur_text = _select_active_output(snap, prev_canvas_text)

        if saw_new and cur_text and not generating:
            if _is_gemini_error(snap, cur_text):
                return {"timed_out": False, "error": True, "source": source, "text": cur_text}
            if cur_text == last_text:
                if stable_since is None:
                    stable_since = loop.time()
                elif (loop.time() - stable_since) >= settle_s:
                    return {"timed_out": False, "error": False, "source": source, "text": cur_text}
            else:
                last_text = cur_text
                stable_since = loop.time()
        else:
            if cur_text != last_text:
                last_text = cur_text
                stable_since = None

        await asyncio.sleep(0.8)

    final_snap = await _snapshot_response_state(page)
    source, text = _select_active_output(final_snap, prev_canvas_text)
    return {
        "timed_out": True,
        "error": _is_gemini_error(final_snap, text),
        "source": source,
        "text": text,
    }


async def _ensure_gemini_model(page: Page, desired_model: str = DEFAULT_MODEL) -> str:
    """Ensure the Web Gemini model picker pill is set to desired_model (default 'Neon')."""
    if not desired_model:
        return "skipped"
    pill_info = await page.evaluate(
        """() => {
            const btns = Array.from(document.querySelectorAll('button, [role="button"]'));
            for (const b of btns) {
                const r = b.getBoundingClientRect();
                if (r.width < 30 || r.height < 16 || r.top < 250) continue;
                const txt = (b.innerText || '').trim();
                if (/^(Hydrogen|Neon|Flash|Pro|Thinking|2\\.5|3\\.0)/i.test(txt)) {
                    return {text: txt, x: r.left + r.width * 0.5, y: r.top + r.height * 0.5};
                }
            }
            return null;
        }""",
    )
    if not pill_info:
        return "not_found"
    if desired_model.lower() in pill_info["text"].lower():
        return f"already:{pill_info['text']}"

    await page.mouse.click(pill_info["x"], pill_info["y"])
    await asyncio.sleep(0.5)
    opt_pt = await page.evaluate(
        """(target) => {
            const needle = target.toLowerCase();
            const items = Array.from(document.querySelectorAll('[role="menuitem"], [role="option"], [role="menuitemradio"], button, li, div'));
            for (const el of items) {
                const r = el.getBoundingClientRect();
                if (r.width < 40 || r.height < 20) continue;
                const txt = (el.innerText || '').trim();
                if (txt.toLowerCase().includes(needle) && txt.length < 80) {
                    return {x: r.left + r.width * 0.5, y: r.top + r.height * 0.5, text: txt};
                }
            }
            return null;
        }""",
        desired_model,
    )
    if opt_pt:
        await page.mouse.click(opt_pt["x"], opt_pt["y"])
        await asyncio.sleep(0.4)
        return f"switched:{pill_info['text']}->{desired_model}"
    await page.keyboard.press("Escape")
    return f"option_not_found:{pill_info['text']}"


async def _ask_on_page(
    page: Page,
    prompt_text: str,
    model_name: str,
    timeout_s: float,
) -> dict[str, object]:
    """Send one prompt on an already-open Gemini page and wait for settlement."""
    await _ensure_gemini_model(page, model_name)
    prev_snap = await _snapshot_response_state(page)
    await _inject_prompt(page, prompt_text)
    return await _wait_for_response_settle(page, prev_snap, timeout_s=timeout_s)


async def cmd_ask(
    cdp_url: str,
    target_url: str,
    prompt_text: str,
    out_path: Optional[Path],
    timeout_s: float,
    model_name: str,
    new_chat: bool = False,
    context_files: Optional[list[str]] = None,
    root: Optional[Path] = None,
) -> int:
    if not prompt_text or not prompt_text.strip():
        print(json.dumps({"status": "ERROR", "message": "Empty prompt rejected."}))
        return 1

    warnings: list[str] = []
    ctx_block = _build_context_block(context_files or [], root or Path.cwd(), warnings)
    full_prompt = ctx_block + prompt_text

    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = await _get_gemini_page(context, target_url=target_url, new_chat=new_chat)

        result = await _ask_on_page(page, full_prompt, model_name, timeout_s)
        text = str(result.get("text") or "")
        timed_out = bool(result.get("timed_out"))
        is_error = bool(result.get("error"))

        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")

        if is_error:
            status = "GEMINI_ERROR"
        elif timed_out:
            status = "TIMEOUT"
        else:
            status = "OK" if text else "EMPTY"

        summary = {
            "status": status,
            "source": result.get("source", "unknown"),
            "chars": len(text),
            "out": str(out_path) if out_path else None,
        }
        if warnings:
            summary["warnings"] = warnings
        print(json.dumps(summary, ensure_ascii=False))
        if is_error:
            return 3
        if timed_out:
            return 2
        return 0 if text else 1


async def cmd_discuss(
    cdp_url: str,
    target_url: str,
    prompt_text: str,
    out_path: Optional[Path],
    timeout_s: float,
    model_name: str,
    max_words: int = 180,
    max_stdout_chars: int = 2400,
    new_chat: bool = False,
    context_files: Optional[list[str]] = None,
    root: Optional[Path] = None,
) -> int:
    """1-turn-per-round compact discussion with Web Gemini (no extra read_file turn needed)."""
    if not prompt_text or not prompt_text.strip():
        print(json.dumps({"status": "ERROR", "message": "Empty prompt rejected."}))
        return 1

    warnings: list[str] = []
    ctx_block = _build_context_block(context_files or [], root or Path.cwd(), warnings)
    wrapped = ctx_block + _wrap_discuss_prompt(prompt_text, max_words=max_words)

    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = await _get_gemini_page(context, target_url=target_url, new_chat=new_chat)

        result = await _ask_on_page(page, wrapped, model_name, timeout_s)
        text = str(result.get("text") or "")
        timed_out = bool(result.get("timed_out"))
        is_error = bool(result.get("error"))

        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")

        if is_error:
            status = "GEMINI_ERROR"
        elif timed_out:
            status = "TIMEOUT"
        else:
            status = "OK" if text else "EMPTY"

        truncated = len(text) > max_stdout_chars
        reply_preview = text[:max_stdout_chars] + ("... [TRUNCATED]" if truncated else "")

        summary = {
            "status": status,
            "source": result.get("source", "unknown"),
            "chars": len(text),
            "truncated": truncated,
            "out": str(out_path) if out_path else None,
            "reply": reply_preview,
            "warnings": warnings,
        }
        print(json.dumps(summary, ensure_ascii=False))
        if is_error:
            return 3
        if timed_out:
            return 2
        return 0 if text else 1


def _finalize_apply_summary(
    *,
    root: Path,
    apply_res: dict[str, object],
    verify_res: Optional[dict[str, object]],
    auto_fix_used: int,
    warnings: list[str],
    out_path: Optional[Path],
    dry_run: bool,
    source: str,
    raw_chars: int,
    timed_out: bool = False,
    is_error: bool = False,
) -> tuple[dict[str, object], int]:
    """Compute final compact JSON summary and exit code for ``apply``."""
    files_written = apply_res["files_written"]
    syntax_errors = apply_res["syntax_errors"]
    verify_failed = bool(verify_res and verify_res.get("ran") and not verify_res.get("passed"))

    if is_error:
        status, code = "GEMINI_ERROR", 3
    elif timed_out:
        status, code = "TIMEOUT", 2
    elif not files_written:
        status, code = "NO_FILE_BLOCKS", 1
    elif syntax_errors or verify_failed:
        status, code = "VERIFY_FAILED", 4
    else:
        status, code = ("DRY_RUN_OK" if dry_run else "OK"), 0

    summary: dict[str, object] = {
        "status": status,
        "source": source,
        "root": str(root.resolve()),
        "raw_chars": raw_chars,
        "files_written": files_written,
        "backup_dir": apply_res.get("backup_dir"),
        "syntax_errors": syntax_errors,
        "verify": verify_res,
        "auto_fix_rounds_used": auto_fix_used,
        "out": str(out_path) if out_path else None,
        "warnings": warnings,
    }
    return summary, code


async def cmd_apply(
    cdp_url: str,
    target_url: str,
    root: Path,
    model_name: str,
    timeout_s: float = 180.0,
    prompt_text: Optional[str] = None,
    from_file: Optional[Path] = None,
    from_tab: bool = False,
    out_path: Optional[Path] = None,
    context_files: Optional[list[str]] = None,
    verify_cmd: Optional[str] = None,
    verify_timeout_s: float = 120.0,
    auto_fix_rounds: int = 0,
    dry_run: bool = False,
    backup: bool = True,
    new_chat: bool = False,
) -> int:
    """Write Web Gemini code blocks directly to project files (zero agent copy-paste tokens)."""
    warnings: list[str] = []
    resolved_root = root.resolve()

    # Mode 1: Completely offline apply from an already-saved markdown/text reply
    if from_file is not None:
        if not from_file.is_file():
            print(json.dumps({"status": "ERROR", "message": f"File not found: {from_file}"}))
            return 1
        raw_text = from_file.read_text(encoding="utf-8", errors="replace")
        blocks = parse_file_blocks(raw_text, warnings)
        apply_res = apply_file_blocks(blocks, resolved_root, warnings, dry_run=dry_run, backup=backup)
        verify_res = (
            run_verify_command(verify_cmd, resolved_root, timeout_s=verify_timeout_s)
            if (verify_cmd and not dry_run and apply_res["files_written"])
            else None
        )
        summary, code = _finalize_apply_summary(
            root=resolved_root,
            apply_res=apply_res,
            verify_res=verify_res,
            auto_fix_used=0,
            warnings=warnings,
            out_path=out_path,
            dry_run=dry_run,
            source=f"file:{from_file}",
            raw_chars=len(raw_text),
        )
        print(json.dumps(summary, ensure_ascii=False))
        return code

    # Modes 2 & 3 need Chrome CDP
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = await _get_gemini_page(context, target_url=target_url, new_chat=new_chat)

        if from_tab:
            snap = await _snapshot_response_state(page)
            source, raw_text = _select_active_output(snap, prev_canvas_text="")
            timed_out = False
            is_error = _is_gemini_error(snap, raw_text)
        else:
            if not prompt_text or not prompt_text.strip():
                print(json.dumps({"status": "ERROR", "message": "Empty prompt rejected."}))
                return 1
            ctx_block = _build_context_block(context_files or [], resolved_root, warnings)
            wrapped_prompt = ctx_block + _wrap_apply_prompt(prompt_text)
            result = await _ask_on_page(page, wrapped_prompt, model_name, timeout_s)
            source = str(result.get("source") or "unknown")
            raw_text = str(result.get("text") or "")
            timed_out = bool(result.get("timed_out"))
            is_error = bool(result.get("error"))

        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(raw_text, encoding="utf-8")

        if is_error or timed_out:
            empty_res: dict[str, object] = {
                "files_written": [],
                "backup_dir": None,
                "syntax_errors": [],
            }
            summary, code = _finalize_apply_summary(
                root=resolved_root,
                apply_res=empty_res,
                verify_res=None,
                auto_fix_used=0,
                warnings=warnings,
                out_path=out_path,
                dry_run=dry_run,
                source=source,
                raw_chars=len(raw_text),
                timed_out=timed_out,
                is_error=is_error,
            )
            print(json.dumps(summary, ensure_ascii=False))
            return code

        blocks = parse_file_blocks(raw_text, warnings)
        apply_res = apply_file_blocks(blocks, resolved_root, warnings, dry_run=dry_run, backup=backup)
        verify_res = (
            run_verify_command(verify_cmd, resolved_root, timeout_s=verify_timeout_s)
            if (verify_cmd and not dry_run and apply_res["files_written"] and not apply_res["syntax_errors"])
            else None
        )

        # Optional zero-agent-token auto-fix loop directly against Web Gemini
        auto_fix_used = 0
        if not dry_run and auto_fix_rounds > 0:
            while auto_fix_used < auto_fix_rounds:
                no_blocks = not apply_res["files_written"]
                has_syntax = bool(apply_res["syntax_errors"])
                verify_failed = bool(verify_res and verify_res.get("ran") and not verify_res.get("passed"))
                if not (no_blocks or has_syntax or verify_failed):
                    break

                auto_fix_used += 1
                fix_prompt = _build_autofix_prompt(
                    files_written=apply_res["files_written"],  # type: ignore[arg-type]
                    syntax_errors=apply_res["syntax_errors"],  # type: ignore[arg-type]
                    verify_result=verify_res,
                    no_blocks_found=no_blocks,
                )
                fix_result = await _ask_on_page(page, fix_prompt, model_name, timeout_s)
                source = str(fix_result.get("source") or source)
                raw_text = str(fix_result.get("text") or "")
                timed_out = bool(fix_result.get("timed_out"))
                is_error = bool(fix_result.get("error"))

                if out_path is not None:
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(raw_text, encoding="utf-8")

                if is_error or timed_out:
                    warnings.append(f"autofix_round_{auto_fix_used}_aborted")
                    break

                fix_blocks = parse_file_blocks(raw_text, warnings)
                fix_apply = apply_file_blocks(
                    fix_blocks, resolved_root, warnings, dry_run=False, backup=backup
                )
                # Merge written file records cleanly (last write per path wins)
                merged_map: dict[str, dict[str, object]] = {
                    str(item["path"]): item for item in apply_res["files_written"]  # type: ignore[union-attr]
                }
                for item in fix_apply["files_written"]:  # type: ignore[union-attr]
                    merged_map[str(item["path"])] = item
                apply_res["files_written"] = list(merged_map.values())
                apply_res["syntax_errors"] = _check_python_syntax(
                    resolved_root,
                    apply_res["files_written"],  # type: ignore[arg-type]
                )
                if fix_apply.get("backup_dir") and not apply_res.get("backup_dir"):
                    apply_res["backup_dir"] = fix_apply["backup_dir"]

                verify_res = (
                    run_verify_command(verify_cmd, resolved_root, timeout_s=verify_timeout_s)
                    if (verify_cmd and apply_res["files_written"] and not apply_res["syntax_errors"])
                    else None
                )

        summary, code = _finalize_apply_summary(
            root=resolved_root,
            apply_res=apply_res,
            verify_res=verify_res,
            auto_fix_used=auto_fix_used,
            warnings=warnings,
            out_path=out_path,
            dry_run=dry_run,
            source=source,
            raw_chars=len(raw_text),
            timed_out=timed_out,
            is_error=is_error,
        )
        print(json.dumps(summary, ensure_ascii=False))
        return code


async def cmd_send(
    cdp_url: str,
    target_url: str,
    prompt_text: str,
    model_name: str,
    new_chat: bool = False,
) -> int:
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = await _get_gemini_page(context, target_url=target_url, new_chat=new_chat)
        await _ensure_gemini_model(page, model_name)
        await _inject_prompt(page, prompt_text)
        print(json.dumps({"status": "SENT", "chars": len(prompt_text)}))
        return 0


async def cmd_extract(cdp_url: str, target_url: str, out_path: Optional[Path]) -> int:
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        page = await _get_gemini_page(context, target_url=target_url)
        snap = await _snapshot_response_state(page)
        source, text = _select_active_output(snap, prev_canvas_text="")
        if out_path is not None:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")
        print(json.dumps({"status": "OK" if text else "EMPTY", "source": source, "chars": len(text)}))
        return 0 if text else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Web Gemini CDP Bridge (Low-Token Edition)")
    parser.add_argument("--cdp-url", default=DEFAULT_CDP_URL, help="Chrome CDP HTTP endpoint")
    parser.add_argument("--target-url", default=DEFAULT_TARGET_URL, help="Pinned Gemini session URL")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model pill to lock (default: Neon)")
    parser.add_argument(
        "--new-chat",
        action="store_true",
        help="Open a fresh Gemini chat tab instead of reusing an existing one",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Existing command: ask
    p_ask = sub.add_parser("ask", help="Send prompt, wait for completion, save raw response")
    g_ask = p_ask.add_mutually_exclusive_group(required=True)
    g_ask.add_argument("--file", type=Path, help="Path to prompt file")
    g_ask.add_argument("--prompt", type=str, help="Inline prompt string")
    p_ask.add_argument("--out", type=Path, default=None, help="Output file path")
    p_ask.add_argument("--timeout", type=float, default=180.0, help="Max wait seconds")
    p_ask.add_argument(
        "--context-files",
        nargs="*",
        default=[],
        help="Local files packed directly into prompt by Python (0 agent read tokens)",
    )
    p_ask.add_argument("--root", type=Path, default=Path.cwd(), help="Base dir for --context-files")

    # New command: discuss (low-token 1-turn back-and-forth)
    p_disc = sub.add_parser(
        "discuss",
        help="Low-token 1-turn discussion (enforces terse reply & prints compact JSON to stdout)",
    )
    g_disc = p_disc.add_mutually_exclusive_group(required=True)
    g_disc.add_argument("--file", type=Path, help="Path to prompt file")
    g_disc.add_argument("--prompt", type=str, help="Inline prompt string")
    p_disc.add_argument("--out", type=Path, default=None, help="Optional file to save full reply")
    p_disc.add_argument("--timeout", type=float, default=180.0, help="Max wait seconds")
    p_disc.add_argument("--max-words", type=int, default=180, help="Max reply word budget (default: 180)")
    p_disc.add_argument(
        "--max-stdout-chars",
        type=int,
        default=2400,
        help="Max characters returned in stdout JSON (default: 2400)",
    )
    p_disc.add_argument(
        "--context-files",
        nargs="*",
        default=[],
        help="Local files packed directly into prompt by Python (0 agent read tokens)",
    )
    p_disc.add_argument("--root", type=Path, default=Path.cwd(), help="Base dir for --context-files")

    # New command: apply (zero-token direct-to-project code writer + auto-fix loop)
    p_app = sub.add_parser(
        "apply",
        help="Have Web Gemini emit <<<FILE: path>>> blocks and write them directly to --root",
    )
    g_app = p_app.add_mutually_exclusive_group(required=True)
    g_app.add_argument("--prompt", type=str, help="Inline coding task prompt")
    g_app.add_argument("--file", type=Path, help="Path to coding task prompt file")
    g_app.add_argument("--from-file", type=Path, help="Offline: apply blocks from an existing reply file")
    g_app.add_argument(
        "--from-tab",
        action="store_true",
        help="Extract latest reply from open Gemini tab and apply its file blocks directly",
    )
    p_app.add_argument("--root", type=Path, default=Path.cwd(), help="Target project root directory")
    p_app.add_argument("--out", type=Path, default=None, help="Optional path to save raw Gemini reply")
    p_app.add_argument("--timeout", type=float, default=180.0, help="Max wait seconds per Gemini turn")
    p_app.add_argument(
        "--context-files",
        nargs="*",
        default=[],
        help="Local files packed directly into prompt by Python (0 agent read tokens)",
    )
    p_app.add_argument(
        "--verify-cmd",
        type=str,
        default=None,
        help="Optional shell command (e.g. 'pytest -q') run inside --root after applying files",
    )
    p_app.add_argument("--verify-timeout", type=float, default=120.0, help="Verify command timeout (s)")
    p_app.add_argument(
        "--auto-fix",
        type=int,
        default=0,
        help="Max zero-agent-token auto-fix rounds directly with Web Gemini if syntax/verify fails",
    )
    p_app.add_argument("--dry-run", action="store_true", help="Parse and preview files without writing")
    p_app.add_argument("--no-backup", action="store_true", help="Skip .gemini_cdp_backups before overwrite")

    # Existing command: send
    p_send = sub.add_parser("send", help="Send prompt without waiting")
    g_send = p_send.add_mutually_exclusive_group(required=True)
    g_send.add_argument("--file", type=Path)
    g_send.add_argument("--prompt", type=str)

    # Existing command: extract
    p_ext = sub.add_parser("extract", help="Extract latest response")
    p_ext.add_argument("--out", type=Path, default=None)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "ask":
        prompt_text = args.file.read_text(encoding="utf-8") if args.file else args.prompt
        return asyncio.run(
            cmd_ask(
                args.cdp_url,
                args.target_url,
                prompt_text,
                args.out,
                args.timeout,
                args.model,
                new_chat=args.new_chat,
                context_files=args.context_files,
                root=args.root,
            )
        )
    if args.command == "discuss":
        prompt_text = args.file.read_text(encoding="utf-8") if args.file else args.prompt
        return asyncio.run(
            cmd_discuss(
                args.cdp_url,
                args.target_url,
                prompt_text,
                args.out,
                args.timeout,
                args.model,
                max_words=args.max_words,
                max_stdout_chars=args.max_stdout_chars,
                new_chat=args.new_chat,
                context_files=args.context_files,
                root=args.root,
            )
        )
    if args.command == "apply":
        prompt_text = None
        if args.file:
            prompt_text = args.file.read_text(encoding="utf-8")
        elif args.prompt is not None:
            prompt_text = args.prompt
        return asyncio.run(
            cmd_apply(
                cdp_url=args.cdp_url,
                target_url=args.target_url,
                root=args.root,
                model_name=args.model,
                timeout_s=args.timeout,
                prompt_text=prompt_text,
                from_file=args.from_file,
                from_tab=args.from_tab,
                out_path=args.out,
                context_files=args.context_files,
                verify_cmd=args.verify_cmd,
                verify_timeout_s=args.verify_timeout,
                auto_fix_rounds=max(0, args.auto_fix),
                dry_run=args.dry_run,
                backup=not args.no_backup,
                new_chat=args.new_chat,
            )
        )
    if args.command == "send":
        prompt_text = args.file.read_text(encoding="utf-8") if args.file else args.prompt
        return asyncio.run(
            cmd_send(args.cdp_url, args.target_url, prompt_text, args.model, new_chat=args.new_chat)
        )
    if args.command == "extract":
        return asyncio.run(cmd_extract(args.cdp_url, args.target_url, args.out))
    return 1


if __name__ == "__main__":
    sys.exit(main())
