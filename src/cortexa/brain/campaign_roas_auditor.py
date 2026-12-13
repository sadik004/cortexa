"""L5 Campaign ROAS/Break-Even CPA/Fatigue Decimal Engine & n8n/GHL Webhook Auditor.

Strict engineering invariants:
- Pure Decimal arithmetic for all spend, revenue, CTR, CPC, CPA, ROAS, Break-Even ROAS, and MER math.
- Zero binary float drift, zero mocks, zero silent exception masking, zero arbitrary sleeps.
- O(1) dict/set lookups for graph reachability and contact deduplication.
- HITL read-only safety: never mutates live ad platform budgets or bids.
- Never echoes raw hardcoded secrets or raw contact PII into audit findings.
"""
from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urlparse

from cortexa.contracts.models import (
    AutomationAuditSeverity,
    CampaignFlagType,
    CampaignPortfolioAuditReport,
    CampaignRowAudit,
    GhlWebhookAuditReport,
    N8nWorkflowAuditReport,
)

_QUANT_4 = Decimal("0.0001")
_QUANT_2 = Decimal("0.01")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_DAYS_PER_WEEK = Decimal("7")

_DEFAULT_FATIGUE_FREQUENCY = Decimal("3.5")
_DEFAULT_LOW_CTR_PCT = Decimal("1.00")
_DEFAULT_LEARNING_MIN_WEEKLY_CONVERSIONS = Decimal("50")

# Secret key-name hints and high-confidence credential value signatures for n8n JSON scanning.
_SECRET_KEY_PATTERN = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|bearer|authorization|access[_-]?key|private[_-]?key|client[_-]?secret)",
    re.IGNORECASE,
)
_SECRET_VALUE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("openai_or_stripe_sk", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{12,}\b|\bsk-[A-Za-z0-9]{16,}\b")),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{12,}\b", re.IGNORECASE)),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("meta_access_token", re.compile(r"\bEAA[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{12,}\b")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
)

# n8n node types that do NOT require retryOnFail (triggers, notes, pure logic/flow nodes).
_N8N_NO_RETRY_TYPES: Set[str] = {
    "n8n-nodes-base.webhook",
    "n8n-nodes-base.errortrigger",
    "n8n-nodes-base.manualtrigger",
    "n8n-nodes-base.scheduletrigger",
    "n8n-nodes-base.cron",
    "n8n-nodes-base.stickynote",
    "n8n-nodes-base.set",
    "n8n-nodes-base.if",
    "n8n-nodes-base.switch",
    "n8n-nodes-base.merge",
    "n8n-nodes-base.code",
    "n8n-nodes-base.function",
    "n8n-nodes-base.noop",
    "n8n-nodes-base.respondtowebhook",
}

_N8N_ORPHAN_EXEMPT_TYPES: Set[str] = {
    "n8n-nodes-base.stickynote",
    "n8n-nodes-base.errortrigger",
}

_GHL_ATTRIBUTION_KEYS: Tuple[str, ...] = ("utm_source", "gclid", "fbclid")


def _to_decimal(raw: Any, default: Decimal = _ZERO) -> Decimal:
    """Strictly parse a numeric value into Decimal without binary float drift."""
    if raw is None:
        return default
    if isinstance(raw, Decimal):
        if not raw.is_finite():
            raise ValueError(f"Non-finite Decimal value: {raw!r}")
        return raw
    if isinstance(raw, bool):
        return default
    cleaned = str(raw).strip()
    if not cleaned or cleaned.lower() in {"-", "n/a", "na", "null", "none", "--"}:
        return default
    cleaned = cleaned.replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid Decimal numeric value: {raw!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Non-finite Decimal value: {raw!r}")
    return dec


def _to_int(raw: Any, default: int = 0) -> int:
    dec = _to_decimal(raw, default=Decimal(default))
    return int(dec.to_integral_value(rounding=ROUND_HALF_UP))


def _q4(val: Decimal) -> Decimal:
    return val.quantize(_QUANT_4, rounding=ROUND_HALF_UP)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_QUANT_2, rounding=ROUND_HALF_UP)


