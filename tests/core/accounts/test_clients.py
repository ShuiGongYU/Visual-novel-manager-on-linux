from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from core.accounts.bangumi_client import (
    BangumiAccountClient,
    build_bangumi_authorize_url,
)
from core.accounts.errors import AccountError, AccountErrorKind
from core.accounts.vndb_client import VndbAccountClient


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or ("" if status_code == 204 else "{}")

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def request(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append(
            {"method": method, "url": url, "headers": headers or {}, "json": json, "timeout": timeout}
        )
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url, headers=None, timeout=None):
        return self.request("GET", url, headers=headers, timeout=timeout)

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append(
            {"method": "POST", "url": url, "headers": headers or {}, "data": data, "timeout": timeout}
        )
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_vndb_authinfo_and_missing_permissions():
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                {"id": "u123", "username": "alice", "permissions": ["listread"]},
            )
        ]
    )
    client = VndbAccountClient("secret-vndb-token", session=session)
    with pytest.raises(AccountError) as exc_info:
        client.get_auth_info()
    assert exc_info.value.kind == AccountErrorKind.INSUFFICIENT_PERMISSION
    assert exc_info.value.missing_permissions == ("listwrite",)
    assert session.calls[0]["headers"]["Authorization"] == "token secret-vndb-token"


def test_vndb_patch_preserves_custom_and_wishlist_blacklist_labels():
    session = _FakeSession([_FakeResponse(204)])
    client = VndbAccountClient("tok", session=session)
    client.patch_ulist_entry(
        "27448",
        existing_label_ids=(1, 3, 5, 6, 7, 12),
        status_label_id=2,
        vote=90,
        notes="great",
    )
    call = session.calls[0]
    assert call["method"] == "PATCH"
    assert call["url"].endswith("/ulist/v27448")
    assert call["json"] == {
        "labels_set": [2],
        "labels_unset": [1, 3],
        "vote": 90,
        "notes": "great",
    }


def test_vndb_error_classification_and_redaction():
    for status, expected in (
        (401, AccountErrorKind.INVALID_TOKEN),
        (403, AccountErrorKind.INSUFFICIENT_PERMISSION),
        (429, AccountErrorKind.RATE_LIMITED),
        (500, AccountErrorKind.NETWORK),
    ):
        session = _FakeSession([_FakeResponse(status)])
        client = VndbAccountClient("top-secret-tok", session=session)
        with pytest.raises(AccountError) as exc_info:
            client.get_auth_info()
        assert exc_info.value.kind == expected
        assert "top-secret-tok" not in str(exc_info.value)

    net_session = _FakeSession([requests.ConnectionError("boom top-secret-tok")])
    client = VndbAccountClient("top-secret-tok", session=net_session)
    with pytest.raises(AccountError) as exc_info:
        client.get_auth_info()
    assert exc_info.value.kind == AccountErrorKind.NETWORK
    assert "top-secret-tok" not in str(exc_info.value)


def test_bangumi_authorize_url_and_token_exchange():
    url = build_bangumi_authorize_url("cid-1", "http://127.0.0.1:18456/callback", "st-1")
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert query["client_id"] == ["cid-1"]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == ["http://127.0.0.1:18456/callback"]
    assert query["state"] == ["st-1"]

    session = _FakeSession(
        [
            _FakeResponse(
                200,
                {
                    "access_token": "acc-tok",
                    "refresh_token": "ref-tok",
                    "expires_in": 3600,
                    "user_id": 42,
                },
            )
        ]
    )
    client = BangumiAccountClient(session=session)
    bundle = client.exchange_code(
        client_id="cid-1",
        client_secret="sec-1",
        code="code-1",
        redirect_uri="http://127.0.0.1:18456/callback",
        now=1000,
    )
    assert bundle.access_token == "acc-tok"
    assert bundle.refresh_token == "ref-tok"
    assert bundle.expires_at == 4600
    assert bundle.user_id == "42"
    assert "acc-tok" not in repr(bundle)
    assert "ref-tok" not in repr(bundle)


def test_bangumi_collection_reads_interest_and_puts_selected_fields(monkeypatch):
    monkeypatch.setattr("core.http_retry.time.sleep", lambda _s: None)
    interest = {"type": 3, "rate": 6, "comment": "", "private": False}
    session = _FakeSession(
        [
            _FakeResponse(200, {"id": 297264}),
            _FakeResponse(200, {"id": 297264, "interest": interest}),
            requests.ConnectionError("dropped"),
            _FakeResponse(200, {}),
        ]
    )
    client = BangumiAccountClient("bgm-tok", session=session)
    assert client.get_collection("297264").exists is False
    col = client.get_collection("297264")
    assert (col.exists, col.collection_type, col.rate, col.comment) == (True, 3, 6, "")

    client.upsert_collection("297264", rate=8, comment="hi")
    assert [call["method"] for call in session.calls[2:]] == ["PUT", "PUT"]
    assert session.calls[3]["url"].endswith("/p1/collections/subjects/297264")
    assert session.calls[3]["json"] == {"rate": 8, "comment": "hi"}


@pytest.mark.parametrize("response", [(401, {}), (404, {}), (504, {}), (200, {}), (200, [])])
def test_bangumi_collection_failure_is_not_treated_as_uncollected(response):
    client = BangumiAccountClient("bgm-tok", session=_FakeSession([_FakeResponse(*response)]))
    with pytest.raises(AccountError):
        client.get_collection("297264")


def test_bangumi_reads_retry_after_connection_drop(monkeypatch):
    monkeypatch.setattr("core.http_retry.time.sleep", lambda _s: None)
    session = _FakeSession(
        [
            requests.exceptions.SSLError("eof"),
            requests.ConnectTimeout("slow"),
            _FakeResponse(200, {"id": 7, "username": "alice"}),
        ]
    )
    assert BangumiAccountClient("tok", session=session).get_me().username == "alice"
    assert [call["timeout"] for call in session.calls] == [(10.0, 60.0)] * 3


def test_bangumi_profile_does_not_retry_after_read_timeout():
    session = _FakeSession([requests.ReadTimeout("slow")])
    with pytest.raises(AccountError) as err:
        BangumiAccountClient("tok", session=session).get_me()
    assert err.value.kind == AccountErrorKind.NETWORK
    assert len(session.calls) == 1


def test_bangumi_code_exchange_does_not_resend_after_read_timeout():
    session = _FakeSession([requests.ReadTimeout("slow")])
    with pytest.raises(AccountError) as err:
        BangumiAccountClient(session=session).exchange_code(
            client_id="cid", client_secret="sec", code="code", redirect_uri="http://127.0.0.1/callback"
        )
    assert err.value.kind == AccountErrorKind.NETWORK
    assert [call["timeout"] for call in session.calls] == [(10.0, 30.0)]


def test_bangumi_interest_comment_newlines_normalized():
    parsed = BangumiAccountClient._parse_interest({"type": 2, "rate": 8, "comment": "a\r\rb\r\nc"})
    assert parsed.comment == "a\n\nb\nc"
