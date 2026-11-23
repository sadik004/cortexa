"""Bounded Browser Context Pool with Persona Isolation & Chromium Flag Sanitizer."""
from __future__ import annotations

from dataclasses import dataclass, field
import inspect
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

_logger = logging.getLogger(__name__)


@dataclass
class ManagedBrowserContext:
    context_id: str
    persona_id: str
    proxy_url: str
    engine: str = "patchright"
    pages_served: int = 0
    in_use: bool = False
    healthy: bool = True
    created_at: float = field(default_factory=time.monotonic)
    playwright_context: Any = None
    simulated: bool = True

    def close_sync(self) -> None:
        ctx = self.playwright_context
        if ctx is None:
            return
        self.playwright_context = None
        close_fn = getattr(ctx, "close", None)
        if callable(close_fn):
            try:
                res = close_fn()
                if inspect.isawaitable(res) and hasattr(res, "close"):
                    res.close()
            except Exception as exc:
                _logger.warning("Failed closing bound browser context %s: %s", self.context_id, exc)


class StealthBrowserContextPool:
    """Manages isolated browser contexts, lifecycle recycling, and launch flag sanitization."""

    REQUIRED_STEALTH_ARGS = (
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    )
    FORBIDDEN_LEAK_ARGS = frozenset({
        "--enable-automation",
        "--disable-popup-blocking",
        "--disable-component-extensions-with-background-pages",
    })

    def __init__(
        self,
        max_contexts: int = 4,
        max_pages_per_context: int = 25,
        context_factory: Optional[Callable[[str, str, str], Any]] = None,
    ) -> None:
        if max_contexts < 1 or max_pages_per_context < 1:
            raise ValueError("max_contexts and max_pages_per_context must be >= 1")
        self.max_contexts = int(max_contexts)
        self.max_pages_per_context = int(max_pages_per_context)
        self._context_factory = context_factory
        self._contexts: Dict[str, ManagedBrowserContext] = {}
        self._seq = 0

    def build_sanitized_launch_args(self, custom_args: Optional[Sequence[str]] = None) -> List[str]:
        cleaned: List[str] = []
        for arg in (custom_args or []):
            if arg not in self.FORBIDDEN_LEAK_ARGS and arg not in cleaned:
                cleaned.append(arg)
        for req in self.REQUIRED_STEALTH_ARGS:
            if req not in cleaned:
                cleaned.append(req)
        return cleaned

    def acquire_context(
        self,
        persona_id: str = "default_win11",
        proxy_url: str = "direct://local",
        engine: str = "patchright",
    ) -> ManagedBrowserContext:
        to_delete = [
            cid
            for cid, ctx in self._contexts.items()
            if not ctx.in_use and (not ctx.healthy or ctx.pages_served >= self.max_pages_per_context)
        ]
        for cid in to_delete:
            evicted = self._contexts.pop(cid)
            evicted.close_sync()

        for ctx in self._contexts.values():
            if not ctx.in_use and ctx.persona_id == persona_id and ctx.proxy_url == proxy_url and ctx.engine == engine:
                ctx.in_use = True
                ctx.pages_served += 1
                return ctx

        if len(self._contexts) >= self.max_contexts:
            idle_candidates = [c for c in self._contexts.values() if not c.in_use]
            if not idle_candidates:
                raise RuntimeError(f"BrowserContextPool exhausted (max_contexts={self.max_contexts})")
            oldest = min(idle_candidates, key=lambda c: c.created_at)
            evicted = self._contexts.pop(oldest.context_id)
            evicted.close_sync()

        self._seq += 1
        cid = f"ctx_{self._seq}"
        raw_ctx = self._context_factory(persona_id, proxy_url, engine) if self._context_factory is not None else None
        new_ctx = ManagedBrowserContext(
            context_id=cid,
            persona_id=persona_id,
            proxy_url=proxy_url,
            engine=engine,
            pages_served=1,
            in_use=True,
            healthy=True,
            playwright_context=raw_ctx,
            simulated=(raw_ctx is None),
        )
        self._contexts[cid] = new_ctx
        return new_ctx

    def release_context(self, context_id: str, tainted: bool = False) -> None:
        ctx = self._contexts.get(context_id)
        if ctx is not None:
            ctx.in_use = False
            if tainted or ctx.pages_served >= self.max_pages_per_context:
                removed = self._contexts.pop(context_id)
                removed.close_sync()

    def close_all(self) -> None:
        for cid in list(self._contexts.keys()):
            self._contexts.pop(cid).close_sync()

