"""Zero-mock tests for UPGRADE-ARIA-SNAPSHOT-010 (No-Screenshot ARIA Tree snapshots)."""
from __future__ import annotations

import os
from typing import Any, Dict, List

from cortexa.gateways.mcp_server import CortexaMCPServer
from cortexa.session.live_mcp_session import (
    _DOM_SNAPSHOT_JS,
    LiveMCPSessionManager,
    LiveSession,
)


class _FakeBodyLocator:
    def __init__(self, aria_text: str = "", fail: bool = False) -> None:
        self._aria_text = aria_text
        self._fail = fail

    async def aria_snapshot(self) -> str:
        if self._fail:
            raise RuntimeError("aria unavailable")
        return self._aria_text


class _FakePage:
    def __init__(
        self,
        elements: List[Dict[str, Any]],
        *,
        aria_text: str = "- button \"Add to Cart\"",
        fail_aria: bool = False,
        url: str = "https://example.com/shop",
        title: str = "Shop",
        html: str = "<html><body><main><button>Add to Cart</button></main></body></html>",
    ) -> None:
        self._elements = elements
        self._aria_text = aria_text
        self._fail_aria = fail_aria
        self.url = url
        self._title = title
        self._html = html

    def is_closed(self) -> bool:
        return False

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        return self._elements

    async def content(self) -> str:
        return self._html

    async def title(self) -> str:
        return self._title

    def locator(self, selector: str) -> _FakeBodyLocator:
        return _FakeBodyLocator(aria_text=self._aria_text, fail=self._fail_aria)


def _sample_elements() -> List[Dict[str, Any]]:
    return [
        {
            "ref_id": 1,
            "tag": "button",
            "role": "button",
            "text": "Add to Cart",
            "type": "button",
            "name": "",
            "selector": "button.add",
            "disabled": False,
            "checked": False,
            "expanded": "",
            "center_x": 120,
            "center_y": 240,
            "bbox": {"x": 80, "y": 220, "width": 80, "height": 40},
        },
        {
            "ref_id": 2,
            "tag": "input",
            "role": "checkbox",
            "text": "Subscribe",
            "type": "checkbox",
            "name": "sub",
            "selector": "input[name=\"sub\"]",
            "disabled": True,
            "checked": True,
            "expanded": "true",
            "center_x": 50,
            "center_y": 300,
            "bbox": {"x": 40, "y": 290, "width": 20, "height": 20},
        },
    ]


def test_dom_snapshot_js_captures_semantic_states() -> None:
    assert "disabled: Boolean(" in _DOM_SNAPSHOT_JS
    assert "checked: Boolean(" in _DOM_SNAPSHOT_JS
    assert "expanded: el.getAttribute('aria-expanded')" in _DOM_SNAPSHOT_JS


def test_compact_indexed_summary_and_aria_tree_truncation() -> None:
    mgr = LiveMCPSessionManager()
    try:
        page = _FakePage(_sample_elements(), aria_text="- main:\n  - button \"Add to Cart\"\n" * 20)
        mgr._sessions["s1"] = LiveSession(session_id="s1", page=page, context=None)

        snap_default = mgr.get_snapshot("s1")
        assert "aria_tree" not in snap_default
        assert "(x=" not in snap_default["indexed_summary"]
        assert "y=" not in snap_default["indexed_summary"]
        assert '[1] <button> "Add to Cart"' in snap_default["indexed_summary"]
        assert '[2] <input> "Subscribe" [disabled] [checked] [expanded=true]' in snap_default["indexed_summary"]
        assert mgr._sessions["s1"].indexed_elements[1]["center_x"] == 120
        assert mgr._sessions["s1"].indexed_elements[1]["bbox"]["width"] == 80

        snap_aria = mgr.get_snapshot("s1", include_aria_tree=True, max_aria_chars=40)
        assert snap_aria["aria_truncated"] is True
        assert len(snap_aria["aria_tree"]) == 40
    finally:
        mgr._sessions.pop("s1", None)


def test_aria_snapshot_error_degrades_gracefully_and_mcp_profile_unchanged() -> None:
    prev_prof = os.environ.get("CORTEXA_MCP_PROFILE")
    os.environ["CORTEXA_MCP_PROFILE"] = "core"
    try:
        mcp = CortexaMCPServer()
        list_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        assert list_resp is not None
        tools = {t["name"]: t for t in list_resp["result"]["tools"]}
        assert "stealth_get_snapshot" in tools
        assert "include_aria_tree" in tools["stealth_get_snapshot"]["inputSchema"]["properties"]

        page = _FakePage(_sample_elements(), fail_aria=True)
        mcp.live_sessions._sessions["s2"] = LiveSession(session_id="s2", page=page, context=None)
        call_resp = mcp.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "stealth_get_snapshot",
                    "arguments": {"session_id": "s2", "include_aria_tree": True},
                },
            }
        )
        assert call_resp is not None
        assert call_resp["result"]["isError"] is False
        import json

        payload = json.loads(call_resp["result"]["content"][0]["text"])
        assert payload["aria_tree"] == ""
        assert payload["aria_truncated"] is False
        mcp.live_sessions._sessions.pop("s2", None)
    finally:
        if prev_prof is None:
            os.environ.pop("CORTEXA_MCP_PROFILE", None)
        else:
            os.environ["CORTEXA_MCP_PROFILE"] = prev_prof
