"""Icon files and empty miss markers under /opt/data.

nginx serves `/opt/data/icons/<name>.png` itself and turns a file in `/opt/data/miss` into a 404.
Temporary failures are not written here.
"""

import os
import tempfile

from lookup import ResultKind
from names import is_valid_dns_name

ICON_DIR = "/opt/data/icons"
MISS_DIR = "/opt/data/miss"


def _checked(name: str) -> None:
    if not is_valid_dns_name(name):
        raise ValueError("name")


def write_icon(name: str, png: bytes, directory: str = ICON_DIR) -> None:
    _checked(name)
    path = os.path.join(directory, name + ".png")
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=directory)
    try:
        os.write(fd, png)
        os.fchmod(fd, 0o644)
        os.close(fd)
        fd = -1
        os.replace(tmp, path)
        tmp = ""
    finally:
        if fd >= 0:
            os.close(fd)
        if tmp:
            os.unlink(tmp)


def write_miss(name: str, directory: str = MISS_DIR) -> None:
    _checked(name)
    path = os.path.join(directory, name)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o644)
    os.close(fd)


def store(name: str, result, icon_dir: str = ICON_DIR, miss_dir: str = MISS_DIR) -> None:
    if result.kind == ResultKind.ICON:
        write_icon(name, result.png, icon_dir)
    elif result.kind == ResultKind.MISS:
        write_miss(name, miss_dir)
