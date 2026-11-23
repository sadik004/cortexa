"""Runtime orchestrators, clearance handoff bridges, multi-tab swarm pools, puzzle solvers, audio captcha decoders, proxy fraud scorers, form auth agents, bandwidth savers, and OOPIF frame bridges."""
from __future__ import annotations

from cortexa.runtime.audio_captcha_solver import (
    AudioSegmentFeatures,
    OfflineAudioChallengeDecoder,
)
from cortexa.runtime.backpressure_controller import (
    ConcurrencyGrant,
    DynamicBackpressureController,
    WatermarkConfig,
)
from cortexa.runtime.bandwidth_saver import (
    AntiBotSafeBandwidthSaver,
    BLOCKED_EXTENSIONS,
    BLOCKED_RESOURCE_TYPES,
    BLOCKED_TRACKER_DOMAINS,
    PROTECTED_SECURITY_TOKENS,
    RouteInterceptionDecision,
)
from cortexa.runtime.captcha_loop_breaker import (
    CAPTCHAInfiniteLoopBreaker,
    LoopReport,
    StatefulEvasionTracker,
)
from cortexa.runtime.chromium_memory_pid import (
    ChromiumMemoryPIDController,
    OSResourceGuard,
    PIDActionReport,
    PIDConfig,
)
from cortexa.runtime.clearance_handoff import (
    ClearanceHandoffBridge,
    ClearanceLease,
    HandoffTicket,
)
from cortexa.runtime.form_auth_agent import CognitiveFormAuthAgent
from cortexa.runtime.oopif_frame_bridge import (
    CDPCommandEnvelope,
    OOPIFFrameBridge,
    UnifiedSubframeTarget,
)
from cortexa.runtime.proxy_fraud_scorer import (
    KNOWN_DATACENTER_ASNS,
    ProxyFraudScorer,
    ProxyRiskVerdict,
    ProxyTelemetryInput,
)
from cortexa.runtime.puzzle_solver import (
    LocalSliderPuzzleSolver,
    SliderDragStep,
    SliderPuzzleSolution,
)
from cortexa.runtime.swarm_pool import (
    ChromiumMemoryPIDGovernor,
    MultiTabSwarmPool,
    PIDMemoryDecision,
    SwarmTaskItem,
)

from cortexa.runtime.kernel_input_bridge import (
    FPGAPCIeDMAHardwareBridge,
    HardwareEventRecord,
    OSKernelHardwareInputBridge,
)
from cortexa.runtime.resilience_subsystem import (
    DistributedIdempotencyQueue,
    DomainSessionAffinityRouter,
    QueuedTaskItem,
    SystemicErrorTaxonomy,
)

__all__ = [
    "AntiBotSafeBandwidthSaver",
    "AudioSegmentFeatures",
    "BLOCKED_EXTENSIONS",
    "BLOCKED_RESOURCE_TYPES",
    "BLOCKED_TRACKER_DOMAINS",
    "CAPTCHAInfiniteLoopBreaker",
    "CDPCommandEnvelope",
    "ChromiumMemoryPIDController",
    "ChromiumMemoryPIDGovernor",
    "ClearanceHandoffBridge",
    "ClearanceLease",
    "CognitiveFormAuthAgent",
    "ConcurrencyGrant",
    "DistributedIdempotencyQueue",
    "DomainSessionAffinityRouter",
    "DynamicBackpressureController",
    "FPGAPCIeDMAHardwareBridge",
    "HandoffTicket",
    "HardwareEventRecord",
    "KNOWN_DATACENTER_ASNS",
    "LocalSliderPuzzleSolver",
    "LoopReport",
    "MultiTabSwarmPool",
    "OOPIFFrameBridge",
    "OSKernelHardwareInputBridge",
    "OSResourceGuard",
    "OfflineAudioChallengeDecoder",
    "PIDActionReport",
    "PIDConfig",
    "PIDMemoryDecision",
    "PROTECTED_SECURITY_TOKENS",
    "ProxyFraudScorer",
    "ProxyRiskVerdict",
    "ProxyTelemetryInput",
    "QueuedTaskItem",
    "RouteInterceptionDecision",
    "SliderDragStep",
    "SliderPuzzleSolution",
    "StatefulEvasionTracker",
    "SwarmTaskItem",
    "SystemicErrorTaxonomy",
    "UnifiedSubframeTarget",
    "WatermarkConfig",
]
