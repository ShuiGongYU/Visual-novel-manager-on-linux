from __future__ import annotations

from http.client import HTTPConnection
import socket
import threading
import time

import pytest

from core.accounts.errors import AccountError, AccountErrorKind
from services.accounts.oauth_listener import BangumiOAuthCallbackServer


def _send_callback(port: int, query: str) -> tuple[int, str]:
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", f"/callback?{query}")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        return resp.status, body
    finally:
        conn.close()


def test_oauth_listener_success_does_not_echo_params():
    server = BangumiOAuthCallbackServer(expected_state="expected-state-123", port=0)
    port = server.start()

    def _hit():
        time.sleep(0.05)
        status, body = _send_callback(port, "code=secret-code-xyz&state=expected-state-123")
        assert status == 200
        assert "secret-code-xyz" not in body
        assert "expected-state-123" not in body

    t = threading.Thread(target=_hit, daemon=True)
    t.start()
    result = server.wait_for_callback(timeout_seconds=3)
    t.join(timeout=2)
    assert result.code == "secret-code-xyz"
    assert "secret-code-xyz" not in repr(result)


def test_oauth_listener_ignores_bad_state_and_forged_error():
    server = BangumiOAuthCallbackServer(expected_state="good-state", port=0)
    port = server.start()

    def _hit():
        time.sleep(0.04)
        status_bad, body_bad = _send_callback(port, "code=bad&state=wrong-state")
        assert status_bad == 400
        assert "wrong-state" not in body_bad

        status_forged_err, _ = _send_callback(port, "error=access_denied&state=wrong-state")
        assert status_forged_err == 400

        status_ok, _ = _send_callback(port, "code=good-code&state=good-state")
        assert status_ok == 200

    t = threading.Thread(target=_hit, daemon=True)
    t.start()
    result = server.wait_for_callback(timeout_seconds=3)
    t.join(timeout=2)
    assert result.code == "good-code"


def test_oauth_listener_user_denied_requires_valid_state():
    server = BangumiOAuthCallbackServer(expected_state="good-state", port=0)
    port = server.start()

    def _hit():
        time.sleep(0.05)
        status, _body = _send_callback(port, "error=access_denied&state=good-state")
        assert status == 400

    t = threading.Thread(target=_hit, daemon=True)
    t.start()
    with pytest.raises(AccountError) as exc_info:
        server.wait_for_callback(timeout_seconds=3)
    t.join(timeout=2)
    assert exc_info.value.kind == AccountErrorKind.OAUTH_DENIED


def test_oauth_listener_idle_connection_does_not_block_timeout():
    server = BangumiOAuthCallbackServer(expected_state="good-state", port=0, connection_timeout=0.1)
    port = server.start()
    sock = socket.create_connection(("127.0.0.1", port), timeout=2)
    try:
        start = time.monotonic()
        with pytest.raises(AccountError) as exc_info:
            server.wait_for_callback(timeout_seconds=0.2)
        elapsed = time.monotonic() - start
        assert exc_info.value.kind == AccountErrorKind.OAUTH_TIMEOUT
        assert elapsed < 1.5
    finally:
        sock.close()


def test_oauth_listener_cancel():
    server = BangumiOAuthCallbackServer(expected_state="good-state", port=0)
    server.start()
    timer = threading.Timer(0.08, server.cancel)
    timer.start()
    try:
        with pytest.raises(AccountError) as exc_info:
            server.wait_for_callback(timeout_seconds=3)
        assert exc_info.value.kind == AccountErrorKind.OAUTH_CANCELLED
    finally:
        timer.cancel()


def test_oauth_listener_port_in_use():
    first = BangumiOAuthCallbackServer(expected_state="s1", port=0)
    port = first.start()
    try:
        second = BangumiOAuthCallbackServer(expected_state="s2", port=port)
        with pytest.raises(AccountError) as exc_info:
            second.start()
        assert exc_info.value.kind == AccountErrorKind.PORT_IN_USE
    finally:
        first.close()
