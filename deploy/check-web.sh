#!/usr/bin/env bash
# 웹 장애 감지 (T-128, docs/01 §7). VM cron이 5분마다 부른다. 컨테이너·파이썬 없이 curl과 sentry-cli만 쓴다
# — 이미지나 가상환경이 깨져도 감시는 돈다(2026-12-04 사용자 결정).
#
# .env의 WEB_CHECK_URLS(쉼표 구분 — 공개 웹의 홈, 층 페이지 하나, 공개 API의 /api/v1/health)를 차례로 연다. 200이 아니거나 제한 시간
# 안에 응답이 없으면 30초 뒤 한 번 더 열고, 그래도 실패하면 sentry-cli로 "web check failed: <경로>"를 보낸다
# (Sentry 규칙 A — 새 이슈·다시 생긴 이슈마다 메일, deploy/README.md 14-5절). 장애가 이어지는 동안은
# 같은 이슈에 쌓여 메일이 쏟아지지 않는다.
# 보내는 것: 경로(쿼리 없음)·실패 종류(timeout·connect·tls·http_<코드>). 응답 본문·헤더는 보내지 않는다.
# API 헬스는 공개 주소(Caddy·TLS 경유)로 넣는다 — API 컨테이너가 죽으면 502, DB가 안 되면 503, 인증서가
# 잘못되면 tls로 잡힌다. 웹 페이지는 ISR 캐시로 API가 멈춰도 200일 수 있어 헬스가 따로 필요하다(2026-12-04
# 사용자 결정).
# 리다이렉트는 따라가지 않는다(3xx도 실패) — WEB_CHECK_URLS에는 최종 https 주소를 넣는다.
#
# 숫자(2026-12-04 사용자 결정): 주기 5분(deploy/crontab), 제한 시간 10초, 같은 실행에서 30초 뒤 1번 더.
# 최악의 경우 주소 3개 × (10 + 30 + 10)초 = 150초로 5분 안에 끝난다.
# 출력: 주소마다 한 줄(ok/fail). 종료 코드: 모두 성공 0, 실패가 있으면 1, 설정 없음 2.
set -uo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"                     # 테스트에서 바꾼다
TIMEOUT_SECONDS="${CHECK_WEB_TIMEOUT:-10}"       # 테스트에서만 바꾼다
RETRY_WAIT_SECONDS="${CHECK_WEB_RETRY_WAIT:-30}" # 테스트에서만 바꾼다

env_value() {
  grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2-
}

urls="$(env_value WEB_CHECK_URLS)"
if [ -z "$urls" ]; then
  echo "check-web: WEB_CHECK_URLS가 비어 있어요 (.env)" >&2
  exit 2
fi
dsn="$(env_value SENTRY_DSN)"

# 한 번 연다. 성공이면 빈 문자열, 실패면 실패 종류를 출력한다
attempt() {
  local code status
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$TIMEOUT_SECONDS" --max-redirs 0 "$1" 2>/dev/null)"
  status=$?
  if [ "$status" -eq 28 ]; then
    echo "timeout"
  elif [ "$status" -eq 35 ] || [ "$status" -eq 51 ] || [ "$status" -eq 58 ] || [ "$status" -eq 60 ]; then
    echo "tls" # TLS 연결·인증서 오류(curl 종료 코드 35·51·58·60)
  elif [ "$status" -ne 0 ] && [ "$code" = "000" ]; then
    echo "connect"
  elif [ "$code" != "200" ]; then
    echo "http_$code"
  fi
}

# `https://host/path?q` → `/path`
path_of() {
  local rest="${1#*://}" path="/"
  case "$rest" in */*) path="/${rest#*/}" ;; esac
  echo "${path%%[?#]*}"
}

notify() {
  local path="$1" kind="$2"
  if [ -z "$dsn" ] || ! command -v sentry-cli > /dev/null; then
    echo "check-web: sentry-cli 또는 SENTRY_DSN이 없어 알리지 못했어요 ($path $kind)" >&2
    return
  fi
  SENTRY_DSN="$dsn" sentry-cli send-event \
    -m "web check failed: $path" \
    -e "failure:$kind" \
    -t "kind:web_check" -t "check_path:$path" \
    > /dev/null \
    || echo "check-web: 보내지 못했어요 ($path $kind)" >&2
}

failed=0
IFS=',' read -r -a list <<< "$urls"
for raw in "${list[@]}"; do
  url="$(echo "$raw" | tr -d '[:space:]')"
  [ -n "$url" ] || continue
  path="$(path_of "$url")"
  kind="$(attempt "$url")"
  if [ -n "$kind" ]; then
    sleep "$RETRY_WAIT_SECONDS"
    kind="$(attempt "$url")"
  fi
  if [ -n "$kind" ]; then
    echo "check-web fail $path $kind"
    notify "$path" "$kind"
    failed=1
  else
    echo "check-web ok $path"
  fi
done
exit "$failed"
