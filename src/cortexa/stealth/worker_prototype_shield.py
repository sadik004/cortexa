from __future__ import annotations

import json
from pydantic import BaseModel

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js





class WorkerShieldConfig(BaseModel):

    spoof_hardware_concurrency: int = 8

    spoof_device_memory: int = 8

    spoof_platform: str = "Win32"

    unmasked_vendor: str = "Google Inc. (NVIDIA)"

    unmasked_renderer: str = "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)"





class WorkerPrototypeSandboxShield:

    """Intercepts window.Worker and window.SharedWorker via Proxy/Blob shim to enforce navigator stealth inside worker threads."""





    def __init__(self, config: WorkerShieldConfig | None = None) -> None:

        self.config = config or WorkerShieldConfig()





    def generate_worker_shim_script(
        self,
        hardware_concurrency: int | None = None,
        device_memory: int | None = None,
        unmasked_vendor: str | None = None,
        unmasked_renderer: str | None = None,
    ) -> str:
        # [AI_SLOT_START: GENERATE_WORKER_PROTOTYPE_SHIM]
        cores = hardware_concurrency if hardware_concurrency is not None else self.config.spoof_hardware_concurrency
        dev_mem = device_memory if device_memory is not None else getattr(self.config, "spoof_device_memory", 8)
        plat = self.config.spoof_platform
        v_str = unmasked_vendor or getattr(self.config, "unmasked_vendor", "Google Inc. (NVIDIA)")
        r_str = unmasked_renderer or getattr(self.config, "unmasked_renderer", "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)")
        v_json = json.dumps(v_str)
        r_json = json.dumps(r_str)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""(() => {{
    const flag = Symbol.for('cortexa.worker.shim');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const patchCode = `
    (() => {{
        const wpFlag = Symbol.for('cortexa.worker.patched');
        if (self[wpFlag]) return;
        try {{ Object.defineProperty(self, wpFlag, {{ value: true, enumerable: false, configurable: true }}); }} catch(e) {{}}
        try {{
            const navProto = Object.getPrototypeOf(self.navigator);
            if (navProto) {{
                try {{ delete self.navigator.hardwareConcurrency; }} catch(e) {{}}
                Object.defineProperty(navProto, 'hardwareConcurrency', {{ get: () => {cores}, configurable: true, enumerable: true }});
                try {{ delete self.navigator.deviceMemory; }} catch(e) {{}}
                Object.defineProperty(navProto, 'deviceMemory', {{ get: () => {dev_mem}, configurable: true, enumerable: true }});
                try {{ delete self.navigator.platform; }} catch(e) {{}}
                Object.defineProperty(navProto, 'platform', {{ get: () => '{plat}', configurable: true, enumerable: true }});
                try {{ delete self.navigator.webdriver; }} catch(e) {{}}
                Object.defineProperty(navProto, 'webdriver', {{ get: () => false, configurable: true, enumerable: true }});
            }}
        }} catch (e) {{}}
        if (typeof self.OffscreenCanvas !== 'undefined') {{
            const origGetContext = self.OffscreenCanvas.prototype.getContext;
            self.OffscreenCanvas.prototype.getContext = function(type, ...args) {{
                const ctx = origGetContext.apply(this, [type, ...args]);
                if (ctx && (type === 'webgl' || type === 'webgl2')) {{
                    const origGetParam = ctx.getParameter;
                    ctx.getParameter = function(param) {{
                        if (param === 37445) return {v_json};
                        if (param === 37446) return {r_json};
                        return origGetParam.apply(this, [param]);
                    }};
                }}
                return ctx;
            }};
        }}
    }})();
    `;

    const OrigWorker = window.Worker;
    const OrigSharedWorker = window.SharedWorker;

    function wrapScriptUrl(scriptUrl, options) {{
        try {{
            const resolved = new URL(String(scriptUrl), window.location.href).href;
            const isModule = options && options.type === 'module';
            let blobContent = '';
            if (isModule) {{
                blobContent = patchCode + '\\nimport ' + JSON.stringify(resolved) + ';';
            }} else {{
                blobContent = patchCode + '\\nimportScripts(' + JSON.stringify(resolved) + ');';
            }}
            const blob = new Blob([blobContent], {{ type: 'application/javascript' }});
            return URL.createObjectURL(blob);
        }} catch (e) {{
            return scriptUrl;
        }}
    }}

    const PatchedWorker = _cortexaCloakCtor(OrigWorker, {{
        construct(Target, args, newTarget) {{
            const [scriptUrl, options] = args || [];
            const wrapped = wrapScriptUrl(scriptUrl, options);
            return Reflect.construct(Target, [wrapped, options], newTarget);
        }}
    }}, "function Worker() {{ [native code] }}");
    window.Worker = PatchedWorker;

    if (OrigSharedWorker) {{
        const PatchedSharedWorker = _cortexaCloakCtor(OrigSharedWorker, {{
            construct(Target, args, newTarget) {{
                const [scriptUrl, options] = args || [];
                const wrapped = wrapScriptUrl(scriptUrl, options);
                return Reflect.construct(Target, [wrapped, options], newTarget);
            }}
        }}, "function SharedWorker() {{ [native code] }}");
        window.SharedWorker = PatchedSharedWorker;
    }}
}})();"""
        # [AI_SLOT_END: GENERATE_WORKER_PROTOTYPE_SHIM]

    def generate_shared_worker_and_offscreen_canvas_shield(
        self,
        unmasked_vendor: str | None = None,
        unmasked_renderer: str | None = None,
        hardware_concurrency: int | None = None,
        device_memory: int | None = None,
    ) -> str:
        """Full Level-5 Quantum Worker & SharedWorker + OffscreenCanvas WebGL 37445/37446 stealth shim."""
        cores = hardware_concurrency if hardware_concurrency is not None else self.config.spoof_hardware_concurrency
        dev_mem = device_memory if device_memory is not None else getattr(self.config, "spoof_device_memory", 8)
        plat = self.config.spoof_platform
        v_str = unmasked_vendor or getattr(self.config, "unmasked_vendor", "Google Inc. (NVIDIA)")
        r_str = unmasked_renderer or getattr(self.config, "unmasked_renderer", "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)")
        v_json = json.dumps(v_str)
        r_json = json.dumps(r_str)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""(() => {{
    const flag = Symbol.for('cortexa.sharedworker.shield');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const patchCode = `
    (() => {{
        const opFlag = Symbol.for('cortexa.offscreen.patched');
        if (self[opFlag]) return;
        try {{ Object.defineProperty(self, opFlag, {{ value: true, enumerable: false, configurable: true }}); }} catch(e) {{}}
        try {{
            const navProto = Object.getPrototypeOf(self.navigator);
            if (navProto) {{
                try {{ delete self.navigator.hardwareConcurrency; }} catch(e) {{}}
                Object.defineProperty(navProto, 'hardwareConcurrency', {{ get: () => {cores}, configurable: true, enumerable: true }});
                try {{ delete self.navigator.deviceMemory; }} catch(e) {{}}
                Object.defineProperty(navProto, 'deviceMemory', {{ get: () => {dev_mem}, configurable: true, enumerable: true }});
                try {{ delete self.navigator.platform; }} catch(e) {{}}
                Object.defineProperty(navProto, 'platform', {{ get: () => '{plat}', configurable: true, enumerable: true }});
                try {{ delete self.navigator.webdriver; }} catch(e) {{}}
                Object.defineProperty(navProto, 'webdriver', {{ get: () => false, configurable: true, enumerable: true }});
            }}
        }} catch (e) {{}}
        if (typeof self.OffscreenCanvas !== 'undefined') {{
            const origGetContext = self.OffscreenCanvas.prototype.getContext;
            self.OffscreenCanvas.prototype.getContext = function(type, ...args) {{
                const ctx = origGetContext.apply(this, [type, ...args]);
                if (ctx && (type === 'webgl' || type === 'webgl2')) {{
                    const origGetParam = ctx.getParameter;
                    ctx.getParameter = function(param) {{
                        if (param === 37445) return {v_json};
                        if (param === 37446) return {r_json};
                        return origGetParam.apply(this, [param]);
                    }};
                }}
                return ctx;
            }};
        }}
    }})();
    `;

    const OrigWorker = window.Worker;
    const OrigSharedWorker = window.SharedWorker;

    function wrapScriptUrl(scriptUrl, options) {{
        try {{
            const resolved = new URL(String(scriptUrl), window.location.href).href;
            const isModule = options && options.type === 'module';
            let blobContent = '';
            if (isModule) {{
                blobContent = patchCode + '\\nimport ' + JSON.stringify(resolved) + ';';
            }} else {{
                blobContent = patchCode + '\\nimportScripts(' + JSON.stringify(resolved) + ');';
            }}
            const blob = new Blob([blobContent], {{ type: 'application/javascript' }});
            return URL.createObjectURL(blob);
        }} catch (e) {{
            return scriptUrl;
        }}
    }}

    if (!window[Symbol.for('cortexa.worker.wrapped')]) {{
        Object.defineProperty(window, Symbol.for('cortexa.worker.wrapped'), {{ value: true, configurable: false, enumerable: false }});
        const PatchedWorker = _cortexaCloakCtor(OrigWorker, {{
            construct(Target, args, newTarget) {{
                const [scriptUrl, options] = args || [];
                const wrapped = wrapScriptUrl(scriptUrl, options);
                return Reflect.construct(Target, [wrapped, options], newTarget);
            }}
        }}, "function Worker() {{ [native code] }}");
        window.Worker = PatchedWorker;

        if (OrigSharedWorker) {{
            const PatchedSharedWorker = _cortexaCloakCtor(OrigSharedWorker, {{
                construct(Target, args, newTarget) {{
                    const [scriptUrl, options] = args || [];
                    const wrapped = wrapScriptUrl(scriptUrl, options);
                    return Reflect.construct(Target, [wrapped, options], newTarget);
                }}
            }}, "function SharedWorker() {{ [native code] }}");
            window.SharedWorker = PatchedSharedWorker;
        }}
    }}
}})();"""


