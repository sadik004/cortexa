# File: E:\Cortexa\src\cortexa\stealth\coherent_profiles.py
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from typing import Any, Dict, List, Tuple

from cortexa.contracts.exceptions import ConfigurationError


@dataclass(frozen=True)
class CoherentDeviceProfile:
    profile_id: str
    os_family: str                      # "Windows" | "macOS" | "Linux"
    user_agent: str
    platform: str                       # "Win32" | "MacIntel" | "Linux x86_64"
    sec_ch_ua: str
    sec_ch_ua_platform: str
    vendor: str
    hardware_concurrency: int
    device_memory: int
    max_touch_points: int
    webgl_vendor: str
    webgl_renderer: str
    screen_width: int
    screen_height: int
    device_pixel_ratio: float
    ja3_impersonate: str
    http2_settings_fingerprint: str
    font_subpixel_engine: str           # "DirectWrite" | "CoreText" | "FreeType"
    languages: Tuple[str, ...] = ("en-US", "en")

    def validate_coherence(self) -> bool:
        if self.os_family == "Windows":
            if self.platform != "Win32" or "Windows NT" not in self.user_agent:
                raise ConfigurationError(
                    f"Windows coherence failure: platform={self.platform}, UA={self.user_agent}"
                )
            if "Apple M" in self.webgl_renderer or self.font_subpixel_engine != "DirectWrite":
                raise ConfigurationError(
                    f"Windows coherence failure: GPU={self.webgl_renderer}, font={self.font_subpixel_engine}"
                )
        elif self.os_family == "macOS":
            if self.platform != "MacIntel" or "Macintosh" not in self.user_agent:
                raise ConfigurationError(
                    f"macOS coherence failure: platform={self.platform}, UA={self.user_agent}"
                )
            if "Direct3D" in self.webgl_renderer or self.font_subpixel_engine != "CoreText":
                raise ConfigurationError(
                    f"macOS coherence failure: GPU={self.webgl_renderer}, font={self.font_subpixel_engine}"
                )
        elif self.os_family == "Linux":
            if not self.platform.startswith("Linux") or self.font_subpixel_engine != "FreeType":
                raise ConfigurationError(
                    f"Linux coherence failure: platform={self.platform}, font={self.font_subpixel_engine}"
                )
            if "Direct3D" in self.webgl_renderer or "Apple M" in self.webgl_renderer:
                raise ConfigurationError(
                    f"Linux coherence failure: GPU={self.webgl_renderer}"
                )
        else:
            raise ConfigurationError(f"Unsupported os_family: {self.os_family}")

        if self.hardware_concurrency not in (4, 8, 12, 16, 24, 32):
            raise ConfigurationError(
                f"Invalid hardware_concurrency: {self.hardware_concurrency}"
            )
        if self.device_memory not in (2, 4, 8):
            raise ConfigurationError(
                f"Invalid device_memory: {self.device_memory}"
            )

        return True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class CoherentProfileLoader:
    """Registry and deterministic selector for hardware-coherent device profiles."""

    PROFILES: Dict[str, CoherentDeviceProfile] = {
        "WIN11_CHROME124_NVIDIA": CoherentDeviceProfile(
            profile_id="WIN11_CHROME124_NVIDIA",
            os_family="Windows",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            platform="Win32",
            sec_ch_ua='"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
            sec_ch_ua_platform='"Windows"',
            vendor="Google Inc.",
            hardware_concurrency=16,
            device_memory=8,
            max_touch_points=0,
            webgl_vendor="Google Inc. (NVIDIA)",
            webgl_renderer="ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            screen_width=1920,
            screen_height=1080,
            device_pixel_ratio=1.0,
            ja3_impersonate="chrome124",
            http2_settings_fingerprint="1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p",
            font_subpixel_engine="DirectWrite",
        ),
        "MACOS_SONOMA_SAFARI17_M3": CoherentDeviceProfile(
            profile_id="MACOS_SONOMA_SAFARI17_M3",
            os_family="macOS",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
            platform="MacIntel",
            sec_ch_ua="",
            sec_ch_ua_platform="",
            vendor="Apple Computer, Inc.",
            hardware_concurrency=8,
            device_memory=8,
            max_touch_points=0,
            webgl_vendor="Apple Inc.",
            webgl_renderer="Apple GPU",
            screen_width=1512,
            screen_height=982,
            device_pixel_ratio=2.0,
            ja3_impersonate="safari17_0",
            http2_settings_fingerprint="2:0;4:4194304;3:100|10485760|0|m,s,p,a",
            font_subpixel_engine="CoreText",
        ),
        "WIN11_EDGE124_INTEL": CoherentDeviceProfile(
            profile_id="WIN11_EDGE124_INTEL",
            os_family="Windows",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
            platform="Win32",
            sec_ch_ua='"Chromium";v="124", "Microsoft Edge";v="124", "Not-A.Brand";v="99"',
            sec_ch_ua_platform='"Windows"',
            vendor="Google Inc.",
            hardware_concurrency=8,
            device_memory=8,
            max_touch_points=0,
            webgl_vendor="Google Inc. (Intel)",
            webgl_renderer="ANGLE (Intel, Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)",
            screen_width=1920,
            screen_height=1080,
            device_pixel_ratio=1.25,
            ja3_impersonate="edge101",
            http2_settings_fingerprint="1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p",
            font_subpixel_engine="DirectWrite",
        ),
    }

    @classmethod
    def select_deterministic(cls, session_seed: str) -> CoherentDeviceProfile:
        keys = sorted(cls.PROFILES.keys())
        idx = int(hashlib.sha256(session_seed.encode("utf-8")).hexdigest(), 16) % len(keys)
        profile = cls.PROFILES[keys[idx]]
        profile.validate_coherence()
        return profile

    @classmethod
    def get_profile(cls, profile_id: str) -> CoherentDeviceProfile:
        if profile_id not in cls.PROFILES:
            raise ConfigurationError(f"Unknown profile_id: {profile_id}")
        profile = cls.PROFILES[profile_id]
        profile.validate_coherence()
        return profile

