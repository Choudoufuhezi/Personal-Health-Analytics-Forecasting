"""One explicit Tailscale Serve host, independent of client forwarding headers."""

import os
import re

from fastapi import Request


def private_host(value: str) -> str:
    if not value:
        return ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.[a-z0-9][a-z0-9-]{0,62}\.ts\.net", value):
        raise ValueError("PRIVATE_HOST must be one lowercase machine.tailnet.ts.net name")
    return value


HOST = private_host(os.getenv("PRIVATE_HOST", ""))


def private_origin(request: Request) -> str | None:
    if HOST and request.headers.get("host") == HOST:
        return "https://" + HOST
    return None
