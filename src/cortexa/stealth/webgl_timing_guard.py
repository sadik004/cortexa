from __future__ import annotations

from typing import Dict, List

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js


class WebGLTimingAndHeapGuard:
    """Protects WebGL GLSL shader precision formats, Mulberry32 pixel noise, and V8 performance.memory heap telemetry."""

    def __init__(self, seed: int = 1337, base_heap_mb: int = 48) -> None:
        self.seed = max(1, int(seed)) & 0xFFFFFFFF
        self.base_heap_bytes = max(16, int(base_heap_mb)) * 1024 * 1024

    @staticmethod
    def _imul32(a: int, b: int) -> int:
        return ((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)) & 0xFFFFFFFF

    def sample_mulberry32(self, count: int = 5) -> List[float]:
        state = self.seed
        outputs: List[float] = []
        for _ in range(max(1, int(count))):
            state = (state + 0x6D2B79F5) & 0xFFFFFFFF
            t = self._imul32(state ^ (state >> 15), state | 1)
            t = (t ^ (t + self._imul32(t ^ (t >> 7), t | 61))) & 0xFFFFFFFF
            val = ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
            outputs.append(round(val, 8))
        return outputs

    def compute_heap_snapshot(self, step: int = 0) -> Dict[str, int]:
        st = max(0, int(step))
        if st == 0:
            cum_jitter = 0
        else:
            samples = self.sample_mulberry32(st)
            cum_jitter = sum(int(s * 131_072) for s in samples)
        used = self.base_heap_bytes + cum_jitter
        total = used + 16_777_216
        limit = 4_294_705_152
        return {
            "usedJSHeapSize": used,
            "totalJSHeapSize": total,
            "jsHeapSizeLimit": limit,
        }

    def build_injection_script(self) -> str:
        snap = self.compute_heap_snapshot(0)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const flag = Symbol.for('cortexa.webgl.timing');
    if (window[flag]) return;
    Object.defineProperty(window, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}
    function mulberry32(a) {{
        return function() {{
            var t = a += 0x6D2B79F5;
            t = Math.imul(t ^ t >>> 15, t | 1);
            t ^= t + Math.imul(t ^ t >>> 7, t | 61);
            return ((t ^ t >>> 14) >>> 0) / 4294967296;
        }};
    }}
    const prng = mulberry32({self.seed});
    if (window.performance) {{
        const origMemDesc = Object.getOwnPropertyDescriptor(window.performance, 'memory')
            || Object.getOwnPropertyDescriptor(Object.getPrototypeOf(window.performance), 'memory');
        const memGetter = _cortexaCloak(origMemDesc && origMemDesc.get, () => ({{
            usedJSHeapSize: {snap["usedJSHeapSize"]} + Math.floor(prng() * 65536),
            totalJSHeapSize: {snap["totalJSHeapSize"]},
            jsHeapSizeLimit: {snap["jsHeapSizeLimit"]}
        }}), "function get memory() {{ [native code] }}");
        try {{
            Object.defineProperty(window.performance, 'memory', {{
                get: memGetter,
                configurable: true
            }});
        }} catch (e) {{}}
    }}
    for (const Ctx of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {{
        if (!Ctx) continue;
        const origPrecision = Ctx.prototype.getShaderPrecisionFormat;
        Ctx.prototype.getShaderPrecisionFormat = _cortexaCloak(origPrecision, function getShaderPrecisionFormat(shaderType, precisionType) {{
            const res = origPrecision ? origPrecision.apply(this, arguments) : null;
            if (precisionType === 0x8DF5 || precisionType === 36341) {{
                return (res && res.precision === 0) ? res : {{ rangeMin: 31, rangeMax: 30, precision: 0 }};
            }}
            if (res) return res;
            return {{ rangeMin: 127, rangeMax: 127, precision: 23 }};
        }}, "function getShaderPrecisionFormat() {{ [native code] }}");
    }}
}})();
""".strip()

