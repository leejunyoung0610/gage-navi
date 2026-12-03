#!/usr/bin/env bash
# 잡·스크립트 실패를 sentry-cli send-event로 알린다 (T-082). DSN은 .env의 SENTRY_DSN에서 읽고 출력하지 않는다.
#   deploy/notify-failure.sh <잡 이름> <종료 코드>
# sentry-cli나 DSN이 없으면 경고 한 줄만 쓰고 0으로 끝난다(알림 실패가 잡 결과를 바꾸지 않는다).
# 공식 문서: https://docs.sentry.io/cli/send-event/
set -uo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"  # 테스트에서 바꾼다
name="$1"
code="$2"

dsn="$(grep -E '^SENTRY_DSN=' "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2-)"
if [ -z "$dsn" ] || ! command -v sentry-cli > /dev/null; then
  echo "notify-failure: sentry-cli 또는 SENTRY_DSN이 없어 알리지 못했어요 (job=$name exit=$code)" >&2
  exit 0
fi
SENTRY_DSN="$dsn" sentry-cli send-event \
  -m "job failed: $name" \
  -e "exit_code:$code" \
  -t "job:$name" -t "kind:job_failed" \
  > /dev/null \
  || echo "notify-failure: 보내지 못했어요 (job=$name exit=$code)" >&2
exit 0
