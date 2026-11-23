# File: E:\Cortexa\src\cortexa\stealth\cdp_weakmap_shield.py
from __future__ import annotations


def get_native_cloak_prelude_js() -> str:
    """Return an idempotent, cross-realm safe Proxy+WeakMap native cloak prelude."""
    return r"""const _cMapSym = Symbol.for('cortexa.nativeFnMap');
const _cRegSym = Symbol.for('cortexa.registerNativeFn');
if (!globalThis[_cMapSym]) {
    const _map = new WeakMap();
    Object.defineProperty(globalThis, _cMapSym, {
        value: _map,
        writable: false,
        enumerable: false,
        configurable: true
    });
    const _origToString = Function.prototype.toString;
    const _pxToString = new Proxy(_origToString, {
        apply(target, thisArg, args) {
            if (thisArg === _pxToString) {
                return "function toString() { [native code] }";
            }
            if (_map.has(thisArg)) {
                return _map.get(thisArg);
            }
            if (typeof _origToString === 'function') {
                return Reflect.apply(_origToString, thisArg, args);
            }
            return "function () { [native code] }";
        }
    });
    _map.set(_pxToString, "function toString() { [native code] }");
    try {
        Object.defineProperty(Function.prototype, 'toString', {
            value: _pxToString,
            writable: true,
            enumerable: false,
            configurable: true
        });
    } catch (e) {}
}
if (!globalThis[_cRegSym]) {
    const _regFn = function(origFn, implFn, nativeSig) {
        const target = typeof origFn === 'function' ? origFn : implFn;
        const wrapped = new Proxy(target, {
            apply(_t, thisArg, args) {
                return Reflect.apply(implFn, thisArg, args);
            }
        });
        const sig = nativeSig || `function ${(origFn && origFn.name) || implFn.name || ''}() { [native code] }`;
        globalThis[_cMapSym].set(wrapped, sig);
        if (typeof window !== 'undefined' && typeof window.__cortexaRegisterNativeFn === 'function') {
            const cleanName = sig.replace(/^function\s+/, '').replace(/\(.*$/, '').trim();
            window.__cortexaRegisterNativeFn(wrapped, cleanName);
        }
        return wrapped;
    };
    Object.defineProperty(globalThis, _cRegSym, {
        value: _regFn,
        writable: false,
        enumerable: false,
        configurable: true
    });
}
const _cCtorSym = Symbol.for('cortexa.registerNativeCtor');
if (!globalThis[_cCtorSym]) {
    const _regCtor = function(origCtor, ctorHandler, nativeSig) {
        if (typeof origCtor !== 'function') return origCtor;
        const wrapped = new Proxy(origCtor, ctorHandler);
        const sig = nativeSig || `function ${origCtor.name || ''}() { [native code] }`;
        globalThis[_cMapSym].set(wrapped, sig);
        if (typeof window !== 'undefined' && typeof window.__cortexaRegisterNativeFn === 'function') {
            const cleanName = sig.replace(/^function\s+/, '').replace(/\(.*$/, '').trim();
            window.__cortexaRegisterNativeFn(wrapped, cleanName);
        }
        return wrapped;
    };
    Object.defineProperty(globalThis, _cCtorSym, {
        value: _regCtor,
        writable: false,
        enumerable: false,
        configurable: true
    });
}
const _cortexaCloak = globalThis[_cRegSym];
const _cortexaCloakCtor = globalThis[_cCtorSym];"""


