"""On-disk icons and miss markers under the data directory."""

import contextlib
import os
import tempfile

from errors import TemporaryFailure


def store_hit(root: str, name: str, png: bytes) -> None:
    icons = os.path.join(root, "icons")
    try:
        os.makedirs(icons, exist_ok=True)
        _atomic(icons, name + ".png", png)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(os.path.join(root, "miss", name))
    except OSError:
        raise TemporaryFailure("store") from None


def store_miss(root: str, name: str) -> None:
    icon = os.path.join(root, "icons", name + ".png")
    if os.path.exists(icon):
        return
    misses = os.path.join(root, "miss")
    marker = os.path.join(misses, name)
    try:
        os.makedirs(misses, exist_ok=True)
        _atomic(misses, name, b"")
        if os.path.exists(icon):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(marker)
    except OSError:
        raise TemporaryFailure("store") from None


def _atomic(directory: str, name: str, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(directory, name))
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
