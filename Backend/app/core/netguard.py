"""SSRF protection: URL validation, IP range checks, and DNS resolution pinning."""

from __future__ import annotations

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.core.errors import BlockedTargetError, ValidationFailedError

ALLOWED_SCHEMES = frozenset({"http", "https"})

BLOCKED_PORTS = frozenset(
    {
        2375,
        2376,
        2379,
        2380,
        3306,
        5432,
        5984,
        6379,
        6443,
        9200,
        9300,
        10250,
        11211,
        27017,
    }
)

BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
BLOCKED_EXACT_HOSTS = frozenset({"localhost", "localhost.localdomain"})

BLOCKED_IPV4_NETWORKS: tuple[ipaddress.IPv4Network, ...] = (
    ipaddress.IPv4Network("0.0.0.0/8"),
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("100.64.0.0/10"),
    ipaddress.IPv4Network("127.0.0.0/8"),
    ipaddress.IPv4Network("169.254.0.0/16"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.0.0.0/24"),
    ipaddress.IPv4Network("192.0.2.0/24"),
    ipaddress.IPv4Network("192.88.99.0/24"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("198.18.0.0/15"),
    ipaddress.IPv4Network("198.51.100.0/24"),
    ipaddress.IPv4Network("203.0.113.0/24"),
    ipaddress.IPv4Network("224.0.0.0/4"),
    ipaddress.IPv4Network("240.0.0.0/4"),
    ipaddress.IPv4Network("255.255.255.255/32"),
)

BLOCKED_IPV6_NETWORKS: tuple[ipaddress.IPv6Network, ...] = (
    ipaddress.IPv6Network("::/128"),
    ipaddress.IPv6Network("::1/128"),
    ipaddress.IPv6Network("100::/64"),
    ipaddress.IPv6Network("2001::/32"),
    ipaddress.IPv6Network("2001:db8::/32"),
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
    ipaddress.IPv6Network("ff00::/8"),
)

_ALWAYS_BLOCKED_IPV4_NETWORKS: tuple[ipaddress.IPv4Network, ...] = (
    ipaddress.IPv4Network("169.254.0.0/16"),
)

_ALWAYS_BLOCKED_IPV6_NETWORKS: tuple[ipaddress.IPv6Network, ...] = (
    ipaddress.IPv6Network("fe80::/10"),
)

_IPV4_MAPPED_NET = ipaddress.IPv6Network("::ffff:0:0/96")
_NAT64_NET = ipaddress.IPv6Network("64:ff9b::/96")


@dataclass(frozen=True, slots=True)
class ValidatedUrl:
    """Normalized components of a validated target URL."""

    url: str
    scheme: str
    host: str
    ascii_host: str
    port: int
    path_and_query: str


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    """Validated target with pinned IP address."""

    validated: ValidatedUrl
    pinned_ip: str
    all_ips: tuple[str, ...]


def _parse_int_part(part: str) -> int | None:
    if not part:
        return None
    try:
        if part.startswith(("0x", "0X")):
            return int(part, 16)
        if part.startswith("0") and len(part) > 1:
            return int(part, 8)
        return int(part, 10)
    except ValueError:
        return None


def parse_literal_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse standard and non-standard (decimal/octal/hex) literal IP addresses."""
    cleaned = host.strip("[]")
    try:
        return ipaddress.ip_address(cleaned)
    except ValueError:
        pass

    parts = cleaned.split(".")
    if 1 <= len(parts) <= 4:
        nums = [_parse_int_part(p) for p in parts]
        if all(n is not None for n in nums):
            values = [n for n in nums if n is not None]
            if len(values) == 1 and 0 <= values[0] <= 0xFFFFFFFF:
                return ipaddress.IPv4Address(values[0])
            if len(values) == 2 and 0 <= values[0] <= 0xFF and 0 <= values[1] <= 0xFFFFFF:
                return ipaddress.IPv4Address((values[0] << 24) | values[1])
            if (
                len(values) == 3
                and 0 <= values[0] <= 0xFF
                and 0 <= values[1] <= 0xFF
                and 0 <= values[2] <= 0xFFFF
            ):
                return ipaddress.IPv4Address((values[0] << 24) | (values[1] << 16) | values[2])
            if len(values) == 4 and all(0 <= v <= 0xFF for v in values):
                return ipaddress.IPv4Address(
                    (values[0] << 24) | (values[1] << 16) | (values[2] << 8) | values[3]
                )
    return None


def is_ip_allowed(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | str,
    *,
    allow_private: bool = False,
) -> bool:
    """Return True only if the IP address is publicly routable and not in blocked ranges."""
    addr = ipaddress.ip_address(ip_obj) if isinstance(ip_obj, str) else ip_obj

    if isinstance(addr, ipaddress.IPv6Address):
        if addr in _IPV4_MAPPED_NET:
            mapped = addr.ipv4_mapped
            return mapped is not None and is_ip_allowed(mapped, allow_private=allow_private)
        if addr in _NAT64_NET:
            embedded_v4 = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
            return is_ip_allowed(embedded_v4, allow_private=allow_private)
        if any(addr in net for net in _ALWAYS_BLOCKED_IPV6_NETWORKS):
            return False
        if allow_private:
            return True
        if not addr.is_global:
            return False
        return not any(addr in net for net in BLOCKED_IPV6_NETWORKS)

    if any(addr in net for net in _ALWAYS_BLOCKED_IPV4_NETWORKS):
        return False
    if allow_private:
        return True
    if not addr.is_global:
        return False
    return not any(addr in net for net in BLOCKED_IPV4_NETWORKS)


def is_port_allowed(port: int) -> bool:
    """Allow ports 80, 443, and 1024-65535 except known internal service ports."""
    if port in (80, 443):
        return True
    return bool(1024 <= port <= 65535 and port not in BLOCKED_PORTS)


def validate_url(url: str, *, allow_private: bool = False) -> ValidatedUrl:
    """Validate URL syntax, scheme, userinfo, port, hostname, and literal IPs."""
    if not url or len(url) > 2048 or any(ch.isspace() for ch in url):
        raise ValidationFailedError(
            code="invalid_url",
            message="URL must be non-empty, <= 2048 characters, and contain no whitespace.",
        )

    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise ValidationFailedError(code="invalid_url", message="Malformed URL.") from exc

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise BlockedTargetError("Only http and https URLs are allowed.")

    if parts.username is not None or parts.password is not None:
        raise BlockedTargetError("Credentials in URLs are not allowed.")

    raw_host = parts.hostname
    if not raw_host:
        raise ValidationFailedError(code="invalid_url", message="URL must include a hostname.")

    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise ValidationFailedError(code="invalid_url", message="Invalid port in URL.") from exc

    if not is_port_allowed(port):
        raise BlockedTargetError(f"Port {port} is not allowed.")

    lower_host = raw_host.lower().rstrip(".")
    if not lower_host:
        raise ValidationFailedError(code="invalid_url", message="URL must include a hostname.")

    literal_ip = parse_literal_ip(lower_host)
    if literal_ip is not None:
        if not is_ip_allowed(literal_ip, allow_private=allow_private):
            raise BlockedTargetError("Target IP address is in a blocked range.")
        ascii_host = str(literal_ip)
    else:
        try:
            ascii_host = lower_host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValidationFailedError(
                code="invalid_url", message="Invalid internationalized hostname."
            ) from exc

        if not allow_private:
            if ascii_host in BLOCKED_EXACT_HOSTS or ascii_host.endswith(BLOCKED_HOST_SUFFIXES):
                raise BlockedTargetError("Target hostname is not allowed.")
            if "." not in ascii_host:
                raise BlockedTargetError("Bare single-label hostnames are not allowed.")

    path = parts.path or "/"
    path_and_query = f"{path}?{parts.query}" if parts.query else path

    return ValidatedUrl(
        url=url,
        scheme=scheme,
        host=raw_host,
        ascii_host=ascii_host,
        port=port,
        path_and_query=path_and_query,
    )


def _dns_lookup(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    seen: list[str] = []
    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        ip_str = str(sockaddr[0])
        if ip_str not in seen:
            seen.append(ip_str)
    return seen


def resolve_and_check(
    url: str,
    *,
    allow_private: bool = False,
    dns_timeout_s: float = 3.0,
) -> ResolvedTarget:
    """Validate URL, resolve A/AAAA records within timeout, and reject any blocked IP."""
    validated = validate_url(url, allow_private=allow_private)

    literal_ip = parse_literal_ip(validated.ascii_host)
    if literal_ip is not None:
        if not is_ip_allowed(literal_ip, allow_private=allow_private):
            raise BlockedTargetError("Target IP address is in a blocked range.")
        ip_str = str(literal_ip)
        return ResolvedTarget(validated=validated, pinned_ip=ip_str, all_ips=(ip_str,))

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_dns_lookup, validated.ascii_host, validated.port)
        try:
            ips = future.result(timeout=dns_timeout_s)
        except FuturesTimeoutError as exc:
            raise TimeoutError("DNS resolution timed out.") from exc
        except OSError as exc:
            raise OSError(f"DNS resolution failed: {exc}") from exc

    if not ips:
        raise OSError("DNS resolution returned no addresses.")

    for ip_str in ips:
        if not is_ip_allowed(ip_str, allow_private=allow_private):
            raise BlockedTargetError("Hostname resolved to a blocked IP address.")

    return ResolvedTarget(validated=validated, pinned_ip=ips[0], all_ips=tuple(ips))
