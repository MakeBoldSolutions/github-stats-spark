"""Which website addresses may be registered and checked."""

import socket

import pytest

from spark.sites.guard import (
    TargetRefused,
    allowed_addresses,
    check_registration,
    is_blocked_address,
    parse_target,
)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.5",
        "192.168.1.197",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # shared address space
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "::ffff:192.168.1.1",
        "not-an-address",
    ],
)
def test_non_public_addresses_are_blocked(address):
    assert is_blocked_address(address)


@pytest.mark.parametrize(
    "address", ["93.184.215.14", "185.199.108.153", "2606:4700::6815:10f7"]
)
def test_public_addresses_are_allowed(address):
    assert not is_blocked_address(address)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://localhost:8086/",
        "https://app.localhost/",
        "http://printer.local/",
        "http://router.lan/",
        "http://intranet/",
        "http://127.0.0.1/",
        "http://192.168.1.197:8086/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "ftp://example.com/",
        "file:///etc/passwd",
        "https://user:secret@example.com/",
        "https://",
        "",
    ],
)
def test_private_names_bad_schemes_and_credentials_are_refused(url):
    with pytest.raises(TargetRefused):
        parse_target(url)


def test_parse_target_keeps_path_query_and_port():
    assert parse_target("https://Example.com:8443/a/b?c=1") == (
        "https",
        "example.com",
        8443,
        "/a/b?c=1",
    )
    assert parse_target("http://example.com") == ("http", "example.com", 80, "/")


def test_a_host_with_any_private_answer_is_refused():
    resolve = lambda host, port: ["93.184.215.14", "10.0.0.5"]  # noqa: E731
    with pytest.raises(TargetRefused, match="10.0.0.5"):
        allowed_addresses("mixed.example.com", 443, resolve)


def test_public_answers_are_returned_in_order():
    resolve = lambda host, port: ["93.184.215.14", "2606:4700::6815:10f7"]  # noqa: E731
    assert allowed_addresses("example.com", 443, resolve) == [
        "93.184.215.14",
        "2606:4700::6815:10f7",
    ]


def test_registration_refuses_a_name_that_resolves_to_a_private_address():
    resolve = lambda host, port: ["192.168.1.197"]  # noqa: E731
    with pytest.raises(TargetRefused):
        check_registration("https://home.example.com/", resolve)


def test_registration_accepts_a_host_that_does_not_resolve_yet():
    def resolve(host, port):
        raise socket.gaierror("not found")

    assert check_registration("https://new.example.com", resolve) == (
        "https://new.example.com/"
    )


def test_registration_normalises_case_and_default_port():
    resolve = lambda host, port: ["93.184.215.14"]  # noqa: E731
    assert check_registration("HTTPS://Example.COM:443/Path", resolve) == (
        "https://example.com/Path"
    )
    assert check_registration("http://example.com:8080", resolve) == (
        "http://example.com:8080/"
    )
