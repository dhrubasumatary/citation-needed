"""citation-needed: Open AI foundation toolkit for Assamese (as) and Bodo (brx)."""

from citation_needed.normalize import (
    AssamesePurityReport,
    BodoPurityReport,
    check_assamese_purity,
    check_bodo_purity,
    detect_bodo_script_mode,
    normalize_assamese,
    normalize_bodo,
    script_profile,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AssamesePurityReport",
    "BodoPurityReport",
    "check_assamese_purity",
    "check_bodo_purity",
    "detect_bodo_script_mode",
    "normalize_assamese",
    "normalize_bodo",
    "script_profile",
]
