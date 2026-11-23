"""Live IETF RFC 6455 WebSocket Frame Unmasker & WHATWG Server-Sent Events Harvester (TAB 106)."""
from __future__ import annotations

from dataclasses import dataclass
import json
import struct
from typing import Any, List, Optional


@dataclass(frozen=True)
class WebSocketFrame:
    fin: bool
    opcode: int
    masked: bool
    payload: bytes

    def text(self) -> str:
        return self.payload.decode("utf-8", errors="replace")

    def json_data(self) -> Optional[Any]:
        try:
            return json.loads(self.text())
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return None


@dataclass(frozen=True)
class SSEMessage:
    event: str
    data: str
    event_id: str = ""


class RealtimeStreamHarvester:
    """Decodes binary RFC 6455 WebSocket frames and WHATWG Server-Sent Events (SSE) streams into structured records."""

    @staticmethod
    def encode_websocket_frame(
        payload: bytes, opcode: int = 0x01, mask_key: Optional[bytes] = None
    ) -> bytes:
        first_byte = 0x80 | (opcode & 0x0F)
        mask_bit = 0x80 if mask_key else 0x00
        length = len(payload)
        if length <= 125:
            header = bytes([first_byte, mask_bit | length])
        elif length <= 65535:
            header = bytes([first_byte, mask_bit | 126]) + struct.pack(">H", length)
        else:
            header = bytes([first_byte, mask_bit | 127]) + struct.pack(">Q", length)

        if mask_key:
            if len(mask_key) != 4:
                raise ValueError("WebSocket mask_key must be exactly 4 bytes")
            masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
            return header + mask_key + masked
        return header + payload

    @staticmethod
    def decode_websocket_frame(raw: bytes) -> WebSocketFrame:
        if len(raw) < 2:
            raise ValueError("WebSocket frame too short")
        b0, b1 = raw[0], raw[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        offset = 2

        if length == 126:
            if len(raw) < offset + 2:
                raise ValueError("Incomplete 16-bit extended length payload")
            length = struct.unpack(">H", raw[offset : offset + 2])[0]
            offset += 2
        elif length == 127:
            if len(raw) < offset + 8:
                raise ValueError("Incomplete 64-bit extended length payload")
            length = struct.unpack(">Q", raw[offset : offset + 8])[0]
            offset += 8

        if masked:
            if len(raw) < offset + 4:
                raise ValueError("Incomplete mask key")
            mask_key = raw[offset : offset + 4]
            offset += 4
            if len(raw) < offset + length:
                raise ValueError("Truncated WebSocket frame")
            enc = raw[offset : offset + length]
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(enc))
        else:
            if len(raw) < offset + length:
                raise ValueError("Truncated WebSocket frame")
            payload = raw[offset : offset + length]

        return WebSocketFrame(fin=fin, opcode=opcode, masked=masked, payload=payload)

    @staticmethod
    def parse_sse_stream(raw_stream: str) -> List[SSEMessage]:
        messages: List[SSEMessage] = []
        blocks = (raw_stream or "").replace("\r\n", "\n").split("\n\n")
        for block in blocks:
            lines = [ln for ln in block.split("\n") if ln and not ln.startswith(":")]
            if not lines:
                continue
            ev_type = "message"
            ev_id = ""
            data_lines: List[str] = []
            for ln in lines:
                if ln.startswith("event:"):
                    ev_type = ln[6:].strip()
                elif ln.startswith("id:"):
                    ev_id = ln[3:].strip()
                elif ln.startswith("data:"):
                    raw_val = ln[5:]
                    data_lines.append(raw_val[1:] if raw_val.startswith(" ") else raw_val)
            if data_lines:
                messages.append(
                    SSEMessage(
                        event=ev_type,
                        data="\n".join(data_lines),
                        event_id=ev_id,
                    )
                )
        return messages

    @staticmethod
    def create_deadline_budget(duration_seconds: float = 4.0) -> float:
        """Returns the monotonic absolute deadline for streaming loops."""
        import time
        return time.perf_counter() + max(0.1, float(duration_seconds))

    @staticmethod
    def remaining_deadline_slice(deadline: float, max_slice: float = 0.25) -> float:
        """Calculates safe remaining timeout slice bounded by max_slice to prevent loop drift."""
        import time
        rem = deadline - time.perf_counter()
        if rem <= 0.0:
            return 0.0
        return min(float(max_slice), rem)
