"""Cross-Origin Subframe (OOPIF) CDP Target.setAutoAttach Context Bridge."""

from __future__ import annotations





from dataclasses import dataclass

from typing import Any, Dict, List









@dataclass(frozen=True)

class CDPCommandEnvelope:

    method: str

    params: Dict[str, Any]

    session_id: str = ""









class OOPIFFrameBridge:

    """Constructs zero-Runtime.enable CDP Target.setAutoAttach sequences for cross-origin OOPIF subframes."""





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
