"""Reading a public web page that a user linked, without letting the link reach the server's own network.

Every hop of a redirect must resolve only to public addresses, on the standard ports. The address is resolved again
when connecting, so a host that changes its DNS answer in between could still slip through; the endpoint that uses
this needs a signed-in user and reads at most one page per request."""
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 2_000_000
TIMEOUT = 8.0
MAX_REDIRECTS = 3
HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; CareerFlow/1.0; +https://careerflow.live)',
           'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': 'ru,en;q=0.8'}


class PageError(Exception):
    """The page could not be read: not public, not HTML, not found or too slow."""


def public_url(url: str, resolve: Callable = socket.getaddrinfo) -> bool:
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
        return False
    if port not in (None, 80, 443):
        return False
    try:
        infos = resolve(parts.hostname, port or (443 if parts.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return False
    for info in infos:
        address = ipaddress.ip_address(str(info[4][0]).split('%')[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global:
            return False
    return bool(infos)


def fetch(url: str, client: httpx.Client | None = None, resolve: Callable = socket.getaddrinfo) -> tuple[str, str]:
    """(final URL, HTML) of a public page; raises PageError."""
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers=HEADERS, trust_env=False)
    try:
        for _ in range(MAX_REDIRECTS + 1):
            if not public_url(url, resolve):
                raise PageError('The address is not a public web page.')
            with client.stream('GET', url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get('location', ''))
                    continue
                if response.status_code != 200:
                    raise PageError(f'The page answered {response.status_code}.')
                if 'html' not in response.headers.get('content-type', '').lower():
                    raise PageError('The page is not HTML.')
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) >= MAX_BYTES:
                        break
                return url, bytes(body[:MAX_BYTES]).decode(response.encoding or 'utf-8', errors='replace')
        raise PageError('Too many redirects.')
    except httpx.HTTPError as error:
        raise PageError(type(error).__name__) from None
    finally:
        if own:
            client.close()
