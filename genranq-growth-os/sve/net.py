"""Network safety: URL normalisation, SSRF guard and an IP-pinned fetcher (CRL-005, CRL-012, SEC-004).

Every fetch resolves DNS once, rejects the request unless *all* resolved addresses are public, then
connects to that exact IP (Host header + TLS SNI carry the hostname). That closes the DNS-rebinding gap
between "validate" and "connect". Redirects are never auto-followed: each hop is re-validated.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import httpx

DEFAULT_PORTS = {"http": 80, "https": 443}
ALLOWED_PORTS = {80, 443, 8080, 8443}
REDIRECT_CODES = {301, 302, 303, 307, 308}
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PCT = re.compile(r"%([0-9A-Fa-f]{2})")
_PATH_SAFE = "/:@!$&'()*+,;=%"
_QUERY_SAFE = "/?:@!$&'()*+,;=%"


class UnsafeURL(ValueError):
    """The URL points somewhere the crawler must never connect to."""


def pct_normalize(s: str, safe: str = _PATH_SAFE) -> str:
    """Decode escaped unreserved chars, upper-case remaining escapes, escape anything not URL-safe."""

    def fix(m: re.Match) -> str:
        ch = chr(int(m[1], 16))
        return ch if ch in _UNRESERVED else "%" + m[1].upper()

    return quote(_PCT.sub(fix, s), safe=safe)


def _remove_dots(path: str) -> str:
    if "." not in path:
        return path
    segs, out = path.split("/"), []
    for i, s in enumerate(segs):
        last = i == len(segs) - 1
        if s in (".", ".."):
            if s == ".." and len(out) > 1:
                out.pop()
            if last:
                out.append("")
            continue
        out.append(s)
    return "/".join(out) or "/"


def normalize_url(url: str, base: str | None = None) -> str | None:
    """Canonical absolute http(s) URL or None. Lower-cases scheme/host, drops default port, fragment and
    userinfo, resolves dot segments and normalises percent-encoding. Deliberately keeps query order,
    trailing slashes and path case: those can be distinct pages."""
    try:
        url = url.strip()
        if base:
            url = urljoin(base, url)
        p = urlsplit(url)
        scheme = p.scheme.lower()
        if scheme not in DEFAULT_PORTS:
            return None
        host = (p.hostname or "").rstrip(".")
        if not host:
            return None
        if ":" not in host:
            host = host.encode("idna").decode("ascii").lower()
        port = p.port
    except (ValueError, UnicodeError):
        return None
    netloc = f"[{host}]" if ":" in host else host
    if port and port != DEFAULT_PORTS[scheme]:
        netloc += f":{port}"
    path = pct_normalize(_remove_dots(p.path or "/"))
    query = pct_normalize(p.query, _QUERY_SAFE) if p.query else ""
    return urlunsplit((scheme, netloc, path, query, ""))


def check_public_ip(ip: str) -> None:
    addr = ipaddress.ip_address(ip.split("%")[0])
    if addr.version == 6:
        embedded = addr.ipv4_mapped or addr.sixtofour or (addr.teredo[1] if addr.teredo else None)
        if embedded is not None:
            addr = embedded
        elif any(addr in n for n in _NAT64):
            raise UnsafeURL(f"blocked NAT64 address {ip}")
    if not addr.is_global or addr.is_multicast:
        raise UnsafeURL(f"blocked non-public address {ip}")


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    return sorted({info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})


def resolve_public(host: str, port: int, resolver: Resolver) -> str:
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        ips = resolver(host, port)  # OSError propagates as a normal network failure
    if not ips:
        raise OSError(f"no addresses for {host}")
    for ip in ips:  # every answer must be public, or a rebinding answer could be picked later
        check_public_ip(ip)
    return ips[0]


@dataclass
class Response:
    url: str
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    elapsed_ms: int = 0
    error: str | None = None
    blocked: bool = False
    truncated: bool = False
    hops: list[dict] = field(default_factory=list)

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def charset(self) -> str | None:
        m = re.search(r"charset=([\w.-]+)", self.headers.get("content-type", ""), re.I)
        return m[1] if m else None

    @property
    def is_html(self) -> bool:
        return self.content_type in ("text/html", "application/xhtml+xml")

    @property
    def location(self) -> str | None:
        return self.headers.get("location")

    def retry_after(self) -> float | None:
        v = self.headers.get("retry-after", "")
        return float(v) if v.isdigit() else None


class Fetcher:
    def __init__(
        self,
        user_agent: str,
        *,
        timeout: float = 15.0,
        max_bytes: int = 5_000_000,
        resolver: Resolver = system_resolver,
        transport: httpx.BaseTransport | None = None,
    ):
        self.user_agent, self.timeout, self.max_bytes = user_agent, timeout, max_bytes
        self.resolver, self.transport = resolver, transport
        self._clients: dict[str, httpx.Client] = {}

    def _client(self, host: str) -> httpx.Client:
        # One client per hostname so pooled TLS connections never carry another host's SNI.
        if host not in self._clients:
            self._clients[host] = httpx.Client(
                transport=self.transport,
                timeout=self.timeout,
                follow_redirects=False,
                trust_env=False,  # a proxy would re-resolve DNS and defeat IP pinning
                headers={"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,*/*;q=0.5"},
            )
        return self._clients[host]

    def close(self) -> None:
        for c in self._clients.values():
            c.close()
        self._clients.clear()

    def get(self, url: str, *, body_for: Callable[[Response], bool] | None = None, max_bytes: int | None = None) -> Response:
        """Single hop GET. Body is read only when body_for(response) is true (default: always)."""
        limit = max_bytes or self.max_bytes
        r = Response(url=url)
        t0 = time.monotonic()
        try:
            p = urlsplit(url)
            host, scheme = p.hostname, p.scheme
            if scheme not in DEFAULT_PORTS or not host:
                raise UnsafeURL("only http(s) URLs are fetched")
            port = p.port or DEFAULT_PORTS[scheme]
            if port not in ALLOWED_PORTS:
                raise UnsafeURL(f"port {port} is not allowed")
            ip = resolve_public(host, port, self.resolver)
            target = urlunsplit((scheme, f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}", p.path or "/", p.query, ""))
            client = self._client(host)
            req = client.build_request(
                "GET",
                target,
                headers={"Host": p.netloc.rsplit("@", 1)[-1]},
                extensions={"sni_hostname": host} if scheme == "https" else {},
            )
            resp = client.send(req, stream=True)
            try:
                r.status = resp.status_code
                for k, v in resp.headers.multi_items():
                    k = k.lower()
                    r.headers[k] = f"{r.headers[k]}, {v}" if k in r.headers else v
                if body_for is None or body_for(r):
                    buf = bytearray()
                    for chunk in resp.iter_bytes():  # decoded bytes: the cap also bounds gzip bombs
                        buf += chunk
                        if len(buf) > limit:
                            r.truncated = True
                            break
                    r.body = bytes(buf[:limit])
            finally:
                resp.close()
        except UnsafeURL as e:
            r.error, r.blocked = str(e), True
        except (httpx.HTTPError, OSError) as e:
            r.error = f"{type(e).__name__}: {e}"
        r.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return r

    def follow(self, url: str, *, max_hops: int = 5, max_bytes: int | None = None) -> Response:
        """GET following redirects, re-validating every hop. Final Response.url is the last URL fetched."""
        hops: list[dict] = []
        for _ in range(max_hops + 1):
            r = self.get(url, max_bytes=max_bytes)
            if r.status in REDIRECT_CODES and r.location:
                nxt = normalize_url(r.location, url)
                hops.append({"url": url, "status": r.status, "location": nxt})
                if not nxt:
                    break
                url = nxt
                continue
            break
        r.hops = hops
        return r
