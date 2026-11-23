from __future__ import annotations





from pydantic import BaseModel

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js





class DirectWriteSubpixelShield:

    """Quantizes Canvas TextMetrics to 1/32th pixel increments (0.03125 px) matching Windows DirectWrite ClearType."""





    def __init__(self) -> None:

        self._ready = True





    def quantize_subpixel(self, value: float) -> float:

        # [AI_SLOT_START: QUANTIZE_DIRECTWRITE_SUBPIXEL]

        return round(float(value) * 32.0) / 32.0

        # [AI_SLOT_END: QUANTIZE_DIRECTWRITE_SUBPIXEL]





    def generate_subpixel_js(self) -> str:

        # [AI_SLOT_START: GENERATE_DIRECTWRITE_SUBPIXEL_JS]

        cloak_prelude = get_native_cloak_prelude_js().replace("\n", " ")

        return (

            "(() => { "

            f"{cloak_prelude} "

            "const origMeasureText = CanvasRenderingContext2D.prototype.measureText; "

            "CanvasRenderingContext2D.prototype.measureText = _cortexaCloak(origMeasureText, function(text) { "

            "  const metrics = origMeasureText.call(this, text); "

            "  const _q = (v) => typeof v === 'number' && !isNaN(v) ? Math.round(v * 32.0) / 32.0 : v; "

            "  const props = ['width', 'actualBoundingBoxLeft', 'actualBoundingBoxRight', 'actualBoundingBoxAscent', 'actualBoundingBoxDescent', 'fontBoundingBoxAscent', 'fontBoundingBoxDescent']; "

            "  for (let i = 0; i < props.length; i++) { "

            "    const p = props[i]; "

            "    if (p in metrics) { "

            "      const qv = _q(metrics[p]); "

            "      Object.defineProperty(metrics, p, { get: () => qv, configurable: true }); "

            "    } "

            "  } "

            "  return metrics; "

            "}, 'function measureText() { [native code] }'); "

            "})();"

        )

        # [AI_SLOT_END: GENERATE_DIRECTWRITE_SUBPIXEL_JS]

    CLEARTYPE_FONT_FACTORS = {

        "arial": 1.0021,

        "segoe ui": 1.0018,

        "calibri": 0.9984,

        "times new roman": 1.0012,

        "tahoma": 1.0009,

    }





    def quantize_font_metric(self, raw_width: float, font_family: str = "Segoe UI") -> float:

        factor = self.CLEARTYPE_FONT_FACTORS.get(font_family.strip().lower(), 1.0)

        return self.quantize_subpixel(raw_width * factor)


import logging
logger = logging.getLogger('cortexa.stealth.directwrite_subpixel_shield')

class SubpixelFontShield:

    @staticmethod

    def get_injection_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const shieldSym = Symbol.for('cortexa.subpixel.font.shield');

            if (globalThis[shieldSym]) return;

            Object.defineProperty(globalThis, shieldSym, {{ value: true, configurable: false, enumerable: false }});

