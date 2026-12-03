#!/usr/bin/env bash
# DB 백업을 Sentry Crons 모니터로 감싸 실행한다 (T-082, docs/01 §7). cron이 backup.sh 대신 이것을 부른다.
# 무료 플랜의 Crons 모니터 1개를 백업에 쓴다(2026-12-04 사용자 결정): 연속 실패·미실행(cron이나
# VM이 멈춤)을 잡는다. 연속 실패 기준(2회)은 Sentry 모니터 설정 화면에서 정한다(deploy/README.md 14절).
# sentry-cli나 DSN이 없으면 경고를 남기고 backup.sh만 실행한다.
# 공식 문서: https://docs.sentry.io/cli/crons/
set -uo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"  # 테스트에서 바꾼다

MONITOR_SLUG=gage-navi-backup
SCHEDULE="30 3 * * *"   # deploy/crontab의 백업 줄과 같아야 한다

dsn="$(grep -E '^SENTRY_DSN=' "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2-)"
if [ -z "$dsn" ] || ! command -v sentry-cli > /dev/null; then
  echo "monitor-backup: sentry-cli 또는 SENTRY_DSN이 없어 감시 없이 실행해요" >&2
  exec deploy/backup.sh
fi
SENTRY_DSN="$dsn" exec sentry-cli monitors run -s "$SCHEDULE" --timezone Asia/Seoul \
  "$MONITOR_SLUG" -- deploy/backup.sh
