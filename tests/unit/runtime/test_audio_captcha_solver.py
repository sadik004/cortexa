"""Locked 5-Gate Verification Suite for TAB 102: Offline Audio WAV/PCM Spectral Normalizer & Acoustic Digit Decoder."""
from __future__ import annotations

from pathlib import Path
import time
import tracemalloc
import pytest

from cortexa.contracts.arch_gate import ArchitectureAndAntiGamingGate
from cortexa.runtime.audio_captcha_solver import (
    AudioSegmentFeatures,
    OfflineAudioChallengeDecoder,
)


def test_offline_audio_wav_segmentation_and_digit_decoding() -> None:
    """Verbatim Section 7 Locked Pytest Verification Suite from Group 11 specification document."""
    decoder = OfflineAudioChallengeDecoder()
    wav_data = decoder.build_test_wav_bytes([320.0, 800.0, 1440.0], sample_rate=8000)
    code, segs = decoder.decode_wav(wav_data)
    assert len(segs) == 3
    assert code == "037"


def test_gate_a_wav_pcm16_unpacking_and_invariants() -> None:
    decoder = OfflineAudioChallengeDecoder()
    wav_bytes = decoder.build_test_wav_bytes([480.0], sample_rate=8000, burst_ms=100, silence_ms=50)
    sample_rate, samples = decoder.unpack_wav_pcm16(wav_bytes)

    assert sample_rate == 8000
    expected_sample_count = int(8000 * 0.05) + int(8000 * 0.10) + int(8000 * 0.05)
    assert len(samples) == expected_sample_count
    assert max(abs(s) for s in samples) > 10000


def test_gate_b_header_validation_and_silence_edge_cases() -> None:
    decoder = OfflineAudioChallengeDecoder()

    # Rejection of invalid headers
    with pytest.raises(ValueError, match="Invalid RIFF/WAVE header"):
        decoder.unpack_wav_pcm16(b"SHORT_DATA")

    with pytest.raises(ValueError, match="Invalid RIFF/WAVE header"):
        decoder.unpack_wav_pcm16(b"RIFF" + b"\x00" * 4 + b"JPEG" + b"\x00" * 32)

    # Pure silence stream produces empty digit string and zero segments
    silence_wav = decoder.build_test_wav_bytes([], sample_rate=8000, burst_ms=0, silence_ms=100)
    code, segs = decoder.decode_wav(silence_wav)
    assert code == ""
    assert segs == []


def test_gate_c_rms_energy_gating_and_zcr_boundaries() -> None:
    decoder = OfflineAudioChallengeDecoder()
    # Frequencies corresponding to codebook: 320Hz (~0.08 -> '0'), 640Hz (~0.16 -> '2'), 1120Hz (~0.28 -> '5')
    wav_data = decoder.build_test_wav_bytes([320.0, 640.0, 1120.0], sample_rate=8000)
    code, segs = decoder.decode_wav(wav_data, energy_threshold=1200.0)

    assert len(segs) == 3
    assert code == "025"
    for seg in segs:
        assert isinstance(seg, AudioSegmentFeatures)
        assert seg.rms_energy >= 1200.0
        assert 0.0 <= seg.zero_crossing_rate <= 1.0
        assert seg.start_frame < seg.end_frame


def test_gate_d_throughput_and_zero_memory_leak() -> None:
    decoder = OfflineAudioChallengeDecoder()
    wav_data = decoder.build_test_wav_bytes([320.0, 800.0], sample_rate=8000, burst_ms=80, silence_ms=40)

    tracemalloc.start()
    t0 = time.perf_counter()
    for _ in range(100):
        _ = decoder.decode_wav(wav_data)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert elapsed_ms < 250.0
    assert peak_bytes < 1_048_576


def test_gate_e_ast_anti_gaming_and_dag_verification() -> None:
    gate = ArchitectureAndAntiGamingGate(Path("src/cortexa"))
    report = gate.audit_directory(check_stubs=True)
    assert report["passed"] is True, f"AST/DAG violation: {report}"
