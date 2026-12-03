"""배치 CLI (python -m jobs.<name>).

`SENTRY_DSN`이 있으면 잡의 ERROR 로그와 처리되지 않은 예외를 오류 보고로 보낸다(T-082).
잡 프로세스가 아예 뜨지 못하는 경우는 `deploy/job.sh`가 `sentry-cli`로 따로 알린다.
"""

from app.core.observability import init_sentry

init_sentry()
