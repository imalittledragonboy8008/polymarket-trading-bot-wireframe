"""File-touch killswitch.

The supervisor polls `is_triggered()` once per tick. If the trigger file
exists, the supervisor drains in-flight intents, persists state, and exits.

Usage:
    operator: `touch /tmp/{{bot_name}}_KILL`
    supervisor: `if killswitch.is_triggered(): shutdown()`
"""

from __future__ import annotations

from pathlib import Path


class Killswitch:
    def __init__(self, path: str = "/tmp/{{bot_name}}_KILL") -> None:
        self._path = Path(path)

    def is_triggered(self) -> bool:
        return self._path.exists()

    def clear(self) -> None:
        """Remove the trigger file. For tests + post-recovery resumption."""
        self._path.unlink(missing_ok=True)
