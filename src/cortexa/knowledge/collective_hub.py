# File: E:\Cortexa\src\cortexa\knowledge\collective_hub.py
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Union

from cortexa.contracts.models import TransportTier

from .clearance_vault import ClearanceLeaseVault
from .domain_bypass_store import DomainBypassStore
from .macro_replayer import ActionMacroStore
from .selector_playbook import SelectorPlaybookStore
from .shield_classifier import WAFShieldClassifier
from .topological_dom_graph import TopologicalDOMGraph
from .web_to_api_compiler import AutonomousWebToAPICompiler


class CollectiveKnowledgeHub:
    """Unified L1 Zero-Token Knowledge Base orchestrating all Group 1 memory engines."""

    def __init__(self, db_path: Union[str, Path] = "E:/Cortexa/data/cortexa_kb.db") -> None:
        self.db_path = Path(db_path)
        self.bypass_store = DomainBypassStore(db_path=self.db_path)
        self.shield_classifier = WAFShieldClassifier()
        self.clearance_vault = ClearanceLeaseVault(db_path=self.db_path)
        self.playbook_store = SelectorPlaybookStore(db_path=self.db_path)
        self.dom_graph = TopologicalDOMGraph()
        self.api_compiler = AutonomousWebToAPICompiler()
        self.macro_store = ActionMacroStore(db_path=self.db_path)

    def preflight_lookup(self, url: str, proxy_url: str = "direct") -> Dict[str, Any]:
        domain = self.bypass_store.extract_domain(url)
        recipe = self.bypass_store.get_recipe(url)
        lease = self.clearance_vault.get_valid_lease(url, proxy_url=proxy_url)
        playbook = self.playbook_store.match_playbook(url)

        return {
            "domain": domain,
            "known_domain": bool(recipe is not None or playbook is not None),
            "recommended_tier": recipe.winning_tier.value if recipe else TransportTier.T1_HTTP.value,
            "clearance_headers": lease.to_request_headers() if lease else {},
            "playbook": playbook.to_dict() if playbook else None,
            "zero_token_ready": bool(playbook is not None and len(playbook.field_selectors) > 0),
        }

