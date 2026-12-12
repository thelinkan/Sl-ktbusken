"""Släktbusken, a desktop genealogy application for Swedish research.

This module only holds the version. It must stay free of imports (no Qt) so
that the build tools can read it.
"""

#: Application version. ``pyproject.toml`` reads this value; keep
#: ``assets/version_info.txt`` and the README status line in step with it
#: (a test checks the version file).
__version__ = "0.4.0"

#: Release stage shown to users, or an empty string for a final release.
RELEASE_STAGE = "beta"

#: Version as shown in the About box, the window title and bug reports.
DISPLAY_VERSION = f"{__version__} {RELEASE_STAGE}".strip()
