from __future__ import annotations


from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js




FORBIDDEN_RENDERER_TOKENS = ("swiftshader", "llvmpipe", "virtualbox", "vmware", "mesa offscreen")




@dataclass(frozen=True)
class BehavioralDNA:
    base_wpm: float
    keystroke_weibull_shape: float
    mouse_fitts_a: float
    mouse_fitts_b: float
    hesitation_ms: float
    scroll_friction: float




@dataclass(frozen=True)
class MediaDeviceSpec:
    device_id: str
    kind: str
    label: str
    group_id: str




@dataclass(frozen=True)
class CoherentPersonaProfile:
    profile_id: str
    os_platform: str
    user_agent: str
    webgl_vendor: str
    webgl_renderer: str
    viewport_width: int
    viewport_height: int
    device_pixel_ratio: float
    timezone_id: str
    locale: str
    dna: BehavioralDNA
    media_devices: List[MediaDeviceSpec] = field(default_factory=list)


    def validate_coherence(self) -> None:
        low_renderer = self.webgl_renderer.lower()
        for bad in FORBIDDEN_RENDERER_TOKENS:
            if bad in low_renderer:
                raise ValueError(f"Forbidden virtual/headless GPU token in renderer: {bad}")
        if self.os_platform == "Win32":
            if "apple" in low_renderer or "metal" in low_renderer:
                raise ValueError("Contradiction: Win32 platform paired with Apple/Metal renderer")
            if "direct3d" not in low_renderer and "d3d11" not in low_renderer and "nvidia" not in low_renderer:
                raise ValueError("Win32 profile requires Direct3D/D3D11/NVIDIA ANGLE renderer")
        elif self.os_platform == "MacIntel":
            if "direct3d" in low_renderer or "d3d11" in low_renderer:
                raise ValueError("Contradiction: MacIntel platform paired with Direct3D/D3D11 renderer")
            if "apple" not in low_renderer:
                raise ValueError("MacIntel profile requires Apple silicon/Metal renderer")
        else:
            raise ValueError(f"Unsupported os_platform for coherent persona: {self.os_platform}")




