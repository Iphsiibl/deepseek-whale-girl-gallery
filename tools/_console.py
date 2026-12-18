from __future__ import annotations

import sys


def configure_stdio() -> None:
    """Make CLI output safe on Windows consoles and redirected pipes.

    The project tools intentionally print Chinese text and Unicode status marks.
    Windows can still expose a legacy GBK stream, which otherwise raises
    ``UnicodeEncodeError`` after a successful check has already completed.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            # Some embedders expose a read-only or already-closed stream.
            pass
