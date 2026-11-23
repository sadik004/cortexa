"""Offline Audio WAV/PCM Spectral Normalizer & Acoustic Digit Decoder (TAB 102)."""
from __future__ import annotations

from dataclasses import dataclass
import array
import math
import struct
from typing import List, Sequence


@dataclass(frozen=True)
class AudioSegmentFeatures:
    start_frame: int
    end_frame: int
    rms_energy: float
    zero_crossing_rate: float
    decoded_token: str


class OfflineAudioChallengeDecoder:
    """Parses 16-bit PCM WAV buffers, strips background noise via RMS energy gating, and decodes acoustic digit bursts."""

    DIGIT_CODEBOOK = (
        ("0", 0.08),
        ("1", 0.12),
        ("2", 0.16),
        ("3", 0.20),
        ("4", 0.24),
        ("5", 0.28),
        ("6", 0.32),
        ("7", 0.36),
        ("8", 0.40),
        ("9", 0.45),
    )

    @staticmethod
    def build_test_wav_bytes(
        burst_frequencies_hz: Sequence[float],
        sample_rate: int = 8000,
        burst_ms: int = 120,
        silence_ms: int = 60,
    ) -> bytes:
        samples: List[int] = []
        n_burst = int(sample_rate * (burst_ms / 1000.0))
        n_sil = int(sample_rate * (silence_ms / 1000.0))
        samples.extend([0] * n_sil)
        for freq in burst_frequencies_hz:
            for i in range(n_burst):
                val = int(14000.0 * math.sin(2.0 * math.pi * float(freq) * i / sample_rate))
                samples.append(val)
            samples.extend([0] * n_sil)

        pcm_bytes = struct.pack(f"<{len(samples)}h", *samples)
        byte_rate = sample_rate * 2
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF",
            36 + len(pcm_bytes),
            b"WAVE",
            b"fmt ",
            16,
            1,
            1,
            sample_rate,
            byte_rate,
            2,
            16,
            b"data",
            len(pcm_bytes),
        )
        return header + pcm_bytes

    @staticmethod
    def unpack_wav_pcm16(wav_bytes: bytes) -> tuple[int, Sequence[int]]:
        if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
            raise ValueError("Invalid RIFF/WAVE header")
        sample_rate = 8000
        pcm_payload = b""
        pos = 12
        while pos + 8 <= len(wav_bytes):
            chunk_id = wav_bytes[pos : pos + 4]
            chunk_size = struct.unpack("<I", wav_bytes[pos + 4 : pos + 8])[0]
            c_start = pos + 8
            c_end = min(len(wav_bytes), c_start + chunk_size)
            if chunk_id == b"fmt " and (c_end - c_start) >= 16:
                _fmt, _ch, sample_rate, _br, _ba, _bps = struct.unpack("<HHIIHH", wav_bytes[c_start : c_start + 16])
            elif chunk_id == b"data":
                pcm_payload = wav_bytes[c_start:c_end]
                break
            pos = c_start + chunk_size + (chunk_size & 1)
        if not pcm_payload and len(wav_bytes) > 44:
            pcm_payload = wav_bytes[44:]
        count = len(pcm_payload) // 2
        samples = array.array("h")
        samples.frombytes(pcm_payload[: count * 2])
        return int(sample_rate), samples

    def decode_wav(
        self, wav_bytes: bytes, frame_size: int = 160, energy_threshold: float = 1500.0
    ) -> tuple[str, List[AudioSegmentFeatures]]:
        sample_rate, samples = self.unpack_wav_pcm16(wav_bytes)
        n_frames = len(samples) // frame_size
        active_runs: List[tuple[int, int]] = []
        in_burst = False
        burst_start = 0

        frame_rms: List[float] = []
        frame_zcr: List[float] = []
        for f_idx in range(n_frames):
            start = f_idx * frame_size
            end = start + frame_size
            if frame_size <= 0 or start >= len(samples):
                frame_rms.append(0.0)
                frame_zcr.append(0.0)
                continue
            prev_s = samples[start]
            sq_sum = prev_s * prev_s
            zc_count = 0
            for i in range(start + 1, end):
                curr_s = samples[i]
                sq_sum += curr_s * curr_s
                if (prev_s < 0) != (curr_s < 0):
                    zc_count += 1
                prev_s = curr_s
            rms = math.sqrt(sq_sum / frame_size)
            zc = zc_count / float(frame_size - 1 if frame_size > 1 else 1)
            frame_rms.append(rms)
            frame_zcr.append(zc)
            if rms >= energy_threshold and not in_burst:
                in_burst = True
                burst_start = f_idx
            elif rms < energy_threshold and in_burst:
                in_burst = False
                active_runs.append((burst_start, f_idx))
        if in_burst:
            active_runs.append((burst_start, n_frames))

        segments: List[AudioSegmentFeatures] = []
        digits: List[str] = []
        scale_8k = float(sample_rate) / 8000.0
        for s_f, e_f in active_runs:
            avg_rms = sum(frame_rms[s_f:e_f]) / max(1, e_f - s_f)
            avg_zcr = sum(frame_zcr[s_f:e_f]) / max(1, e_f - s_f)
            equiv_8k_zcr = avg_zcr * scale_8k
            best_digit = min(
                self.DIGIT_CODEBOOK, key=lambda item: abs(item[1] - equiv_8k_zcr)
            )[0]
            digits.append(best_digit)
            segments.append(
                AudioSegmentFeatures(
                    start_frame=s_f,
                    end_frame=e_f,
                    rms_energy=round(avg_rms, 2),
                    zero_crossing_rate=round(avg_zcr, 4),
                    decoded_token=best_digit,
                )
            )
        return "".join(digits), segments
