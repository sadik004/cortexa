from __future__ import annotations





from dataclasses import dataclass, field

import hashlib

import json

import os

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js





class CoherentPersona(BaseModel):

    os_name: Literal["Windows", "macOS", "Linux"]

    user_agent: str

    hardware_concurrency: int

    webgl_vendor: str

    webgl_renderer: str

    audio_sample_rate: int

    screen_width: int

    screen_height: int





class HardwareCoherentPersonaGenerator:

    """Enforces cross-layer hardware coherence across OS, WebGL GPU renderer, CPU core parity, and audio sample rate."""





    def __init__(self) -> None:

        self._ready = True





    _PERSONA_CATALOG = (
        {
            "os_name": "Windows",
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
            "hardware_concurrency": 8,
            "webgl_vendor": "Google Inc. (NVIDIA)",
            "webgl_renderer": "ANGLE (NVIDIA, NVIDIA GeForce RTX 3080 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            "audio_sample_rate": 48000,
            "screen_width": 1920,
            "screen_height": 1080,
        },
        {
            "os_name": "macOS",
            "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
            "hardware_concurrency": 8,
            "webgl_vendor": "Apple Inc.",
            "webgl_renderer": "Apple GPU",
            "audio_sample_rate": 48000,
            "screen_width": 1512,
            "screen_height": 982,
        },
        {
            "os_name": "Linux",
            "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
            "hardware_concurrency": 12,
            "webgl_vendor": "Google Inc. (Intel)",
            "webgl_renderer": "ANGLE (Intel, Mesa Intel(R) UHD Graphics 770 (ADL-S GT1), OpenGL 4.6)",
            "audio_sample_rate": 44100,
            "screen_width": 2560,
            "screen_height": 1440,
        },
    )

    def generate_persona(self, seed: Optional[str] = None) -> CoherentPersona:
        """Generates a mathematically coherent hardware persona deterministically or randomly."""
        seed_val = str(seed) if seed is not None else os.urandom(16).hex()
        idx = int(hashlib.sha256(seed_val.encode("utf-8")).hexdigest(), 16) % len(self._PERSONA_CATALOG)
        return CoherentPersona(**self._PERSONA_CATALOG[idx])

    def validate_coherence(self, persona: CoherentPersona) -> bool:

        # [AI_SLOT_START: VALIDATE_CROSS_LAYER_PERSONA_COHERENCE]

        if persona.hardware_concurrency < 2 or (persona.hardware_concurrency % 2 != 0):

            return False

        if persona.screen_width <= 0 or persona.screen_height <= 0:

            return False

        if persona.audio_sample_rate not in (44100, 48000):

            return False

        ua_low = (persona.user_agent or "").lower()
        if persona.os_name == "Windows":
            if "windows nt" not in ua_low or any(bad in ua_low for bad in ("iphone", "ipad", "android", "macintosh", "mac os x", "linux")):
                return False
        elif persona.os_name == "macOS":
            if ("macintosh" not in ua_low and "mac os x" not in ua_low) or any(bad in ua_low for bad in ("windows", "iphone", "android", "linux")):
                return False
        elif persona.os_name == "Linux":
            if ("linux" not in ua_low and "x11" not in ua_low) or any(bad in ua_low for bad in ("windows", "iphone", "ipad", "macintosh", "mac os x")):
                return False





        renderer_up = persona.webgl_renderer.upper()

        vendor_up = persona.webgl_vendor.upper()

        if persona.os_name == "Windows":

            if "APPLE" in renderer_up or "APPLE" in vendor_up:

                return False

            if not any(tok in renderer_up for tok in ("ANGLE", "DIRECT3D", "NVIDIA", "AMD", "INTEL")):

                return False

        elif persona.os_name == "macOS":

            if "DIRECT3D" in renderer_up:

                return False

        elif persona.os_name == "Linux":

            if "APPLE" in renderer_up or "APPLE" in vendor_up or "DIRECT3D" in renderer_up:

                return False

            if not any(tok in renderer_up for tok in ("MESA", "INTEL", "AMD", "NVIDIA", "GALLIUM", "VULKAN", "OPENGL")):

                return False

        return True

        # [AI_SLOT_END: VALIDATE_CROSS_LAYER_PERSONA_COHERENCE]

