"""Per-task lock held by the operating system: it disappears with the process, so a killed run is told from a live one."""
from __future__ import annotations

import os
import time
from pathlib import Path


class TaskLocked(RuntimeError):
    pass


class TaskLock:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._fh = None

    def acquire(self, timeout_s: float = 0.0) -> "TaskLock":
        """Take the lock; wait up to timeout_s seconds (Windows frees the lock of a killed process with a delay)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_s
        while True:
            fh = open(self.path, "a+b")
            try:
                fh.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                fh.close()
                if time.monotonic() >= deadline:
                    raise TaskLocked(f"the task is running in another process ({self.path.name})") from exc
                time.sleep(0.2)
                continue
            self._fh = fh
            return self

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            self._fh.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None

    def __enter__(self) -> "TaskLock":
        return self.acquire()

    def __exit__(self, *exc: object) -> None:
        self.release()
