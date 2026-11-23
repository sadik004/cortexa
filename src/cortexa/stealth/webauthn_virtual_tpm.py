# File: E:\Cortexa\src\cortexa\stealth\webauthn_virtual_tpm.py
from __future__ import annotations

from typing import Any, Dict

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js


class WebAuthnVirtualTPMBridge:
    """Configures Chromium CDP CTAP2 Virtual Authenticator and PublicKeyCredential readiness."""

    @staticmethod
    def get_cdp_authenticator_options() -> Dict[str, Any]:
        return {
            "options": {
                "protocol": "ctap2",
                "transport": "internal",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        }

    @classmethod
    def attach_to_cdp_session(cls, cdp_session: Any) -> str:
        cdp_session.send("WebAuthn.enable", {"enableUI": False})
        resp = cdp_session.send("WebAuthn.addVirtualAuthenticator", cls.get_cdp_authenticator_options())
        return str(resp.get("authenticatorId", ""))

    @staticmethod
    def build_init_script() -> str:
        cloak_prelude = get_native_cloak_prelude_js()
        js_script = f"""(() => {{
    'use strict';

    const flag = Symbol.for('cortexa.webauthn.active');
    if (globalThis[flag]) return;
    Object.defineProperty(globalThis, flag, {{ value: true, configurable: false, enumerable: false }});
{cloak_prelude}

    if (typeof window.PublicKeyCredential !== 'undefined') {{
        const origUVPA = PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable;
        const isUserVerifyingPlatformAuthenticatorAvailable = _cortexaCloak(origUVPA, function() {{
            return Promise.resolve(true);
        }}, "function isUserVerifyingPlatformAuthenticatorAvailable() {{ [native code] }}");
        const origCMA = PublicKeyCredential.isConditionalMediationAvailable;
        const isConditionalMediationAvailable = _cortexaCloak(origCMA, function() {{
            return Promise.resolve(true);
        }}, "function isConditionalMediationAvailable() {{ [native code] }}");

        try {{
            Object.defineProperty(PublicKeyCredential, "isUserVerifyingPlatformAuthenticatorAvailable", {{
                value: isUserVerifyingPlatformAuthenticatorAvailable,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable = isUserVerifyingPlatformAuthenticatorAvailable;
        }}

        try {{
            Object.defineProperty(PublicKeyCredential, "isConditionalMediationAvailable", {{
                value: isConditionalMediationAvailable,
                writable: true,
                enumerable: true,
                configurable: true
            }});
        }} catch (e) {{
            PublicKeyCredential.isConditionalMediationAvailable = isConditionalMediationAvailable;
        }}
    }}
}})();"""
        return js_script