class VirtualHardwareSynthesizer:

    """Synthesizes authentic Realtek High Definition Audio & Webcam MediaDeviceInfo descriptors to defeat empty headless enumerateDevices leaks."""





    @staticmethod

    def generate_media_devices_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js().replace("\n", " ")

        return (

            "(() => { "

            f"{cloak_prelude} "

            "const devices = ["

            "{ deviceId: 'a8f3c7e2b1d9', kind: 'audioinput', label: 'Microphone (Realtek(R) Audio)', groupId: 'grp1' },"

            "{ deviceId: 'c3d4e5f6a7b8', kind: 'audiooutput', label: 'Speakers (Realtek(R) Audio)', groupId: 'grp1' },"

            "{ deviceId: 'b5c6d7e8f9a0', kind: 'videoinput', label: 'Integrated Webcam (04f2:b6d9)', groupId: 'grp2' }"

            "]; "

            "const origEnum = (typeof MediaDevices !== 'undefined' && MediaDevices.prototype && MediaDevices.prototype.enumerateDevices) "

            "|| (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices); "

            "const wrappedEnum = _cortexaCloak(origEnum, async () => devices, 'function enumerateDevices() { [native code] }'); "

            "if (typeof MediaDevices !== 'undefined' && MediaDevices.prototype) { MediaDevices.prototype.enumerateDevices = wrappedEnum; } "

            "else if (navigator.mediaDevices) { navigator.mediaDevices.enumerateDevices = wrappedEnum; } "

            "})();"

        )


from enum import Enum
import logging
import os
import random
import time
from cortexa.stealth.coherent_profiles import (
    CoherentDeviceProfile as _BaseCoherentDeviceProfile,
    CoherentProfileLoader as _BaseCoherentProfileLoader,
)


class CoherentDeviceProfile(_BaseCoherentDeviceProfile):
    """Canonical coherent hardware profile with stealth init-script emitter."""

    def generate_injection_script(self) -> str:
        from cortexa.stealth.navigator_mask import NavigatorPropertyMask
        from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer
        from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield

        return "\n".join(
            [
                V8BytecodeAndStackShield.build_init_script(),
                NavigatorPropertyMask.build_init_script(self),
                WebGLVendorRendererSpoofer.build_init_script(self),
            ]
        )


class CoherentProfileLoader(_BaseCoherentProfileLoader):
    """Loads validated hardware-coherent profiles with JS emitter support."""

    @classmethod
    def load_profile(cls, profile_id: str = "WIN11_CHROME124_NVIDIA") -> CoherentDeviceProfile:
        base = cls.get_profile(profile_id)
        return CoherentDeviceProfile(**base.to_dict())

logger = logging.getLogger("cortexa.stealth.hardware_coherent_persona")

class Veil_VirtualHardwareSynthesizer:

    @staticmethod

    def get_injection_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const shieldSym = Symbol.for('cortexa.virtual.hw.synth');

            if (globalThis[shieldSym]) return;

            Object.defineProperty(globalThis, shieldSym, {{ value: true, configurable: false, enumerable: false }});

