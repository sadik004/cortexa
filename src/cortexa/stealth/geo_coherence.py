from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Dict, List, Tuple

from cortexa.stealth.cdp_weakmap_shield import get_native_cloak_prelude_js


COUNTRY_GEO_REGISTRY: Dict[str, Tuple[str, str, float, float, int]] = {
    "US": ("America/New_York", "en-US", 40.7128, -74.0060, 300),
    "GB": ("Europe/London", "en-GB", 51.5074, -0.1278, 0),
    "UK": ("Europe/London", "en-GB", 51.5074, -0.1278, 0),
    "DE": ("Europe/Berlin", "de-DE", 52.5200, 13.4050, -60),
    "FR": ("Europe/Paris", "fr-FR", 48.8566, 2.3522, -60),
    "JP": ("Asia/Tokyo", "ja-JP", 35.6762, 139.6503, -540),
    "SG": ("Asia/Singapore", "en-SG", 1.3521, 103.8198, -480),
    "BD": ("Asia/Dhaka", "bn-BD", 23.8103, 90.4125, -360),
    "CA": ("America/Toronto", "en-CA", 43.6532, -79.3832, 300),
    "AU": ("Australia/Sydney", "en-AU", -33.8688, 151.2093, -600),
    "IN": ("Asia/Kolkata", "en-IN", 19.0760, 72.8777, -330),
    "BR": ("America/Sao_Paulo", "pt-BR", -23.5505, -46.6333, 180),
    "KR": ("Asia/Seoul", "ko-KR", 37.5665, 126.9780, -540),
    "NL": ("Europe/Amsterdam", "nl-NL", 52.3676, 4.9041, -60),
    "ES": ("Europe/Madrid", "es-ES", 40.4168, -3.7038, -60),
    "IT": ("Europe/Rome", "it-IT", 41.9028, 12.4964, -60),
    "MX": ("America/Mexico_City", "es-MX", 19.4326, -99.1332, 360),
    "SE": ("Europe/Stockholm", "sv-SE", 59.3293, 18.0686, -60),
    "CH": ("Europe/Zurich", "de-CH", 47.3769, 8.5417, -60),
    "PL": ("Europe/Warsaw", "pl-PL", 52.2297, 21.0122, -60),
    "AE": ("Asia/Dubai", "ar-AE", 25.2048, 55.2708, -240),
}


@dataclass(frozen=True)
class GeoCoherenceContext:
    country_code: str
    timezone_id: str
    primary_locale: str
    languages: List[str]
    accept_language_header: str
    latitude: float
    longitude: float
    accuracy_meters: float
    utc_offset_minutes: int