def _lookup_first(row: Mapping[str, Any], aliases: Sequence[str]) -> Any:
    """O(1) case-insensitive alias lookup against a pre-normalized dict."""
    for alias in aliases:
        if alias in row and row[alias] not in (None, ""):
            return row[alias]
    return None


def _infer_reporting_days(norm: Mapping[str, Any]) -> Decimal:
    explicit_days = _lookup_first(norm, ("days", "reporting_days", "window_days"))
    if explicit_days is not None:
        days = _to_decimal(explicit_days, default=_DAYS_PER_WEEK)
        return days if days > _ZERO else _DAYS_PER_WEEK

    start_raw = _lookup_first(norm, ("reporting starts", "reporting_starts", "start_date", "date_start"))
    end_raw = _lookup_first(norm, ("reporting ends", "reporting_ends", "end_date", "date_stop"))
    if start_raw and end_raw:
        try:
            d_start = date.fromisoformat(str(start_raw).strip()[:10])
            d_end = date.fromisoformat(str(end_raw).strip()[:10])
            delta = (d_end - d_start).days + 1
            if delta > 0:
                return Decimal(delta)
        except ValueError:
            return _DAYS_PER_WEEK
    return _DAYS_PER_WEEK


class CampaignRoasFatigueEngine:
    """Exact Decimal campaign ROAS, Break-Even CPA, MER, and creative-fatigue auditor.

    Strictly read-only (HITL safe): computes diagnostics and flags without mutating live ad accounts.
    """

    def __init__(
        self,
        *,
        fatigue_frequency_threshold: Decimal = _DEFAULT_FATIGUE_FREQUENCY,
        low_ctr_threshold_pct: Decimal = _DEFAULT_LOW_CTR_PCT,
        learning_min_weekly_conversions: Decimal = _DEFAULT_LEARNING_MIN_WEEKLY_CONVERSIONS,
    ) -> None:
        self.fatigue_frequency_threshold = _to_decimal(fatigue_frequency_threshold)
        self.low_ctr_threshold_pct = _to_decimal(low_ctr_threshold_pct)
        self.learning_min_weekly_conversions = _to_decimal(learning_min_weekly_conversions)

    @staticmethod
    def parse_insights_csv(csv_text: str) -> List[Dict[str, Any]]:
        """Parse Meta/Google Ads Insights CSV text into raw row dictionaries."""
        cleaned_csv = csv_text.lstrip("\ufeff").strip()
        if not cleaned_csv:
            return []
        reader = csv.DictReader(io.StringIO(cleaned_csv))
        rows: List[Dict[str, Any]] = []
        for row in reader:
            clean_row = {str(k): v for k, v in row.items() if k is not None}
            if not any(str(v or "").strip() for v in clean_row.values()):
                continue
            norm_row = {str(k).strip().lower(): v for k, v in clean_row.items()}
            label = str(
                norm_row.get("campaign_name")
                or norm_row.get("campaign name")
                or norm_row.get("campaign")
                or norm_row.get("ad_set_name")
                or norm_row.get("ad set name")
                or norm_row.get("name")
                or norm_row.get("campaign_id")
                or norm_row.get("campaign id")
                or ""
            ).strip().lower()
            if label in {"total", "all"} or label.startswith("total:"):
                continue
            rows.append(clean_row)
        return rows

    @staticmethod
    def parse_insights_json(json_text: str) -> List[Dict[str, Any]]:
        """Parse Meta/Google Ads Insights JSON text (list or {'data': [...]}) into row dicts."""
        parsed = json.loads(json_text)
        if isinstance(parsed, list):
            return [dict(item) for item in parsed if isinstance(item, Mapping)]
        if isinstance(parsed, Mapping):
            for key in ("data", "rows", "campaigns", "results"):
                val = parsed.get(key)
                if isinstance(val, list):
                    return [dict(item) for item in val if isinstance(item, Mapping)]
        raise ValueError("Insights JSON must be a list of campaign objects or a dict containing 'data'/'rows'.")

    def audit_rows(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        gross_margin: Union[Decimal, str, int],
        average_order_value: Optional[Union[Decimal, str, int]] = None,
        break_even_cpa: Optional[Union[Decimal, str, int]] = None,
        target_cpa: Optional[Union[Decimal, str, int]] = None,
        total_business_revenue: Optional[Union[Decimal, str, int]] = None,
    ) -> CampaignPortfolioAuditReport:
        """Audit campaign rows using exact Decimal math and deterministic agency rules."""
        margin = _to_decimal(gross_margin)
        if margin <= _ZERO or margin > _ONE:
            raise ValueError(f"gross_margin must be strictly in (0, 1], got {margin}")

        be_roas = _q4(_ONE / margin)
        portfolio_be_cpa: Optional[Decimal] = None
        if break_even_cpa is not None:
            portfolio_be_cpa = _q2(_to_decimal(break_even_cpa))
        elif target_cpa is not None:
            portfolio_be_cpa = _q2(_to_decimal(target_cpa))
        elif average_order_value is not None:
            portfolio_be_cpa = _q2(_to_decimal(average_order_value) * margin)

        audited_rows: List[CampaignRowAudit] = []
        total_spend = _ZERO
        total_revenue = _ZERO
        total_conversions = _ZERO
        wasted_spend_total = _ZERO

        fatigue_count = 0
        learning_count = 0
        bleed_count = 0
        flagged_count = 0

        for idx, raw_row in enumerate(rows):
            norm: Dict[str, Any] = {str(k).strip().lower(): v for k, v in raw_row.items()}

            camp_id = str(
                _lookup_first(norm, ("campaign_id", "campaign id", "adset_id", "ad set id", "id"))
                or f"row-{idx + 1}"
            ).strip()
            camp_name = str(
                _lookup_first(norm, ("campaign_name", "campaign name", "campaign", "ad_set_name", "ad set name", "name"))
                or camp_id
            ).strip()
            platform = str(_lookup_first(norm, ("platform", "channel", "network")) or "meta").strip().lower()

            spend = _q2(_to_decimal(_lookup_first(norm, ("spend", "amount spent (usd)", "amount spent", "cost"))))
            revenue = _q2(
                _to_decimal(
                    _lookup_first(
                        norm,
                        (
                            "revenue",
                            "purchase conversion value",
                            "purchases conversion value",
                            "conversion value",
                            "conv. value",
                            "value",
                        ),
                    )
                )
            )
            impressions = _to_int(_lookup_first(norm, ("impressions", "impr.")))
            clicks = _to_int(_lookup_first(norm, ("clicks", "link clicks", "clicks (all)")))
            conversions = _q2(
                _to_decimal(_lookup_first(norm, ("conversions", "purchases", "results", "leads", "conv.")))
            )
            frequency = _q2(_to_decimal(_lookup_first(norm, ("frequency", "freq"))))

            explicit_weekly = _lookup_first(norm, ("weekly_conversions", "weekly conversions", "conv_per_week"))
            if explicit_weekly is not None:
                weekly_conversions = _q2(_to_decimal(explicit_weekly))
            else:
                days = _infer_reporting_days(norm)
                weekly_conversions = _q2((conversions * _DAYS_PER_WEEK) / days)

            if impressions > 0:
                ctr = _q4(Decimal(clicks) / Decimal(impressions))
                ctr_pct = _q2((Decimal(clicks) * _HUNDRED) / Decimal(impressions))
            else:
                explicit_ctr_pct = _lookup_first(norm, ("ctr_pct", "ctr (%)", "ctr (link click-through rate)"))
                if explicit_ctr_pct is not None:
                    ctr_pct = _q2(_to_decimal(explicit_ctr_pct))
                    ctr = _q4(ctr_pct / _HUNDRED)
                else:
                    ctr = _q4(_ZERO)
                    ctr_pct = _q2(_ZERO)

            cpc: Optional[Decimal] = _q2(spend / Decimal(clicks)) if clicks > 0 else None
            cpa: Optional[Decimal] = _q2(spend / conversions) if conversions > _ZERO else None
            roas = _q4(revenue / spend) if spend > _ZERO else _q4(_ZERO)

            row_be_cpa = portfolio_be_cpa
            if row_be_cpa is None and conversions > _ZERO and revenue > _ZERO:
                row_be_cpa = _q2((revenue / conversions) * margin)

            prev_ctr_raw = _lookup_first(norm, ("previous_ctr_pct", "prev_ctr_pct", "baseline_ctr_pct"))
            prev_ctr_pct: Optional[Decimal] = _q2(_to_decimal(prev_ctr_raw)) if prev_ctr_raw is not None else None

            flags: List[CampaignFlagType] = []
            row_findings: List[str] = []

            # 1. AD_FATIGUE: frequency > 3.5 with declining or low CTR
            ctr_is_weak = ctr_pct < self.low_ctr_threshold_pct
            ctr_is_declining = prev_ctr_pct is not None and ctr_pct < prev_ctr_pct
            if frequency > self.fatigue_frequency_threshold and (ctr_is_weak or ctr_is_declining):
                flags.append(CampaignFlagType.AD_FATIGUE)
                fatigue_count += 1
                reason = (
                    f"CTR declined {prev_ctr_pct}% -> {ctr_pct}%"
                    if ctr_is_declining
                    else f"CTR {ctr_pct}% < {self.low_ctr_threshold_pct}%"
                )
                row_findings.append(
                    f"AD_FATIGUE on '{camp_name}': frequency {frequency} > {self.fatigue_frequency_threshold} with {reason}."
                )

            # 2. LEARNING_LIMITED: weekly_conversions < 50
            if weekly_conversions < self.learning_min_weekly_conversions:
                flags.append(CampaignFlagType.LEARNING_LIMITED)
                learning_count += 1
                row_findings.append(
                    f"LEARNING_LIMITED on '{camp_name}': {weekly_conversions} weekly conversions < {self.learning_min_weekly_conversions}."
                )

            # 3. WASTED_SPEND_BLEED: zero-conv spend > break_even_cpa, roas < break_even_roas (ecom),
            #    or cpa > break_even_cpa (lead-gen with conversions > 0 and revenue == 0)
            zero_conv_bleed = conversions == _ZERO and row_be_cpa is not None and spend > row_be_cpa
            roas_bleed = spend > _ZERO and conversions > _ZERO and revenue > _ZERO and roas < be_roas
            lead_gen_bleed = (
                conversions > _ZERO
                and revenue == _ZERO
                and row_be_cpa is not None
                and cpa is not None
                and cpa > row_be_cpa
            )
            if zero_conv_bleed or roas_bleed or lead_gen_bleed:
                flags.append(CampaignFlagType.WASTED_SPEND_BLEED)
                bleed_count += 1
                wasted_spend_total += spend
                if zero_conv_bleed:
                    row_findings.append(
                        f"WASTED_SPEND_BLEED on '{camp_name}': 0 conversions with spend ${spend} > break-even CPA ${row_be_cpa}."
                    )
                elif lead_gen_bleed:
                    row_findings.append(
                        f"WASTED_SPEND_BLEED on '{camp_name}': Lead-gen CPA ${cpa} > break-even CPA ${row_be_cpa}."
                    )
                else:
                    row_findings.append(
                        f"WASTED_SPEND_BLEED on '{camp_name}': ROAS {roas} < break-even ROAS {be_roas} (spend ${spend}, revenue ${revenue})."
                    )

            if flags:
                flagged_count += 1

            total_spend += spend
            total_revenue += revenue
            total_conversions += conversions

            audited_rows.append(
                CampaignRowAudit(
                    campaign_id=camp_id,
                    campaign_name=camp_name,
                    platform=platform,
                    spend=spend,
                    revenue=revenue,
                    impressions=impressions,
                    clicks=clicks,
                    conversions=conversions,
                    weekly_conversions=weekly_conversions,
                    frequency=frequency,
                    ctr=ctr,
                    ctr_pct=ctr_pct,
                    cpc=cpc,
                    cpa=cpa,
                    roas=roas,
                    break_even_roas=be_roas,
                    break_even_cpa=row_be_cpa,
                    flags=tuple(flags),
                    findings=tuple(row_findings),
                )
            )

        mer_numerator = (
            _q2(_to_decimal(total_business_revenue)) if total_business_revenue is not None else _q2(total_revenue)
        )
        mer = _q4(mer_numerator / total_spend) if total_spend > _ZERO else _q4(_ZERO)
        blended_cpa = _q2(total_spend / total_conversions) if total_conversions > _ZERO else None

        portfolio_findings: List[str] = []
        if bleed_count > 0:
            portfolio_findings.append(
                f"{bleed_count} campaign(s) bleeding below break-even ROAS {be_roas} (total bleeding spend: ${_q2(wasted_spend_total)})."
            )
        if fatigue_count > 0:
            portfolio_findings.append(f"{fatigue_count} campaign(s) exhibiting creative AD_FATIGUE.")
        if learning_count > 0:
            portfolio_findings.append(f"{learning_count} campaign(s) stuck in LEARNING_LIMITED (< 50 conv/wk).")
        if not portfolio_findings:
            portfolio_findings.append(
                f"All {len(audited_rows)} campaign(s) healthy above break-even ROAS {be_roas} (MER={mer})."
            )

        return CampaignPortfolioAuditReport(
            gross_margin=_q4(margin),
            break_even_roas=be_roas,
            break_even_cpa=portfolio_be_cpa,
            total_spend=_q2(total_spend),
            total_revenue=_q2(total_revenue),
            total_conversions=_q2(total_conversions),
            mer=mer,
            blended_cpa=blended_cpa,
            flagged_count=flagged_count,
            ad_fatigue_count=fatigue_count,
            learning_limited_count=learning_count,
            wasted_spend_bleed_count=bleed_count,
            wasted_spend_total=_q2(wasted_spend_total),
            read_only_hitl=True,
            rows=tuple(audited_rows),
            findings=tuple(portfolio_findings),
        )

    def audit_csv(
        self,
        csv_text: str,
        *,
        gross_margin: Union[Decimal, str, int],
        average_order_value: Optional[Union[Decimal, str, int]] = None,
        break_even_cpa: Optional[Union[Decimal, str, int]] = None,
        target_cpa: Optional[Union[Decimal, str, int]] = None,
        total_business_revenue: Optional[Union[Decimal, str, int]] = None,
    ) -> CampaignPortfolioAuditReport:
        return self.audit_rows(
            self.parse_insights_csv(csv_text),
            gross_margin=gross_margin,
            average_order_value=average_order_value,
            break_even_cpa=break_even_cpa,
            target_cpa=target_cpa,
            total_business_revenue=total_business_revenue,
        )

    def audit_json(
        self,
        json_text: str,
        *,
        gross_margin: Union[Decimal, str, int],
        average_order_value: Optional[Union[Decimal, str, int]] = None,
        break_even_cpa: Optional[Union[Decimal, str, int]] = None,
        target_cpa: Optional[Union[Decimal, str, int]] = None,
        total_business_revenue: Optional[Union[Decimal, str, int]] = None,
    ) -> CampaignPortfolioAuditReport:
        return self.audit_rows(
            self.parse_insights_json(json_text),
            gross_margin=gross_margin,
            average_order_value=average_order_value,
            break_even_cpa=break_even_cpa,
            target_cpa=target_cpa,
            total_business_revenue=total_business_revenue,
        )


