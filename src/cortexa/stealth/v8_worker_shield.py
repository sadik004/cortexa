from __future__ import annotations


from dataclasses import dataclass, field
import hashlib
import json
from typing import Dict

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js




DEFAULT_DIRECTWRITE_FACTORS: Dict[str, float] = {
    "arial": 1.0021,
    "segoe ui": 1.0018,
    "calibri": 0.9984,
    "times new roman": 1.0012,
    "tahoma": 1.0009,
    "verdana": 1.0015,
}




@dataclass(frozen=True)
class V8WorkerSubpixelProfile:
    platform: str = "Win32"
    hardware_concurrency: int = 8
    device_memory: int = 8
    unmasked_vendor: str = "Google Inc. (NVIDIA)"
    unmasked_renderer: str = (
        "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)"
    )
    session_seed: int = 42069
    font_factors: Dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_DIRECTWRITE_FACTORS)
    )




class V8WorkerSubpixelShield:
    """Unified V8 prototype reflection, Web Worker/SharedWorker sandbox, and DirectWrite font shield."""


    def __init__(self, profile: V8WorkerSubpixelProfile | None = None) -> None:
        self.profile = profile or V8WorkerSubpixelProfile()


    def compute_font_factor(self, font_css: str) -> float:
        if not font_css or not font_css.strip():
            return 1.0
        lowered = font_css.lower()
        for family, base_factor in self.profile.font_factors.items():
            if family in lowered:
                digest = hashlib.sha256(
                    f"{self.profile.session_seed}:{family}".encode("utf-8")
                ).digest()
                micro_jitter = ((digest[0] / 255.0) - 0.5) * 0.0002
                return round(base_factor + micro_jitter, 6)
        return 1.0


    def build_v8_reflection_script(self) -> str:
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const v8Flag = Symbol.for('__cortexa_v8_shield_active__');
    if (globalThis[v8Flag]) return;
    Object.defineProperty(globalThis, v8Flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}
    const hookedRegistry = globalThis[Symbol.for('cortexa.nativeFnMap')];
    const registerNative = (fn, name) => {{
        if (typeof fn === "function") {{
            hookedRegistry.set(fn, `function ${{name || fn.name || ""}}() {{ [native code] }}`);
        }}
        return fn;
    }};
    Object.defineProperty(globalThis, Symbol.for('__cortexa_register_native__'), {{
        value: registerNative,
        writable: false,
        enumerable: false,
        configurable: true
    }});
    const origGetOwnProp = Object.getOwnPropertyDescriptor;
    const maskedGetOwnProp = _cortexaCloak(origGetOwnProp, function getOwnPropertyDescriptor(target, prop) {{
        const desc = origGetOwnProp.call(Object, target, prop);
        if (desc && prop === "toString" && hookedRegistry.has(target)) {{
            return undefined;
        }}
        return desc;
    }}, "function getOwnPropertyDescriptor() {{ [native code] }}");
    Object.getOwnPropertyDescriptor = maskedGetOwnProp;
}})();
""".strip()


    def build_main_webgl_script(self) -> str:
        vendor_js = json.dumps(self.profile.unmasked_vendor)
        renderer_js = json.dumps(self.profile.unmasked_renderer)
        platform_js = json.dumps(self.profile.platform)
        hc = int(self.profile.hardware_concurrency)
        dm = int(self.profile.device_memory)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const mainWebglFlag = Symbol.for('__cortexa_main_webgl_shield_active__');
    if (globalThis[mainWebglFlag]) return;
    Object.defineProperty(globalThis, mainWebglFlag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const UNMASKED_VENDOR_WEBGL = 37445;
    const UNMASKED_RENDERER_WEBGL = 37446;
    const spoofedVendor = {vendor_js};
    const spoofedRenderer = {renderer_js};

    function patchGetParameter(proto) {{
        if (!proto || typeof proto.getParameter !== 'function') return;
        const origGetParam = proto.getParameter;
        const patched = _cortexaCloak(origGetParam, function getParameter(param) {{
            if (param === UNMASKED_VENDOR_WEBGL) {{
                return spoofedVendor;
            }}
            if (param === UNMASKED_RENDERER_WEBGL) {{
                return spoofedRenderer;
            }}
            return origGetParam.apply(this, arguments);
        }}, "function getParameter() {{ [native code] }}");
        try {{
            Object.defineProperty(proto, "getParameter", {{
                value: patched,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (_e) {{
            proto.getParameter = patched;
        }}
    }}

    if (typeof WebGLRenderingContext !== 'undefined') {{
        patchGetParameter(WebGLRenderingContext.prototype);
    }}
    if (typeof WebGL2RenderingContext !== 'undefined') {{
        patchGetParameter(WebGL2RenderingContext.prototype);
    }}

    if (typeof window !== 'undefined' && window.OffscreenCanvas && window.OffscreenCanvas.prototype.getContext) {{
        const origOffscreenGetContext = window.OffscreenCanvas.prototype.getContext;
        window.OffscreenCanvas.prototype.getContext = _cortexaCloak(origOffscreenGetContext, function getContext(type, ...rest) {{
            const ctx = origOffscreenGetContext.call(this, type, ...rest);
            if (ctx && (type === 'webgl' || type === 'webgl2')) {{
                patchGetParameter(Object.getPrototypeOf(ctx) || ctx);
                const origParam = ctx.getParameter;
                if (origParam) {{
                    ctx.getParameter = _cortexaCloak(origParam, function getParameter(param) {{
                        if (param === UNMASKED_VENDOR_WEBGL) return spoofedVendor;
                        if (param === UNMASKED_RENDERER_WEBGL) return spoofedRenderer;
                        return origParam.apply(this, arguments);
                    }}, "function getParameter() {{ [native code] }}");
                }}
            }}
            return ctx;
        }}, "function getContext() {{ [native code] }}");
    }}

    if (typeof HTMLCanvasElement !== 'undefined' && HTMLCanvasElement.prototype.getContext) {{
        const origCanvasGetContext = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = _cortexaCloak(origCanvasGetContext, function getContext(type, ...rest) {{
            const ctx = origCanvasGetContext.call(this, type, ...rest);
            if (ctx && (type === 'webgl' || type === 'webgl2' || type === 'experimental-webgl')) {{
                patchGetParameter(Object.getPrototypeOf(ctx) || ctx);
                const origParam = ctx.getParameter;
                if (origParam) {{
                    ctx.getParameter = _cortexaCloak(origParam, function getParameter(param) {{
                        if (param === UNMASKED_VENDOR_WEBGL) return spoofedVendor;
                        if (param === UNMASKED_RENDERER_WEBGL) return spoofedRenderer;
                        return origParam.apply(this, arguments);
                    }}, "function getParameter() {{ [native code] }}");
                }}
            }}
            return ctx;
        }}, "function getContext() {{ [native code] }}");
    }}

    if (typeof navigator !== 'undefined') {{
        try {{
            Object.defineProperty(navigator, 'platform', {{
                get: () => {platform_js},
                configurable: true,
                enumerable: true
            }});
        }} catch (_e) {{}}
        try {{
            Object.defineProperty(navigator, 'hardwareConcurrency', {{
                get: () => {hc},
                configurable: true,
                enumerable: true
            }});
        }} catch (_e) {{}}
        try {{
            Object.defineProperty(navigator, 'deviceMemory', {{
                get: () => {dm},
                configurable: true,
                enumerable: true
            }});
        }} catch (_e) {{}}
    }}
}})();
""".strip()


    def build_worker_propagation_script(self) -> str:
        vendor_js = json.dumps(self.profile.unmasked_vendor)
        renderer_js = json.dumps(self.profile.unmasked_renderer)
        platform_js = json.dumps(self.profile.platform)
        hc = int(self.profile.hardware_concurrency)
        dm = int(self.profile.device_memory)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const workerFlag = Symbol.for('__cortexa_worker_shield_active__');
    if (globalThis[workerFlag]) return;
    Object.defineProperty(globalThis, workerFlag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}
    const hookedRegistry = globalThis[Symbol.for('cortexa.nativeFnMap')];
    const OriginalWorker = window.Worker;
    const OriginalSharedWorker = window.SharedWorker;
    function wrapWorkerUrl(scriptUrl) {{
        const resolved = new URL(String(scriptUrl), window.location.href).href;
        const bootstrap = [
            "try {{ Object.defineProperty(self, '__cortexa_worker_sandbox__', {{ value: true, enumerable: false, configurable: true }}); }} catch (_e) {{}}",
            `try {{ Object.defineProperty(self.navigator, 'platform', {{get: () => {platform_js}, configurable: true}}); }} catch (_e) {{}}`,
            `try {{ Object.defineProperty(self.navigator, 'hardwareConcurrency', {{get: () => {hc}}}); }} catch (_e) {{}}`,
            `try {{ Object.defineProperty(self.navigator, 'deviceMemory', {{get: () => {dm}, configurable: true}}); }} catch (_e) {{}}`,
            "if (self.OffscreenCanvas) {{",
            "  const origGetCtx = self.OffscreenCanvas.prototype.getContext;",
            "  self.OffscreenCanvas.prototype.getContext = new Proxy(origGetCtx, {{",
            "    apply(target, thisArg, args) {{",
            "      const type = args && args[0];",
            "      const ctx = Reflect.apply(target, thisArg, args);",
            "      if (ctx && (type === 'webgl' || type === 'webgl2')) {{",
            "        const origParam = ctx.getParameter;",
            "        ctx.getParameter = new Proxy(origParam, {{",
            "          apply(t, ta, a) {{",
            "            const p = a && a[0];",
            `            if (p === 37445) return {vendor_js};`,
            `            if (p === 37446) return {renderer_js};`,
            "            return Reflect.apply(t, ta, a);",
            "          }}",
            "        }});",
            "      }}",
            "      return ctx;",
            "    }}",
            "  }});",
            "}}",
            `importScripts(${{JSON.stringify(resolved)}});`
        ].join("\\n");
        const blob = new Blob([bootstrap], {{type: "application/javascript"}});
        return URL.createObjectURL(blob);
    }}
    if (OriginalWorker) {{
        const WrappedWorker = new Proxy(OriginalWorker, {{
            construct(Target, args, newTarget) {{
                const scriptURL = args && args[0];
                const options = args && args[1];
                if (options && options.type === "module") {{
                    return Reflect.construct(Target, args, newTarget);
                }}
                return Reflect.construct(Target, [wrapWorkerUrl(scriptURL), options], newTarget);
            }}
        }});
        hookedRegistry.set(WrappedWorker, "function Worker() {{ [native code] }}");
        window.Worker = WrappedWorker;
    }}
    if (OriginalSharedWorker) {{
        const WrappedSharedWorker = new Proxy(OriginalSharedWorker, {{
            construct(Target, args, newTarget) {{
                const scriptURL = args && args[0];
                const options = args && args[1];
                return Reflect.construct(Target, [wrapWorkerUrl(scriptURL), options], newTarget);
            }}
        }});
        hookedRegistry.set(WrappedSharedWorker, "function SharedWorker() {{ [native code] }}");
        window.SharedWorker = WrappedSharedWorker;
    }}
}})();
""".strip()


    def build_subpixel_font_script(self) -> str:
        factors_map = {
            fam: self.compute_font_factor(fam) for fam in self.profile.font_factors
        }
        factors_json = json.dumps(factors_map, sort_keys=True)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const fontFlag = Symbol.for('__cortexa_subpixel_shield_active__');
    if (globalThis[fontFlag]) return;
    Object.defineProperty(globalThis, fontFlag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}
    const factors = {factors_json};
    function resolveFactor(fontStr) {{
        if (!fontStr) return 1.0;
        const low = String(fontStr).toLowerCase();
        for (const [k, v] of Object.entries(factors)) {{
            if (low.includes(k)) return v;
        }}
        return 1.0;
    }}
    if (window.CanvasRenderingContext2D) {{
        const origMeasure = CanvasRenderingContext2D.prototype.measureText;
        CanvasRenderingContext2D.prototype.measureText = _cortexaCloak(origMeasure, function measureText(text) {{
            const metrics = origMeasure.call(this, text);
            const f = resolveFactor(this.font);
            if (f !== 1.0 && metrics) {{
                const scaledWidth = metrics.width * f;
                Object.defineProperty(metrics, "width", {{ get: () => scaledWidth, configurable: true }});
            }}
            return metrics;
        }}, "function measureText() {{ [native code] }}");
    }}
}})();
""".strip()


    def build_combined_injection_script(self) -> str:
        parts = [
            self.build_v8_reflection_script(),
            self.build_main_webgl_script(),
            self.build_worker_propagation_script(),
            self.build_subpixel_font_script(),
        ]
        return "\n".join(parts)
