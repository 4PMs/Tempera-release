"""Privacy-preserving Android mobile assessment primitives.

The mobile adapter deliberately exposes a small, typed API instead of a
general ``adb shell`` transport.  It is safe to import in a Console process;
ADB is only invoked when a caller explicitly creates an assessment adapter.
"""

from .adapter import MobileAssessmentAdapter
from .contracts import (
    MobileApplicationProfile,
    MobileAssessmentPolicy,
    MobileAssessmentResult,
    MobileDeviceBaseline,
    MobileDeviceRef,
    MobileStaticSignal,
    MobileRuntimeObservation,
    MobileScreenCapture,
)
from .executor import MobileAssessmentExecutor
from .instructions import ALL_MOBILE_CHECKS, MobileInstructionPlan, plan_mobile_instruction, validate_proposed_checks
from .verification import MobileVerificationEngine, MobileVerificationEvidence, MobileVerificationVerdict
from .gateway import read_mobile_safe_proof
from .safe_proof import MobileSafeProof
from .playwright_capture import PlaywrightAndroidCapture

__all__ = [
    "MobileApplicationProfile",
    "MobileAssessmentAdapter",
    "MobileAssessmentExecutor",
    "MobileAssessmentPolicy",
    "MobileAssessmentResult",
    "MobileDeviceBaseline",
    "MobileDeviceRef",
    "MobileStaticSignal",
    "MobileRuntimeObservation",
    "MobileScreenCapture",
    "PlaywrightAndroidCapture",
    "MobileInstructionPlan",
    "ALL_MOBILE_CHECKS",
    "plan_mobile_instruction",
    "validate_proposed_checks",
    "MobileVerificationEngine",
    "MobileVerificationEvidence",
    "MobileVerificationVerdict",
    "read_mobile_safe_proof",
    "MobileSafeProof",
]