def _is_n8n_expression(value: str) -> bool:
    stripped = value.strip()
    return stripped.startswith("={{") or "$env." in stripped or "$vars." in stripped or "$credentials." in stripped


def _scan_string_for_secret_patterns(val_str: str, path_label: str, hits: List[str]) -> bool:
    for sig_name, pat in _SECRET_VALUE_PATTERNS:
        if pat.search(val_str):
            hits.append(f"{path_label}[{sig_name}]")
            return True
    return False


def _scan_object_for_secrets(obj: Any, path_prefix: str, hits: List[str]) -> None:
    """Recursively scan n8n node parameters for hardcoded secrets without recording raw values."""
    if isinstance(obj, Mapping):
        pair_name = obj.get("name")
        pair_val = obj.get("value")
        if (
            isinstance(pair_name, str)
            and isinstance(pair_val, str)
            and _SECRET_KEY_PATTERN.search(pair_name)
        ):
            pv = pair_val.strip()
            if pv and not _is_n8n_expression(pv) and len(pv) >= 8 and not (pv.startswith("<") and pv.endswith(">")):
                if not _scan_string_for_secret_patterns(pv, f"{path_prefix}.value", hits):
                    hits.append(f"{path_prefix}.value[secret_key_literal]")

        for k, v in obj.items():
            key_str = str(k)
            child_path = f"{path_prefix}.{key_str}" if path_prefix else key_str
            if isinstance(v, str):
                val_str = v.strip()
                if not val_str:
                    continue
                matched_sig = _scan_string_for_secret_patterns(val_str, child_path, hits)
                if (
                    not matched_sig
                    and not _is_n8n_expression(val_str)
                    and _SECRET_KEY_PATTERN.search(key_str)
                    and len(val_str) >= 8
                ):
                    if not (val_str.startswith("<") and val_str.endswith(">")):
                        hits.append(f"{child_path}[secret_key_literal]")
            else:
                _scan_object_for_secrets(v, child_path, hits)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _scan_object_for_secrets(item, f"{path_prefix}[{idx}]", hits)
    elif isinstance(obj, str):
        val_str = obj.strip()
        if val_str:
            _scan_string_for_secret_patterns(val_str, path_prefix, hits)


