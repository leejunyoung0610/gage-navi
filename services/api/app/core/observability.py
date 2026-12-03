"""오류 보고(Sentry) 초기화와 보내기 전 지우기 (docs/01 §6·§7, docs/60 §5, T-082).

- `SENTRY_DSN`이 비어 있으면 아무것도 하지 않는다(로컬·CI·테스트는 그대로 돈다)
- 트레이싱은 켜지 않는다(2026-12-04 사용자 결정 — 표본 요청의 주소까지 가면 지울 범위가 넓어진다)
- 보내지 않는 것: 쿼리스트링(주소 검색어), 요청 본문(정정 요청 메시지 등), 쿠키(관리자 세션),
  요청 헤더, 이용자 IP, 스택 프레임의 지역 변수. SDK 수집 설정(`data_collection`)으로 끄고,
  `before_send`·`before_breadcrumb`에서 한 번 더 지운다(SDK 기본값이 바뀌어도 새지 않게)
- 이벤트에 요청 ID 태그(`request_id`)를 붙인다 — 응답·로그와 같은 값(docs/30 §1)
"""

import logging
import os
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger_for_events

from app.core.request_id import current_request_id

# SDK 3.x는 `data_collection`을 비워 두면 대부분을 모은다 — 범주마다 끈다
DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "database_query_data": False,
    "stack_frame_variables": False,
}
# 요청 정보 중 남기는 것: 경로(쿼리 없음)와 메서드
_REQUEST_KEEP = ("url", "method")
# 브레드크럼 `data`에서 지우는 키 (HTTP 클라이언트·로그)
_BREADCRUMB_DROP = ("http.query", "http.fragment", "query", "params", "body")


def strip_query(url: str) -> str:
    """`https://h/p?q=1#f` → `https://h/p`."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def scrub_event(event: dict[str, Any], _hint: Any = None) -> dict[str, Any]:
    """보내기 전 지우기. 요청은 경로·메서드만, 사용자 정보는 통째로 뺀다."""
    request = event.get("request")
    if isinstance(request, dict):
        kept = {k: request[k] for k in _REQUEST_KEEP if k in request}
        if isinstance(kept.get("url"), str):
            kept["url"] = strip_query(kept["url"])
        event["request"] = kept
    event.pop("user", None)
    # 예외 메시지에는 요청 값(검색어·SQL 인자)이 들어 있을 수 있다 — 종류와 스택만 남긴다
    exception = event.get("exception")
    if isinstance(exception, dict):
        for value in exception.get("values") or []:
            if isinstance(value, dict) and "value" in value:
                value["value"] = ""
    breadcrumbs = event.get("breadcrumbs")
    values = breadcrumbs.get("values") if isinstance(breadcrumbs, dict) else breadcrumbs
    if isinstance(values, list):
        crumbs = [c for c in values if not isinstance(c, dict) or scrub_breadcrumb(c) is not None]
        if isinstance(breadcrumbs, dict):
            breadcrumbs["values"] = crumbs
        else:
            event["breadcrumbs"] = crumbs
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        for key in ("message", "formatted"):
            if isinstance(logentry.get(key), str):
                logentry[key] = _QUERY_IN_TEXT.sub("", logentry[key])
        params = logentry.get("params")
        if isinstance(params, list):
            logentry["params"] = [
                _QUERY_IN_TEXT.sub("", v) if isinstance(v, str) else v for v in params
            ]
    request_id = current_request_id()
    if request_id:
        event.setdefault("tags", {})["request_id"] = request_id
    return event


# 로그 줄 속 URL의 쿼리스트링(`/path?q=…`, `…?keyword=…`) — `?`부터 공백·따옴표 전까지
_QUERY_IN_TEXT = re.compile(r"\?[^\s\"']*")
# 브레드크럼으로 남기지 않는 로거: uvicorn 접속 로그는 경로·쿼리·클라이언트를 담는다
# (`app.core.logging`이 쿼리·IP를 지우지만, 필터가 빠진 설정에서도 새지 않게 통째로 뺀다)
_DROP_BREADCRUMB_LOGGERS = ("uvicorn.access",)


def scrub_breadcrumb(crumb: dict[str, Any], _hint: Any = None) -> dict[str, Any] | None:
    if crumb.get("category") in _DROP_BREADCRUMB_LOGGERS:
        return None
    if isinstance(crumb.get("message"), str):
        crumb["message"] = _QUERY_IN_TEXT.sub("", crumb["message"])
    data = crumb.get("data")
    if isinstance(data, dict):
        for key in _BREADCRUMB_DROP:
            data.pop(key, None)
        if isinstance(data.get("url"), str):
            data["url"] = strip_query(data["url"])
    return crumb


def init_sentry(*, transport: Any = None) -> bool:
    """`SENTRY_DSN`이 있으면 초기화한다. 초기화했으면 `True`. `transport`는 테스트용."""
    dsn = os.environ.get("SENTRY_DSN") or None
    if dsn is None:
        return False
    os.environ.setdefault("SENTRY_AGENT_HINTS", "0")  # SDK 설정 안내 문구를 운영 로그에 찍지 않는다
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT") or None,
        data_collection=DATA_COLLECTION,  # type: ignore[arg-type]
        max_request_body_size="never",
        traces_sample_rate=None,
        before_send=scrub_event,  # type: ignore[arg-type]
        before_breadcrumb=scrub_breadcrumb,
        # ERROR 이상 로그 → 이벤트. 처리되지 않은 예외는 `errors.py`가 따로 보낸다(아래 무시)
        integrations=[LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)],
        transport=transport,
        send_client_reports=False,
    )
    # 5xx 로그 줄은 `capture_exception`과 겹치므로 이벤트로 만들지 않는다
    ignore_logger_for_events("app.core.errors")
    return True
