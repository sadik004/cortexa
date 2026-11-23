"""Atomic Temporal DOM Honeypot & Invisible Bot-Trap Shield."""

from __future__ import annotations





from dataclasses import dataclass, field

from typing import List









TRAP_URL_PATTERNS = (

    "/honeypot",

    "/bot-trap",

    "/spider-trap",

    "/blackhole",

    "/hidden-node",

    "trap=true",

    "honeypot=1",

)









@dataclass(frozen=True)

class DOMElementSnapshot:

    tag_name: str

    href: str = ""

    width: float = 100.0

    height: float = 30.0

    left: float = 10.0

    top: float = 10.0

    display: str = "inline-block"

    visibility: str = "visible"

    opacity: float = 1.0

    pointer_events: str = "auto"

    aria_hidden: bool = False

    tabindex: int = 0

    occluded_by_overlay: bool = False

    font_size_px: float = 14.0

    clip_hidden: bool = False

    color_transparent: bool = False









@dataclass(frozen=True)

class HoneypotAuditVerdict:

    is_honeypot: bool

    risk_score: float

    reasons: List[str] = field(default_factory=list)









class HoneypotIsolationGuard:

    """Evaluates DOM element geometry, CSS computed styles, and runtime JS hit-testing to block honeypot traps."""





    def evaluate_element(self, snap: DOMElementSnapshot) -> HoneypotAuditVerdict:

        reasons: List[str] = []

        if snap.width < 2.0 or snap.height < 2.0:

            reasons.append("ZERO_OR_SUBPIXEL_DIMENSIONS")

        if snap.display.lower() in ("none", "hidden"):

            reasons.append("CSS_DISPLAY_NONE")

        if snap.visibility.lower() in ("hidden", "collapse", "none"):

            reasons.append("CSS_VISIBILITY_HIDDEN")

        if float(snap.opacity) <= 0.05:

            reasons.append("TRANSPARENT_OPACITY_TRAP")

            reasons.append("TRANSPARENT_OPACITY")

        if snap.pointer_events.lower() == "none":

            reasons.append("POINTER_EVENTS_NONE")

        if (snap.left + snap.width) <= 0.0 or (snap.top + snap.height) <= 0.0 or snap.left >= 9999.0 or snap.top >= 9999.0:

            reasons.append("OFFSCREEN_NEGATIVE_COORDINATES")

        if float(snap.font_size_px) <= 0.0:

            reasons.append("ZERO_FONT_SIZE_TRAP")

        if snap.clip_hidden:

            reasons.append("CLIP_PATH_HIDDEN_TRAP")

        if snap.color_transparent:

            reasons.append("TRANSPARENT_TEXT_TRAP")

        if snap.aria_hidden and snap.tabindex < 0:

            reasons.append("ARIA_HIDDEN_NEGATIVE_TABINDEX")

        if snap.occluded_by_overlay:

            reasons.append("OCCLUDED_BY_HIT_TEST_OVERLAY")

        low_href = snap.href.lower()

        if any(pat in low_href for pat in TRAP_URL_PATTERNS):

            reasons.append("HONEYPOT_URL_SIGNATURE")

            reasons.append("HIDDEN_URL_SIGNATURE")





        is_trap = len(reasons) > 0

        distinct_flaws = len(

            set(reasons) - {"TRANSPARENT_OPACITY", "HIDDEN_URL_SIGNATURE"}

        )

        risk = min(1.0, round(distinct_flaws * 0.35, 4)) if is_trap else 0.0

        return HoneypotAuditVerdict(

            is_honeypot=is_trap,

            risk_score=risk,

            reasons=reasons,

        )





    def filter_safe_elements(

        self, elements: List[DOMElementSnapshot]

    ) -> List[DOMElementSnapshot]:

        return [el for el in elements if not self.evaluate_element(el).is_honeypot]





    @staticmethod

    def get_runtime_js_guard() -> str:

        return """

(() => {

    const sym = Symbol.for('cortexa.honeypot.guard');

    if (typeof globalThis[sym] === 'function') return globalThis[sym];

    const isHoneypot = (el) => {

        if (!el) return true;

        const rect = el.getBoundingClientRect();

        const style = window.getComputedStyle(el);

        if (rect.width < 2 || rect.height < 2) return true;

        if (style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity) <= 0.05) return true;

        if (style.pointerEvents === "none") return true;

        if (parseFloat(style.fontSize) === 0 || style.clipPath === "inset(100%)") return true;

        if (rect.right <= 0 || rect.bottom <= 0 || rect.left > window.innerWidth || rect.top > window.innerHeight || rect.left >= 9999 || rect.top >= 9999) return true;

        const cx = rect.left + rect.width / 2;

        const cy = rect.top + rect.height / 2;

        const topEl = document.elementFromPoint(cx, cy);

        if (topEl && !el.contains(topEl) && !topEl.contains(el)) return true;

        return false;

    };

    Object.defineProperty(globalThis, sym, { value: isHoneypot, configurable: false });

    return isHoneypot;

})();

""".strip()