class PersonaContinuityMatrix:
    """Deterministic hardware coherence, media-device synthesis, and behavioral DNA vault."""


    def __init__(self, storage_dir: str | Path = "/tmp/cortexa_personas") -> None:
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)


    @staticmethod
    def _sha_hex(seed_str: str) -> str:
        return hashlib.sha256(seed_str.encode("utf-8")).hexdigest()


    def synthesize_dna(self, profile_id: str) -> BehavioralDNA:
        digest = hashlib.sha256(f"dna:{profile_id}".encode("utf-8")).digest()
        wpm = round(58.0 + (digest[0] / 255.0) * 38.0, 2)
        shape = round(1.85 + (digest[1] / 255.0) * 0.55, 3)
        fitts_a = round(0.045 + (digest[2] / 255.0) * 0.035, 4)
        fitts_b = round(0.110 + (digest[3] / 255.0) * 0.045, 4)
        hesitation = round(65.0 + (digest[4] / 255.0) * 95.0, 2)
        friction = round(0.88 + (digest[5] / 255.0) * 0.07, 4)
        return BehavioralDNA(
            base_wpm=wpm,
            keystroke_weibull_shape=shape,
            mouse_fitts_a=fitts_a,
            mouse_fitts_b=fitts_b,
            hesitation_ms=hesitation,
            scroll_friction=friction,
        )


    def synthesize_media_devices(self, profile_id: str, os_platform: str) -> List[MediaDeviceSpec]:
        audio_group = self._sha_hex(f"{profile_id}:audio_group")
        video_group = self._sha_hex(f"{profile_id}:video_group")
        if os_platform == "MacIntel":
            mic_label = "MacBook Pro Microphone (Built-in)"
            spk_label = "MacBook Pro Speakers (Built-in)"
            cam_label = "FaceTime HD Camera (Built-in)"
        else:
            mic_label = "Microphone (Realtek(R) Audio)"
            spk_label = "Speakers (Realtek(R) Audio)"
            cam_label = "Integrated Webcam (04f2:b6d9)"


        return [
            MediaDeviceSpec(
                device_id=self._sha_hex(f"{profile_id}:audioinput:0"),
                kind="audioinput",
                label=mic_label,
                group_id=audio_group,
            ),
            MediaDeviceSpec(
                device_id=self._sha_hex(f"{profile_id}:audiooutput:0"),
                kind="audiooutput",
                label=spk_label,
                group_id=audio_group,
            ),
            MediaDeviceSpec(
                device_id=self._sha_hex(f"{profile_id}:videoinput:0"),
                kind="videoinput",
                label=cam_label,
                group_id=video_group,
            ),
        ]


    def get_or_create_persona(
        self,
        profile_id: str,
        os_platform: str = "Win32",
        timezone_id: str = "America/New_York",
        locale: str = "en-US",
    ) -> CoherentPersonaProfile:
        file_path = self.storage_dir / f"{profile_id}.json"
        if file_path.exists():
            raw = json.loads(file_path.read_text(encoding="utf-8"))
            dna = BehavioralDNA(**raw["dna"])
            devices = [MediaDeviceSpec(**d) for d in raw["media_devices"]]
            prof = CoherentPersonaProfile(
                profile_id=raw["profile_id"],
                os_platform=raw["os_platform"],
                user_agent=raw["user_agent"],
                webgl_vendor=raw["webgl_vendor"],
                webgl_renderer=raw["webgl_renderer"],
                viewport_width=raw["viewport_width"],
                viewport_height=raw["viewport_height"],
                device_pixel_ratio=raw["device_pixel_ratio"],
                timezone_id=raw["timezone_id"],
                locale=raw["locale"],
                dna=dna,
                media_devices=devices,
            )
            prof.validate_coherence()
            return prof


        if os_platform == "MacIntel":
            ua = (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            vendor = "Google Inc. (Apple)"
            renderer = "ANGLE (Apple, ANGLE Metal Renderer: Apple M3 Pro, Unspecified Version)"
            vw, vh, dpr = 1512, 982, 2.0
        else:
            ua = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            vendor = "Google Inc. (NVIDIA)"
            renderer = "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)"
            vw, vh, dpr = 1920, 1080, 1.0


        prof = CoherentPersonaProfile(
            profile_id=profile_id,
            os_platform=os_platform,
            user_agent=ua,
            webgl_vendor=vendor,
            webgl_renderer=renderer,
            viewport_width=vw,
            viewport_height=vh,
            device_pixel_ratio=dpr,
            timezone_id=timezone_id,
            locale=locale,
            dna=self.synthesize_dna(profile_id),
            media_devices=self.synthesize_media_devices(profile_id, os_platform),
        )
        prof.validate_coherence()
        file_path.write_text(json.dumps(asdict(prof), indent=2), encoding="utf-8")
        return prof


    @staticmethod
    def build_media_devices_injection_script(profile: CoherentPersonaProfile) -> str:
        devices_payload = [
            {
                "deviceId": d.device_id,
                "kind": d.kind,
                "label": d.label,
                "groupId": d.group_id,
            }
            for d in profile.media_devices
        ]
        devices_json = json.dumps(devices_payload)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const flag = Symbol.for('cortexa.media.synth');
    if (globalThis[flag]) return;
    Object.defineProperty(globalThis, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}
    const devices = {devices_json};
    const origEnum = (typeof MediaDevices !== 'undefined' && MediaDevices.prototype && MediaDevices.prototype.enumerateDevices)
        || (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices);
    const wrappedEnum = _cortexaCloak(origEnum, async function enumerateDevices() {{
        return devices.map(d => Object.freeze({{ ...d, toJSON: () => ({{ ...d }}) }}));
    }}, "function enumerateDevices() {{ [native code] }}");
    if (typeof MediaDevices !== 'undefined' && MediaDevices.prototype) {{
        MediaDevices.prototype.enumerateDevices = wrappedEnum;
    }} else if (navigator.mediaDevices) {{
        navigator.mediaDevices.enumerateDevices = wrappedEnum;
    }}
}})();
""".strip()
