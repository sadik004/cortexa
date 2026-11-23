"""Tamper-Evident SHA-256 Hash-Chained Compliance Audit Ledger & Session Replay Recorder."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import time
from typing import Any, Dict, List


@dataclass
class AuditChainEntry:
    seq: int
    timestamp: float
    url: str
    action: str
    compliance_status: str
    prev_hash: str
    entry_hash: str


class TamperEvidentAuditAndReplayLedger:
    """Maintains a SHA-256 hash-chained compliance audit log and deterministic session replay timeline."""

    GENESIS_HASH = "0" * 64

    def __init__(self) -> None:
        self.chain: List[AuditChainEntry] = []
        self.replays: Dict[str, List[Dict[str, Any]]] = {}
        self._replay_hashes: Dict[str, List[str]] = {}

    @staticmethod
    def _compute_hash(seq: int, ts: float, url: str, action: str, status: str, prev_hash: str) -> str:
        raw = json.dumps([int(seq), f"{ts:.6f}", url, action, status, prev_hash], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    @staticmethod
    def _compute_replay_hash(session_id: str, step_index: int, step_type: str, target: str, dom_hash: str, prev_hash: str) -> str:
        raw = json.dumps([session_id, int(step_index), step_type, target, dom_hash, prev_hash], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def append_audit_event(self, url: str, action: str, compliance_status: str = "COMPLIANT") -> AuditChainEntry:
        # [AI_SLOT_START: APPEND_HASH_CHAINED_AUDIT_ENTRY]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Read `prev_hash` from `self.chain[-1].entry_hash` (or `GENESIS_HASH` if empty).
        # 2. Compute `entry_hash = self._compute_hash(seq, ts, url, action, compliance_status, prev_hash)` and append `AuditChainEntry`.
        seq = len(self.chain) + 1
        ts = round(time.time(), 6)
        prev = self.chain[-1].entry_hash if self.chain else self.GENESIS_HASH
        ehash = self._compute_hash(seq, ts, url, action, compliance_status, prev)
        entry = AuditChainEntry(seq, ts, url, action, compliance_status, prev, ehash)
        self.chain.append(entry)
        return entry
        # [AI_SLOT_END: APPEND_HASH_CHAINED_AUDIT_ENTRY]

    def verify_chain_integrity(self) -> bool:
        # [AI_SLOT_START: VERIFY_SHA256_AUDIT_CHAIN_INTEGRITY]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Walk `self.chain` from index 0, verifying `entry.prev_hash == expected_prev` and `entry.entry_hash == _compute_hash(...)`.
        expected_prev = self.GENESIS_HASH
        for idx, entry in enumerate(self.chain, 1):
            if entry.seq != idx or entry.prev_hash != expected_prev:
                return False
            recomputed = self._compute_hash(
                entry.seq,
                entry.timestamp,
                entry.url,
                entry.action,
                entry.compliance_status,
                entry.prev_hash,
            )
            if recomputed != entry.entry_hash:
                return False
            expected_prev = entry.entry_hash
        for session_id, steps in self.replays.items():
            hashes = self._replay_hashes.get(session_id, [])
            if len(hashes) != len(steps):
                return False
            r_prev = self.GENESIS_HASH
            for idx, step in enumerate(steps, 1):
                if int(step.get("step_index", -1)) != idx:
                    return False
                recomputed_r = self._compute_replay_hash(
                    session_id,
                    idx,
                    str(step.get("step_type", "")),
                    str(step.get("target", "")),
                    str(step.get("dom_hash", "")),
                    r_prev,
                )
                if recomputed_r != hashes[idx - 1]:
                    return False
                r_prev = hashes[idx - 1]
        return True
        # [AI_SLOT_END: VERIFY_SHA256_AUDIT_CHAIN_INTEGRITY]

    def record_replay_step(self, session_id: str, step_type: str, selector_or_url: str, dom_hash: str) -> None:
        steps = self.replays.setdefault(session_id, [])
        hashes = self._replay_hashes.setdefault(session_id, [])
        idx = len(steps) + 1
        prev = hashes[-1] if hashes else self.GENESIS_HASH
        rhash = self._compute_replay_hash(session_id, idx, step_type, selector_or_url, dom_hash, prev)
        hashes.append(rhash)
        steps.append(
            {
                "step_index": idx,
                "step_type": step_type,
                "target": selector_or_url,
                "dom_hash": dom_hash,
            }
        )

    def get_session_replay(self, session_id: str) -> List[Dict[str, Any]]:
        return list(self.replays.get(session_id, []))

