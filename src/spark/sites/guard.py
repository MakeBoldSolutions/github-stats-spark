"""Which website addresses may be checked.

Only addresses on the public internet are allowed. Private, loopback,
link-local (which includes cloud metadata at 169.254.169.254), shared
(carrier-grade NAT), multicast, reserved and unspecified addresses are
refused, so a registered URL, a DNS answer or a redirect can never point a
check at the server itself, the home network or a metadata service.

The check runs three times: when an environment is registered, on every DNS
answer before connecting, and on every redirect target.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Callable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048
_BLOCKED_NAMES = ("localhost", "localhost.localdomain", "ip6-localhost")
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")

Resolver = Callable[[str, int], Sequence[str]]


class TargetRefused(ValueError):
    """The URL or the address it resolves to may not be checked."""


def is_blocked_address(value: str) -> bool:
    """True for any address that is not a globally reachable unicast address."""
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return True
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return (
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _literal_address(host: str) -> Optional[str]:
    try:
        return str(ipaddress.ip_address(host.strip("[]")))
    except ValueError:
        return None


def parse_target(url: str) -> Tuple[str, str, int, str]:
    """Validate the form of a URL: (scheme, host, port, path-and-query).

    Refuses anything but http(s), credentials in the URL, a missing host, a
    blocked literal address and names that only exist on a private network.
    Does not resolve DNS."""
    text = (url or "").strip()
    if not text or len(text) > MAX_URL_LENGTH:
        raise TargetRefused(f"a URL must be 1-{MAX_URL_LENGTH} characters")
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as error:
        raise TargetRefused(f"not a valid URL: {error}") from error
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise TargetRefused("only http and https URLs can be checked")
    if parts.username or parts.password:
        raise TargetRefused("a URL must not contain a user name or password")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise TargetRefused("the URL has no host name")
    literal = _literal_address(host)
    if literal is not None:
        if is_blocked_address(literal):
            raise TargetRefused(f"{literal} is not a public internet address")
        host = literal
    elif "." not in host or host in _BLOCKED_NAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise TargetRefused(f"{host} is not a public internet host name")
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return scheme, host, port or (443 if scheme == "https" else 80), path


def system_resolver(host: str, port: int) -> List[str]:
    """Every address DNS gives for ``host`` (IPv4 first). Raises socket.gaierror."""
    infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    found: List[str] = []
    for family, _type, _proto, _name, sockaddr in infos:
        address = str(sockaddr[0])
        if address not in found:
            found.append(address)
    return sorted(found, key=lambda a: ":" in a)


def allowed_addresses(
    host: str,
    port: int,
    resolve: Resolver = system_resolver,
    blocked: Callable[[str], bool] = is_blocked_address,
) -> List[str]:
    """The addresses to connect to for ``host``. Refuses the host when any
    answer is blocked, so a name that mixes public and private answers cannot
    be used to reach the private one. Raises socket.gaierror on DNS failure."""
    literal = _literal_address(host)
    addresses = [literal] if literal else list(resolve(host, port))
    if not addresses:
        raise socket.gaierror(f"no addresses for {host}")
    refused = [a for a in addresses if blocked(a)]
    if refused:
        raise TargetRefused(f"{host} resolves to {refused[0]}, which is not public")
    return addresses


def check_registration(url: str, resolve: Resolver = system_resolver) -> str:
    """Validate a URL an administrator is registering; returns it normalised.

    A host that does not resolve yet is accepted (the checks will report it as
    a DNS failure); one that resolves to a blocked address is refused."""
    scheme, host, port, path = parse_target(url)
    try:
        allowed_addresses(host, port, resolve)
    except (socket.gaierror, OSError):
        pass
    default = 443 if scheme == "https" else 80
    netloc = f"[{host}]" if ":" in host else host
    if port != default:
        netloc = f"{netloc}:{port}"
    return f"{scheme}://{netloc}{path}"