{cloak_prelude}

            const authenticDevices = [

                {{

                    deviceId: "a8f3c7e2b1d9482716305a9c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e",

                    kind: "audioinput",

                    label: "Microphone (Realtek(R) Audio)",

                    groupId: "e1f2a3b4c5d6e7f8a9b0c1d2ea8f3c7e2b1d9482716305a9c3d4e5f6a7b8c9d0"

                }},

                {{

                    deviceId: "c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2ea8f3c7e2b1d9482716305a9",

                    kind: "audiooutput",

                    label: "Speakers (Realtek(R) Audio)",

                    groupId: "e1f2a3b4c5d6e7f8a9b0c1d2ea8f3c7e2b1d9482716305a9c3d4e5f6a7b8c9d0"

                }},

                {{

                    deviceId: "b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6",

                    kind: "audiooutput",

                    label: "Realtek Digital Output (Realtek(R) Audio)",

                    groupId: "e1f2a3b4c5d6e7f8a9b0c1d2ea8f3c7e2b1d9482716305a9c3d4e5f6a7b8c9d0"

                }}

            ];

            const origEnumerateDevices = (typeof MediaDevices !== 'undefined' && MediaDevices.prototype && MediaDevices.prototype.enumerateDevices)

                || (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices);

            const wrappedEnum = _cortexaCloak(origEnumerateDevices, async function() {{

                try {{

                    if (typeof origEnumerateDevices === 'function') {{

                        const realDevices = await origEnumerateDevices.apply(this);

                        if (realDevices && realDevices.length > 0) {{

                            return realDevices;

                        }}

                    }}

                }} catch(e) {{}}

                return authenticDevices;

            }}, "function enumerateDevices() {{ [native code] }}");

            if (typeof MediaDevices !== 'undefined' && MediaDevices.prototype) {{

                MediaDevices.prototype.enumerateDevices = wrappedEnum;

            }} else if (navigator.mediaDevices) {{

                navigator.mediaDevices.enumerateDevices = wrappedEnum;

            }}

        }})();

        """

class OSPlatform(str, Enum):

    WINDOWS = "windows"

    MACOS = "macos"

    LINUX = "linux"

@dataclass

class WebGLMetadata:

    vendor: str = "Google Inc. (NVIDIA)"

    renderer: str = "ANGLE (NVIDIA, NVIDIA GeForce RTX 3080 Direct3D11 vs_5_0 ps_5_0, D3D11)"

@dataclass

class FingerprintProfile:

    platform: OSPlatform = OSPlatform.WINDOWS

    locale: str = "en-US"

    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

    hardware_concurrency: int = 12

    device_memory: int = 16

    webgl: WebGLMetadata = field(default_factory=WebGLMetadata)

    seed: int = 1337

class FingerprintGenerator:

    def __init__(self, seed: Optional[int] = None) -> None:

        self.seed = seed if seed is not None else 1337

        self._rng = random.Random(self.seed)

    def generate(self, platform: OSPlatform = OSPlatform.WINDOWS, locale: str = "en-US") -> FingerprintProfile:

        cores = self._rng.choice([8, 12, 16])

        mem = self._rng.choice([8, 16, 32])

        if platform == OSPlatform.MACOS:

            webgl = WebGLMetadata(

                vendor="Apple Inc.",

                renderer="ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)",

            )

            ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

        else:

            webgl = WebGLMetadata()

            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

        return FingerprintProfile(

            platform=platform,

            locale=locale,

            user_agent=ua,

            hardware_concurrency=cores,

            device_memory=mem,

            webgl=webgl,

            seed=self.seed,

        )

    def generate_evasion_script(self, profile: FingerprintProfile) -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        locale_json = json.dumps(profile.locale)

        vendor_json = json.dumps(profile.webgl.vendor)

        renderer_json = json.dumps(profile.webgl.renderer)

        return f"""

        (function() {{

{cloak_prelude}

            const navProto = Object.getPrototypeOf(navigator);

            const defineNav = (prop, val) => {{

                try {{ delete navigator[prop]; }} catch (_e) {{}}

                const origDesc = Object.getOwnPropertyDescriptor(navProto, prop);

                Object.defineProperty(navProto, prop, {{

                    get: _cortexaCloak(origDesc && origDesc.get, () => val, `function get ${{prop}}() {{ [native code] }}`),

                    enumerable: true,

                    configurable: true

                }});

            }};

            defineNav('webdriver', false);

            defineNav('language', {locale_json});

            defineNav('hardwareConcurrency', {profile.hardware_concurrency});

            defineNav('deviceMemory', {profile.device_memory});

            const UNMASKED_VENDOR_WEBGL = 0x9245;

            const UNMASKED_RENDERER_WEBGL = 0x9246;

            if (typeof WebGLRenderingContext !== 'undefined') {{

                const orig = WebGLRenderingContext.prototype.getParameter;

                const wrappedGetParam = _cortexaCloak(orig, function(p) {{

                    if (p === UNMASKED_VENDOR_WEBGL) return {vendor_json};

                    if (p === UNMASKED_RENDERER_WEBGL) return {renderer_json};

                    return orig.apply(this, arguments);

                }}, "function getParameter() {{ [native code] }}");

                WebGLRenderingContext.prototype.getParameter = wrappedGetParam;

                if (typeof WebGL2RenderingContext !== 'undefined') {{

                    WebGL2RenderingContext.prototype.getParameter = wrappedGetParam;

                }}

            }}

        }})();

        """