import logging
logger = logging.getLogger('cortexa.stealth.worker_prototype_shield')

class WorkerUniversalShield:

    @staticmethod

    def get_injection_script(profile: Any = None) -> str:

        webgl = getattr(profile, "webgl", {}) if profile is not None else {}

        vendor = webgl.get("unmasked_vendor", "Google Inc. (NVIDIA)") if isinstance(webgl, dict) else "Google Inc. (NVIDIA)"

        renderer = webgl.get(

            "unmasked_renderer",

            "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)",

        ) if isinstance(webgl, dict) else "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)"

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const wFlag = Symbol.for('cortexa.worker.universal');

            if (globalThis[wFlag]) return;

            Object.defineProperty(globalThis, wFlag, {{ value: true, configurable: false, enumerable: false }});

{cloak_prelude}

            const OriginalWorker = window.Worker;

            const OriginalSharedWorker = window.SharedWorker;

            function wrapWorkerScriptUrl(scriptUrl) {{

                try {{

                    const resolvedUrl = new URL(scriptUrl, window.location.href).href;

                    const bootstrapCode = [

                        'try {{ Object.defineProperty(self, Symbol.for("cortexa.worker.sandbox.shield"), {{ value: true, enumerable: false, configurable: true }}); }} catch(_e) {{}}',

                        'if (!self.window) self.window = self;',

                        'if (self.navigator) {{ try {{ Object.defineProperty(self.navigator, "webdriver", {{ get: () => undefined, configurable: true }}); }} catch(e) {{}} }}',

                        'if (typeof self.OffscreenCanvas !== "undefined") {{',

                        '    const origGetContext = self.OffscreenCanvas.prototype.getContext;',

                        '    self.OffscreenCanvas.prototype.getContext = function(type, ...args) {{',

                        '        const ctx = origGetContext.apply(this, [type, ...args]);',

                        '        if (ctx && (type === "webgl" || type === "webgl2" || type === "experimental-webgl")) {{',

                        '            const origGetParam = ctx.getParameter;',

                        '            ctx.getParameter = function(param) {{',

                        '                if (param === 0x9245) return "{vendor}";',

                        '                if (param === 0x9246) return "{renderer}";',

                        '                return origGetParam.apply(this, [param]);',

                        '            }};',

                        '        }}',

                        '        return ctx;',

                        '    }};',

                        '}}'

                    ].join('\\n');

                    const blobContent = 'try {{ ' + bootstrapCode + ' }} catch(e) {{}}\\nimportScripts("' + resolvedUrl + '");';

                    const blob = new Blob([blobContent], {{ type: 'application/javascript' }});

                    return URL.createObjectURL(blob);

                }} catch(e) {{

                    return scriptUrl;

                }}

            }}

            window.Worker = _cortexaCloakCtor(OriginalWorker, {{

                construct(Target, args, newTarget) {{

                    const [scriptUrl, options] = args || [];

                    const wrappedUrl = wrapWorkerScriptUrl(scriptUrl);

                    return Reflect.construct(Target, [wrappedUrl, options], newTarget);

                }}

            }}, "function Worker() {{ [native code] }}");

            if (OriginalSharedWorker) {{

                window.SharedWorker = _cortexaCloakCtor(OriginalSharedWorker, {{

                    construct(Target, args, newTarget) {{

                        const [scriptUrl, options] = args || [];

                        const wrappedUrl = wrapWorkerScriptUrl(scriptUrl);

                        return Reflect.construct(Target, [wrappedUrl, options], newTarget);

                    }}

                }}, "function SharedWorker() {{ [native code] }}");

            }}

        }})();

        """

class VirtualTPMWebAuthnRelay:

    """

    Mocks WebAuthn / FIDO2 hardware assertion challenge relay.

    Handles sandboxed and cross-origin iframe origins cleanly.

    """

    @staticmethod

    def get_webauthn_relay_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const rFlag = Symbol.for('cortexa.webauthn.relay');

            if (globalThis[rFlag]) return;

            Object.defineProperty(globalThis, rFlag, {{ value: true, configurable: false, enumerable: false }});

{cloak_prelude}

            if (navigator.credentials && navigator.credentials.get) {{

                const origGet = navigator.credentials.get;

                const credsProto = (typeof CredentialsContainer !== 'undefined' && CredentialsContainer.prototype) || navigator.credentials;

                const wrappedGet = _cortexaCloak(origGet, async function(options) {{

                    if (options && options.publicKey) {{

                        const authData = new Uint8Array(37);

                        for (let i = 0; i < 32; i++) authData[i] = (i * 7) % 256;

                        authData[32] = 0x05;

                        authData[33] = 0x00; authData[34] = 0x00; authData[35] = 0x00; authData[36] = 0x01;

                        const dummySig = new Uint8Array([

                            0x30, 0x44, 0x02, 0x20,

                            0x7F, 0x3A, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE,

                            0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x01,

                            0x02, 0x20,

                            0x6A, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF,

                            0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x02

                        ]);

                        let targetOrigin = "https://localhost";

                        try {{

                            if (window.location.origin && window.location.origin !== "null") {{

                                targetOrigin = window.location.origin;

                            }} else if (window.top && window.top.location && window.top.location.origin) {{

                                targetOrigin = window.top.location.origin;

                            }}

                        }} catch (e) {{

                            targetOrigin = document.referrer ? new URL(document.referrer).origin : "https://localhost";

                        }}

                        const clientDataJSON = new TextEncoder().encode(JSON.stringify({{

                            type: "webauthn.get",

                            challenge: "powerhand_crypto_challenge_base64",

                            origin: targetOrigin,

                            crossOrigin: false

                        }}));

                        return {{

                            id: btoa(targetOrigin).replace(/=/g, '').slice(0, 22),

                            rawId: new Uint8Array([1, 3, 3, 7]).buffer,

                            response: {{

                                clientDataJSON: clientDataJSON.buffer,

                                authenticatorData: authData.buffer,

                                signature: dummySig.buffer,

                                userHandle: null

                            }},

                            type: 'public-key'

                        }};

                    }}

                    return origGet.apply(this, arguments);

                }}, "function get() {{ [native code] }}");

                credsProto.get = wrappedGet;

            }}

        }})();

        """
