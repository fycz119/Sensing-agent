"""URL safety: SSRF protection for any outbound fetch driven by external content."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

_ALLOWED_SCHEMES = {"http", "https"}
_BLOCKED_HOSTS = {"localhost", "metadata.google.internal", "metadata"}


class UnsafeURLError(ValueError):
    pass


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Reject non-HTTP(S), private/loopback/link-local targets and internal hosts.

    Used before the Research Agent or Discovery Agent fetches any URL that
    originated from untrusted external content.
    """
    parsed = urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Scheme not allowed: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeURLError("Missing hostname")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise UnsafeURLError(f"Blocked internal host: {host}")
    addr = None
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        pass  # not a literal IP; resolve DNS below
    if addr is not None:
        if not addr.is_global:
            raise UnsafeURLError(f"Non-public IP address: {host}")
    elif resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            raise UnsafeURLError(f"Unresolvable host: {host}")
        for info in infos:
            resolved = ipaddress.ip_address(info[4][0])
            if not resolved.is_global:
                raise UnsafeURLError(f"Host resolves to non-public address: {host}")
    return url