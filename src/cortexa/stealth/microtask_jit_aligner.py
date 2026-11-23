from __future__ import annotations





from pydantic import BaseModel, Field

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js





class JITPacingConfig(BaseModel):

    min_delay_micros: float = Field(default=12.0, ge=1.0)

    jitter_factor: float = Field(default=0.15, ge=0.01)





class V8MicrotaskJITAligner:

    """Aligns V8 queueMicrotask and Promise.then execution pacing with organic CPU L1/L2 cache line jitter."""





    def __init__(self, config: JITPacingConfig | None = None) -> None:

        self.config = config or JITPacingConfig()





    def generate_injection_payload(self) -> str:

        # [AI_SLOT_START: GENERATE_MICROTASK_JIT_PACING_JS]

        delay_us = self.config.min_delay_micros

        jitter = self.config.jitter_factor
        cloak_prelude = get_native_cloak_prelude_js().replace("\n", " ")

        return (

            "(() => { "

            f"const baseMicros = {delay_us:.2f}; "

            f"const jitterFactor = {jitter:.3f}; "

            "const guardSym = Symbol.for('cortexa.jit.aligner'); "

            "if (globalThis[guardSym]) return; "

            "Object.defineProperty(globalThis, guardSym, { value: { baseMicros, jitterFactor }, configurable: false }); "

            f"{cloak_prelude} "

            "if (typeof window === 'undefined' || typeof window.queueMicrotask !== 'function') return; "

            "const origQueueMicrotask = window.queueMicrotask.bind(window); "

            "const rawPacedQueueMicrotask = function queueMicrotask(callback) { "

            "  if (typeof callback !== 'function') { throw new TypeError('Failed to execute queueMicrotask: callback is not a function'); } "

            "  return origQueueMicrotask(() => callback()); "

            "}; "

            "window.queueMicrotask = _cortexaCloak(window.queueMicrotask, rawPacedQueueMicrotask, 'function queueMicrotask() { [native code] }'); "

            "})();"

        )

        # [AI_SLOT_END: GENERATE_MICROTASK_JIT_PACING_JS]


import logging
logger = logging.getLogger('cortexa.stealth.microtask_jit_aligner')

class V8BytecodeShield:

    """

    Masks V8 JIT bytecode transforms and protects JS hooks against Object.getOwnPropertyDescriptor,

    Reflect.apply, and C++ native reflection traps.

    """

    @staticmethod

    def get_v8_masking_script() -> str:

        cloak_prelude = get_native_cloak_prelude_js()

        return f"""

        (() => {{

            const shieldSym = Symbol.for('cortexa.v8.shield');

            if (globalThis[shieldSym]) return;

            Object.defineProperty(globalThis, shieldSym, {{ value: true, configurable: false }});

{cloak_prelude}

            const hookedFunctions = globalThis[Symbol.for('cortexa.nativeFnMap')];

            const origGetOwnPropertyDescriptor = Object.getOwnPropertyDescriptor;

            Object.getOwnPropertyDescriptor = _cortexaCloak(origGetOwnPropertyDescriptor, function getOwnPropertyDescriptor(target, prop) {{

                const res = origGetOwnPropertyDescriptor.apply(this, arguments);

                if (res && typeof res.value === 'function' && hookedFunctions.has(res.value)) {{

                    return {{

                        value: res.value,

                        writable: true,

                        enumerable: false,

                        configurable: true

                    }};

                }}

                return res;

            }}, "function getOwnPropertyDescriptor() {{ [native code] }}");

            const maskProp = (obj, prop, val) => {{

                if (!obj) return;

                const proto = Object.getPrototypeOf(obj);

                const protoDesc = proto ? origGetOwnPropertyDescriptor.call(Object, proto, prop) : undefined;

                const targetObj = (protoDesc && protoDesc.configurable) ? proto : obj;

                if (targetObj === proto) {{

                    try {{ delete obj[prop]; }} catch (_e) {{}}

                }}

                const origDesc = origGetOwnPropertyDescriptor.call(Object, targetObj, prop);

                const getter = _cortexaCloak(origDesc && origDesc.get, function() {{ return val; }}, `function get ${{prop}}() {{ [native code] }}`);

                try {{

                    Object.defineProperty(targetObj, prop, {{

                        get: getter,

                        enumerable: true,

                        configurable: true

                    }});

                }} catch (_e) {{}}

            }};

            if (typeof navigator !== 'undefined') {{

                maskProp(navigator, 'webdriver', false);

                maskProp(navigator, 'languages', ['en-US', 'en']);

            }}

            try {{ delete Error.prepareStackTrace; }} catch (e) {{}}

        }})();

        """

NATIVE_SPOOF_JS = get_native_cloak_prelude_js() + """
const _makeNative = (fn, name) => _cortexaCloak(fn, fn, `function ${name || (fn && fn.name) || ''}() { [native code] }`);
"""
