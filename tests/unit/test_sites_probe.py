"""One availability check: redirects through the guard, failure classes, timing."""

import socket
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from spark.sites import probe
from spark.sites.probe import ProbeFailure, Response, check_url

PUBLIC = "93.184.215.14"


def public_resolver(host, port):
    return [PUBLIC]


class FakeClock:
    def __init__(self, step=0.05):
        self.value = 0.0
        self.step = step

    def __call__(self):
        self.value += self.step
        return self.value


def run(url, fetch, resolve=public_resolver, **kwargs):
    return check_url(
        url,
        resolve=resolve,
        fetch=fetch,
        now=lambda: datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc),
        clock=kwargs.pop("clock", FakeClock()),
        **kwargs,
    )


def test_a_200_is_up_with_timing_and_certificate():
    result = run(
        "https://example.com/",
        lambda hop, timeout: Response(200, tls_expires_at="2027-01-01T00:00:00+00:00"),
    )
    assert result.up and result.failure is None
    assert result.status_code == 200
    assert result.response_ms is not None and result.response_ms > 0
    assert result.tls_expires_at == "2027-01-01T00:00:00+00:00"
    assert result.checked_at == "2026-12-05T12:00:00+00:00"


def test_redirects_are_followed_and_recorded():
    answers = {
        "http://example.com/": Response(301, location="https://example.com/"),
        "https://example.com/": Response(302, location="/home"),
        "https://example.com/home": Response(200),
    }
    result = run("http://example.com/", lambda hop, timeout: answers[hop.url])
    assert result.up
    assert result.final_url == "https://example.com/home"
    assert [r["status"] for r in result.redirects] == [301, 302]


def test_a_redirect_to_a_private_address_is_blocked():
    def fetch(hop, timeout):
        return Response(302, location="http://169.254.169.254/latest/meta-data/")

    result = run("https://example.com/", fetch)
    assert not result.up
    assert result.failure == probe.BLOCKED


def test_a_redirect_to_a_name_that_resolves_privately_is_blocked():
    def resolve(host, port):
        return ["10.0.0.8"] if host == "inside.example.com" else [PUBLIC]

    def fetch(hop, timeout):
        assert hop.address == PUBLIC  # never connects to the private one
        return Response(302, location="https://inside.example.com/")

    result = run("https://example.com/", fetch, resolve=resolve)
    assert result.failure == probe.BLOCKED


def test_the_connection_goes_to_the_checked_address():
    seen = []

    def fetch(hop, timeout):
        seen.append((hop.host, hop.address))
        return Response(200)

    run("https://example.com/", fetch)
    assert seen == [("example.com", PUBLIC)]


def test_too_many_redirects():
    result = run(
        "https://example.com/",
        lambda hop, timeout: Response(302, location="https://example.com/again"),
    )
    assert result.failure == probe.REDIRECTS


@pytest.mark.parametrize("status", [404, 500, 503])
def test_an_error_status_is_down_with_the_http_class(status):
    result = run("https://example.com/", lambda hop, timeout: Response(status))
    assert not result.up
    assert result.failure == probe.HTTP
    assert result.detail == f"HTTP {status}"
    assert result.status_code == status


def test_a_3xx_without_a_location_counts_as_up():
    assert run("https://example.com/", lambda hop, timeout: Response(304)).up


def test_a_dns_failure_is_classified():
    def resolve(host, port):
        raise socket.gaierror("Name or service not known")

    result = run(
        "https://gone.example.com/", lambda h, t: Response(200), resolve=resolve
    )
    assert result.failure == probe.DNS


@pytest.mark.parametrize("kind", [probe.CONNECT, probe.TLS, probe.TIMEOUT])
def test_fetch_failures_keep_their_class(kind):
    def fetch(hop, timeout):
        raise ProbeFailure(kind, "boom")

    result = run("https://example.com/", fetch)
    assert result.failure == kind and result.detail == "boom"


def test_the_deadline_covers_every_hop():
    timeouts = []

    def fetch(hop, timeout):
        timeouts.append(timeout)
        return Response(302, location="https://example.com/next")

    result = run("https://example.com/", fetch, timeout=1.0, clock=FakeClock(step=0.3))
    assert result.failure == probe.TIMEOUT
    assert timeouts and all(t <= 1.0 for t in timeouts)


@pytest.mark.parametrize(
    "error, kind",
    [
        (probe.SSLError("certificate verify failed"), probe.TLS),
        (probe.NewConnectionError(None, "refused"), probe.CONNECT),
        (probe.ConnectTimeoutError("connect timed out"), probe.TIMEOUT),
        (probe.ReadTimeoutError(None, "/", "read timed out"), probe.TIMEOUT),
        (ConnectionResetError("reset"), probe.CONNECT),
    ],
)
def test_library_errors_map_to_failure_classes(error, kind):
    assert probe._classify(error).kind == kind


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server API
        if self.path == "/old":
            self.send_response(301)
            self.send_header("Location", "/new")
            self.end_headers()
            return
        self.send_response(200 if self.path == "/new" else 503)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


@pytest.fixture
def local_site():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()


def test_real_http_requests_through_urllib3(local_site):
    """End to end over a real socket. The guard is told the test server's
    address is allowed; the site is reached by a public-looking name."""
    port = local_site
    resolve = lambda host, p: ["127.0.0.1"]  # noqa: E731
    up = check_url(
        f"http://site.example.com:{port}/old",
        resolve=resolve,
        blocked=lambda address: False,
        timeout=5,
    )
    assert up.up and up.status_code == 200
    assert up.final_url == f"http://site.example.com:{port}/new"
    assert up.redirects == [
        {"url": f"http://site.example.com:{port}/old", "status": 301}
    ]

    down = check_url(
        f"http://site.example.com:{port}/broken",
        resolve=resolve,
        blocked=lambda address: False,
        timeout=5,
    )
    assert down.failure == probe.HTTP and down.status_code == 503


def test_a_stopped_site_is_a_connect_failure(local_site):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
    result = check_url(
        f"http://site.example.com:{closed_port}/",
        resolve=lambda host, p: ["127.0.0.1"],
        blocked=lambda address: False,
        timeout=5,
    )
    assert not result.up and result.failure == probe.CONNECT


def test_the_real_guard_refuses_the_local_test_server(local_site):
    result = check_url(
        f"http://site.example.com:{local_site}/new",
        resolve=lambda host, p: ["127.0.0.1"],
        timeout=5,
    )
    assert result.failure == probe.BLOCKED


def test_one_cap_covers_connect_and_headers(monkeypatch):
    """The remaining budget caps connect and response headers together, so a
    slow connect followed by slow headers cannot run to twice the timeout."""
    seen = {}

    class SpyPool:
        def __init__(self, **options):
            seen["timeout"] = options["timeout"]

        def urlopen(self, *args, **kwargs):
            raise TimeoutError("stop here")

        def close(self):
            pass

    monkeypatch.setattr(probe.urllib3, "HTTPConnectionPool", SpyPool)
    hop = probe.Hop(
        "http://site.example.com/", "http", "site.example.com", 80, "/", PUBLIC
    )
    with pytest.raises(ProbeFailure) as failure:
        probe.urllib3_fetch(hop, 7.5)
    assert failure.value.kind == probe.TIMEOUT
    assert seen["timeout"].total == 7.5
