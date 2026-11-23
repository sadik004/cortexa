"""Cortexa Layer 3 Kinematics Engine."""
from __future__ import annotations

from cortexa.kinematics.biometric_distribution_validator import (
    BiometricDistributionValidator,
    ValidationReport,
)
from cortexa.kinematics.gaze_physics import (
    CognitiveGazePhysics,
    GazeConfig,
    GazeFixation,
    NewtonianGazeEngine,
)
from cortexa.kinematics.neuromuscular_tremor import (
    CostelloSaccadicBezierEngine,
    NeuromuscularTremorEngine,
    TrajectoryPoint,
    TremorConfig,
)
from cortexa.kinematics.saccadic_overshoot import (
    OvershootConfig,
    Point2D,
    SaccadicOvershootCompensator,
)
from cortexa.kinematics.stateful_evasion_tracker import (
    SessionTelemetrySnapshot,
    StatefulEvasionTracker,
    TrackerConfig,
)
from cortexa.kinematics.vlm_action_guard import (
    UltimateVisionLanguageActionGuard,
    VLMActionVerdict,
    VLMGuardDiscrepancyException,
)
from cortexa.kinematics.sigma_lognormal import LognormalStrokeSpec, SigmaLognormalMotor
from cortexa.kinematics.win_multimedia_timer import (
    CognitiveKeystrokeEngine,
    PrecisionSleepStats,
    TimerResolutionInfo,
    WindowsMultimediaTimer,
)

__all__ = [
    "BiometricDistributionValidator",
    "CognitiveGazePhysics",
    "CognitiveKeystrokeEngine",
    "CostelloSaccadicBezierEngine",
    "GazeConfig",
    "GazeFixation",
    "LognormalStrokeSpec",
    "NeuromuscularTremorEngine",
    "NewtonianGazeEngine",
    "OvershootConfig",
    "Point2D",
    "PrecisionSleepStats",
    "SaccadicOvershootCompensator",
    "SessionTelemetrySnapshot",
    "SigmaLognormalMotor",
    "StatefulEvasionTracker",
    "TimerResolutionInfo",
    "TrackerConfig",
    "TrajectoryPoint",
    "TremorConfig",
    "UltimateVisionLanguageActionGuard",
    "ValidationReport",
    "VLMActionVerdict",
    "VLMGuardDiscrepancyException",
    "WindowsMultimediaTimer",
]
