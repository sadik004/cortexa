# File: E:\Cortexa\src\cortexa\stealth\navigator_mask.py
from __future__ import annotations

import json
import re
from typing import Any

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js
from cortexa.stealth.coherent_profiles import CoherentDeviceProfile


class NavigatorPropertyMask:
    """Generates prototype-level Navigator and UserAgentData stealth init-scripts."""

    @staticmethod
    def build_init_script(profile: CoherentDeviceProfile) -> str:
        profile.validate_coherence()

        platform_json = json.dumps(profile.platform)
        vendor_json = json.dumps(profile.vendor)
        languages_list = list(profile.languages)
        languages_json = json.dumps(languages_list)
        primary_language_json = json.dumps(languages_list[0] if languages_list else "en-US")
        hw_concurrency = int(profile.hardware_concurrency)
        device_mem = int(profile.device_memory)
        max_touch = int(profile.max_touch_points)
        os_family_json = json.dumps(profile.os_family)
        ua_json = json.dumps(profile.user_agent)
        sec_ch_ua_platform_json = json.dumps(profile.sec_ch_ua_platform.strip('"'))
        arch = "arm" if (
            profile.os_family.lower() == "macos"
            or "apple" in profile.webgl_renderer.lower()
            or "arm" in profile.platform.lower()
        ) else "x86"
        arch_json = json.dumps(arch)
        plat_ver = "14.4.0" if profile.os_family.lower() == "macos" else ("6.5.0" if profile.os_family.lower() == "linux" else "15.0.0")
        plat_ver_json = json.dumps(plat_ver)
        m_ver = re.search(r"(?:Chrome|Edg|Version)/([0-9]+(?:\.[0-9]+)*)", profile.user_agent)
        ua_full_ver_json = json.dumps(m_ver.group(1) if m_ver else "124.0.0.0")
        cloak_prelude = get_native_cloak_prelude_js()

        js_script = f"""(() => {{
    'use strict';
{cloak_prelude}
    const proto = Object.getPrototypeOf(navigator);

    function defineProtoGetter(prop, valueFn) {{
        try {{
            delete navigator[prop];
        }} catch (e) {{}}

        const origDesc = Object.getOwnPropertyDescriptor(proto, prop);
        const origGet = origDesc && origDesc.get;
        const getter = _cortexaCloak(origGet, function() {{
            return valueFn();
        }}, "function get " + prop + "() {{ [native code] }}");

        try {{
            Object.defineProperty(proto, prop, {{
                get: getter,
                set: undefined,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{}}
    }}

    // 1. Prototype overrides (zero own-property leaks)
    defineProtoGetter('webdriver', () => false);
    defineProtoGetter('platform', () => {platform_json});
    defineProtoGetter('vendor', () => {vendor_json});
    defineProtoGetter('language', () => {primary_language_json});
    defineProtoGetter('languages', () => Object.freeze({languages_json}));
    defineProtoGetter('hardwareConcurrency', () => {hw_concurrency});
    defineProtoGetter('deviceMemory', () => {device_mem});
    defineProtoGetter('maxTouchPoints', () => {max_touch});

    // 2. Client Hints / UserAgentData Patch
    if (navigator.userAgentData) {{
        const originalGetHighEntropyValues = navigator.userAgentData.getHighEntropyValues;
        const patchedGetHighEntropyValues = _cortexaCloak(originalGetHighEntropyValues, function(hints) {{
            return new Promise((resolve) => {{
                const result = {{
                    brands: navigator.userAgentData.brands,
                    mobile: navigator.userAgentData.mobile,
                    platform: {sec_ch_ua_platform_json}
                }};
                if (Array.isArray(hints)) {{
                    if (hints.includes('architecture')) result.architecture = {arch_json};
                    if (hints.includes('bitness')) result.bitness = "64";
                    if (hints.includes('model')) result.model = "";
                    if (hints.includes('platformVersion')) result.platformVersion = {plat_ver_json};
                    if (hints.includes('uaFullVersion')) result.uaFullVersion = {ua_full_ver_json};
                    if (hints.includes('fullVersionList')) result.fullVersionList = navigator.userAgentData.brands;
                }}
                resolve(result);
            }});
        }}, "function getHighEntropyValues() {{ [native code] }}");

        try {{
            const uadProto = Object.getPrototypeOf(navigator.userAgentData);
            delete navigator.userAgentData.getHighEntropyValues;
            Object.defineProperty(uadProto, 'getHighEntropyValues', {{
                value: patchedGetHighEntropyValues,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            navigator.userAgentData.getHighEntropyValues = patchedGetHighEntropyValues;
        }}
    }}
}})();"""
        return js_script