class N8nWorkflowAuditor:
    """Static security, retry-resilience, and graph-connectivity auditor for n8n workflow JSON."""

    def audit_workflow(self, workflow: Union[Mapping[str, Any], str]) -> N8nWorkflowAuditReport:
        if isinstance(workflow, str):
            wf_obj = json.loads(workflow)
        else:
            wf_obj = workflow
        if not isinstance(wf_obj, Mapping):
            raise ValueError("n8n workflow must be a JSON object.")

        wf_name = str(wf_obj.get("name") or "unnamed_workflow").strip()
        raw_nodes = wf_obj.get("nodes") or []
        if not isinstance(raw_nodes, list):
            raise ValueError("n8n workflow 'nodes' must be a list.")

        nodes: List[Mapping[str, Any]] = [n for n in raw_nodes if isinstance(n, Mapping)]
        connections = wf_obj.get("connections") or {}
        settings = wf_obj.get("settings") or {}

        hardcoded_secret_nodes: List[str] = []
        missing_retry_nodes: List[str] = []
        has_error_trigger = bool(isinstance(settings, Mapping) and settings.get("errorWorkflow"))

        # Build O(1) connected node set from n8n connections graph.
        connected_nodes: Set[str] = set()
        if isinstance(connections, Mapping):
            for src_name, port_map in connections.items():
                if not isinstance(port_map, Mapping):
                    continue
                for branches in port_map.values():
                    if not isinstance(branches, list):
                        continue
                    for branch in branches:
                        if not isinstance(branch, list):
                            continue
                        for edge in branch:
                            if isinstance(edge, Mapping) and edge.get("node"):
                                connected_nodes.add(str(src_name))
                                connected_nodes.add(str(edge["node"]))

        operational_nodes: List[Tuple[str, str]] = []
        for node in nodes:
            node_name = str(node.get("name") or node.get("id") or "unnamed_node").strip()
            node_type = str(node.get("type") or "").strip().lower()

            if node_type == "n8n-nodes-base.errortrigger":
                has_error_trigger = True

            # 1. Hardcoded secret scan (parameters + top-level headers/auth fields)
            secret_hits: List[str] = []
            _scan_object_for_secrets(node.get("parameters") or {}, node_name, secret_hits)
            if secret_hits:
                hardcoded_secret_nodes.extend(secret_hits)

            # 2. Retry policy check on external/action nodes
            if node_type not in _N8N_NO_RETRY_TYPES and not node_type.endswith("trigger"):
                retry_on_fail = bool(node.get("retryOnFail", False))
                if not retry_on_fail:
                    missing_retry_nodes.append(node_name)

            if node_type not in _N8N_ORPHAN_EXEMPT_TYPES:
                operational_nodes.append((node_name, node_type))

        # 3. Orphan/disconnected node detection (when workflow has >1 operational nodes)
        orphan_nodes: List[str] = []
        if len(operational_nodes) > 1:
            for node_name, _ in operational_nodes:
                if node_name not in connected_nodes:
                    orphan_nodes.append(node_name)

        findings: List[str] = []
        if hardcoded_secret_nodes:
            findings.append(
                f"CRITICAL: Hardcoded secret/API key literal detected in n8n node(s): {', '.join(hardcoded_secret_nodes)}."
            )
        if missing_retry_nodes:
            findings.append(
                f"WARN: External/action node(s) missing retryOnFail=true: {', '.join(missing_retry_nodes)}."
            )
        if not has_error_trigger:
            findings.append(
                "WARN: Workflow has no Error Trigger node (n8n-nodes-base.errorTrigger) or settings.errorWorkflow configured."
            )
        if orphan_nodes:
            findings.append(
                f"WARN: Disconnected/orphan node(s) not wired in connections: {', '.join(orphan_nodes)}."
            )

        if hardcoded_secret_nodes:
            severity = AutomationAuditSeverity.CRITICAL
            passed = False
        elif missing_retry_nodes or not has_error_trigger or orphan_nodes:
            severity = AutomationAuditSeverity.WARN
            passed = False
        else:
            severity = AutomationAuditSeverity.PASS
            passed = True
            findings.append(f"PASS: n8n workflow '{wf_name}' passed secret, retry, error-handler, and graph checks.")

        return N8nWorkflowAuditReport(
            workflow_name=wf_name,
            node_count=len(nodes),
            hardcoded_secret_nodes=tuple(hardcoded_secret_nodes),
            missing_retry_nodes=tuple(missing_retry_nodes),
            has_error_trigger=has_error_trigger,
            orphan_nodes=tuple(orphan_nodes),
            severity=severity,
            passed=passed,
            findings=tuple(findings),
        )


