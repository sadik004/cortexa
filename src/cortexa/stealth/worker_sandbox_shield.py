# File: E:\Cortexa\src\cortexa\stealth\worker_sandbox_shield.py
from __future__ import annotations

import json

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js
from cortexa.stealth.coherent_profiles import CoherentDeviceProfile


class WorkerUniversalShield:
    """Propagates Navigator and OffscreenCanvas WebGL stealth patches into Worker and SharedWorker threads."""

    @staticmethod
    def build_init_script(profile: CoherentDeviceProfile) -> str:
        profile.validate_coherence()

        platform_json = json.dumps(profile.platform)
        ua_json = json.dumps(profile.user_agent)
        languages_list = list(profile.languages)
        languages_json = json.dumps(languages_list)
        hw_concurrency = int(profile.hardware_concurrency)
        device_mem = int(profile.device_memory)
        webgl_vendor_json = json.dumps(profile.webgl_vendor)
        webgl_renderer_json = json.dumps(profile.webgl_renderer)
        cloak_prelude = get_native_cloak_prelude_js()

        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.worker.sandbox');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const workerPrelude = `
    (() => {{
        'use strict';
        const navProto = Object.getPrototypeOf(self.navigator);

        function defineNavGetter(prop, val) {{
            try {{ delete self.navigator[prop]; }} catch (e) {{}}
            try {{
                Object.defineProperty(navProto, prop, {{
                    get: () => val,
                    set: undefined,
                    enumerable: true,
                    configurable: true
                }});
            }} catch (e) {{}}
        }}

        defineNavGetter('webdriver', false);
        defineNavGetter('platform', {platform_json});
        defineNavGetter('userAgent', {ua_json});
        defineNavGetter('hardwareConcurrency', {hw_concurrency});
        defineNavGetter('deviceMemory', {device_mem});
        defineNavGetter('languages', Object.freeze({languages_json}));

        const UNMASKED_VENDOR_WEBGL = 37445;
        const UNMASKED_RENDERER_WEBGL = 37446;
        const vVendor = {webgl_vendor_json};
        const vRenderer = {webgl_renderer_json};

        function patchContext(proto) {{
            if (!proto || typeof proto.getParameter !== 'function') return;
            const orig = proto.getParameter;
            proto.getParameter = function(param) {{
                if (param === UNMASKED_VENDOR_WEBGL) return vVendor;
                if (param === UNMASKED_RENDERER_WEBGL) return vRenderer;
                return orig.apply(this, arguments);
            }};
        }}

        if (typeof WebGLRenderingContext !== 'undefined') patchContext(WebGLRenderingContext.prototype);
        if (typeof WebGL2RenderingContext !== 'undefined') patchContext(WebGL2RenderingContext.prototype);
    }})();
    `;

    function buildWrappedUrl(scriptURL, options) {{
        const isModule = options && options.type === "module";
        const absUrl = new URL(scriptURL, window.location.href).href;
        let loaderCode = "";
        if (isModule) {{
            loaderCode = workerPrelude + '\\nimport ' + JSON.stringify(absUrl) + ';';
        }} else {{
            loaderCode = workerPrelude + '\\nimportScripts(' + JSON.stringify(absUrl) + ');';
        }}
        const blob = new Blob([loaderCode], {{ type: 'application/javascript' }});
        return URL.createObjectURL(blob);
    }}

    const OrigWorker = window.Worker;
    const OrigSharedWorker = window.SharedWorker;

    const PatchedWorker = _cortexaCloakCtor(OrigWorker, {{
        construct(Target, args, newTarget) {{
            const [scriptURL, options] = args || [];
            try {{
                const wrappedUrl = buildWrappedUrl(scriptURL, options);
                return Reflect.construct(Target, [wrappedUrl, options], newTarget);
            }} catch (e) {{
                return Reflect.construct(Target, args, newTarget);
            }}
        }}
    }}, "function Worker() {{ [native code] }}");
    window.Worker = PatchedWorker;

    if (typeof OrigSharedWorker !== 'undefined') {{
        const PatchedSharedWorker = _cortexaCloakCtor(OrigSharedWorker, {{
            construct(Target, args, newTarget) {{
                const [scriptURL, options] = args || [];
                try {{
                    const wrappedUrl = buildWrappedUrl(scriptURL, options);
                    return Reflect.construct(Target, [wrappedUrl, options], newTarget);
                }} catch (e) {{
                    return Reflect.construct(Target, args, newTarget);
                }}
            }}
        }}, "function SharedWorker() {{ [native code] }}");
        window.SharedWorker = PatchedSharedWorker;
    }}
}})();"""
        return js_script

