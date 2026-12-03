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
)
from .executor import MobileAssessmentExecutor

__all__ = [
    "MobileApplicationProfile",
    "MobileAssessmentAdapter",
    "MobileAssessmentExecutor",
    "MobileAssessmentPolicy",
    "MobileAssessmentResult",
    "MobileDeviceBaseline",
    "MobileDeviceRef",
]
