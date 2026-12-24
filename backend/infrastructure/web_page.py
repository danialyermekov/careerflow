"""Reading a public web page that a user linked, without letting the link reach the server's own network.

Every hop of a redirect must resolve only to public addresses, on the standard ports, and the connection goes to the
address that was checked, so a host that changes its DNS answer in between gains nothing. The endpoint that uses this
needs a signed-in user and reads at most one page per request."""
import ipaddress
import socket
import zlib
from collections.abc import Callable
from threading import BoundedSemaphore
from time import monotonic
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 2_000_000
TIMEOUT = 8.0  # for one read
DEADLINE = 15.0  # for the whole page: a site that sends a byte a second would hold the thread for hours
AT_ONCE = BoundedSemaphore(4)  # so that slow sites never take the threads that serve everyone else
MAX_REDIRECTS = 3
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; CareerFlow/1.0; +https://careerflow.live)',
           'Accept': 'text/html,application/xhtml+xml', 'Accept-Encoding': 'gzip', 'Accept-Language': 'ru,en;q=0.8'}


class PageError(Exception):
    """The page could not be read: not public, not HTML, not found or too slow."""


def public_address(url: str, resolve: Callable = socket.getaddrinfo) -> str | None:
    """The address to read `url` from, when it is a web page and every address of its host is public."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
        return None
    if port not in (None, 80, 443):
        return None
    try:
        infos = resolve(parts.hostname, port or (443 if parts.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None
    addresses = []
    for info in infos:
        address = ipaddress.ip_address(str(info[4][0]).split('%')[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global:
            return None
        addresses.append(address)
    # IPv4 first: the host may have no IPv6 route.
    return str(min(addresses, key=lambda address: address.version)) if addresses else None


def public_url(url: str, resolve: Callable = socket.getaddrinfo) -> bool:
    return public_address(url, resolve) is not None


def _pinned(url: str, address: str) -> dict:
    """Request arguments that connect to `address` while the site still sees, and proves, its own name."""
    parsed = httpx.URL(url)
    return {'url': parsed.copy_with(host=address), 'headers': {'Host': parsed.netloc.decode('ascii')},
            'extensions': {'sni_hostname': parsed.raw_host.decode('ascii')}}


def _unpacked(raw: bytes, encoding: str) -> bytes:
    """At most MAX_BYTES of the page: 400 KB of gzip can unpack to 400 MB, and the host has 512."""
    if encoding in ('', 'identity'):
        return raw
    if encoding not in ('gzip', 'x-gzip', 'deflate'):
        raise PageError('The page is packed in an unknown way.')
    try:
        return zlib.decompressobj(zlib.MAX_WBITS | 32).decompress(raw, MAX_BYTES)
    except zlib.error:
        raise PageError('The page is damaged.') from None


def fetch(url: str, client: httpx.Client | None = None, resolve: Callable = socket.getaddrinfo) -> tuple[str, str]:
    """(final URL, HTML) of a public page; raises PageError."""
    if not AT_ONCE.acquire(blocking=False):
        raise PageError('Too many pages are being read.')
    own, started = client is None, monotonic()
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers=HEADERS, trust_env=False)
    try:
        for _ in range(MAX_REDIRECTS + 1):
            address = public_address(url, resolve)
            if address is None:
                raise PageError('The address is not a public web page.')
            with client.stream('GET', **_pinned(url, address)) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get('location', ''))
                    continue
                if response.status_code != 200:
                    raise PageError(f'The page answered {response.status_code}.')
                if 'html' not in response.headers.get('content-type', '').lower():
                    raise PageError('The page is not HTML.')
                body = bytearray()
                for chunk in response.iter_raw():
                    body.extend(chunk)
                    if len(body) >= MAX_BYTES:
                        break
                    if monotonic() - started > DEADLINE:
                        raise PageError('The page is too slow.')
                page = _unpacked(bytes(body[:MAX_BYTES]), response.headers.get('content-encoding', '').strip().lower())
                return url, page.decode(response.encoding or 'utf-8', errors='replace')
        raise PageError('Too many redirects.')
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
        raise PageError(type(error).__name__) from None
    finally:
        AT_ONCE.release()
        if own:
            client.close()
