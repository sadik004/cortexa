# File: E:\Cortexa\src\cortexa\stealth\subpixel_font_shield.py
from __future__ import annotations

import json
from typing import Dict

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js
from cortexa.stealth.coherent_profiles import CoherentDeviceProfile


class DirectWriteSubpixelFontShield:
    """Translates FreeType integer glyph metrics into DirectWrite or CoreText subpixel metrics."""

    ENGINE_FACTORS: Dict[str, Dict[str, float]] = {
        "DirectWrite": {
            "Arial": 1.0021,
            "Segoe UI": 1.0018,
            "Calibri": 0.9984,
            "Times New Roman": 1.0012,
            "Tahoma": 1.0009,
            "Verdana": 1.0015,
            "Courier New": 1.00012,
            "default": 1.00035,
        },
        "CoreText": {
            "Helvetica": 1.00185,
            "San Francisco": 0.99915,
            "Times": 1.00110,
            "Courier": 1.00025,
            "default": 1.00065,
        },
        "FreeType": {
            "default": 1.0,
        },
    }

    @classmethod
    def calibrate_width(cls, raw_width: float, font_family: str, engine: str) -> float:
        table = cls.ENGINE_FACTORS.get(engine, cls.ENGINE_FACTORS["FreeType"])
        font_family_lower = font_family.lower()
        factor = table.get("default", 1.0)
        for name, val in table.items():
            if name != "default" and name.lower() in font_family_lower:
                factor = val
                break
        return round(raw_width * factor, 6)

    @classmethod
    def build_init_script(cls, profile: CoherentDeviceProfile) -> str:
        profile.validate_coherence()
        engine = profile.font_subpixel_engine
        table = cls.ENGINE_FACTORS.get(engine, cls.ENGINE_FACTORS["FreeType"])
        table_json = json.dumps(table)
        cloak_prelude = get_native_cloak_prelude_js()

        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.font.shield');
    if (globalThis[flag]) return;
    Object.defineProperty(globalThis, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    const factors = {table_json};
    const defaultFactor = factors.default || 1.0;

    const origMeasureText = CanvasRenderingContext2D.prototype.measureText;

    const patchedMeasureText = _cortexaCloak(origMeasureText, function(text) {{
        const metrics = origMeasureText.apply(this, arguments);
        const fontStr = (this.font || "").toLowerCase();
        let factor = defaultFactor;

        for (const [family, fVal] of Object.entries(factors)) {{
            if (family !== 'default' && fontStr.includes(family.toLowerCase())) {{
                factor = fVal;
                break;
            }}
        }}

        const adjustedWidth = metrics.width * factor;

        return new Proxy(metrics, {{
            get(target, prop, receiver) {{
                if (prop === 'width') {{
                    return adjustedWidth;
                }}
                const val = Reflect.get(target, prop, receiver);
                if (typeof val === 'function') {{
                    return val.bind(target);
                }}
                return val;
            }}
        }});
    }}, "function measureText() {{ [native code] }}");

    try {{
        Object.defineProperty(CanvasRenderingContext2D.prototype, "measureText", {{
            value: patchedMeasureText,
            writable: true,
            enumerable: true,
            configurable: true
        }});
    }} catch (e) {{
        CanvasRenderingContext2D.prototype.measureText = patchedMeasureText;
    }}
}})();"""
        return js_script