{cloak_prelude}

            const directWriteAdjustments = {{

                'arial': 1.0021,

                'segoe ui': 1.0018,

                'calibri': 0.9984,

                'times new roman': 1.0012,

                'tahoma': 1.0009

            }};

            function getActiveFontAdjustment(fontString) {{

                if (!fontString) return 1.0;

                const lower = fontString.toLowerCase();

                for (const [fontName, factor] of Object.entries(directWriteAdjustments)) {{

                    if (lower.includes(fontName)) {{

                        return factor;

                    }}

                }}

                return 1.0;

            }}

            const origMeasureText = CanvasRenderingContext2D.prototype.measureText;

            CanvasRenderingContext2D.prototype.measureText = _cortexaCloak(origMeasureText, function(text) {{

                const metrics = origMeasureText.apply(this, [text]);

                const factor = getActiveFontAdjustment(this.font);

                if (factor !== 1.0 && metrics && typeof metrics.width === 'number') {{

                    const adjustedWidth = metrics.width * factor;

                    return new Proxy(metrics, {{

                        get(target, prop) {{

                            if (prop === 'width') return adjustedWidth;

                            if (prop === 'actualBoundingBoxRight') return adjustedWidth;

                            const val = Reflect.get(target, prop);

                            return typeof val === 'function' ? val.bind(target) : val;

                        }}

                    }});

                }}

                return metrics;

            }}, "function measureText() {{ [native code] }}");

            const origGetBoundingClientRect = Element.prototype.getBoundingClientRect;

            Element.prototype.getBoundingClientRect = _cortexaCloak(origGetBoundingClientRect, function() {{

                const rect = origGetBoundingClientRect.apply(this);

                if (this.tagName === 'SPAN' || this.tagName === 'DIV' || this.tagName === 'FONT') {{

                    const computed = window.getComputedStyle(this);

                    const factor = getActiveFontAdjustment(computed.fontFamily);

                    if (factor !== 1.0 && rect.width > 0 && (rect.left < -500 || computed.opacity === '0' || computed.visibility === 'hidden')) {{

                        const adjW = rect.width * factor;

                        return new DOMRect(rect.x, rect.y, adjW, rect.height);

                    }}

                }}

                return rect;

            }}, "function getBoundingClientRect() {{ [native code] }}");

        }})();

        """

class CanvasWebGLShaderSpoofer:

    """Injects sub-pixel dynamic noise into HTML5 Canvas and WebGL shaders via Mulberry32 PRNG."""

    @staticmethod

    def get_canvas_shader_spoofer_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const shieldSym = Symbol.for('cortexa.canvas.webgl.spoofer');

            if (globalThis[shieldSym]) return;

            Object.defineProperty(globalThis, shieldSym, {{ value: true, configurable: false, enumerable: false }});

{cloak_prelude}

            function mulberry32(a) {{

                return function() {{

                  var t = a += 0x6D2B79F5;

                  t = Math.imul(t ^ t >>> 15, t | 1);

                  t ^= t + Math.imul(t ^ t >>> 7, t | 61);

                  return ((t ^ t >>> 14) >>> 0) / 4294967296;

                }}

            }}

            const origGetImageData = CanvasRenderingContext2D.prototype.getImageData;

            CanvasRenderingContext2D.prototype.getImageData = _cortexaCloak(origGetImageData, function(x, y, w, h) {{

                const prng = mulberry32((1337 ^ Math.imul((x | 0) + 1, 73856093) ^ Math.imul((y | 0) + 1, 19349663) ^ Math.imul((w | 0) + 1, 83492791) ^ Math.imul((h | 0) + 1, 29765797)) >>> 0);

                const imgData = origGetImageData.apply(this, arguments);

                for (let i = 0; i < imgData.data.length; i += 4) {{

                    if (prng() < 0.05) {{

                        imgData.data[i] = imgData.data[i] ^ 1;

                    }}

                }}

                return imgData;

            }}, "function getImageData() {{ [native code] }}");

            const UNMASKED_VENDOR_WEBGL = 37445;

            const UNMASKED_RENDERER_WEBGL = 37446;

            const origGetParameter = WebGLRenderingContext.prototype.getParameter;

            const webglHandler = _cortexaCloak(origGetParameter, function(param) {{

                if (param === UNMASKED_VENDOR_WEBGL || param === 37445) return 'Intel Inc.';

                if (param === UNMASKED_RENDERER_WEBGL || param === 37446) return 'Intel(R) Iris(TM) Xe Graphics Direct3D11 vs_5_0 ps_5_0';

                return origGetParameter.apply(this, arguments);

            }}, "function getParameter() {{ [native code] }}");

            WebGLRenderingContext.prototype.getParameter = webglHandler;

            if (window.WebGL2RenderingContext) {{

                WebGL2RenderingContext.prototype.getParameter = webglHandler;

            }}

            try {{

                if (window.Notification && Notification.permission === 'denied') {{

                    const origPerm = Object.getOwnPropertyDescriptor(Notification, 'permission');

                    const permGetter = _cortexaCloak(origPerm && origPerm.get, () => 'default', "function get permission() {{ [native code] }}");

                    Object.defineProperty(Notification, 'permission', {{ get: permGetter, configurable: true }});

                }}

            }} catch (e) {{}}

        }})();

        """
