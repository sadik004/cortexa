# File: E:\Cortexa\src\cortexa\stealth\virtual_media_devices.py
from __future__ import annotations

import hashlib
import json
from typing import Dict, List

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js
from cortexa.stealth.coherent_profiles import CoherentDeviceProfile


class VirtualMediaDeviceSynthesizer:
    """Synthesizes deterministic audioinput, videoinput, and audiooutput devices for headless VMs."""

    @staticmethod
    def synthesize_device_descriptors(profile: CoherentDeviceProfile, seed: int) -> List[Dict[str, str]]:
        profile.validate_coherence()

        audio_group = hashlib.sha256(f"{profile.profile_id}:{seed}:grp-audio".encode()).hexdigest()
        video_group = hashlib.sha256(f"{profile.profile_id}:{seed}:grp-video".encode()).hexdigest()
        video_device_id = hashlib.sha256(f"{profile.profile_id}:{seed}:dev-cam".encode()).hexdigest()

        return [
            {
                "kind": "audioinput",
                "deviceId": "default",
                "groupId": audio_group,
                "label": "",
            },
            {
                "kind": "videoinput",
                "deviceId": video_device_id,
                "groupId": video_group,
                "label": "",
            },
            {
                "kind": "audiooutput",
                "deviceId": "default",
                "groupId": audio_group,
                "label": "",
            },
        ]

    @classmethod
    def build_init_script(cls, profile: CoherentDeviceProfile, seed: int) -> str:
        descriptors = cls.synthesize_device_descriptors(profile, seed)
        descriptors_json = json.dumps(descriptors)
        cloak_prelude = get_native_cloak_prelude_js()

        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.media.devices.active');
    if (globalThis[flag]) return;
    Object.defineProperty(globalThis, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const devicesData = {descriptors_json};

    function createMediaDeviceInfo(dev) {{
        const obj = Object.create(MediaDeviceInfo.prototype);
        Object.defineProperties(obj, {{
            deviceId: {{ value: dev.deviceId, enumerable: true }},
            kind: {{ value: dev.kind, enumerable: true }},
            label: {{ value: dev.label, enumerable: true }},
            groupId: {{ value: dev.groupId, enumerable: true }}
        }});
        return obj;
    }}

    const origEnum = (typeof MediaDevices !== 'undefined' && MediaDevices.prototype && MediaDevices.prototype.enumerateDevices)
        || (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices);
    const patchedEnumerateDevices = _cortexaCloak(origEnum, function() {{
        return Promise.resolve(devicesData.map(createMediaDeviceInfo));
    }}, "function enumerateDevices() {{ [native code] }}");

    if (typeof MediaDevices !== 'undefined' && MediaDevices.prototype) {{
        try {{
            Object.defineProperty(MediaDevices.prototype, "enumerateDevices", {{
                value: patchedEnumerateDevices,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            MediaDevices.prototype.enumerateDevices = patchedEnumerateDevices;
        }}
    }} else if (navigator.mediaDevices) {{
        try {{
            Object.defineProperty(navigator.mediaDevices, "enumerateDevices", {{
                value: patchedEnumerateDevices,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            navigator.mediaDevices.enumerateDevices = patchedEnumerateDevices;
        }}
    }}
}})();"""
        return js_script

