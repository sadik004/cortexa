from __future__ import annotations

import logging
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel

from cortexa.contracts.exceptions import BrowserProviderError

_logger = logging.getLogger(__name__)





class ProviderStatus(BaseModel):

    name: str

    is_healthy: bool

    consecutive_failures: int

    latency_ms: float





class CloudBrowserBrokerMatrix:

    """Failover broker matrix orchestrating Patchright, Camoufox, and Cloud Cluster browser providers."""





    def __init__(self) -> None:

        self.providers: Dict[str, ProviderStatus] = {

            "patchright": ProviderStatus(name="patchright", is_healthy=True, consecutive_failures=0, latency_ms=45.0),

            "camoufox": ProviderStatus(name="camoufox", is_healthy=True, consecutive_failures=0, latency_ms=85.0),

            "cloud_cluster": ProviderStatus(name="cloud_cluster", is_healthy=True, consecutive_failures=0, latency_ms=210.0),

        }

        self._priority_order = ("patchright", "camoufox", "cloud_cluster")





    def get_best_provider(self) -> str:
        # [AI_SLOT_START: SELECT_BEST_BROWSER_PROVIDER]
        prio_map = {name: idx for idx, name in enumerate(self._priority_order)}
        candidates = [
            st
            for st in self.providers.values()
            if st is not None and st.is_healthy and st.consecutive_failures < 3
        ]
        if not candidates:
            raise BrowserProviderError("All browser providers unavailable (all circuits open)")
        candidates.sort(
            key=lambda st: (
                float(st.latency_ms) * (1.0 + 0.5 * st.consecutive_failures),
                prio_map.get(st.name, 999),
            )
        )
        return candidates[0].name
        # [AI_SLOT_END: SELECT_BEST_BROWSER_PROVIDER]

    def report_outcome(self, provider_name: str, success: bool, latency_ms: float) -> None:
        # [AI_SLOT_START: REPORT_PROVIDER_OUTCOME]
        st = self.providers.get(provider_name)
        if st is None:
            return
        alpha = 0.30
        sample_ms = max(0.0, float(latency_ms))
        st.latency_ms = round((1.0 - alpha) * float(st.latency_ms) + alpha * sample_ms, 3)
        if success:
            st.consecutive_failures = 0
            st.is_healthy = True
        else:
            st.consecutive_failures += 1
            if st.consecutive_failures >= 3:
                st.is_healthy = False
        # [AI_SLOT_END: REPORT_PROVIDER_OUTCOME]
