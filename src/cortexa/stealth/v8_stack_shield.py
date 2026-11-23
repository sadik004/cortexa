# File: E:\Cortexa\src\cortexa\stealth\v8_stack_shield.py
from __future__ import annotations

import json
from typing import Tuple

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js


class V8BytecodeAndStackShield:
    """Sanitizes V8 Error.prototype.stack and Error.prepareStackTrace CallSites against automation leaks."""

    FORBIDDEN_FRAME_MARKERS: Tuple[str, ...] = (
        "__playwright_evaluation_script__",
        "UtilityScript",
        "pptr:",
        "cdp_weakmap_shield",
        "__cortexa",
    )

    @classmethod
    def build_init_script(cls) -> str:
        markers_json = json.dumps(list(cls.FORBIDDEN_FRAME_MARKERS))
        cloak_prelude = get_native_cloak_prelude_js()
        js_script = f"""(() => {{
    'use strict';

{cloak_prelude}
    const forbidden = {markers_json};

    function isTainted(val) {{
        if (!val || typeof val !== 'string') return false;
        for (let i = 0; i < forbidden.length; i++) {{
            if (val.includes(forbidden[i])) return true;
        }}
        return false;
    }}

    // 1. Wrap Object.getOwnPropertyDescriptor(Error.prototype, "stack").get
    try {{
        const stackDesc = Object.getOwnPropertyDescriptor(Error.prototype, "stack");
        if (stackDesc && typeof stackDesc.get === 'function') {{
            const origStackGetter = stackDesc.get;
            const sanitizedStackGetter = _cortexaCloak(origStackGetter, function() {{
                const rawStack = origStackGetter.call(this);
                if (typeof rawStack !== 'string') return rawStack;
                const lines = rawStack.split('\\n');
                const cleanLines = lines.filter(line => !isTainted(line));
                return cleanLines.join('\\n');
            }}, "function get stack() {{ [native code] }}");

            Object.defineProperty(Error.prototype, "stack", {{
                get: sanitizedStackGetter,
                set: stackDesc.set,
                enumerable: stackDesc.enumerable,
                configurable: stackDesc.configurable
            }});
        }}
    }} catch (e) {{}}

    // 2. Wrap Error.prepareStackTrace for structured CallSite[] filtering
    let userPrepareStackTrace = undefined;
    let wrappedUserFn = undefined;

    const wrapUserHook = function(fn) {{
        if (typeof fn !== 'function') return fn;
        const hook = function(error, structuredStackTrace) {{
            let filtered = structuredStackTrace;
            if (Array.isArray(structuredStackTrace)) {{
                filtered = structuredStackTrace.filter(cs => {{
                    try {{
                        const fileName = typeof cs.getFileName === 'function' ? cs.getFileName() : "";
                        const fnName = typeof cs.getFunctionName === 'function' ? cs.getFunctionName() : "";
                        return !isTainted(fileName) && !isTainted(fnName);
                    }} catch (err) {{
                        return true;
                    }}
                }});
            }}
            return fn.call(Error, error, filtered);
        }};
        try {{
            if (globalThis[_cMapSym]) {{
                globalThis[_cMapSym].set(hook, Function.prototype.toString.call(fn));
            }}
        }} catch (e) {{}}
        return hook;
    }};

    try {{
        const origPrepDesc = Object.getOwnPropertyDescriptor(Error, "prepareStackTrace");
        const prepGetter = _cortexaCloak(origPrepDesc && origPrepDesc.get, function() {{
            return userPrepareStackTrace ? wrappedUserFn : undefined;
        }}, "function get prepareStackTrace() {{ [native code] }}");
        const prepSetter = _cortexaCloak(origPrepDesc && origPrepDesc.set, function(fn) {{
            userPrepareStackTrace = fn;
            wrappedUserFn = wrapUserHook(fn);
        }}, "function set prepareStackTrace() {{ [native code] }}");
        Object.defineProperty(Error, "prepareStackTrace", {{
            get: prepGetter,
            set: prepSetter,
            enumerable: false,
            configurable: true
        }});
    }} catch (e) {{}}
}})();"""
        return js_script

