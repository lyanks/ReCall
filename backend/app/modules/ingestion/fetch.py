"""Downloading a file from an address a user gave us, without letting that address reach our own network.

The server fetches what users paste, so a link like http://169.254.169.254/ or http://localhost:5432/ must not
be followed (SSRF). Every hop of a redirect is checked again, and the download stops at a size and time limit,
so a huge or endlessly slow file costs little.
"""

import ipaddress
import socket
import time
from urllib.parse import urljoin, urlparse

import httpx


class FetchError(ValueError):
    """The address is not allowed, or the file could not be downloaded within the limits."""


MAX_REDIRECTS = 5
_REDIRECTS = {301, 302, 303, 307, 308}


def check_public(url: str) -> None:
    """Raise FetchError unless url is http(s) and its host resolves only to public internet addresses."""
    u = urlparse(url)
    if u.scheme not in {"http", "https"} or not u.hostname:
        raise FetchError("bad_url")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise FetchError("unknown_host") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise FetchError("private_address")


def download(url: str, max_bytes: int, headers: dict | None = None, timeout: float = 10,
             total_seconds: float = 30) -> tuple[str, bytes, str]:
    """(final url, body, content type). Follows up to MAX_REDIRECTS redirects, checking each address."""
    deadline = time.monotonic() + total_seconds
    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            check_public(url)
            with client.stream("GET", url) as r:
                if r.status_code in _REDIRECTS and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                if int(r.headers.get("content-length") or 0) > max_bytes:
                    raise FetchError("too_large")
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise FetchError("too_large")
                    if time.monotonic() > deadline:
                        raise FetchError("too_slow")
                return url, bytes(body), r.headers.get("content-type", "")
    raise FetchError("too_many_redirects")
