"""Cross-Origin Subframe (OOPIF) CDP Target.setAutoAttach Context Bridge."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Set
from urllib.parse import urlparse


@dataclass(frozen=True)
class CDPCommandEnvelope:
    method: str
    params: Dict[str, Any]
    session_id: str = ""


@dataclass(frozen=True)
class UnifiedSubframeTarget:
    target_id: str
    target_type: str
    url: str
    is_cross_origin: bool
    session_id: str = ""


class OOPIFFrameBridge:
    """Constructs zero-Runtime.enable CDP Target.setAutoAttach sequences for cross-origin OOPIF subframes."""

    @staticmethod
    def unify_subframe_inventory(
        cdp_targets: List[Any],
        page_frames: List[Any],
        main_origin: str = "",
    ) -> List[UnifiedSubframeTarget]:
        """Cleanly unifies both true CDP OOPIF targets and in-process DOM subframes.

        Removes duplicates, categorizes cross-origin boundaries, and normalizes
        attributes into a cohesive List[UnifiedSubframeTarget].
        """
        parsed_main = urlparse(main_origin) if main_origin else None
        main_netloc = parsed_main.netloc.lower() if parsed_main else ""

        unified: List[UnifiedSubframeTarget] = []
        seen_urls: Set[str] = set()
        seen_ids: Set[str] = set()

        def _is_cross_origin(url: str) -> bool:
            if not url or url.startswith("about:") or url.startswith("javascript:") or url.startswith("data:"):
                return False
            if not main_netloc:
                return False
            parsed = urlparse(url)
            return bool(parsed.netloc and parsed.netloc.lower() != main_netloc)

        # 1. Ingest true CDP attached targets
        for idx, item in enumerate(cdp_targets):
            tid = ""
            ttype = "iframe"
            turl = ""
            tsess = ""
            if isinstance(item, dict):
                tid = str(item.get("targetId") or item.get("target_id") or f"cdp_{idx}")
                ttype = str(item.get("type") or item.get("target_type") or "iframe")
                turl = str(item.get("url") or item.get("targetUrl") or "")
                tsess = str(item.get("sessionId") or item.get("session_id") or "")
            elif hasattr(item, "target_id") or hasattr(item, "url"):
                tid = str(getattr(item, "target_id", getattr(item, "id", f"cdp_{idx}")))
                ttype = str(getattr(item, "type", getattr(item, "target_type", "iframe")))
                turl = str(getattr(item, "url", ""))
                tsess = str(getattr(item, "session_id", ""))

            if tid:
                seen_ids.add(tid)
            if turl:
                seen_urls.add(turl)

            cross_orig = _is_cross_origin(turl)
            unified.append(
                UnifiedSubframeTarget(
                    target_id=tid or f"cdp_{idx}",
                    target_type=ttype,
                    url=turl,
                    is_cross_origin=cross_orig,
                    session_id=tsess,
                )
            )

        # 2. Ingest in-process subframes (e.g. from Playwright page.frames)
        for idx, frame in enumerate(page_frames):
            f_url = ""
            f_name = ""
            is_main = False
            if hasattr(frame, "parent_frame") and getattr(frame, "parent_frame", 1) is None:
                is_main = True
            if isinstance(frame, dict):
                f_url = str(frame.get("url") or "")
                f_name = str(frame.get("name") or "")
                if frame.get("is_main") or f_name in ("main", "top", "_top"):
                    is_main = True
            elif hasattr(frame, "url"):
                f_url = str(frame.url if not callable(frame.url) else frame.url())
                if hasattr(frame, "name"):
                    f_name = str(frame.name if not callable(frame.name) else frame.name())

            if is_main:
                continue

            if not f_url or f_url in seen_urls:
                continue

            if main_origin:
                if f_url.rstrip("/") == main_origin.rstrip("/"):
                    continue
                parsed_f = urlparse(f_url)
                if parsed_main and parsed_main.path and parsed_main.path != "/":
                    if parsed_f.netloc.lower() == main_netloc and parsed_f.path == parsed_main.path:
                        continue

            frame_id = f"frame_{f_name}" if f_name else f"in_proc_frame_{idx}"
            if frame_id in seen_ids:
                frame_id = f"{frame_id}_{idx}"
            seen_ids.add(frame_id)
            seen_urls.add(f_url)

            cross_orig = _is_cross_origin(f_url)
            unified.append(
                UnifiedSubframeTarget(
                    target_id=frame_id,
                    target_type="in_process_iframe",
                    url=f_url,
                    is_cross_origin=cross_orig,
                    session_id="",
                )
            )

        return unified





    @staticmethod

    def build_auto_attach_command() -> CDPCommandEnvelope:

        return CDPCommandEnvelope(

            method="Target.setAutoAttach",

            params={

                "autoAttach": True,

                "waitForDebuggerOnStart": True,

                "flatten": True,

                "filter": [

                    {"type": "iframe", "exclude": False},

                    {"type": "page", "exclude": False},

                    {"type": "worker", "exclude": False},

                ],

            },

        )





    @staticmethod

    def build_subframe_bootstrap_sequence(

        session_id: str, stealth_js_source: str

    ) -> List[CDPCommandEnvelope]:

        return [

            CDPCommandEnvelope(

                method="Page.enable",

                params={},

                session_id=session_id,

            ),

            CDPCommandEnvelope(

                method="Page.addScriptToEvaluateOnNewDocument",

                params={"source": stealth_js_source, "runImmediately": True},

                session_id=session_id,

            ),

            CDPCommandEnvelope(

                method="Runtime.runIfWaitingForDebugger",

                params={},

                session_id=session_id,

            ),

        ]

    async def attach_to_cdp_session(

        self, cdp_session: Any, stealth_js_source: str = ""

    ) -> List[CDPCommandEnvelope]:

        """Dispatch real CDP Target.setAutoAttach & wire child session injection without Runtime.enable."""

        dispatched: List[CDPCommandEnvelope] = []

        attach_cmd = self.build_auto_attach_command()

        async def _send_envelope(env: CDPCommandEnvelope) -> None:

            if hasattr(cdp_session, "send"):

                try:

                    await cdp_session.send(env.method, env.params)

                except TypeError:

                    await cdp_session.send(

                        {"method": env.method, "params": env.params, **({"sessionId": env.session_id} if env.session_id else {})}

                    )

            dispatched.append(env)

        if hasattr(cdp_session, "on"):

            async def _on_attached(event: Mapping[str, Any] if False else Any) -> None:

                child_sess = ""

                if isinstance(event, dict):

                    child_sess = str(event.get("sessionId", ""))

                if child_sess:

                    for step in self.build_subframe_bootstrap_sequence(child_sess, stealth_js_source):

                        await _send_envelope(step)

            cdp_session.on("Target.attachedToTarget", _on_attached)

        await _send_envelope(attach_cmd)

        return dispatched