class CDPWeakMapShield:
    """Neutralizes CDP Runtime.enable console getter traps and provides WeakMap Function.toString cloaking."""

    @staticmethod
    def build_init_script() -> str:
        cloak_prelude = get_native_cloak_prelude_js()
        js_script = f"""(() => {{
    'use strict';

    // 1. WeakMap Native Function Cloak (cross-realm Proxy safe)
{cloak_prelude}
    const maskedFns = globalThis[Symbol.for('cortexa.nativeFnMap')];

    // Expose registration helper to stealth layers (non-enumerable on window)
    const registerFn = (fn, name) => {{
        if (typeof fn === 'function') {{
            const label = name || fn.name || '';
            maskedFns.set(fn, label.startsWith('function ') ? label : `function ${{label}}() {{ [native code] }}`);
        }}
        return fn;
    }};
    try {{
        Object.defineProperty(window, '__cortexaRegisterNativeFn', {{
            value: registerFn,
            writable: true,
            enumerable: false,
            configurable: true
        }});
    }} catch (e) {{
        try {{
            Object.defineProperty(globalThis, '__cortexaRegisterNativeFn', {{
                value: registerFn,
                writable: true,
                enumerable: false,
                configurable: true
            }});
        }} catch (_err) {{}}
    }}

    // Cross-realm iframe protection: ensure same-origin iframes share cloaked toString
    try {{
        const origContentWindowDesc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, 'contentWindow');
        if (origContentWindowDesc && origContentWindowDesc.get) {{
            const cwGetter = _cortexaCloak(origContentWindowDesc.get, function() {{
                const cw = origContentWindowDesc.get.call(this);
                if (cw && cw.Function && cw.Function.prototype && cw.Function.prototype.toString !== Function.prototype.toString) {{
                    try {{
                        cw.Function.prototype.toString = Function.prototype.toString;
                    }} catch (err) {{}}
                }}
                return cw;
            }}, "function get contentWindow() {{ [native code] }}");
            Object.defineProperty(HTMLIFrameElement.prototype, 'contentWindow', {{
                get: cwGetter,
                enumerable: origContentWindowDesc.enumerable,
                configurable: true
            }});
        }}
    }} catch (e) {{}}

    // Filter internal stealth flags from window reflection to guarantee 0 leaked globals
    try {{
        const origGOPN = Object.getOwnPropertyNames;
        Object.getOwnPropertyNames = _cortexaCloak(origGOPN, function getOwnPropertyNames(obj) {{
            const names = origGOPN.call(Object, obj);
            if (obj === window || (typeof globalThis !== 'undefined' && obj === globalThis)) {{
                return names.filter(n => !n.startsWith('__cortexa') && !n.startsWith('__v8_') && !n.startsWith('__veil') && !n.startsWith('__worker') && !n.startsWith('__canvas'));
            }}
            return names;
        }}, "function getOwnPropertyNames() {{ [native code] }}");
    }} catch (e) {{}}
    try {{
        if (typeof Reflect !== 'undefined' && Reflect.ownKeys) {{
            const origOwnKeys = Reflect.ownKeys;
            Reflect.ownKeys = _cortexaCloak(origOwnKeys, function ownKeys(target) {{
                const keys = origOwnKeys.call(Reflect, target);
                if (target === window || (typeof globalThis !== 'undefined' && target === globalThis)) {{
                    return keys.filter(k => typeof k === 'symbol' || (!k.startsWith('__cortexa') && !k.startsWith('__v8_') && !k.startsWith('__veil') && !k.startsWith('__worker') && !k.startsWith('__canvas')));
                }}
                return keys;
            }}, "function ownKeys() {{ [native code] }}");
        }}
    }} catch (e) {{}}

    // 2. CDP Runtime.enable Console Getter Trap Neutralizer
    function hasGetterTrap(arg) {{
        if (arg === null || (typeof arg !== 'object' && typeof arg !== 'function')) {{
            return false;
        }}
        try {{
            const descStack = Object.getOwnPropertyDescriptor(arg, "stack");
            if (descStack && typeof descStack.get === 'function') {{
                return true;
            }}
            const descId = Object.getOwnPropertyDescriptor(arg, "id");
            if (descId && typeof descId.get === 'function') {{
                return true;
            }}
        }} catch (e) {{
            return true;
        }}
        return false;
    }}

    const consoleMethods = ["log", "debug", "info", "warn", "error", "table", "dir"];
    for (const m of consoleMethods) {{
        if (typeof console[m] === 'function') {{
            const origMethod = console[m];
            const wrappedMethod = _cortexaCloak(origMethod, function(...args) {{
                for (let i = 0; i < args.length; i++) {{
                    if (hasGetterTrap(args[i])) {{
                        return undefined;
                    }}
                }}
                return origMethod.apply(console, args);
            }}, `function ${{m}}() {{ [native code] }}`);

            try {{
                Object.defineProperty(console, m, {{
                    value: wrappedMethod,
                    writable: true,
                    enumerable: true,
                    configurable: true
                }});
            }} catch (e) {{
                console[m] = wrappedMethod;
            }}
        }}
    }}

    // 3. Remove CDC / Selenium / Automated Driver artifacts
    const cdcRegex = /^(\\$cdc_|cdc_[a-zA-Z0-9]+)/;
    try {{
        const propNames = Object.getOwnPropertyNames(window);
        for (let i = 0; i < propNames.length; i++) {{
            const prop = propNames[i];
            if (cdcRegex.test(prop) || prop.includes("cdc_")) {{
                try {{
                    delete window[prop];
                }} catch (e) {{}}
            }}
        }}
    }} catch (e) {{}}
}})();"""
        return js_script
