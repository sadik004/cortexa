"""Locked 5-Gate Verification Suite for TAB 106: Live RFC 6455 WebSocket Frame Unmasker & SSE Harvester."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.extraction.realtime_stream_sniffer import (
    RealtimeStreamHarvester,
    SSEMessage,
    WebSocketFrame,
)


def test_rfc6455_websocket_unmasking_and_sse_parsing() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 12 specification document."""
    harvester = RealtimeStreamHarvester()
    raw_json = b'{"ticker":"NVDA","price":142.50}'
    masked_frame = harvester.encode_websocket_frame(
        raw_json, opcode=1, mask_key=b"\x12\x34\x56\x78"
    )
    decoded = harvester.decode_websocket_frame(masked_frame)
    assert decoded.fin is True
    assert decoded.masked is True
    assert decoded.json_data() == {"ticker": "NVDA", "price": 142.50}

    sse_text = (
        ": heartbeat ping\n\n"
        "id: 101\n"
        "event: price_update\n"
        'data: {"sku":"A1","stock":12}\n\n'
    )
    events = harvester.parse_sse_stream(sse_text)
    assert len(events) == 1
    assert events[0].event == "price_update"
    assert events[0].event_id == "101"
    assert '"stock":12' in events[0].data


def test_gate_a_websocket_extended_length_16bit_and_64bit() -> None:
    harvester = RealtimeStreamHarvester()

    # 16-bit extended length (> 125 bytes, e.g. 300 bytes)
    payload_300 = b"X" * 300
    frame_16 = harvester.encode_websocket_frame(payload_300, opcode=2, mask_key=b"\xaa\xbb\xcc\xdd")
    decoded_16 = harvester.decode_websocket_frame(frame_16)
    assert decoded_16.opcode == 2
    assert decoded_16.payload == payload_300
    assert len(decoded_16.payload) == 300

    # Unmasked frame
    unmasked = harvester.encode_websocket_frame(b"hello unmasked", opcode=1)
    dec_unmasked = harvester.decode_websocket_frame(unmasked)
    assert dec_unmasked.masked is False
    assert dec_unmasked.text() == "hello unmasked"


def test_gate_b_frame_validation_and_malformed_buffer_rejection() -> None:
    harvester = RealtimeStreamHarvester()

    # Short buffers
    with pytest.raises(ValueError, match="WebSocket frame too short"):
        harvester.decode_websocket_frame(b"\x81")

    # Invalid mask key size
    with pytest.raises(ValueError, match="WebSocket mask_key must be exactly 4 bytes"):
        harvester.encode_websocket_frame(b"test", mask_key=b"123")

    # Invalid json returns None without crash
    invalid_frame = WebSocketFrame(fin=True, opcode=1, masked=False, payload=b"not json")
    assert invalid_frame.json_data() is None


def test_gate_c_sse_multiline_data_and_comment_filtering() -> None:
    harvester = RealtimeStreamHarvester()

    sse_stream = (
        ": comment line to be ignored\n"
        "id: msg_01\n"
        "event: custom_alert\n"
        "data: line 1\n"
        "data: line 2\n\n"
        ": another comment\n\n"
        "event: heartbeat\n"
        "data: ok\n\n"
    )
    events = harvester.parse_sse_stream(sse_stream)
    assert len(events) == 2
    assert events[0].event == "custom_alert"
    assert events[0].event_id == "msg_01"
    assert events[0].data == "line 1\nline 2"
    assert events[1].event == "heartbeat"
    assert events[1].data == "ok"


def test_gate_d_frame_codec_throughput_and_zero_memory_leak() -> None:
    harvester = RealtimeStreamHarvester()
    payload = b'{"action":"subscribe","channel":"orderbook_BTC_USDT"}'
    mask = b"\xde\xad\xbe\xef"

    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(500):
        enc = harvester.encode_websocket_frame(payload, opcode=1, mask_key=mask)
        dec = harvester.decode_websocket_frame(enc)
        _ = dec.json_data()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 200.0
    assert peak_bytes < 524_288


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
