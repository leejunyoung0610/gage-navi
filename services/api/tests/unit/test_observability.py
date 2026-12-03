"""오류 보고(Sentry)로 보내는 이벤트에 개인정보가 없는지 (docs/01 §6·§7, docs/60 §5, T-082).

실제 Sentry로 보내지 않는다 — 가짜 DSN과 가짜 전송으로 이벤트를 모아 본다. 검색어·본문·쿠키·IP는
모두 가상 예시다.
"""

import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from app.address import router as address_router
from app.core import db
from app.core.observability import init_sentry, scrub_event, strip_query
from app.core.ratelimit import correction_limiter, lookup_limiter
from app.main import app
from jobs.correction_maintenance import MaintenanceResult, alert_if_overdue

FAKE_DSN = "https://public@example.invalid/1"  # 가상 예시
KEYWORD = "가상검색어동 123"  # 가상 예시: 보내면 안 되는 값
MESSAGE = "가상 연락처 010-0000-0000"  # 가상 예시
COOKIE = "virtual-session-token-abcdef"  # 가상 예시
CLIENT_IP = "203.0.113.77"  # 문서용 IP 대역(RFC 5737)
PNU = "1121510700100470001"  # 가상 예시


class Collect(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        event = envelope.get_event()
        if event is not None:
            self.events.append(dict(event))


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    transport = Collect()
    monkeypatch.setenv("SENTRY_DSN", FAKE_DSN)
    assert init_sentry(transport=transport) is True
    lookup_limiter.reset()
    correction_limiter.reset()
    yield transport.events
    sentry_sdk.get_client().close()
    sentry_sdk.init(dsn=None)  # 다른 테스트에 남기지 않는다
    lookup_limiter.reset()
    correction_limiter.reset()


def flush() -> None:
    sentry_sdk.flush()


def without_source_lines(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """스택 프레임의 소스 코드 줄(이 테스트 파일의 코드 문자열)은 요청 값이 아니므로 뺀다."""
    copied: list[dict[str, Any]] = json.loads(json.dumps(events, default=str))
    for event in copied:
        for value in (event.get("exception") or {}).get("values") or []:
            for frame in (value.get("stacktrace") or {}).get("frames") or []:
                for key in ("pre_context", "context_line", "post_context"):
                    frame.pop(key, None)
    return copied


def dump(events: list[dict[str, Any]]) -> str:
    return json.dumps(events, ensure_ascii=False, default=str)


def test_no_dsn_means_no_init(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_sentry() is False
    monkeypatch.setenv("SENTRY_DSN", "")
    assert init_sentry() is False


def test_unhandled_error_event_has_no_query_cookie_ip_or_exception_text(
    sent: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """500: 검색어(쿼리스트링·예외 메시지), 관리자 쿠키, 이용자 IP가 없다. 요청 ID 태그는 있다."""

    async def boom(_client: Any, keyword: str, _page: int) -> Any:
        raise RuntimeError(f"upstream exploded for {keyword}")

    monkeypatch.setattr(address_router, "_search", boom)
    app.dependency_overrides[address_router.get_juso_client] = lambda: object()
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                "/api/v1/address/search",
                params={"q": KEYWORD},
                headers={
                    "Cookie": f"gn_admin_session={COOKIE}",
                    "X-Forwarded-For": CLIENT_IP,
                    "X-Real-IP": CLIENT_IP,
                },
            )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 500
    flush()
    assert len(sent) == 1, dump(sent)  # 같은 오류가 두 이벤트로 가지 않는다
    event = sent[0]
    text = dump(sent)
    for secret in (KEYWORD, "가상검색어", COOKIE, CLIENT_IP, "q="):
        assert secret not in text, secret
    assert event["exception"]["values"][-1]["type"] == "RuntimeError"
    assert event["request"] == {
        "url": "http://testserver/api/v1/address/search",
        "method": "GET",
    }
    assert "user" not in event
    assert event["tags"]["request_id"] == response.headers["x-request-id"]


def test_breadcrumbs_from_same_request_do_not_carry_search_keyword(
    sent: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """주소 검색 요청 안에서 오류: 브레드크럼(message·data)까지 이벤트 어디에도 검색어가 없다.

    같은 요청 안의 접속 로그(uvicorn 형식), 쿼리를 담은 로그 줄, 바깥 API 호출(도로명주소 —
    `?keyword=`)을 브레드크럼으로 남긴 뒤 예외를 낸다.
    """

    async def boom(_client: Any, keyword: str, _page: int) -> Any:
        full_path = f"/api/v1/address/search?q={keyword}"
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', f"{CLIENT_IP}:5000", "GET", full_path, "1.1", 200
        )
        logging.getLogger("app.example").info("GET %s took 5ms", full_path)
        sentry_sdk.add_breadcrumb(
            category="httplib",
            message=f"GET https://business.juso.go.kr/addrlink/addrLinkApi.do?keyword={keyword}",
            data={
                "url": f"https://business.juso.go.kr/addrlink/addrLinkApi.do?keyword={keyword}",
                "http.query": f"keyword={keyword}",
            },
        )
        raise RuntimeError(f"upstream exploded for {keyword}")

    monkeypatch.setattr(address_router, "_search", boom)
    app.dependency_overrides[address_router.get_juso_client] = lambda: object()
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            assert client.get("/api/v1/address/search", params={"q": KEYWORD}).status_code == 500
    finally:
        app.dependency_overrides.clear()
    flush()
    assert len(sent) == 1
    crumbs = sent[0]["breadcrumbs"]["values"]
    assert crumbs, "브레드크럼이 실제로 붙었는지(검사가 비어 통과하지 않게)"
    assert {c.get("category") for c in crumbs} >= {"app.example", "httplib"}
    assert "uvicorn.access" not in {c.get("category") for c in crumbs}
    text = dump(without_source_lines(sent))
    for secret in (KEYWORD, "가상검색어", "%EA%B0%80", "q=", "keyword=", CLIENT_IP):
        assert secret not in text, secret


def test_5xx_api_error_event_has_no_request_body(
    sent: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """503(정정 요청 저장 실패): 요청 본문(메시지)이 이벤트에 없다."""

    def broken_engine() -> Any:
        raise RuntimeError(f"db down while saving {MESSAGE}")

    monkeypatch.setattr(db, "get_engine", broken_engine)
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/places/{PNU}/corrections",
            json={"kind": "other", "message": MESSAGE},
            headers={"Cookie": f"gn_admin_session={COOKIE}", "X-Forwarded-For": CLIENT_IP},
        )
    assert response.status_code == 503
    flush()
    assert [e.get("message") or e.get("logentry", {}).get("message") for e in sent] == [
        "api error SERVICE_UNAVAILABLE"
    ]
    text = dump(sent)
    for secret in (MESSAGE, "010-0000-0000", COOKIE, CLIENT_IP):
        assert secret not in text, secret
    assert sent[0]["request"] == {
        "url": f"http://testserver/api/v1/places/{PNU}/corrections",
        "method": "POST",
    }


def test_4xx_is_not_reported(sent: list[dict[str, Any]]) -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/places/123").status_code == 422
    flush()
    assert sent == []


def test_scrub_event_removes_request_parts_user_and_breadcrumb_queries() -> None:
    """SDK 기본값이 바뀌어도 보내기 전에 한 번 더 지운다."""
    event: dict[str, Any] = {
        "request": {
            "url": "https://api.example.invalid/api/v1/address/search?q=x",
            "method": "GET",
            "query_string": "q=x",
            "data": {"message": MESSAGE},
            "cookies": {"gn_admin_session": COOKIE},
            "headers": {"X-Forwarded-For": CLIENT_IP},
            "env": {"REMOTE_ADDR": CLIENT_IP},
        },
        "user": {"ip_address": CLIENT_IP},
        "exception": {"values": [{"type": "ValueError", "value": f"bad {KEYWORD}"}]},
        "breadcrumbs": {
            "values": [
                {
                    "category": "httplib",
                    "data": {"url": "https://h.invalid/p?q=x#f", "http.query": "q=x"},
                }
            ]
        },
    }
    scrubbed = dump([scrub_event(event)])
    for secret in (MESSAGE, COOKIE, CLIENT_IP, KEYWORD, "q=x"):
        assert secret not in scrubbed, secret
    assert strip_query("https://h.invalid/p?q=1#f") == "https://h.invalid/p"


def result(open_requests: int, oldest: int | None) -> MaintenanceResult:
    return MaintenanceResult(0, 0, 0, open_requests, oldest)


def test_overdue_alert_threshold_three_days(caplog: pytest.LogCaptureFixture) -> None:
    """정정 요청 경보(T-115 → T-082): 2일 → 없음, 3일 → ERROR 1건. 수와 일수만 쓴다."""
    caplog.set_level(logging.INFO, logger="jobs.correction_maintenance")
    assert alert_if_overdue(result(0, None)) is False
    assert alert_if_overdue(result(2, 2)) is False
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert alert_if_overdue(result(2, 3)) is True
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert [r.getMessage() for r in errors] == ["correction requests overdue: open=2 oldest_days=3"]


def test_overdue_alert_reaches_sentry_as_one_issue_message(sent: list[dict[str, Any]]) -> None:
    alert_if_overdue(result(1, 4))
    alert_if_overdue(result(2, 5))
    flush()
    assert [e["level"] for e in sent] == ["error", "error"]
    # 날마다 숫자가 달라도 같은 이슈로 묶이게 메시지 틀은 같다
    assert {e["logentry"]["message"] for e in sent} == {
        "correction requests overdue: open=%d oldest_days=%d"
    }
