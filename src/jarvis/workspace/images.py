"""Images the operator attaches to a message for a session. The page makes them small
enough; the server takes only what Claude reads, whatever the page sent."""

from __future__ import annotations

import base64
from typing import Any

from .hub import HubError

MOST = 5  # in one message
BYTES = 3_750_000  # of one image: 5 million characters of base64, the most Claude takes
ALL_CHARS = 12_000_000  # of base64 in one message; a request of the page has 16 MB
KINDS = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),
}


def parse(sent: Any) -> list[dict[str, str]]:
    """What a page sent, as {media_type, data}. Raises when any of it cannot go."""
    if not sent:
        return []
    if not isinstance(sent, list) or len(sent) > MOST:
        raise HubError(f"Not sent: at most {MOST} images with one message.")
    found, total = [], 0
    for each in sent:
        try:
            kind, data = str(each["media_type"]), str(each["data"])
            total += len(data)
            if total > ALL_CHARS or len(data) > BYTES * 4 // 3 + 4:
                raise HubError("Not sent: the images are too large.")
            start = base64.b64decode(data, validate=True)[:12]
        except (KeyError, TypeError, ValueError):
            raise HubError("Not sent: an image was not understood.") from None
        if not start.startswith(KINDS.get(kind, ())) or kind not in KINDS:
            raise HubError("Not sent: only PNG, JPEG, GIF and WebP images can go.")
        found.append({"media_type": kind, "data": data})
    return found
