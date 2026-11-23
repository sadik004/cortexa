# File: E:\Cortexa\src\cortexa\stealth\canvas_noise_spoofer.py
from __future__ import annotations

from typing import List, Tuple

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js


class Mulberry32CanvasSpoofer:
    """Deterministic Mulberry32 PRNG 2D canvas edge-pixel spoofer."""

    @staticmethod
    def mulberry32_next(seed: int) -> Tuple[float, int]:
        a = (seed + 0x6D2B79F5) & 0xFFFFFFFF
        t = a ^ (a >> 15)
        t = (t * (a | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        val = ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
        return val, a

    @classmethod
    def perturb_rgba_buffer(cls, rgba: List[int], seed: int) -> List[int]:
        out = list(rgba)
        state = seed & 0xFFFFFFFF
        for i in range(0, len(out) - 4, 16):
            if out[i] != out[i + 4] or out[i + 1] != out[i + 5]:
                val, state = cls.mulberry32_next(state)
                delta = 1 if val > 0.5 else -1
                out[i] = max(0, min(255, out[i] + delta))
        return out

    @staticmethod
    def build_init_script(canvas_seed: int) -> str:
        seed_val = int(canvas_seed) & 0xFFFFFFFF
        cloak_prelude = get_native_cloak_prelude_js()
        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.canvas.shield');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    function createMulberry32(initialSeed) {{
        let a = initialSeed >>> 0;
        return function() {{
            a = (a + 0x6D2B79F5) >>> 0;
            let t = a ^ (a >>> 15);
            t = Math.imul(t, a | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296.0;
        }};
    }}

    function perturbBuffer(data, initialSeed) {{
        const prng = createMulberry32(initialSeed);
        for (let i = 0; i < data.length - 4; i += 16) {{
            if (data[i] !== data[i + 4] || data[i + 1] !== data[i + 5]) {{
                const val = prng();
                const delta = val > 0.5 ? 1 : -1;
                data[i] = Math.max(0, Math.min(255, data[i] + delta));
            }}
        }}
    }}

    function patchContextProto(proto) {{
        if (!proto || !proto.getImageData) return;
        const origGetImageData = proto.getImageData;
        const patchedGetImageData = _cortexaCloak(origGetImageData, function(sx, sy, sw, sh) {{
            const imgData = origGetImageData.apply(this, arguments);
            perturbBuffer(imgData.data, {seed_val});
            return imgData;
        }}, "function getImageData() {{ [native code] }}");
        try {{
            Object.defineProperty(proto, "getImageData", {{
                value: patchedGetImageData,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            proto.getImageData = patchedGetImageData;
        }}
    }}

    patchContextProto(CanvasRenderingContext2D.prototype);
    if (typeof OffscreenCanvasRenderingContext2D !== 'undefined') {{
        patchContextProto(OffscreenCanvasRenderingContext2D.prototype);
    }}

    const origToDataURL = HTMLCanvasElement.prototype.toDataURL;
    const patchedToDataURL = _cortexaCloak(origToDataURL, function(type, encoderOptions) {{
        try {{
            const ctx = this.getContext('2d');
            if (ctx && this.width > 0 && this.height > 0) {{
                const aux = document.createElement('canvas');
                aux.width = this.width;
                aux.height = this.height;
                const auxCtx = aux.getContext('2d');
                if (auxCtx) {{
                    const img = ctx.getImageData(0, 0, this.width, this.height);
                    auxCtx.putImageData(img, 0, 0);
                    return origToDataURL.call(aux, type, encoderOptions);
                }}
            }}
        }} catch (e) {{}}
        return origToDataURL.apply(this, arguments);
    }}, "function toDataURL() {{ [native code] }}");
    try {{
        Object.defineProperty(HTMLCanvasElement.prototype, "toDataURL", {{
            value: patchedToDataURL,
            writable: true,
            enumerable: true,
            configurable: true
        }});
    }} catch (e) {{
        HTMLCanvasElement.prototype.toDataURL = patchedToDataURL;
    }}

    const origToBlob = HTMLCanvasElement.prototype.toBlob;
    const patchedToBlob = _cortexaCloak(origToBlob, function(callback, type, quality) {{
        try {{
            const ctx = this.getContext('2d');
            if (ctx && this.width > 0 && this.height > 0) {{
                const aux = document.createElement('canvas');
                aux.width = this.width;
                aux.height = this.height;
                const auxCtx = aux.getContext('2d');
                if (auxCtx) {{
                    const img = ctx.getImageData(0, 0, this.width, this.height);
                    auxCtx.putImageData(img, 0, 0);
                    return origToBlob.call(aux, callback, type, quality);
                }}
            }}
        }} catch (e) {{}}
        return origToBlob.apply(this, arguments);
    }}, "function toBlob() {{ [native code] }}");
    try {{
        Object.defineProperty(HTMLCanvasElement.prototype, "toBlob", {{
            value: patchedToBlob,
            writable: true,
            enumerable: true,
            configurable: true
        }});
    }} catch (e) {{
        HTMLCanvasElement.prototype.toBlob = patchedToBlob;
    }}

    if (typeof OffscreenCanvas !== 'undefined' && OffscreenCanvas.prototype.convertToBlob) {{
        const origConvertToBlob = OffscreenCanvas.prototype.convertToBlob;
        const patchedConvertToBlob = _cortexaCloak(origConvertToBlob, function(options) {{
            try {{
                const ctx = this.getContext('2d');
                if (ctx && this.width > 0 && this.height > 0) {{
                    const aux = new OffscreenCanvas(this.width, this.height);
                    const auxCtx = aux.getContext('2d');
                    if (auxCtx) {{
                        const img = ctx.getImageData(0, 0, this.width, this.height);
                        auxCtx.putImageData(img, 0, 0);
                        return origConvertToBlob.call(aux, options);
                    }}
                }}
            }} catch (e) {{}}
            return origConvertToBlob.apply(this, arguments);
        }}, "function convertToBlob() {{ [native code] }}");
        try {{
            Object.defineProperty(OffscreenCanvas.prototype, "convertToBlob", {{
                value: patchedConvertToBlob,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            OffscreenCanvas.prototype.convertToBlob = patchedConvertToBlob;
        }}
    }}
}})();"""
        return js_script

