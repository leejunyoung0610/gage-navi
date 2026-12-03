#!/usr/bin/env bash
# 운영 VM에서 배치 잡 하나를 실행한다 (docs/01 §5). 저장소 루트 어디서 불러도 된다.
#   deploy/job.sh correction_maintenance
#   deploy/job.sh ingest_licenses --mode full --type general_restaurant --file /repo/data/raw/…
# 원본 파일은 컨테이너 안에서 /repo/data/… 경로다(compose.prod.yml).
#
# 잡이 0이 아닌 코드로 끝나면 sentry-cli로 "job failed: <잡 이름>"을 보낸다(T-082, docs/01 §7).
# 파이썬 쪽 Sentry가 뜨지 못하는 경우(이미지·가상환경이 깨져 import에서 죽는 경우)도 잡는다.
# 메시지는 잡 이름만 — 원인이 달라도 한 이슈에 쌓여 "1주 안에 2번" 경보가 그 이슈에 걸린다.
# 잡 출력·인자는 보내지 않는다. 종료 코드만 추가 정보로 보낸다.
set -uo pipefail
cd "$(dirname "$0")/.."
name="$1"
shift

docker compose -f deploy/compose.prod.yml --env-file .env run --rm -T api python -m "jobs.${name}" "$@"
code=$?
if [ "$code" -ne 0 ]; then
  deploy/notify-failure.sh "$name" "$code"
fi
exit "$code"
