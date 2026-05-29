"""File-touch killswitch.

The supervisor polls `is_triggered()` once per tick. If the trigger file
exists, the supervisor drains in-flight intents, persists state, and exits.

The default path lives under `./state/` (relative to the project working
directory) rather than `/tmp/`. This is deliberate: a killswitch trigger
must survive process restarts. `/tmp/` is cleared on reboot on many systems
(and is world-writable), which would silently reset the killswitch and let
a tripped bot come back online unattended.

Usage:
    operator: `touch ./state/{{bot_name}}.KILL`
    supervisor: `if killswitch.is_triggered(): shutdown()`
"""

from __future__ import annotations

from pathlib import Path


class Killswitch:
    def __init__(self, path: str = "./state/{{bot_name}}.KILL") -> None:
        self._path = Path(path)
        # Ensure the parent dir exists so an operator can `touch` the path
        # without having to mkdir first.
        parent = self._path.parent
        if parent and not parent.exists():
            parent.mkdir(parents=True, exist_ok=True)

    def is_triggered(self) -> bool:
        return self._path.exists()

    def clear(self) -> None:
        """Remove the trigger file. For tests + post-recovery resumption."""
        self._path.unlink(missing_ok=True)
