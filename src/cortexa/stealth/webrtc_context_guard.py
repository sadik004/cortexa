# File: E:\Cortexa\src\cortexa\stealth\webrtc_context_guard.py
from __future__ import annotations

import json
import re

from cortexa.stealth.canvas_noise_spoofer import Mulberry32CanvasSpoofer
from cortexa.stealth.cdp_weakmap_shield import CDPWeakMapShield, get_native_cloak_prelude_js
from cortexa.stealth.living_digital_twin import LivingDigitalTwin
from cortexa.stealth.navigator_mask import NavigatorPropertyMask
from cortexa.stealth.subpixel_font_shield import DirectWriteSubpixelFontShield
from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield
from cortexa.stealth.virtual_media_devices import VirtualMediaDeviceSynthesizer
from cortexa.stealth.webauthn_virtual_tpm import WebAuthnVirtualTPMBridge
from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer
from cortexa.stealth.worker_sandbox_shield import WorkerUniversalShield


class WebRTCLeakMaskAndAssembler:
    """Sanitizes WebRTC SDP IPv4 leaks and compiles the unified 10-layer stealth init-script."""

    IPV4_REGEX = re.compile(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b")
    IPV6_REGEX = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){2,7}[0-9A-Fa-f]{0,4}(?:%[0-9A-Za-z_.-]+)?|::1\b|(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){1,6}:[0-9A-Fa-f]{1,4}(?:\:[0-9A-Fa-f]{1,4})*", re.IGNORECASE)
    SDP_PREFIXES = ("o=", "a=candidate:", "c=IN IP4", "c=IN IP6", "a=rtcp:")

    @classmethod
    def sanitize_sdp_ips(cls, sdp_text: str, replacement_ip: str = "0.0.0.0") -> str:
        lines = sdp_text.splitlines()
        sanitized_lines = []
        for line in lines:
            if line.startswith(cls.SDP_PREFIXES):
                sanitized_line = cls.IPV4_REGEX.sub(replacement_ip, line)
                sanitized_line = cls.IPV6_REGEX.sub("::", sanitized_line)
                sanitized_lines.append(sanitized_line)
            else:
                sanitized_lines.append(line)
        return "\n".join(sanitized_lines)

    @staticmethod
    def build_webrtc_mask_script(replacement_ip: str = "0.0.0.0") -> str:
        ip_json = json.dumps(replacement_ip)
        cloak_prelude = get_native_cloak_prelude_js()
        js_script = f"""(() => {{
    'use strict';

    const flagSym = Symbol.for('cortexa.webrtcShield');
    if (window[flagSym]) return;
    Object.defineProperty(window, flagSym, {{ value: true, configurable: true }});
{cloak_prelude}

    if (typeof window.RTCPeerConnection !== 'undefined') {{
        const origCreateOffer = RTCPeerConnection.prototype.createOffer;
        const origCreateAnswer = RTCPeerConnection.prototype.createAnswer;
        const ipv4Regex = /\\b(?:[0-9]{{1,3}}\\.){{3}}[0-9]{{1,3}}\\b/g;
        const ipv6Regex = /(?:[0-9A-Fa-f]{{1,4}}:){{2,7}}[0-9A-Fa-f]{{0,4}}|::1\\b|(?:[0-9A-Fa-f]{{1,4}}:){{1,6}}:[0-9A-Fa-f]{{1,4}}/g;
        const repIp = {ip_json};
        const sdpPrefixes = ["o=", "a=candidate:", "c=IN IP4", "c=IN IP6", "a=rtcp:"];

        function sanitizeSdp(sdp) {{
            if (typeof sdp !== 'string') return sdp;
            return sdp.split('\\n').map(line => {{
                for (let i = 0; i < sdpPrefixes.length; i++) {{
                    if (line.startsWith(sdpPrefixes[i])) {{
                        return line.replace(ipv4Regex, repIp).replace(ipv6Regex, '::');
                    }}
                }}
                return line;
            }}).join('\\n');
        }}

        function wrapSdpMethod(origFn, fnName) {{
            if (typeof origFn !== 'function') return origFn;
            const patched = _cortexaCloak(origFn, function() {{
                const promise = origFn.apply(this, arguments);
                return promise.then(desc => {{
                    if (desc && desc.sdp) {{
                        const maskedSdp = sanitizeSdp(desc.sdp);
                        return new Proxy(desc, {{
                            get(target, prop, receiver) {{
                                if (prop === 'sdp') return maskedSdp;
                                const val = Reflect.get(target, prop, receiver);
                                return typeof val === 'function' ? val.bind(target) : val;
                            }}
                        }});
                    }}
                    return desc;
                }});
            }}, `function ${{fnName}}() {{ [native code] }}`);
            try {{
                Object.defineProperty(RTCPeerConnection.prototype, fnName, {{
                    value: patched,
                    writable: true,
                    enumerable: false,
                    configurable: true
                }});
            }} catch (e) {{
                RTCPeerConnection.prototype[fnName] = patched;
            }}
        }}

        wrapSdpMethod(origCreateOffer, "createOffer");
        wrapSdpMethod(origCreateAnswer, "createAnswer");

        const origAddEventListener = RTCPeerConnection.prototype.addEventListener;
        if (typeof origAddEventListener === 'function') {{
            const patchedAddEventListener = _cortexaCloak(origAddEventListener, function(type, listener, options) {{
                if (type === 'icecandidate' && typeof listener === 'function') {{
                    const wrappedListener = function(ev) {{
                        if (ev && ev.candidate && ev.candidate.candidate && ipv4Regex.test(ev.candidate.candidate)) {{
                            return;
                        }}
                        return listener.apply(this, arguments);
                    }};
                    return origAddEventListener.call(this, type, wrappedListener, options);
                }}
                return origAddEventListener.apply(this, arguments);
            }}, "function addEventListener() {{ [native code] }}");
            try {{
                Object.defineProperty(RTCPeerConnection.prototype, "addEventListener", {{
                    value: patchedAddEventListener,
                    writable: true,
                    enumerable: false,
                    configurable: true
                }});
            }} catch (e) {{}}
        }}
    }}
}})();"""
        return js_script

    @classmethod
    def compile_master_stealth_script(
        cls,
        twin: LivingDigitalTwin,
        proxy_exit_ip: str = "0.0.0.0",
    ) -> str:
        twin.hardware_profile.validate_coherence()
        hp = twin.hardware_profile
        seed = twin.canvas_seed

        # Exact dependency order: CDPWeakMapShield first!
        scripts = [
            CDPWeakMapShield.build_init_script(),
            V8BytecodeAndStackShield.build_init_script(),
            NavigatorPropertyMask.build_init_script(hp),
            Mulberry32CanvasSpoofer.build_init_script(seed),
            WebGLVendorRendererSpoofer.build_init_script(hp),
            WorkerUniversalShield.build_init_script(hp),
            DirectWriteSubpixelFontShield.build_init_script(hp),
            VirtualMediaDeviceSynthesizer.build_init_script(hp, seed),
            WebAuthnVirtualTPMBridge.build_init_script(),
            cls.build_webrtc_mask_script(proxy_exit_ip),
        ]
        return "\n\n".join(scripts)