class ProxyGeoCoherenceEngine:
    """Synchronizes browser timezone, BCP 47 locales, Accept-Language headers, and GPS coordinates with proxy exit IP geography."""

    def resolve_geo_context(
        self, country_code: str = "US", session_seed: int = 42069
    ) -> GeoCoherenceContext:
        cc = (country_code or "US").strip().upper()
        if cc in COUNTRY_GEO_REGISTRY:
            tz_id, locale, base_lat, base_lon, offset_min = COUNTRY_GEO_REGISTRY[cc]
        else:
            cc = "US"
            tz_id, locale, base_lat, base_lon, offset_min = COUNTRY_GEO_REGISTRY["US"]
        lang_short = locale.split("-")[0]
        langs: List[str] = [locale]
        if lang_short != locale:
            langs.append(lang_short)
        if "en-US" not in langs:
            langs.append("en-US")
        if "en" not in langs:
            langs.append("en")

        header_parts: List[str] = [langs[0]]
        for idx, lg in enumerate(langs[1:], start=1):
            q_val = max(0.5, round(1.0 - idx * 0.1, 1))
            header_parts.append(f"{lg};q={q_val}")
        accept_lang = ",".join(header_parts)

        digest = hashlib.sha256(f"{cc}:{session_seed}".encode("utf-8")).digest()
        lat_jitter = ((digest[0] / 255.0) - 0.5) * 0.02
        lon_jitter = ((digest[1] / 255.0) - 0.5) * 0.02
        acc = round(12.0 + (digest[2] / 255.0) * 18.0, 2)

        return GeoCoherenceContext(
            country_code=cc,
            timezone_id=tz_id,
            primary_locale=locale,
            languages=langs,
            accept_language_header=accept_lang,
            latitude=round(base_lat + lat_jitter, 6),
            longitude=round(base_lon + lon_jitter, 6),
            accuracy_meters=acc,
            utc_offset_minutes=offset_min,
        )

    @staticmethod
    def build_geo_injection_script(ctx: GeoCoherenceContext) -> str:
        langs_json = json.dumps(ctx.languages)
        primary_json = json.dumps(ctx.primary_locale)
        tz_json = json.dumps(ctx.timezone_id)
        cloak_prelude = get_native_cloak_prelude_js()
        return f"""
(() => {{
    const flagSym = Symbol.for('cortexa.geoCoherence');
    if (window[flagSym]) return;
    Object.defineProperty(window, flagSym, {{ value: true, configurable: true }});
{cloak_prelude}
    const navProto = Object.getPrototypeOf(navigator);
    const origLangDesc = Object.getOwnPropertyDescriptor(navProto, 'language');
    const origLangsDesc = Object.getOwnPropertyDescriptor(navProto, 'languages');
    const langGetter = _cortexaCloak(origLangDesc && origLangDesc.get, () => {primary_json}, "function get language() {{ [native code] }}");
    const langsGetter = _cortexaCloak(origLangsDesc && origLangsDesc.get, () => Object.freeze({langs_json}), "function get languages() {{ [native code] }}");
    try {{
        delete navigator.language;
        Object.defineProperty(navProto, 'language', {{ get: langGetter, enumerable: true, configurable: true }});
    }} catch (_e) {{
        Object.defineProperty(navigator, 'language', {{ get: langGetter, configurable: true }});
    }}
    try {{
        delete navigator.languages;
        Object.defineProperty(navProto, 'languages', {{ get: langsGetter, enumerable: true, configurable: true }});
    }} catch (_e) {{
        Object.defineProperty(navigator, 'languages', {{ get: langsGetter, configurable: true }});
    }}
    const origTzOffset = Date.prototype.getTimezoneOffset;
    Date.prototype.getTimezoneOffset = _cortexaCloak(origTzOffset, function getTimezoneOffset() {{ return {ctx.utc_offset_minutes}; }}, "function getTimezoneOffset() {{ [native code] }}");
    const OrigDTF = Intl.DateTimeFormat;
    const explicitTzWeakMap = new WeakMap();
    const origResolved = Intl.DateTimeFormat.prototype.resolvedOptions;
    const WrappedDTF = _cortexaCloakCtor(OrigDTF, {{
        construct(Target, args, newTarget) {{
            const [locales, options] = args || [];
            const inst = Reflect.construct(Target, args, newTarget);
            if (options && typeof options.timeZone === 'string' && options.timeZone.length > 0) {{
                explicitTzWeakMap.set(inst, options.timeZone);
            }}
            return inst;
        }},
        apply(Target, thisArg, args) {{
            const [locales, options] = args || [];
            const inst = Reflect.apply(Target, thisArg, args);
            if (options && typeof options.timeZone === 'string' && options.timeZone.length > 0) {{
                explicitTzWeakMap.set(inst, options.timeZone);
            }}
            return inst;
        }}
    }}, "function DateTimeFormat() {{ [native code] }}");
    Intl.DateTimeFormat = WrappedDTF;
    Intl.DateTimeFormat.prototype.resolvedOptions = _cortexaCloak(origResolved, function resolvedOptions() {{
        const res = origResolved.call(this);
        res.timeZone = explicitTzWeakMap.get(this) || {tz_json};
        res.locale = {primary_json};
        return res;
    }}, "function resolvedOptions() {{ [native code] }}");
}})();
""".strip()

