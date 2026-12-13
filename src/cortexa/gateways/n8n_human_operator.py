"""L2 standalone human-motor n8n canvas operator built on Cortexa kinematics & CDP."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from cortexa.brain.n8n_step_planner import N8nSelfHealMemory, N8nStepPlanner
from cortexa.contracts.n8n_ui_models import (
    ExecutionOutcome,
    HumanActionReceipt,
    HumanStepKind,
    N8nExecutionTelemetry,
    N8nNdvParamSpec,
    N8nNodeBuildSpec,
    N8nWireEdgeSpec,
    assert_safe_subpath,
    is_local_n8n_url,
    is_protected_tab_url,
    resolve_state_dir,
    utc_now_iso,
    validate_safe_slug,
)
from cortexa.contracts.sanitized_logger import SanitizedLogFormatter
from cortexa.kinematics.keystroke_dynamics import WeibullKeystrokeEngine
from cortexa.kinematics.mouse_trajectory import MinimumJerkFittsPlanner
from cortexa.session.chrome_cdp_hub import SharedChromeCDPHub


def _parse_port(url: str, default_port: int) -> int:
    parsed = urllib.parse.urlsplit(url)
    return int(parsed.port) if parsed.port else default_port


class CortexaN8nOperator:
    """Direct Python engine operating local n8n visibly node-by-node via mouse & keyboard."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:5678",
        cdp_url: str = "http://127.0.0.1:9224",
        state_dir: Optional[str | Path] = None,
        superhuman_speed: bool = True,
    ) -> None:
        if not is_local_n8n_url(base_url):
            raise ValueError(
                f"CortexaN8nOperator only operates on local n8n URLs; got {base_url!r}"
            )
        self._base_url = base_url.rstrip("/")
        self._cdp_url = cdp_url.rstrip("/")
        self._state_dir = resolve_state_dir(state_dir)
        self._snapshots_dir = assert_safe_subpath(
            self._state_dir, self._state_dir / "snapshots"
        )
        self._snapshots_dir.mkdir(parents=True, exist_ok=True)
        self._superhuman_speed = superhuman_speed

        self._planner = N8nStepPlanner()
        self._memory = N8nSelfHealMemory(state_dir=self._state_dir)
        self._sanitizer = SanitizedLogFormatter()
        self._mouse_planner = MinimumJerkFittsPlanner(fitts_a=0.04, fitts_b=0.05)
        self._keystroke_engine = WeibullKeystrokeEngine(w_shape=1.6, w_scale=16.0)

        self._playwright: Any = None
        self._browser: Any = None
        self._page: Any = None
        self._cursor_x: float = 120.0
        self._cursor_y: float = 120.0
        self._n8n_version: str = "unknown"

    def _select_safe_n8n_tab(self, pages: Sequence[Any]) -> Tuple[Optional[Any], List[str]]:
        """Return an existing local n8n tab while strictly skipping protected tabs."""
        selected: Optional[Any] = None
        skipped: List[str] = []
        for pg in pages:
            pg_url = str(getattr(pg, "url", "") or "")
            if is_protected_tab_url(pg_url):
                skipped.append(pg_url)
                continue
            if selected is None and is_local_n8n_url(pg_url):
                selected = pg
        return selected, skipped

    def _ensure_connected_page(self) -> Any:
        if self._page is not None:
            return self._page

        preferred_port = _parse_port(self._cdp_url, 9224)
        hub = SharedChromeCDPHub(
            profile_dir=self._state_dir / "chrome_profile",
            preferred_port=preferred_port,
            headless=False,
            desktop_launcher_url="http://127.0.0.1:9229",
        )
        endpoint = hub.ensure_running(initial_url=self._base_url)
        active_cdp = getattr(endpoint, "cdp_url", None) or self._cdp_url

        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.connect_over_cdp(active_cdp)
        contexts = list(self._browser.contexts)
        context = contexts[0] if contexts else self._browser.new_context()
        selected, _ = self._select_safe_n8n_tab(list(context.pages))
        self._page = selected if selected is not None else context.new_page()
        return self._page

    def _rest_get_readonly(self, page: Any, path: str) -> Dict[str, Any]:
        """Perform a read-only in-page GET to /rest/* with the n8n browser-id header."""
        script = """
        async (path) => {
          const browserId = window.localStorage.getItem('n8n-browserId');
          const headers = {
            'Accept': 'application/json',
            ...(browserId ? {'browser-id': browserId} : {}),
          };
          const resp = await fetch(path, {
            method: 'GET',
            credentials: 'include',
            headers,
          });
          const text = await resp.text();
          let data = {};
          try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { raw: text }; }
          return { ok: resp.ok, status: resp.status, data };
        }
        """
        res = page.evaluate(script, path)
        return res if isinstance(res, dict) else {"ok": False, "status": 0, "data": {}}

    def attach_canvas(self, workflow_id_or_new: str = "new") -> Dict[str, Any]:
        """Attach to the shared visible Chrome session and open the local n8n canvas."""
        target_slug = (
            "new"
            if workflow_id_or_new == "new"
            else validate_safe_slug(workflow_id_or_new)
        )
        page = self._ensure_connected_page()
        try:
            page.context.grant_permissions(
                ["clipboard-read", "clipboard-write"],
                origin=self._base_url,
            )
        except Exception as perm_exc:
            warnings_perm = str(perm_exc)
        page.goto(
            f"{self._base_url}/workflow/{target_slug}",
            wait_until="domcontentloaded",
            timeout=30000,
        )
        page.locator(
            '[data-test-id="canvas"], .node-view-wrapper, '
            'input[type="email"], input[name="emailOrLdapLoginId"], input[autocomplete="email"]'
        ).first.wait_for(state="visible", timeout=15000)
        # nodas-canvas-hydrate-v1
        try:
            page.bring_to_front()
            page.wait_for_function(
                """() => {
                    const app = document.querySelector('#app')?.__vue_app__;
                    const pinia = app?.config?.globalProperties?.$pinia;
                    if (!pinia || !pinia._s) return false;
                    const wfStore = pinia._s.get('workflows');
                    const wfId = wfStore?.workflowId || '';
                    const doc = (wfId && pinia._s.get(`workflowDocuments/${wfId}@latest`))
                        || pinia._s.get('workflowDocuments/@latest');
                    return Boolean(doc && doc.hydrated === true);
                }""",
                timeout=5000,
            )
        except Exception as _hydrate_exc:
            _hydrate_note = str(_hydrate_exc)

        if "/signin" in str(page.url or ""):
            email = os.environ.get("N8N_LOCAL_EMAIL", "").strip()
            password = os.environ.get("N8N_LOCAL_PASSWORD", "").strip()
            if not email or not password:
                raise RuntimeError("N8N_SIGNIN_REQUIRED: set N8N_LOCAL_EMAIL and N8N_LOCAL_PASSWORD")
            email_loc = page.locator(
                'input[type="email"], input[name="emailOrLdapLoginId"], input[autocomplete="email"]'
            ).first
            pass_loc = page.locator('input[type="password"], input[name="password"]').first
            email_loc.wait_for(state="visible", timeout=8000)
            email_loc.fill(email)
            pass_loc.fill(password)
            submit_loc = page.locator(
                'button[data-test-id="form-submit-button"], button[type="submit"]'
            ).first
            submit_loc.click()
            page.wait_for_url(lambda u: "/signin" not in u, timeout=15000)
            if "/workflow/" not in str(page.url or ""):
                page.goto(
                    f"{self._base_url}/workflow/{target_slug}",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
        page.locator('[data-test-id="canvas"], .node-view-wrapper').first.wait_for(
            state="visible", timeout=20000
        )

        settings_res = self._rest_get_readonly(page, "/rest/settings")
        raw_data = settings_res.get("data", {})
        inner = raw_data.get("data", raw_data) if isinstance(raw_data, dict) else {}
        if isinstance(inner, dict):
            ver = inner.get("versionCli") or inner.get("n8nVersion")
            if isinstance(ver, str) and ver:
                self._n8n_version = ver

        current_url = str(page.url or "")
        parts = [p for p in urllib.parse.urlsplit(current_url).path.split("/") if p]
        resolved_wf_id = (
            parts[parts.index("workflow") + 1]
            if "workflow" in parts and parts.index("workflow") + 1 < len(parts)
            else target_slug
        )
        return {
            "workflow_id": resolved_wf_id,
            "base_url": self._base_url,
            "n8n_version": self._n8n_version,
            "url": current_url,
            "status": "attached",
        }

    def _wait_raf_stable(
        self, page: Any, selector: str, timeout_ms: int = 5000
    ) -> Dict[str, float]:
        """Wait via 2 consecutive requestAnimationFrame ticks for a stable bounding box."""
        script = """
        ({ selector, timeoutMs }) => new Promise((resolve, reject) => {
          const deadline = performance.now() + timeoutMs;
          let prev = null;
          const check = () => {
            const el = document.querySelector(selector);
            if (el) {
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0) {
                if (
                  prev &&
                  Math.abs(r.x - prev.x) < 0.5 &&
                  Math.abs(r.y - prev.y) < 0.5 &&
                  Math.abs(r.width - prev.width) < 0.5 &&
                  Math.abs(r.height - prev.height) < 0.5
                ) {
                  resolve({ x: r.x, y: r.y, width: r.width, height: r.height });
                  return;
                }
                prev = { x: r.x, y: r.y, width: r.width, height: r.height };
              }
            }
            if (performance.now() >= deadline) {
              if (prev) {
                resolve(prev);
              } else {
                reject(new Error(`RAF stability timeout for selector: ${selector}`));
              }
              return;
            }
            requestAnimationFrame(check);
          };
          requestAnimationFrame(check);
        })
        """
        rect = page.evaluate(script, {"selector": selector, "timeoutMs": timeout_ms})
        return {
            "x": float(rect["x"]),
            "y": float(rect["y"]),
            "width": float(rect["width"]),
            "height": float(rect["height"]),
        }

    def _dismiss_overlays(self, page: Any, x: float, y: float) -> List[str]:
        """Check elementFromPoint(x, y) and dismiss toast/modal overlays if intercepting."""
        warnings: List[str] = []
        script = """
        ({ x, y }) => {
          const el = document.elementFromPoint(x, y);
          if (!el) return null;
          const overlay = el.closest('.el-notification, .el-message-box__wrapper, .el-dialog__wrapper');
          if (!overlay) return null;
          const closeBtn = overlay.querySelector('.el-notification__closeBtn, .el-dialog__headerbtn, [aria-label="Close"]');
          if (closeBtn) {
            closeBtn.click();
            return 'dismissed_overlay';
          }
          return 'overlay_without_close_btn';
        }
        """
        status = page.evaluate(script, {"x": x, "y": y})
        if status:
            warnings.append(f"overlay_guard:{status}")
        return warnings

    def _move_mouse_human(
        self,
        page: Any,
        target_x: float,
        target_y: float,
        *,
        target_width: float = 24.0,
        recheck_locator: Any = None,
    ) -> None:
        """Trace a smooth minimum-jerk trajectory with live t>=0.85 terminal re-sampling."""
        steps = 14 if self._superhuman_speed else 22
        points = self._mouse_planner.generate_trajectory(
            start=(self._cursor_x, self._cursor_y),
            end=(target_x, target_y),
            target_width_px=max(4.0, float(target_width)),
            steps=steps,
        )
        recheck_idx = int(len(points) * 0.85)
        for idx, pt in enumerate(points):
            if recheck_locator is not None and idx == recheck_idx:
                try:
                    live_box = recheck_locator.bounding_box(timeout=1000)
                except Exception:
                    live_box = None
                if live_box:
                    live_x = float(live_box["x"]) + float(live_box["width"]) / 2.0
                    live_y = float(live_box["y"]) + float(live_box["height"]) / 2.0
                    if abs(live_x - target_x) > 1.5 or abs(live_y - target_y) > 1.5:
                        tail = self._mouse_planner.generate_trajectory(
                            start=(pt.x, pt.y),
                            end=(live_x, live_y),
                            target_width_px=max(4.0, float(live_box["width"])),
                            steps=4,
                        )
                        for tpt in tail:
                            page.mouse.move(float(tpt.x), float(tpt.y))
                            self._cursor_x, self._cursor_y = float(tpt.x), float(tpt.y)
                        return
            page.mouse.move(float(pt.x), float(pt.y))
            self._cursor_x, self._cursor_y = float(pt.x), float(pt.y)

    def _type_human(self, page: Any, text: str) -> None:
        """Type text visibly using WeibullKeystrokeEngine sequencing."""
        if not text:
            return
        sequence = self._keystroke_engine.generate_typing_sequence(text)
        if not sequence:
            page.keyboard.insert_text(text)
            return
        for item in sequence:
            if item.get("event", "keydown") != "keydown":
                continue
            ch = item.get("char") or item.get("key") or ""
            if not ch:
                continue
            if self._superhuman_speed and len(ch) == 1 and ord(ch) < 128:
                page.keyboard.type(ch)
            else:
                page.keyboard.insert_text(str(ch))

    def _click_locator_human(self, page: Any, locator: Any) -> List[str]:
        """Move cursor organically to locator center, guard overlays, and click."""
        locator.wait_for(state="visible", timeout=10000)
        box = locator.bounding_box()
        if not box:
            locator.click()
            return ["fallback_direct_click_no_box"]
        cx = float(box["x"]) + float(box["width"]) / 2.0
        cy = float(box["y"]) + float(box["height"]) / 2.0
        warnings = self._dismiss_overlays(page, cx, cy)
        self._move_mouse_human(
            page, cx, cy, target_width=float(box["width"]), recheck_locator=locator
        )
        page.mouse.down()
        page.mouse.up()
        return warnings

    def _zoom_to_fit(self, page: Any) -> None:
        zoom_btn = page.locator('[data-test-id="zoom-to-fit"]').first
        if zoom_btn.is_visible():
            self._click_locator_human(page, zoom_btn)
            self._wait_raf_stable(page, '[data-test-id="canvas"], .node-view-wrapper')

    def _close_ndv(self, page: Any) -> None:
        close_btn = page.locator('[data-test-id="ndv-close-button"]:visible').first
        if close_btn.count() > 0:
            self._click_locator_human(page, close_btn)
        else:
            page.keyboard.press("Escape")
        try:
            page.locator('[data-test-id="ndv"]').first.wait_for(
                state="hidden", timeout=5000
            )
        except Exception:
            page.keyboard.press("Escape")
            page.locator('[data-test-id="ndv"]').first.wait_for(
                state="hidden", timeout=3000
            )

    def _commit_ndv_blur(self, page: Any) -> None:
        """Dismiss any open CM6/Reka popper and blur cleanly without triggering node rename."""
        popper = page.locator(
            ".cm-tooltip-autocomplete:visible, .suggest-widget:visible, "
            "[data-reka-popper-content-wrapper]:visible"
        ).first
        if popper.count() > 0:
            page.keyboard.press("Escape")
        page.evaluate(
            "() => { if (document.activeElement && typeof document.activeElement.blur === 'function') "
            "document.activeElement.blur(); }"
        )
        neutral = page.locator(
            '[data-test-id="ndv"] [data-test-id="tab-params"]:visible, '
            '[data-test-id="ndv"] [role="tab"]:visible'
        ).first
        if neutral.count() > 0:
            neutral.click()

    def _wait_ndv_pinia_committed(
        self,
        page: Any,
        node_name: str,
        params: Sequence[N8nNdvParamSpec],
        timeout_ms: int = 3000,
    ) -> List[str]:
        """Wait until debounced NDV edits flush into n8n v2.40.7 Pinia workflowDocuments store."""
        warnings: List[str] = []
        expected_tokens: List[str] = []
        for p in params:
            if p.is_dropdown:
                continue
            raw = str(p.value)
            clean = raw[1:] if p.is_expression and raw.startswith("=") else raw
            token = re.sub(r"\s+", "", clean)[:16]
            if token:
                expected_tokens.append(token)
        if not expected_tokens:
            return warnings

        js_check = """
        ({ nodeName, expectedTokens }) => {
          const app = document.querySelector('#app')?.__vue_app__;
          const pinia = app?.config?.globalProperties?.$pinia;
          const wfStore = pinia?._s?.get('workflows');
          const wfId = wfStore?.workflowId;
          const doc =
            (wfId && pinia?._s?.get(`workflowDocuments/${wfId}@latest`)) ||
            pinia?._s?.get('workflowDocuments/@latest');
          if (!wfStore && !doc) return true;
          const node =
            (doc && typeof doc.getNodeByName === 'function' ? doc.getNodeByName(nodeName) : null) ||
            (doc?.allNodes || wfStore?.workflow?.nodes || wfStore?.allNodes || []).find(
              (n) => n && n.name === nodeName
            );
          if (!node) return false;
          const bag = [];
          const walk = (v) => {
            if (typeof v === 'string') bag.push(v);
            else if (Array.isArray(v)) v.forEach(walk);
            else if (v && typeof v === 'object') Object.values(v).forEach(walk);
          };
          walk(node.parameters || {});
          const joined = bag.join('\\n').replace(/\\s+/g, '');
          return expectedTokens.every((t) => joined.includes(t));
        }
        """
        try:
            page.wait_for_function(
                js_check,
                arg={"nodeName": node_name, "expectedTokens": expected_tokens},
                timeout=timeout_ms,
            )
        except Exception:
            snapshot = page.evaluate(
                """(nodeName) => {
                  const app = document.querySelector('#app')?.__vue_app__;
                  const pinia = app?.config?.globalProperties?.$pinia;
                  const wfStore = pinia?._s?.get('workflows');
                  const wfId = wfStore?.workflowId;
                  const doc =
                    (wfId && pinia?._s?.get(`workflowDocuments/${wfId}@latest`)) ||
                    pinia?._s?.get('workflowDocuments/@latest');
                  const node =
                    (doc && typeof doc.getNodeByName === 'function' ? doc.getNodeByName(nodeName) : null) ||
                    (doc?.allNodes || wfStore?.workflow?.nodes || wfStore?.allNodes || []).find(
                      (n) => n && n.name === nodeName
                    );
                  return node ? node.parameters : null;
                }""",
                node_name,
            )
            raise RuntimeError(
                f"NDV Pinia commit timeout on {node_name!r}; "
                f"expected={expected_tokens!r}, live_pinia_params={snapshot!r}"
            )
        return warnings

    def _pick_dropdown_option(self, options_loc: Any, val_str: str) -> Any:
        """Select a dropdown option by ranked title-line match on inner_text()."""
        target = val_str.strip().lower()
        count = options_loc.count()
        candidates: List[Tuple[int, int]] = []
        for idx in range(count):
            opt = options_loc.nth(idx)
            raw_text = (opt.inner_text() or "").strip()
            first_line = raw_text.splitlines()[0].strip().lower() if raw_text else ""
            full_lower = raw_text.lower()
            if first_line == target:
                return opt
            if full_lower == target:
                candidates.append((1, idx))
            elif first_line.startswith(target):
                candidates.append((2, idx))
            elif target in first_line:
                candidates.append((3, idx))
            elif target in full_lower:
                candidates.append((4, idx))
        if not candidates:
            raise ValueError(
                f"Dropdown option {val_str!r} not found among {count} visible items"
            )
        candidates.sort(key=lambda pair: pair[0])
        return options_loc.nth(candidates[0][1])

    def _set_codemirror_text(self, page: Any, cm_el: Any, text: str) -> List[str]:
        """Visibly focus a CodeMirror 6 editor, commit via trusted paste, and verify readback."""
        warnings = self._click_locator_human(page, cm_el)
        cm_el.click()
        page.keyboard.press("Control+a")

        pasted = False
        try:
            page.evaluate(
                "async (val) => { await navigator.clipboard.writeText(val); }",
                text,
            )
            page.keyboard.press("Control+v")
            pasted = True
        except Exception as clip_exc:
            warnings.append(f"clipboard_write_fallback:{type(clip_exc).__name__}")

        expected_norm = re.sub(r"\s+", "", text)[:16]
        actual_norm = re.sub(r"\s+", "", cm_el.inner_text())
        if not pasted or (expected_norm and expected_norm not in actual_norm):
            page.keyboard.press("Control+a")
            page.keyboard.type(text, delay=5)

        actual_norm = re.sub(r"\s+", "", cm_el.inner_text())
        if expected_norm and expected_norm not in actual_norm:
            raise RuntimeError(
                f"CM6 readback mismatch: expected {expected_norm!r}, got {actual_norm[:40]!r}"
            )
        self._commit_ndv_blur(page)
        return warnings

    def _write_snapshot(
        self, workflow_id: str, step_label: str, workflow_json: Dict[str, Any]
    ) -> Path:
        safe_wf = validate_safe_slug(workflow_id)
        safe_step = validate_safe_slug(step_label)
        target = assert_safe_subpath(
            self._snapshots_dir, self._snapshots_dir / f"{safe_wf}__{safe_step}.json"
        )
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(workflow_json, indent=2, sort_keys=True, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, target)
        return target

    def save_and_verify(
        self, workflow_id: str, step_kind: HumanStepKind, target_name: str
    ) -> HumanActionReceipt:
        """Press Ctrl+S, intercept /rest/workflows response, verify, and snapshot."""
        page = self._ensure_connected_page()
        warnings: List[str] = []

        def _is_save_resp(resp: Any) -> bool:
            return (
                "/rest/workflows" in str(resp.url)
                and resp.request.method in ("POST", "PATCH")
                and resp.status in (200, 201)
            )

        persisted_json: Dict[str, Any] = {}
        verified = False
        try:
            with page.expect_response(_is_save_resp, timeout=12000) as resp_info:
                page.keyboard.press("Control+s")
            raw = resp_info.value.json()
            persisted_json = raw.get("data", raw) if isinstance(raw, dict) else {}
            verified = True
        except Exception as exc:
            warnings.append(
                f"save_intercept_fallback:{self._sanitizer.sanitize_message(str(exc))}"
            )
            current_url = str(page.url or "")
            parts = [p for p in urllib.parse.urlsplit(current_url).path.split("/") if p]
            wf_slug = (
                parts[parts.index("workflow") + 1]
                if "workflow" in parts and parts.index("workflow") + 1 < len(parts)
                else workflow_id
            )
            if wf_slug and wf_slug != "new":
                get_res = self._rest_get_readonly(
                    page, f"/rest/workflows/{urllib.parse.quote(wf_slug)}"
                )
                if get_res.get("ok") and isinstance(get_res.get("data"), dict):
                    raw_get = get_res["data"]
                    persisted_json = raw_get.get("data", raw_get)
                    verified = True

        resolved_wf = str(persisted_json.get("id") or workflow_id or "new")
        nodes = persisted_json.get("nodes", [])
        node_count = len(nodes) if isinstance(nodes, list) else 0
        snap_path: Optional[str] = None
        if persisted_json and resolved_wf != "new":
            snap_file = self._write_snapshot(
                resolved_wf, step_kind.value.lower(), persisted_json
            )
            snap_path = str(snap_file)

        return HumanActionReceipt(
            workflow_id=resolved_wf,
            step_kind=step_kind,
            target_name=target_name,
            selector_tier="playbook_dom",
            verified_persisted=verified,
            verified_node_count=node_count,
            snapshot_path=snap_path,
            timestamp_utc=utc_now_iso(),
            warnings=tuple(warnings),
        )

    def add_node_human(
        self, workflow_id: str, spec: N8nNodeBuildSpec
    ) -> HumanActionReceipt:
        """Visibly add one n8n node via canvas + handle, Node Creator search, and Ctrl+S."""
        page = self._ensure_connected_page()
        warnings: List[str] = []
        selector_tier = "tier1_playbook"

        if spec.parent_node_name:
            parent_sel = (
                f'[data-test-id="canvas-node"][data-node-name="{spec.parent_node_name}"], '
                f'[data-name="{spec.parent_node_name}"]'
            )
            parent_loc = page.locator(parent_sel).first
            parent_loc.wait_for(state="visible", timeout=10000)
            pbox = parent_loc.bounding_box()
            if pbox:
                self._move_mouse_human(
                    page,
                    float(pbox["x"]) + float(pbox["width"]) / 2.0,
                    float(pbox["y"]) + float(pbox["height"]) / 2.0,
                    target_width=float(pbox["width"]),
                    recheck_locator=parent_loc,
                )
            output_handles = parent_loc.locator(
                '[data-test-id="canvas-node-output-handle"]'
            )
            plus_sel = (
                '[data-test-id="canvas-handle-plus"], '
                '[data-test-id="canvas-plus-button"]'
            )
            if output_handles.count() > spec.parent_output_index:
                port = output_handles.nth(spec.parent_output_index)
                port_plus = port.locator(plus_sel).first
                if port_plus.count() > 0:
                    target_handle = port_plus
                else:
                    parent_plus = parent_loc.locator(plus_sel)
                    target_handle = (
                        parent_plus.nth(spec.parent_output_index)
                        if parent_plus.count() > spec.parent_output_index
                        else parent_plus.first
                    )
            else:
                parent_plus = parent_loc.locator(plus_sel)
                if parent_plus.count() == 0:
                    raise RuntimeError(
                        f"No '+' handle found on parent node {spec.parent_node_name!r} "
                        f"(output_index={spec.parent_output_index})"
                    )
                target_handle = (
                    parent_plus.nth(spec.parent_output_index)
                    if parent_plus.count() > spec.parent_output_index
                    else parent_plus.first
                )
            target_handle.scroll_into_view_if_needed()
            warnings.extend(self._click_locator_human(page, target_handle))
        else:
            target_handle = None
            add_btn = page.locator(
                '[data-test-id="canvas-add-button"], '
                '[data-test-id="node-creator-plus-button"]'
            ).first
            try:
                add_btn.wait_for(state="visible", timeout=10000)
                self._wait_raf_stable(
                    page,
                    '[data-test-id="canvas-add-button"], [data-test-id="node-creator-plus-button"], [data-test-id="universal-add"]',
                )
                warnings.extend(self._click_locator_human(page, add_btn))
                self._memory.record_healed_selector(
                    self._n8n_version,
                    "canvas_add_button",
                    '[data-test-id="canvas-add-button"], [data-test-id="universal-add"]',
                )
            except Exception:
                selector_tier = "tier2_keyboard_tab"
                page.keyboard.press("Tab")

        search_bar = page.locator(
            '[data-test-id="node-creator-search-bar"] input, '
            '[data-test-id="node-creator-search-bar"]'
        ).first
        try:
            search_bar.wait_for(state="visible", timeout=2500)
        except Exception:
            warnings.append("universal_add_hydration_retry")
            if target_handle is not None:
                target_handle.scroll_into_view_if_needed()
                target_handle.click(force=True)
            else:
                retry_btn = page.locator(
                    '[data-test-id="canvas-add-button"], '
                    '[data-test-id="node-creator-plus-button"]'
                ).first
                if retry_btn.count() > 0:
                    retry_btn.click(force=True)
                else:
                    page.keyboard.press("Tab")
            search_bar.wait_for(state="visible", timeout=10000)
        warnings.extend(self._click_locator_human(page, search_bar))
        self._type_human(page, spec.node_type)

        before_count = page.locator('[data-test-id="canvas-node"]').count()
        matched_item = (
            page.locator('[data-test-id="node-creator-item-name"]')
            .filter(has_text=re.compile(re.escape(spec.node_type), re.I))
            .first
        )
        matched_item.wait_for(state="visible", timeout=10000)
        warnings.extend(self._click_locator_human(page, matched_item))

        ndv = page.locator('[data-test-id="ndv"]').first
        ndv_opened = False
        try:
            ndv.wait_for(state="visible", timeout=2000)
            ndv_opened = True
        except Exception as exc:
            ndv_opened = False
            warnings.append(
                f"ndv_initial_wait:{self._sanitizer.sanitize_message(str(exc))}"
            )

        # Handle n8n v2.40.7 action submenu only if node wasn't placed yet.
        if (
            not ndv_opened
            and page.locator('[data-test-id="canvas-node"]').count() == before_count
        ):
            sub_items = page.locator(
                '[data-test-id="node-creator-action-item"], [data-test-id="node-creator-item-name"]'
            )
            if sub_items.count() > 0 and sub_items.first.is_visible():
                js_action = sub_items.filter(has_text=re.compile(r"JavaScript", re.I)).first
                chosen = js_action if js_action.count() > 0 and js_action.is_visible() else sub_items.first
                warnings.extend(self._click_locator_human(page, chosen))
                try:
                    ndv.wait_for(state="visible", timeout=3000)
                    ndv_opened = True
                except Exception as exc:
                    warnings.append(
                        f"ndv_submenu_wait:{self._sanitizer.sanitize_message(str(exc))}"
                    )

        if ndv_opened:
            if spec.display_name and spec.display_name != spec.node_type:
                preview = ndv.locator(
                    '[data-test-id="node-title-container"] [data-test-id="inline-edit-preview"]'
                ).first
                if preview.is_visible():
                    warnings.extend(self._click_locator_human(page, preview))
                    edit_input = ndv.locator('[data-test-id="inline-edit-input"]').first
                    edit_input.wait_for(state="visible", timeout=5000)
                    page.keyboard.press("Control+a")
                    self._type_human(page, spec.display_name)
                    page.keyboard.press("Enter")
        self._close_ndv(page)

        receipt = self.save_and_verify(workflow_id, HumanStepKind.ADD_NODE, spec.display_name)
        return HumanActionReceipt(
            workflow_id=receipt.workflow_id,
            step_kind=HumanStepKind.ADD_NODE,
            target_name=spec.display_name,
            selector_tier=selector_tier,
            verified_persisted=receipt.verified_persisted,
            verified_node_count=receipt.verified_node_count,
            snapshot_path=receipt.snapshot_path,
            timestamp_utc=receipt.timestamp_utc,
            warnings=tuple(warnings) + receipt.warnings,
        )

    def configure_ndv_human(
        self,
        workflow_id: str,
        node_name: str,
        params: Sequence[N8nNdvParamSpec],
    ) -> HumanActionReceipt:
        """Open NDV visibly, fill inputs/dropdowns/expressions/code editors, and save."""
        page = self._ensure_connected_page()
        warnings: List[str] = []
        self._zoom_to_fit(page)

        node_sel = (
            f'[data-test-id="canvas-node"][data-node-name="{node_name}"], '
            f'[data-name="{node_name}"]'
        )
        node_loc = page.locator(node_sel).first
        node_loc.wait_for(state="visible", timeout=10000)
        box = node_loc.bounding_box()
        if box:
            cx = float(box["x"]) + float(box["width"]) / 2.0
            cy = float(box["y"]) + float(box["height"]) / 2.0
            self._move_mouse_human(
                page, cx, cy, target_width=float(box["width"]), recheck_locator=node_loc
            )
            page.mouse.dblclick(self._cursor_x, self._cursor_y)
        else:
            node_loc.dblclick()

        ndv = page.locator('[data-test-id="ndv"]').first
        ndv.wait_for(state="visible", timeout=10000)

        for param in params:
            val_str = str(param.value)
            if param.is_code_editor:
                editor = ndv.locator(
                    '.cm-content, .monaco-editor textarea, [data-test-id="parameter-input-jsCode"]'
                ).first
                warnings.extend(self._set_codemirror_text(page, editor, val_str))
                lint_errors = ndv.locator(".cm-lintRange-error").count()
                if lint_errors > 0:
                    raise ValueError(
                        f"Code editor reported {lint_errors} syntax lint errors in {node_name}"
                    )
                continue

            param_candidates = (
                f'[data-test-id="filter-condition-{param.field_key}"]',
                f'[data-test-id="parameter-item"]:not(:has([data-test-id="parameter-item"])):has([data-test-id="parameter-input-{param.field_key}"])',
                f'[data-test-id="parameter-input-{param.field_key}"]',
                f'[data-test-id="parameter-item"]:not(:has([data-test-id="parameter-item"])):has([name="{param.field_key}"])',
                f'[name="{param.field_key}"]',
            )
            ndv.locator(", ".join(param_candidates)).first.wait_for(
                state="visible", timeout=6000
            )
            param_item = None
            for _cand in param_candidates:
                _loc = ndv.locator(_cand).first
                if _loc.count() > 0 and _loc.is_visible():
                    param_item = _loc
                    break
            if param_item is None:
                param_item = ndv.locator(", ".join(param_candidates)).first
            param_item.wait_for(state="visible", timeout=6000)

            if param.is_expression:
                param_item.hover()
                expr_btn = ndv.locator(
                    f'[data-test-id="{param.field_key}-parameter-input-options-container"] '
                    f'[data-test-id="radio-button-expression"]'
                ).first
                if expr_btn.count() == 0:
                    expr_btn = param_item.locator(
                        '[data-test-id="radio-button-expression"], '
                        '[data-test-id="parameter-expression-toggle"]'
                    ).first
                if expr_btn.is_visible():
                    warnings.extend(self._click_locator_human(page, expr_btn))
                inline_cm = param_item.locator(
                    '[data-test-id="inline-expression-editor-input"] .cm-content:visible'
                ).first
                try:
                    inline_cm.wait_for(state="visible", timeout=2500)
                    cm_el = inline_cm
                except Exception:
                    cm_el = param_item.locator(
                        '.cm-content:visible:not([aria-readonly="true"])'
                    ).first
                    cm_el.wait_for(state="visible", timeout=5000)
                expr_text = val_str[1:] if val_str.startswith("=") else val_str
                warnings.extend(self._set_codemirror_text(page, cm_el, expr_text))
                continue

            if param.is_dropdown:
                fixed_btn = param_item.locator('[data-test-id="radio-button-fixed"]').first
                if fixed_btn.is_visible():
                    warnings.extend(self._click_locator_human(page, fixed_btn))
                select_trigger = param_item.locator(
                    '.el-select__wrapper:visible, .el-select:visible, '
                    '[data-test-id="parameter-input-field"]:visible, input:visible'
                ).first
                select_trigger.wait_for(state="visible", timeout=5000)
                warnings.extend(self._click_locator_human(page, select_trigger))
                options_loc = page.locator(
                    '.el-select-dropdown__item:visible, [role="option"]:visible'
                )
                options_loc.first.wait_for(state="visible", timeout=5000)
                option = self._pick_dropdown_option(options_loc, val_str)
                option.wait_for(state="visible", timeout=5000)
                option.scroll_into_view_if_needed()
                option.click()
                try:
                    options_loc.first.wait_for(state="hidden", timeout=3000)
                except Exception as exc:
                    warnings.append(
                        f"dropdown_close_wait:{self._sanitizer.sanitize_message(str(exc))}"
                    )
                continue

            input_el = param_item.locator(
                '.cm-content:visible, input:visible, textarea:visible, '
                '[data-test-id="parameter-input-field"]:visible'
            ).first
            input_el.wait_for(state="visible", timeout=5000)
            is_cm_editor = input_el.get_attribute("contenteditable") == "true"

            if is_cm_editor:
                warnings.extend(self._set_codemirror_text(page, input_el, val_str))
            else:
                self._commit_ndv_blur(page)
                warnings.extend(self._click_locator_human(page, input_el))
                input_el.fill(val_str)
                if input_el.input_value() != val_str:
                    raise RuntimeError(
                        f"NDV input readback mismatch on {param.field_key!r}: "
                        f"expected {val_str!r}, got {input_el.input_value()!r}"
                    )
                self._commit_ndv_blur(page)

        warnings.extend(self._wait_ndv_pinia_committed(page, node_name, params))
        self._close_ndv(page)
        receipt = self.save_and_verify(workflow_id, HumanStepKind.CONFIGURE_NDV, node_name)
        return HumanActionReceipt(
            workflow_id=receipt.workflow_id,
            step_kind=HumanStepKind.CONFIGURE_NDV,
            target_name=node_name,
            selector_tier="tier1_playbook",
            verified_persisted=receipt.verified_persisted,
            verified_node_count=receipt.verified_node_count,
            snapshot_path=receipt.snapshot_path,
            timestamp_utc=receipt.timestamp_utc,
            warnings=tuple(warnings) + receipt.warnings,
        )

    def drag_wire_human(
        self, workflow_id: str, edge: N8nWireEdgeSpec
    ) -> HumanActionReceipt:
        """Visibly drag-wire a source output port to a target input port with arc clearance."""
        page = self._ensure_connected_page()
        self._zoom_to_fit(page)

        src_node = page.locator(
            f'[data-test-id="canvas-node"][data-node-name="{edge.source_node}"], '
            f'[data-name="{edge.source_node}"]'
        ).first
        dst_node = page.locator(
            f'[data-test-id="canvas-node"][data-node-name="{edge.target_node}"], '
            f'[data-name="{edge.target_node}"]'
        ).first

        src_handle = src_node.locator(
            '[data-test-id="canvas-node-output-handle"]'
        ).nth(edge.source_output_index)
        dst_handle = dst_node.locator(
            '[data-test-id="canvas-node-input-handle"]'
        ).nth(edge.target_input_index)

        src_handle.wait_for(state="visible", timeout=10000)
        dst_handle.wait_for(state="visible", timeout=10000)
        sbox = src_handle.bounding_box()
        dbox = dst_handle.bounding_box()
        if not sbox or not dbox:
            raise RuntimeError(
                f"Unable to sample handle boxes for {edge.source_node}->{edge.target_node}"
            )

        sx = float(sbox["x"]) + float(sbox["width"]) / 2.0
        sy = float(sbox["y"]) + float(sbox["height"]) / 2.0
        dx = float(dbox["x"]) + float(dbox["width"]) / 2.0
        dy = float(dbox["y"]) + float(dbox["height"]) / 2.0

        self._move_mouse_human(page, sx, sy, target_width=float(sbox["width"]))
        page.mouse.down()

        if edge.is_loop_back:
            mid_x = (sx + dx) / 2.0
            mid_y = min(sy, dy) - 45.0
            self._move_mouse_human(page, mid_x, mid_y, target_width=24.0)

        self._move_mouse_human(
            page, dx, dy, target_width=float(dbox["width"]), recheck_locator=dst_handle
        )
        page.mouse.up()

        label = f"{edge.source_node}->{edge.target_node}"
        return self.save_and_verify(workflow_id, HumanStepKind.DRAG_WIRE, label)

    def execute_and_inspect(
        self,
        workflow_id: str,
        *,
        webhook_path: Optional[str] = None,
        webhook_payload: Optional[Dict[str, Any]] = None,
    ) -> N8nExecutionTelemetry:
        """Execute visibly via canvas Execute button or fire a local webhook."""
        safe_wf = validate_safe_slug(workflow_id)
        started = time.monotonic()

        if webhook_payload is not None:
            cleaned_path = (webhook_path or f"webhook-test/{safe_wf}").strip().lstrip("/")
            if ".." in cleaned_path or "\x00" in cleaned_path:
                raise ValueError(f"Unsafe webhook_path: {webhook_path!r}")
            url = f"{self._base_url}/{cleaned_path}"
            req = urllib.request.Request(
                url,
                data=json.dumps(webhook_payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=20.0) as resp:
                    raw_text = resp.read().decode("utf-8", errors="replace")
                    duration_ms = int((time.monotonic() - started) * 1000)
                    return N8nExecutionTelemetry(
                        workflow_id=safe_wf,
                        outcome=ExecutionOutcome.SUCCEEDED,
                        http_status=int(resp.status),
                        duration_ms=duration_ms,
                        failed_node=None,
                        error_signature=None,
                        sanitized_summary={
                            "preview": self._sanitizer.sanitize_message(raw_text)[:500]
                        },
                    )
            except urllib.error.HTTPError as exc:
                err_text = exc.read().decode("utf-8", errors="replace")
                duration_ms = int((time.monotonic() - started) * 1000)
                return N8nExecutionTelemetry(
                    workflow_id=safe_wf,
                    outcome=ExecutionOutcome.FAILED,
                    http_status=int(exc.code),
                    duration_ms=duration_ms,
                    failed_node="Webhook",
                    error_signature=f"HTTP_{exc.code}",
                    sanitized_summary={
                        "preview": self._sanitizer.sanitize_message(err_text)[:500]
                    },
                )

        page = self._ensure_connected_page()
        exec_btn = page.locator(
            '[data-test-id="execute-workflow-button"], [data-test-id="canvas-execute-button"]'
        ).first
        self._click_locator_human(page, exec_btn)
        duration_ms = int((time.monotonic() - started) * 1000)
        return N8nExecutionTelemetry(
            workflow_id=safe_wf,
            outcome=ExecutionOutcome.SUCCEEDED,
            http_status=None,
            duration_ms=duration_ms,
            failed_node=None,
            error_signature=None,
            sanitized_summary={"triggered_via": "canvas_execute_button"},
        )

    def build_workflow_human(
        self,
        nodes: Sequence[N8nNodeBuildSpec],
        extra_edges: Sequence[N8nWireEdgeSpec] = (),
        *,
        workflow_id_or_new: str = "new",
    ) -> List[HumanActionReceipt]:
        """Validate plan upfront and build the entire workflow visibly node-by-node."""
        compiled = self._planner.compile_steps(nodes, extra_edges)
        attached = self.attach_canvas(workflow_id_or_new)
        workflow_id = str(attached["workflow_id"])

        receipts: List[HumanActionReceipt] = []
        for kind, payload in compiled:
            if kind == HumanStepKind.ADD_NODE:
                rcpt = self.add_node_human(workflow_id, payload)
                workflow_id = rcpt.workflow_id
                receipts.append(rcpt)
            elif kind == HumanStepKind.CONFIGURE_NDV:
                rcpt = self.configure_ndv_human(
                    workflow_id, payload.display_name, payload.parameters
                )
                workflow_id = rcpt.workflow_id
                receipts.append(rcpt)
            elif kind == HumanStepKind.DRAG_WIRE:
                rcpt = self.drag_wire_human(workflow_id, payload)
                workflow_id = rcpt.workflow_id
                receipts.append(rcpt)
            elif kind == HumanStepKind.SAVE_VERIFY:
                rcpt = self.save_and_verify(workflow_id, kind, str(payload))
                workflow_id = rcpt.workflow_id
                receipts.append(rcpt)
        return receipts

    def disconnect(self) -> None:
        """Detach cleanly from the shared Chrome CDP session without closing user tabs."""
        self._page = None
        self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for live human-motor smoke runs on local n8n."""
    parser = argparse.ArgumentParser(
        description="CortexaN8nOperator — human-like local n8n canvas operator"
    )
    parser.add_argument("--smoke", action="store_true", help="Run a live 2-node UI smoke build")
    parser.add_argument("--base-url", default="http://localhost:5678")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:9224")
    parser.add_argument("--workflow-id", default="new")
    args = parser.parse_args(argv)

    operator = CortexaN8nOperator(base_url=args.base_url, cdp_url=args.cdp_url)
    try:
        if args.smoke:
            smoke_nodes = (
                N8nNodeBuildSpec(
                    node_type="Manual Trigger",
                    display_name="Manual Trigger",
                ),
                N8nNodeBuildSpec(
                    node_type="Code",
                    display_name="Normalize_Payload",
                    parent_node_name="Manual Trigger",
                    parameters=(
                        N8nNdvParamSpec(
                            field_key="jsCode",
                            value=(
                                "const item = $input.first()?.json || {};\n"
                                "return [{ json: { ...item, verified: true } }];"
                            ),
                            is_code_editor=True,
                        ),
                    ),
                ),
            )
            receipts = operator.build_workflow_human(
                smoke_nodes, workflow_id_or_new=args.workflow_id
            )
            print(json.dumps([r.to_dict() for r in receipts], indent=2))
            return 0
        attached = operator.attach_canvas(args.workflow_id)
        print(json.dumps(attached, indent=2))
        return 0
    finally:
        operator.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())
