# File: E:\Cortexa\src\cortexa\stealth\webgl_shader_spoofer.py
from __future__ import annotations

import json

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js
from cortexa.stealth.coherent_profiles import CoherentDeviceProfile


class WebGLVendorRendererSpoofer:
    """Patches WebGL1 and WebGL2 getParameter (37445/37446) to match CoherentDeviceProfile."""

    UNMASKED_VENDOR_WEBGL: int = 37445
    UNMASKED_RENDERER_WEBGL: int = 37446

    @classmethod
    def build_init_script(cls, profile: CoherentDeviceProfile) -> str:
        profile.validate_coherence()

        vendor_json = json.dumps(profile.webgl_vendor)
        renderer_json = json.dumps(profile.webgl_renderer)
        cloak_prelude = get_native_cloak_prelude_js()

        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.webgl.spoofer');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const UNMASKED_VENDOR_WEBGL = 37445;
    const UNMASKED_RENDERER_WEBGL = 37446;

    const spoofedVendor = {vendor_json};
    const spoofedRenderer = {renderer_json};

    function patchWebGLContext(ctxProto, ctxName) {{
        if (!ctxProto || typeof ctxProto.getParameter !== 'function') return;

        const origGetParameter = ctxProto.getParameter;
        const patchedGetParameter = _cortexaCloak(origGetParameter, function(param) {{
            if (param === UNMASKED_VENDOR_WEBGL) {{
                return spoofedVendor;
            }}
            if (param === UNMASKED_RENDERER_WEBGL) {{
                return spoofedRenderer;
            }}
            return origGetParameter.apply(this, arguments);
        }}, "function getParameter() {{ [native code] }}");

        try {{
            Object.defineProperty(ctxProto, "getParameter", {{
                value: patchedGetParameter,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            ctxProto.getParameter = patchedGetParameter;
        }}
    }}

    if (typeof WebGLRenderingContext !== 'undefined') {{
        patchWebGLContext(WebGLRenderingContext.prototype, "WebGLRenderingContext");
    }}
    if (typeof WebGL2RenderingContext !== 'undefined') {{
        patchWebGLContext(WebGL2RenderingContext.prototype, "WebGL2RenderingContext");
    }}
}})();"""
        return js_script

