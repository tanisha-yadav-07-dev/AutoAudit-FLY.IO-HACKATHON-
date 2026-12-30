import pytest
from fastapi import HTTPException

from app.security.url_policy import _is_public_ip, validate_public_http_url


def test_public_ip_filter_rejects_private_and_loopback() -> None:
    assert _is_public_ip("1.1.1.1")
    assert not _is_public_ip("127.0.0.1")
    assert not _is_public_ip("10.0.0.1")
    assert not _is_public_ip("169.254.169.254")
    assert not _is_public_ip("::1")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1/",
        "http://localhost/",
        "http://169.254.169.254/latest/meta-data/",
        "http://user:pass@example.com/",
        "http://service.internal/",
    ],
)
async def test_unsafe_urls_are_rejected(url: str) -> None:
    with pytest.raises(HTTPException):
        await validate_public_http_url(url)


@pytest.mark.asyncio
async def test_public_ip_url_is_normalized() -> None:
    target = await validate_public_http_url("https://1.1.1.1")
    assert target.normalized_url == "https://1.1.1.1/"
    assert target.hostname == "1.1.1.1"


@pytest.mark.asyncio
async def test_ipv6_public_url_is_bracketed() -> None:
    target = await validate_public_http_url("https://[2606:4700:4700::1111]/")
    assert target.normalized_url == "https://[2606:4700:4700::1111]/"
