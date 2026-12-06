"""Unit tests for app.core.netguard."""

from __future__ import annotations

import pytest

from app.core.errors import BlockedTargetError, ValidationFailedError
from app.core.netguard import is_ip_allowed, is_port_allowed, resolve_and_check, validate_url


def test_validate_url_accepts_public_http_and_https() -> None:
    res = validate_url("https://api.example.com/health?ok=1")
    assert res.scheme == "https"
    assert res.ascii_host == "api.example.com"
    assert res.port == 443
    assert res.path_and_query == "/health?ok=1"


def test_validate_url_converts_idn_to_punycode() -> None:
    res = validate_url("https://münchen.example.com/status")
    assert res.ascii_host == "xn--mnchen-3ya.example.com"


def test_validate_url_rejects_oversized_and_whitespace() -> None:
    with pytest.raises(ValidationFailedError):
        validate_url("https://example.com/" + "a" * 2048)
    with pytest.raises(ValidationFailedError):
        validate_url("https://example.com/has space")


def test_port_allow_list() -> None:
    assert is_port_allowed(80)
    assert is_port_allowed(443)
    assert is_port_allowed(8080)
    assert not is_port_allowed(22)
    assert not is_port_allowed(6379)
    assert not is_port_allowed(5432)


def test_ip_allow_list_public_vs_private() -> None:
    assert is_ip_allowed("93.184.216.34")
    assert is_ip_allowed("2606:2800:220:1:248:1893:25c8:1946")
    assert not is_ip_allowed("127.0.0.1")
    assert not is_ip_allowed("10.0.0.1")
    assert not is_ip_allowed("169.254.169.254")
    assert not is_ip_allowed("::ffff:127.0.0.1")
    assert not is_ip_allowed("64:ff9b::10.0.0.1")
    assert is_ip_allowed("127.0.0.1", allow_private=True)
    assert not is_ip_allowed("169.254.169.254", allow_private=True)
    assert not is_ip_allowed("::ffff:169.254.169.254", allow_private=True)
    assert not is_ip_allowed("64:ff9b::169.254.169.254", allow_private=True)
    assert not is_ip_allowed("fe80::1", allow_private=True)


def test_resolve_and_check_pins_public_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.netguard._dns_lookup",
        lambda host, port: ["93.184.216.34", "93.184.216.35"],
    )
    resolved = resolve_and_check("https://example.com/health")
    assert resolved.pinned_ip == "93.184.216.34"
    assert resolved.all_ips == ("93.184.216.34", "93.184.216.35")


def test_resolve_and_check_rejects_if_any_ip_is_private(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.netguard._dns_lookup",
        lambda host, port: ["93.184.216.34", "10.0.0.5"],
    )
    with pytest.raises(BlockedTargetError):
        resolve_and_check("https://example.com/health")


def test_netguard_edge_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import time

    from app.core.netguard import _dns_lookup, parse_literal_ip

    assert str(parse_literal_ip("0x7f.0.0.1")) == "127.0.0.1"
    assert str(parse_literal_ip("127.0.1")) == "127.0.0.1"
    assert parse_literal_ip("127..0.1") is None
    assert parse_literal_ip("not-an-ip") is None

    with pytest.raises(ValidationFailedError):
        validate_url("")
    with pytest.raises(ValidationFailedError):
        validate_url("https:///no-host")
    with pytest.raises(ValidationFailedError):
        validate_url("https://./path")
    with pytest.raises(ValidationFailedError):
        validate_url("https://example.com:99999/path")
    with pytest.raises(ValidationFailedError):
        validate_url("https://[invalid/path")
    with pytest.raises(BlockedTargetError):
        validate_url("https://localhost/admin")
    with pytest.raises(BlockedTargetError):
        validate_url("https://singlelabel/path")

    resolved_ip = resolve_and_check("https://93.184.216.34/health")
    assert resolved_ip.pinned_ip == "93.184.216.34"

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=0: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        ],
    )
    assert _dns_lookup("example.com", 443) == ["93.184.216.34"]

    monkeypatch.setattr("app.core.netguard._dns_lookup", lambda host, port: [])
    with pytest.raises(OSError):
        resolve_and_check("https://empty.example.com/health")

    def slow_lookup(host: str, port: int) -> list[str]:
        time.sleep(0.2)
        return ["93.184.216.34"]

    monkeypatch.setattr("app.core.netguard._dns_lookup", slow_lookup)
    with pytest.raises(TimeoutError):
        resolve_and_check("https://slow.example.com/health", dns_timeout_s=0.01)

    def raise_oserror(host: str, port: int) -> list[str]:
        raise OSError("nxdomain")

    monkeypatch.setattr("app.core.netguard._dns_lookup", raise_oserror)
    with pytest.raises(OSError):
        resolve_and_check("https://missing.example.com/health")
