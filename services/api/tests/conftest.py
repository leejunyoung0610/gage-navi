"""모든 테스트 공통: 실제 Sentry로 보내지 않는다 (T-082).

`.env`에 운영 `SENTRY_DSN`이 있어도 테스트는 오류 보고를 초기화하지 않는다. 오류 보고 테스트는
가짜 전송(`tests/unit/test_observability.py`)으로 따로 초기화한다.
"""

import os

os.environ.pop("SENTRY_DSN", None)