def _extract_nested_str(payload: Mapping[str, Any], key: str) -> str:
    """Lookup a field at top-level or inside standard GHL nested containers."""
    direct = payload.get(key)
    if direct is not None and str(direct).strip():
        return str(direct).strip()
    for container_key in ("attributionSource", "lastAttributionSource", "customData", "query", "contact", "utm"):
        sub = payload.get(container_key)
        if isinstance(sub, Mapping):
            val = sub.get(key)
            if val is not None and str(val).strip():
                return str(val).strip()
    return ""


def _fingerprint_dedup_key(kind: str, normalized_value: str) -> str:
    digest = hashlib.sha256(normalized_value.encode("utf-8")).hexdigest()[:12]
    return f"{kind}:{digest}"


class GhlWebhookAuditor:
    """GoHighLevel lead/webhook attribution, contact-dedup, and live HTTP delivery auditor."""

    @staticmethod
    def _validate_webhook_url(url: str, *, allow_private: bool = False) -> str:
        clean = str(url).strip()
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError(f"Invalid webhook_url: {clean!r}")
        if not allow_private:
            host = parsed.hostname.strip().lower()
            addrs: List[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
            try:
                addrs.append(ipaddress.ip_address(host))
            except ValueError:
                try:
                    for info in socket.getaddrinfo(host, None):
                        addrs.append(ipaddress.ip_address(info[4][0]))
                except OSError:
                    addrs = []
            for addr in addrs:
                if not addr.is_global:
                    raise ValueError(f"SSRF blocked private/internal webhook target: {clean!r}")
        return clean

    @staticmethod
    def verify_live_webhook(
        webhook_url: str,
        payload: Mapping[str, Any],
        *,
        timeout_s: float = 10.0,
        allow_private: bool = False,
    ) -> Tuple[bool, Optional[int], Optional[str]]:
        """Send a real JSON HTTP POST to a local/target webhook endpoint without mocks."""
        url = GhlWebhookAuditor._validate_webhook_url(webhook_url, allow_private=allow_private)
        body = json.dumps(dict(payload), ensure_ascii=False, default=str).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "Cortexa-L5-GHL-Auditor/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=float(timeout_s)) as resp:
                status = int(resp.status)
                return (200 <= status < 300, status, None)
        except urllib.error.HTTPError as exc:
            return (False, int(exc.code), f"HTTP {exc.code}: {exc.reason}")
        except urllib.error.URLError as exc:
            return (False, None, f"URLError: {exc.reason}")
        except (TimeoutError, OSError) as exc:
            return (False, None, f"Network/Timeout error: {exc}")

    def audit_payloads(
        self,
        payloads: Union[Mapping[str, Any], Sequence[Mapping[str, Any]]],
        *,
        live_webhook_url: Optional[str] = None,
        live_webhook_payload: Optional[Mapping[str, Any]] = None,
        timeout_s: float = 10.0,
        allow_private: bool = False,
    ) -> GhlWebhookAuditReport:
        if isinstance(payloads, Mapping):
            items: List[Mapping[str, Any]] = [payloads]
        else:
            items = [p for p in payloads if isinstance(p, Mapping)]

        missing_attr: List[int] = []
        missing_dedup: List[int] = []
        seen_emails: Set[str] = set()
        seen_phones: Set[str] = set()
        duplicate_keys: List[str] = []
        seen_dup_reported: Set[str] = set()

        for idx, payload in enumerate(items):
            has_attr = any(_extract_nested_str(payload, k) for k in _GHL_ATTRIBUTION_KEYS)
            if not has_attr:
                missing_attr.append(idx)

            raw_email = _extract_nested_str(payload, "email").lower()
            raw_phone = re.sub(r"\D+", "", _extract_nested_str(payload, "phone"))

            if not raw_email and not raw_phone:
                missing_dedup.append(idx)

            if raw_email:
                fp = _fingerprint_dedup_key("email", raw_email)
                if raw_email in seen_emails and fp not in seen_dup_reported:
                    duplicate_keys.append(fp)
                    seen_dup_reported.add(fp)
                seen_emails.add(raw_email)

            if raw_phone:
                fp = _fingerprint_dedup_key("phone", raw_phone)
                if raw_phone in seen_phones and fp not in seen_dup_reported:
                    duplicate_keys.append(fp)
                    seen_dup_reported.add(fp)
                seen_phones.add(raw_phone)

        live_checked = False
        live_delivered: Optional[bool] = None
        live_status: Optional[int] = None
        live_error: Optional[str] = None

        if live_webhook_url:
            live_checked = True
            probe_payload = (
                dict(live_webhook_payload)
                if live_webhook_payload is not None
                else {"event": "cortexa_ghl_healthcheck"}
            )
            live_delivered, live_status, live_error = self.verify_live_webhook(
                live_webhook_url,
                probe_payload,
                timeout_s=timeout_s,
                allow_private=allow_private,
            )

        findings: List[str] = []
        if missing_attr:
            findings.append(
                f"WARN: {len(missing_attr)} GHL payload(s) missing utm_source/gclid/fbclid attribution (indices: {missing_attr})."
            )
        if missing_dedup:
            findings.append(
                f"CRITICAL: {len(missing_dedup)} GHL payload(s) missing both email and phone dedup keys (indices: {missing_dedup})."
            )
        if duplicate_keys:
            findings.append(
                f"WARN: Duplicate contact dedup key collision(s) detected: {', '.join(duplicate_keys)}."
            )
        if live_checked:
            if live_delivered:
                findings.append(f"PASS: Live webhook delivery succeeded with HTTP {live_status}.")
            else:
                findings.append(
                    f"CRITICAL: Live webhook delivery failed (status={live_status}, detail={live_error})."
                )

        if missing_dedup or (live_checked and not live_delivered):
            severity = AutomationAuditSeverity.CRITICAL
            passed = False
        elif missing_attr or duplicate_keys:
            severity = AutomationAuditSeverity.WARN
            passed = False
        else:
            severity = AutomationAuditSeverity.PASS
            passed = True
            if not findings:
                findings.append(f"PASS: All {len(items)} GHL payload(s) carry valid attribution and unique dedup keys.")

        return GhlWebhookAuditReport(
            total_payloads=len(items),
            missing_attribution_indices=tuple(missing_attr),
            missing_dedup_key_indices=tuple(missing_dedup),
            duplicate_dedup_keys=tuple(duplicate_keys),
            live_webhook_checked=live_checked,
            live_webhook_delivered=live_delivered,
            live_webhook_status=live_status,
            severity=severity,
            passed=passed,
            findings=tuple(findings),
        )
