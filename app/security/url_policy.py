import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException, status


BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".lan",
    ".home",
    ".test",
)


@dataclass(frozen=True)
class ValidatedTarget:
    normalized_url: str
    hostname: str


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", maxsplit=1)[0])
    except ValueError:
        return False
    return address.is_global and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


async def validate_public_http_url(
    raw_url: str,
    *,
    dns_timeout_seconds: float = 3.0,
) -> ValidatedTarget:
    """Validate a URL before it is ever passed to an outbound worker.

    This is preflight validation, not a complete SSRF boundary. The eventual
    browser worker must enforce destination restrictions at connection time
    and on every redirect using an egress proxy/firewall.
    """
    try:
        parts = urlsplit(raw_url)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            raise ValueError("Only HTTP and HTTPS URLs are supported")
        if parts.username is not None or parts.password is not None:
            raise ValueError("URLs containing credentials are not allowed")
        if not parts.hostname:
            raise ValueError("A hostname is required")
        if parts.port is not None and not 1 <= parts.port <= 65535:
            raise ValueError("Invalid port")

        hostname = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith(BLOCKED_SUFFIXES):
            raise ValueError("Local and internal hostnames are not allowed")

        try:
            ipaddress.ip_address(hostname)
            if not _is_public_ip(hostname):
                raise ValueError("Non-public IP addresses are not allowed")
        except ValueError as exc:
            if str(exc) == "Non-public IP addresses are not allowed":
                raise
            loop = asyncio.get_running_loop()
            records = await asyncio.wait_for(
                loop.getaddrinfo(
                    hostname,
                    parts.port or (443 if scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                ),
                timeout=dns_timeout_seconds,
            )
            addresses = {record[4][0] for record in records}
            if not addresses:
                raise ValueError("Hostname did not resolve")
            if any(not _is_public_ip(address) for address in addresses):
                raise ValueError("Hostname resolves to a non-public IP address")

        netloc = hostname
        if parts.port is not None:
            netloc = f"{hostname}:{parts.port}"
        normalized = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
        return ValidatedTarget(normalized_url=normalized, hostname=hostname)
    except (ValueError, UnicodeError, OSError, asyncio.TimeoutError, socket.gaierror) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "UNSAFE_OR_INVALID_TARGET", "message": str(exc)},
        ) from exc
