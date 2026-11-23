"""Cortexa Layer 2 Stealth Engine."""
from __future__ import annotations

from cortexa.stealth.canvas_noise_spoofer import Mulberry32CanvasSpoofer
from cortexa.stealth.cdp_weakmap_shield import CDPWeakMapShield
from cortexa.stealth.clearance_token_pool import (
    ClearanceTokenPool,
    PooledClearanceToken,
)
from cortexa.stealth.directwrite_subpixel_shield import DirectWriteSubpixelShield
from cortexa.stealth.coherent_profiles import (
    CoherentDeviceProfile,
    CoherentProfileLoader,
)
from cortexa.stealth.cookie_warmer import (
    CookieWarmupScheduler,
    ProfileTrustStatus,
    WarmupHop,
)
from cortexa.stealth.dns_doh_resolver import (
    DEFAULT_DOH_ENDPOINTS,
    DoHWirePacket,
    QTYPE_A,
    QTYPE_AAAA,
    QTYPE_HTTPS,
    RFC8484DoHResolver,
)
from cortexa.stealth.geo_coherence import (
    COUNTRY_GEO_REGISTRY,
    GeoCoherenceContext,
    ProxyGeoCoherenceEngine,
)
from cortexa.stealth.hardware_coherent_persona import (
    CoherentPersona,
    HardwareCoherentPersonaGenerator,
    VirtualHardwareSynthesizer,
)
from cortexa.stealth.living_digital_twin import (
    LivingDigitalTwin,
    LivingDigitalTwinManager,
)
from cortexa.stealth.microtask_jit_aligner import (
    JITPacingConfig,
    V8MicrotaskJITAligner,
)
from cortexa.stealth.navigator_mask import NavigatorPropertyMask
from cortexa.stealth.os_tcp_stack_spoofer import (
    OS_TCP_PROFILES,
    OSTCPStackSpoofer,
    TCPStackProfile,
)
from cortexa.stealth.pow_challenge_solver import (
    NativePoWChallengeSolver,
    PoWSolution,
)
from cortexa.stealth.quic_http3_spoofer import (
    QUICHTTP3Spoofer,
    QUICTransportProfile,
)
from cortexa.stealth.subpixel_font_shield import DirectWriteSubpixelFontShield
from cortexa.stealth.v8_stack_shield import V8BytecodeAndStackShield
from cortexa.stealth.virtual_media_devices import VirtualMediaDeviceSynthesizer
from cortexa.stealth.webauthn_virtual_tpm import WebAuthnVirtualTPMBridge
from cortexa.stealth.webgl_shader_spoofer import WebGLVendorRendererSpoofer
from cortexa.stealth.webgl_timing_guard import WebGLTimingAndHeapGuard
from cortexa.stealth.webrtc_context_guard import WebRTCLeakMaskAndAssembler
from cortexa.stealth.worker_sandbox_shield import WorkerUniversalShield
from cortexa.stealth.worker_prototype_shield import (
    WorkerPrototypeSandboxShield,
    WorkerShieldConfig,
)

__all__ = [
    "CDPWeakMapShield",
    "COUNTRY_GEO_REGISTRY",
    "ClearanceTokenPool",
    "CoherentDeviceProfile",
    "CoherentPersona",
    "CoherentProfileLoader",
    "CookieWarmupScheduler",
    "DEFAULT_DOH_ENDPOINTS",
    "DirectWriteSubpixelFontShield",
    "DirectWriteSubpixelShield",
    "DoHWirePacket",
    "GeoCoherenceContext",
    "HardwareCoherentPersonaGenerator",
    "JITPacingConfig",
    "LivingDigitalTwin",
    "LivingDigitalTwinManager",
    "Mulberry32CanvasSpoofer",
    "NativePoWChallengeSolver",
    "NavigatorPropertyMask",
    "OSTCPStackSpoofer",
    "OS_TCP_PROFILES",
    "PoWSolution",
    "PooledClearanceToken",
    "ProfileTrustStatus",
    "ProxyGeoCoherenceEngine",
    "QTYPE_A",
    "QTYPE_AAAA",
    "QTYPE_HTTPS",
    "QUICHTTP3Spoofer",
    "QUICTransportProfile",
    "RFC8484DoHResolver",
    "TCPStackProfile",
    "V8BytecodeAndStackShield",
    "V8MicrotaskJITAligner",
    "VirtualHardwareSynthesizer",
    "VirtualMediaDeviceSynthesizer",
    "WarmupHop",
    "WebAuthnVirtualTPMBridge",
    "WebGLTimingAndHeapGuard",
    "WebGLVendorRendererSpoofer",
    "WebRTCLeakMaskAndAssembler",
    "WorkerPrototypeSandboxShield",
    "WorkerShieldConfig",
    "WorkerUniversalShield",
]
