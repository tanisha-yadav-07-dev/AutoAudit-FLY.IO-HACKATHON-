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


async def _resolve_and_check_public(hostname: str, port: int, timeout: float) -> None:
    loop = asyncio.get_running_loop()
    records = await asyncio.wait_for(
        loop.getaddrinfo(hostname, port, type=socket.SOCK_STREAM),
        timeout=timeout,
    )
    addresses = {record[4][0] for record in records}
    if not addresses:
        raise ValueError("Hostname did not resolve")
    if any(not _is_public_ip(address) for address in addresses):
        raise ValueError("Hostname resolves to a non-public IP address")


async def validate_public_http_url(
    raw_url: str,
    *,
    dns_timeout_seconds: float = 3.0,
) -> ValidatedTarget:
    """Preflight-check a public HTTP(S) target before queuing any work.

    This is not a complete SSRF boundary. The browser worker must enforce
    destination restrictions at connection time and on every redirect with
    network-level egress controls. DNS preflight alone cannot stop rebinding.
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

        port = parts.port or (443 if scheme == "https" else 80)
        if not 1 <= port <= 65535:
            raise ValueError("Invalid port")

        hostname = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        if hostname == "localhost" or hostname == "metadata.google.internal":
            raise ValueError("Local and internal hostnames are not allowed")
        if hostname.endswith(BLOCKED_SUFFIXES):
            raise ValueError("Local and internal hostnames are not allowed")

        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            await _resolve_and_check_public(hostname, port, dns_timeout_seconds)
        else:
            if not _is_public_ip(hostname):
                raise ValueError("Non-public IP addresses are not allowed")

        # IPv6 literals must be bracketed when reconstructed as a URL authority.
        authority_host = f"[{hostname}]" if ":" in hostname else hostname
        netloc = authority_host
        if parts.port is not None:
            netloc = f"{authority_host}:{parts.port}"
        normalized = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
        return ValidatedTarget(normalized_url=normalized, hostname=hostname)
    except (ValueError, UnicodeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "UNSAFE_OR_INVALID_TARGET",
                "message": (
                    "The target URL is invalid or does not resolve exclusively "
                    "to public addresses."
                ),
            },
        ) from None
    except (TimeoutError, OSError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "UNSAFE_OR_INVALID_TARGET",
                "message": "The target hostname could not be resolved safely.",
            },
        ) from None
