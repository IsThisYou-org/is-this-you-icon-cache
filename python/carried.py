"""Icons carried in the image for names that would otherwise be a miss.

The image build writes one 128x128 PNG per site under
`/usr/local/share/icon-cache/carried/<domain>.png`, from `etc/carried.txt`.
`www.<domain>` uses that same file. A name with no file here is not carried.
"""

import os

from names import is_valid_dns_name

DIRECTORY = "/usr/local/share/icon-cache/carried"


def carried_png(name: str) -> bytes | None:
    """The carried PNG for `name`, or None when this image has none."""
    if not isinstance(name, str):
        return None
    host = name.lower().removeprefix("www.")
    if not is_valid_dns_name(host):
        return None
    path = os.path.join(DIRECTORY, host + ".png")
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if not data:
        return None
    return data
