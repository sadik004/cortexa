from __future__ import annotations

import asyncio
import random

from cortexa.session.live_mcp_session import LiveMCPSessionManager


class _FakeCandidate:
    def __init__(self, visible: bool, tag: str) -> None:
        self._visible = visible
        self.tag = tag

    async def is_visible(self) -> bool:
        return self._visible


class _FakeLocator:
    def __init__(self, items: list[_FakeCandidate]) -> None:
        self._items = items

    async def count(self) -> int:
        return len(self._items)

    def nth(self, idx: int) -> _FakeCandidate:
        return self._items[idx]

    @property
    def first(self) -> _FakeCandidate:
        return self._items[0]


class _FakePage:
    def __init__(self, items: list[_FakeCandidate]) -> None:
        self._items = items

    def locator(self, _selector: str) -> _FakeLocator:
        return _FakeLocator(self._items)


def test_resolve_visible_locator_skips_hidden_react_duplicates() -> None:
    hidden = _FakeCandidate(visible=False, tag="hidden-0")
    visible = _FakeCandidate(visible=True, tag="visible-1")
    page = _FakePage([hidden, visible])

    chosen = asyncio.run(LiveMCPSessionManager._resolve_visible_locator(page, "button[aria-label='Edit']"))
    assert chosen.tag == "visible-1"


def test_human_inner_offset_stays_inside_inner_60_percent() -> None:
    box = {"x": 100.0, "y": 200.0, "width": 100.0, "height": 50.0}
    rng = random.Random(42)
    for _ in range(50):
        tx, ty = LiveMCPSessionManager._human_inner_offset(box, rng)
        assert 120.0 <= tx <= 180.0
        assert 210.0 <= ty <= 240.0


def test_extract_act_id_parses_query_and_path_formats() -> None:
    from cortexa.session.live_mcp_session import _extract_act_id

    assert _extract_act_id("https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=315927032853094") == "315927032853094"
    assert _extract_act_id("https://graph.facebook.com/v27.0/act_315927032853094/insights") == "315927032853094"
    assert _extract_act_id("https://example.com/") is None
