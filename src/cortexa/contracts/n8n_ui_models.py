"""L0 pure-stdlib contracts and validators for human-like n8n canvas operation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.parse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_STATE_DIR = Path(r"E:\Cortexa\.aci")
STATE_DIR_ENV_VAR = "CORTEXA_N8N_STATE_DIR"

_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_PROTECTED_DOMAINS = (
    "gemini.google.com",
    "aistudio.google.com",
    "notebook.google.com",
    "notebooklm.google.com",
)


class HumanStepKind(str, Enum):
    """Atomic human-visible UI operation kinds on the n8n canvas."""

    OPEN_CANVAS = "OPEN_CANVAS"
    ADD_NODE = "ADD_NODE"
    CONFIGURE_NDV = "CONFIGURE_NDV"
    DRAG_WIRE = "DRAG_WIRE"
    SAVE_VERIFY = "SAVE_VERIFY"
    EXECUTE_INSPECT = "EXECUTE_INSPECT"


class ExecutionOutcome(str, Enum):
    """Sanitized outcome of a live n8n workflow execution."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class N8nNdvParamSpec:
    """Single Node Details View (NDV) field configuration instruction."""

    field_key: str
    value: Any
    is_expression: bool = False
    is_dropdown: bool = False
    is_code_editor: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class N8nNodeBuildSpec:
    """Declarative specification for placing and configuring one n8n node visibly."""

    node_type: str
    display_name: str
    parent_node_name: Optional[str] = None
    parent_output_index: int = 0
    parameters: Tuple[N8nNdvParamSpec, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class N8nWireEdgeSpec:
    """Specification for visibly drag-wiring an output port to an input port."""

    source_node: str
    target_node: str
    source_output_index: int = 0
    target_input_index: int = 0
    is_loop_back: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HumanActionReceipt:
    """Closed-loop verification receipt returned after a visible UI action."""

    workflow_id: str
    step_kind: HumanStepKind
    target_name: str
    selector_tier: str
    verified_persisted: bool
    verified_node_count: int
    snapshot_path: Optional[str]
    timestamp_utc: str
    warnings: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["step_kind"] = self.step_kind.value
        return data


@dataclass(frozen=True)
class N8nExecutionTelemetry:
    """Sanitized telemetry from a live n8n execution or local webhook call."""

    workflow_id: str
    outcome: ExecutionOutcome
    http_status: Optional[int]
    duration_ms: int
    failed_node: Optional[str]
    error_signature: Optional[str]
    sanitized_summary: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["outcome"] = self.outcome.value
        return data


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def compute_canonical_sha256(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest of a JSON-serializable payload."""
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_safe_slug(value: str) -> str:
    """Validate a filesystem- and URL-safe identifier without dots or traversal."""
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"Invalid slug: {value!r}")
    if not _SAFE_SLUG_RE.match(value):
        raise ValueError(
            f"Slug {value!r} must match ^[A-Za-z0-9][A-Za-z0-9_-]{{0,95}}$"
        )
    return value


def assert_safe_subpath(root: Path, target: Path) -> Path:
    """Resolve target and guarantee it remains strictly inside root."""
    if "\x00" in str(target):
        raise ValueError("Null byte in target path is forbidden")
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(resolved_root):
        raise ValueError(
            f"Path escape rejected: {resolved_target} is outside {resolved_root}"
        )
    return resolved_target


def is_local_n8n_url(url: str) -> bool:
    """Return True only when url points to localhost, 127.0.0.1, or [::1]."""
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return host in _LOCAL_HOSTS


def is_protected_tab_url(url: str) -> bool:
    """Return True if a browser tab belongs to a protected AI/workspace domain."""
    if not isinstance(url, str) or not url.strip():
        return False
    host = (urllib.parse.urlsplit(url.strip()).hostname or "").lower()
    return any(host == dom or host.endswith(f".{dom}") for dom in _PROTECTED_DOMAINS)


def validate_non_skeleton_node(spec: N8nNodeBuildSpec) -> List[str]:
    """Fail-closed anti-skeleton validator for a single node build spec."""
    violations: List[str] = []
    node_type = (spec.node_type or "").strip()
    display_name = (spec.display_name or "").strip()
    if not node_type:
        violations.append(f"MISSING_NODE_TYPE:{display_name or 'unnamed'}")
    if not display_name:
        violations.append(f"MISSING_DISPLAY_NAME:{node_type or 'untyped'}")

    normalized_type = node_type.lower().replace(" ", "")
    is_code_node = normalized_type == "code" or normalized_type.endswith(".code")
    if is_code_node:
        has_valid_code = any(
            (p.is_code_editor or p.field_key in ("jsCode", "pythonCode"))
            and len(str(p.value or "").strip()) >= 10
            for p in spec.parameters
        )
        if not has_valid_code:
            violations.append(f"EMPTY_CODE_NODE:{display_name or node_type}")

    is_http_node = (
        normalized_type == "httprequest" or normalized_type.endswith(".httprequest")
    )
    if is_http_node:
        has_valid_url = any(
            p.field_key == "url" and len(str(p.value or "").strip()) > 0
            for p in spec.parameters
        )
        if not has_valid_url:
            violations.append(f"EMPTY_HTTP_URL:{display_name or node_type}")

    return violations


def resolve_state_dir(override: Optional[str | Path] = None) -> Path:
    """Resolve the persistent .aci state directory with env-var and explicit override."""
    if override is not None:
        return Path(override).resolve()
    env_val = os.environ.get(STATE_DIR_ENV_VAR)
    if env_val:
        return Path(env_val).resolve()
    return DEFAULT_STATE_DIR.resolve()
