"""SEC EDGAR Point-in-Time (PiT) Bitemporal Aligner & NASDAQ TotalView-ITCH 5.0 Binary Parser."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import struct
from typing import Any, Dict, List, Union


@dataclass(frozen=True)
class ITCHAddOrderEvent:
    symbol: str
    order_ref: int
    side: str
    shares: int
    price: Decimal
    notional_usd: Decimal
    timestamp_ns: int
    is_whale_order: bool


class QuantPiTAndITCHEngine:
    """Parses NASDAQ TotalView-ITCH 5.0 binary streams and enforces SEC EDGAR Point-in-Time bitemporal alignment."""

    _PRICE_SCALE = Decimal("10000")
    _PRICE_Q = Decimal("0.0001")
    _NOTIONAL_Q = Decimal("0.01")

    def __init__(self, whale_dollar_threshold: Union[Decimal, float, int, str] = Decimal("50000.00")) -> None:
        self.whale_dollar_threshold = Decimal(str(whale_dollar_threshold))

    @staticmethod
    def encode_itch50_add_order(
        symbol: str,
        order_ref: int,
        shares: int,
        price_usd: Union[Decimal, float, int, str],
        side: str = "B",
        timestamp_ns: int = 34_200_000_000_000,
    ) -> bytes:
        hdr = struct.pack(">HH", 1, 2) + int(timestamp_ns).to_bytes(6, "big")
        sym_b = symbol.encode("ascii")[:8].ljust(8, b" ")
        side_b = (side or "B")[0].encode("ascii")
        px_dec = price_usd if isinstance(price_usd, Decimal) else Decimal(str(price_usd))
        px_int = int((px_dec * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        msg = b"A" + hdr + struct.pack(">Q", int(order_ref)) + side_b + struct.pack(">I", int(shares)) + sym_b + struct.pack(">I", px_int)
        return struct.pack(">H", len(msg)) + msg

    def parse_itch50_stream(self, raw_bytes: bytes) -> List[ITCHAddOrderEvent]:
        # [AI_SLOT_START: PARSE_NASDAQ_ITCH50_BINARY_STREAM]
        # IMPLEMENTATION BLUEPRINT:
        # 1. Walk length-prefixed (`>H`) frames in `raw_bytes`.
        # 2. For Add Order (`msg[0:1] == b"A"`, length 36 bytes), unpack 6-byte `timestamp_ns`, `>Q` `order_ref`, 1-byte `side`, `>I` `shares`, 8-byte ASCII `symbol`, and `>I` `Decimal(price_raw) / Decimal(10000)`.
        events: List[ITCHAddOrderEvent] = []
        offset = 0
        n = len(raw_bytes or b"")
        while offset + 2 <= n:
            (msg_len,) = struct.unpack(">H", raw_bytes[offset : offset + 2])
            offset += 2
            if msg_len <= 0 or offset + msg_len > n:
                break
            msg = raw_bytes[offset : offset + msg_len]
            offset += msg_len
            if msg[:1] == b"A" and len(msg) >= 36:
                ts_ns = int.from_bytes(msg[5:11], "big")
                (order_ref,) = struct.unpack(">Q", msg[11:19])
                side = msg[19:20].decode("ascii", errors="replace")
                (shares,) = struct.unpack(">I", msg[20:24])
                symbol = msg[24:32].decode("ascii", errors="replace").strip()
                (px_raw,) = struct.unpack(">I", msg[32:36])
                price = (Decimal(px_raw) / self._PRICE_SCALE).quantize(self._PRICE_Q, rounding=ROUND_HALF_UP)
                notional = (Decimal(shares) * price).quantize(self._NOTIONAL_Q, rounding=ROUND_HALF_UP)
                events.append(
                    ITCHAddOrderEvent(
                        symbol=symbol,
                        order_ref=order_ref,
                        side=side,
                        shares=shares,
                        price=price,
                        notional_usd=notional,
                        timestamp_ns=ts_ns,
                        is_whale_order=(notional >= self.whale_dollar_threshold),
                    )
                )
        return events
        # [AI_SLOT_END: PARSE_NASDAQ_ITCH50_BINARY_STREAM]

    @staticmethod
    def align_pit_filing(
        symbol: str,
        cik: str,
        period_end_epoch: int,
        sec_dissemination_epoch: int,
        metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        if int(sec_dissemination_epoch) < int(period_end_epoch):
            raise ValueError("Lookahead violation: dissemination timestamp cannot precede period_end_epoch")
        return {
            "symbol": symbol.upper(),
            "cik": str(cik).zfill(10),
            "event_timestamp": int(period_end_epoch),
            "knowledge_timestamp": int(sec_dissemination_epoch),
            "publication_lag_seconds": int(sec_dissemination_epoch) - int(period_end_epoch),
            "lookahead_safe": True,
            "metrics": dict(metrics),
        }

