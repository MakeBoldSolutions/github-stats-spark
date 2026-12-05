"""One availability check of one URL.

Redirects are followed here, not by the HTTP library, so every hop goes
through the target guard: the host is validated, resolved, every answer is
checked, and the connection is made to that checked address (the host name
is still used for TLS SNI, certificate verification and the Host header), so
a DNS answer cannot change between the check and the connection.

No credentials, cookies or request body are ever sent.
"""

from __future__ import annotations

import socket
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin

import certifi
import urllib3
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    NewConnectionError,
    ProtocolError,
    ReadTimeoutError,
    SSLError,
)

from spark.sites.guard import (
    Resolver,
    TargetRefused,
    allowed_addresses,
    is_blocked_address,
    parse_target,
    system_resolver,
)

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_REDIRECTS = 10
USER_AGENT = "StatsSpark-SiteCheck/1.0 (availability monitor)"

# Failure classes, most specific first in the order a request meets them.
DNS = "dns"
BLOCKED = "blocked"
CONNECT = "connect"
TLS = "tls"
TIMEOUT = "timeout"
HTTP = "http"
REDIRECTS = "redirects"
FAILURES = (DNS, BLOCKED, CONNECT, TLS, TIMEOUT, HTTP, REDIRECTS)


class ProbeFailure(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


@dataclass
class Hop:
    url: str
    scheme: str
    host: str
    port: int
    path: str
    address: str


@dataclass
class Response:
    status: int
    location: Optional[str] = None
    tls_expires_at: Optional[str] = None


@dataclass
class CheckResult:
    checked_at: str
    up: bool
    failure: Optional[str] = None
    detail: Optional[str] = None
    status_code: Optional[int] = None
    response_ms: Optional[int] = None
    final_url: Optional[str] = None
    redirects: List[Dict[str, Any]] = field(default_factory=list)
    tls_expires_at: Optional[str] = None


Fetcher = Callable[[Hop, float], Response]


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _host_header(hop: Hop) -> str:
    host = f"[{hop.host}]" if ":" in hop.host else hop.host
    default = 443 if hop.scheme == "https" else 80
    return host if hop.port == default else f"{host}:{hop.port}"


def _certificate_expiry(response: Any) -> Optional[str]:
    """notAfter of the verified peer certificate, when the socket is still there."""
    try:
        sock = response.connection.sock
        not_after = sock.getpeercert()["notAfter"]
        seconds = ssl.cert_time_to_seconds(not_after)
        return _iso(datetime.fromtimestamp(seconds, tz=timezone.utc))
    except Exception:  # noqa: BLE001 - expiry is extra detail, never a failure
        return None


def _classify(error: BaseException) -> ProbeFailure:
    if isinstance(error, MaxRetryError) and error.reason is not None:
        error = error.reason
    if isinstance(error, SSLError):
        return ProbeFailure(TLS, str(error))
    if isinstance(error, NewConnectionError):
        return ProbeFailure(CONNECT, str(error))
    if isinstance(error, (ConnectTimeoutError, ReadTimeoutError, TimeoutError)):
        return ProbeFailure(TIMEOUT, str(error) or "timed out")
    if isinstance(error, ssl.SSLError):
        return ProbeFailure(TLS, str(error))
    if isinstance(error, (ProtocolError, ConnectionError, OSError)):
        return ProbeFailure(CONNECT, str(error))
    return ProbeFailure(CONNECT, f"{type(error).__name__}: {error}")


def urllib3_fetch(hop: Hop, timeout: float) -> Response:
    """GET one hop from its checked address; never follows redirects."""
    options: Dict[str, Any] = dict(
        host=hop.address,
        port=hop.port,
        # One cap for connect and response headers together, so a hop never
        # runs past the check's remaining budget.
        timeout=urllib3.Timeout(total=timeout),
        retries=False,
        maxsize=1,
    )
    if hop.scheme == "https":
        pool: urllib3.HTTPConnectionPool = urllib3.HTTPSConnectionPool(
            server_hostname=hop.host,
            assert_hostname=hop.host,
            cert_reqs="CERT_REQUIRED",
            ca_certs=certifi.where(),
            **options,
        )
    else:
        pool = urllib3.HTTPConnectionPool(**options)
    try:
        response = pool.urlopen(
            "GET",
            hop.path,
            headers={
                "Host": _host_header(hop),
                "User-Agent": USER_AGENT,
                "Accept": "*/*",
            },
            redirect=False,
            retries=False,
            preload_content=False,
            assert_same_host=False,
        )
    except Exception as error:  # noqa: BLE001 - classified below
        raise _classify(error) from error
    try:
        expires = _certificate_expiry(response) if hop.scheme == "https" else None
        return Response(
            status=response.status,
            location=response.headers.get("Location"),
            tls_expires_at=expires,
        )
    finally:
        response.close()
        pool.close()


def check_url(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    resolve: Resolver = system_resolver,
    fetch: Fetcher = urllib3_fetch,
    blocked: Callable[[str], bool] = is_blocked_address,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    clock: Callable[[], float] = time.monotonic,
) -> CheckResult:
    """Check ``url``: up when the final response is 2xx or 3xx within ``timeout``."""
    result = CheckResult(checked_at=_iso(now()), up=False)
    started = clock()
    current = url
    try:
        for _ in range(MAX_REDIRECTS + 1):
            remaining = timeout - (clock() - started)
            if remaining <= 0:
                raise ProbeFailure(TIMEOUT, f"no answer within {timeout:g}s")
            try:
                scheme, host, port, path = parse_target(current)
                addresses = allowed_addresses(host, port, resolve, blocked)
            except TargetRefused as error:
                raise ProbeFailure(BLOCKED, str(error)) from error
            except (socket.gaierror, UnicodeError) as error:
                raise ProbeFailure(DNS, f"{host}: {error}") from error
            hop = Hop(current, scheme, host, port, path, addresses[0])
            response = fetch(hop, remaining)
            result.status_code = response.status
            result.response_ms = int(round((clock() - started) * 1000))
            result.final_url = current
            if response.tls_expires_at:
                result.tls_expires_at = response.tls_expires_at
            if 300 <= response.status < 400 and response.location:
                result.redirects.append({"url": current, "status": response.status})
                current = urljoin(current, response.location.strip())
                continue
            if 200 <= response.status < 400:
                result.up = True
            else:
                result.failure = HTTP
                result.detail = f"HTTP {response.status}"
            return result
        raise ProbeFailure(REDIRECTS, f"more than {MAX_REDIRECTS} redirects")
    except ProbeFailure as failure:
        result.failure = failure.kind
        result.detail = failure.detail[:300]
        if result.response_ms is None:
            result.response_ms = int(round((clock() - started) * 1000))
        return result
