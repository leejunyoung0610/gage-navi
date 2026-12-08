"""e2e-full 시드 — 가상 예시 기록과 시험용 관리자 계정 (docs/50 §8 `e2e-full`, T-037).

    cd services/api
    E2E_ADMIN_USERNAME=… E2E_ADMIN_PASSWORD=… uv run python -m tests.e2e_full_seed

필지·업소·주소·날짜는 모두 **가상 예시**다(AGENTS.md §2.3). 관리자 계정 이름·비밀번호는 시험을
띄우는 쪽(CI 작업, 로컬 실행자)이 실행마다 새로 만든 시험용 값을 환경 변수로 준다. 이 모듈은
그 값을 출력하지 않는다. 비밀번호 규칙은 `jobs.set_admin_password`와 같다(12자 이상).

**기록이 이 시드뿐인 DB에서만 돈다.** 다른 인허가 기록이 하나라도 있거나 `APP_ENV=prod`이면 아무것도
바꾸지 않고 종료 코드 2로 멈춘다(개발·운영 DB를 지우지 않게). 다시 돌리면 시드 기록·요약·정정 요청·
숨김을 처음 상태로 되돌린다 — 로컬에서 e2e-full을 다시 돌릴 때 쓴다. 그때는 웹이 지난 실행의
API 응답을 캐시하고 있으므로 `WEB_REVALIDATE_URL`·`REVALIDATE_SECRET`이 있으면 시드 필지의 웹
캐시도 지운다(API의 숨김 처리와 같은 `app.admin.revalidate`). 지우지 못하면 종료 코드 1 —
`next start`는 그 캐시를 디스크에 두어 웹을 다시 띄워도 남는다. 없으면(CI — 웹을 시드 뒤에
새로 빌드해 띄운다) 부르지 않는다.

화면 쪽 시험(`apps/web/tests/e2e-full/corrections.spec.ts`)이 아래 `PNU`·`FLOOR`·상호를
같은 값으로 쓴다.
"""

import asyncio
import json
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin import revalidate
from app.admin.auth import set_password
from app.core.db import get_engine
from app.location.corrections.store import place_paths
from app.location.history.job import build_history
from jobs.set_admin_password import MIN_LENGTH

# 가상 예시 필지: 법정동 코드는 통합 시험(test_admin_corrections)과 같고 이름은 "가상구 가상동"
LEGAL_DONG = ("1121510700", "서울특별시", "가상구", "가상동", "서울특별시 가상구 가상동")
PNU = "1121510700100990001"  # 가상 예시 (가상동 99-1)
FLOOR = "1"
MGMT_PREFIX = "E2E-가상-"  # 시드 기록만 이 관리번호로 시작한다
SOURCE_UPDATED_MAX = datetime(2026, 11, 30, 9, 0, tzinfo=ZoneInfo("Asia/Seoul"))  # 가상 예시


@dataclass(frozen=True)
class SeedRecord:
    mgmt: str
    name: str
    status: str
    opened_on: date
    closed_on: date | None


# 가상 예시 업소 3곳 (같은 층). 시험은 "가상 예시 카페"를 숨긴다
RECORDS = (
    SeedRecord("E2E-가상-001", "가상 예시 분식", "closed", date(2012, 5, 1), date(2016, 8, 31)),
    SeedRecord("E2E-가상-002", "가상 예시 카페", "closed", date(2016, 10, 1), date(2018, 12, 31)),
    SeedRecord("E2E-가상-003", "가상 예시 국숫집", "open", date(2019, 3, 1), None),
)
TARGET_NAME = "가상 예시 카페"

INSERT_RECORD = text(
    """
INSERT INTO license_record
  (license_type, mgmt_no, jurisdiction_code, name, biz_category, status, status_raw,
   opened_on, closed_on, road_addr, pnu, floor, geom, bulk_closure, no_fixed_place, parse_version)
VALUES ('general_restaurant', :mgmt, '3040000', :name, '한식', :status, :status,
        :opened_on, :closed_on, '서울특별시 가상구 가상로 99',
        :pnu, :floor, ST_GeomFromEWKT('SRID=4326;POINT(127.07 37.54)'), false, false,
        'e2e-가상-예시')
"""
)
# 시드가 다시 만드는 표. 시드 기록뿐인 DB에서만 비운다(아래 `_foreign_records` 확인 뒤)
RESET_TABLES = (
    "record_suppression, correction_request, record_prior, floor_summary, parcel, "
    "license_record, data_snapshot"
)


class SeedRefused(Exception):
    """이 DB에는 시드를 넣지 않는다 (다른 기록이 있거나 운영 환경)."""


def admin_credentials(env: dict[str, str]) -> tuple[str, str]:
    username = env.get("E2E_ADMIN_USERNAME", "").strip()
    password = env.get("E2E_ADMIN_PASSWORD", "")
    if not username or len(password) < MIN_LENGTH:
        raise SeedRefused(
            f"E2E_ADMIN_USERNAME과 {MIN_LENGTH}자 이상의 E2E_ADMIN_PASSWORD(시험용 값)가 필요해요"
        )
    return username, password


async def _foreign_records(engine: AsyncEngine) -> int:
    async with engine.connect() as conn:
        count = await conn.execute(
            text("SELECT count(*) FROM license_record WHERE mgmt_no NOT LIKE :prefix"),
            {"prefix": f"{MGMT_PREFIX}%"},
        )
        return int(count.scalar_one())


async def seed(engine: AsyncEngine, env: dict[str, str]) -> dict[str, object]:
    """시드를 넣고 요약을 돌려준다(비밀번호·사용자명은 넣지 않는다)."""
    if env.get("APP_ENV") == "prod":
        raise SeedRefused("APP_ENV=prod에는 시드를 넣지 않아요")
    username, password = admin_credentials(env)
    foreign = await _foreign_records(engine)
    if foreign:
        raise SeedRefused(f"시드가 아닌 인허가 기록 {foreign}건이 있는 DB예요 — 빈 DB에서만 돌려요")

    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {RESET_TABLES} CASCADE"))
        await conn.execute(
            text(
                "INSERT INTO legal_dong (code, sido, sigungu, eupmyeondong, full_name) "
                "VALUES (:code, :sido, :sigungu, :dong, :full) ON CONFLICT (code) DO NOTHING"
            ),
            dict(zip(("code", "sido", "sigungu", "dong", "full"), LEGAL_DONG, strict=True)),
        )
        await conn.execute(
            text(
                "INSERT INTO data_snapshot "
                "(source, license_type, row_count, status, source_updated_max) "
                "VALUES ('license_file', 'general_restaurant', :rows, 'validated', :updated)"
            ),
            {"rows": len(RECORDS), "updated": SOURCE_UPDATED_MAX},
        )
        for record in RECORDS:
            await conn.execute(
                INSERT_RECORD,
                {
                    "mgmt": record.mgmt,
                    "name": record.name,
                    "status": record.status,
                    "opened_on": record.opened_on,
                    "closed_on": record.closed_on,
                    "pnu": PNU,
                    "floor": FLOOR,
                },
            )
    await build_history(engine)
    async with engine.begin() as conn:
        admin = await set_password(conn, username, password)
    web_revalidated = None
    if env.get("WEB_REVALIDATE_URL") and env.get("REVALIDATE_SECRET"):
        web_revalidated = await revalidate.revalidate(place_paths(PNU, FLOOR), 0)
    return {
        "seed": "e2e_full",
        "pnu": PNU,
        "floor": FLOOR,
        "records": len(RECORDS),
        "admin": "created" if admin.created else "updated",
        "web_revalidated": web_revalidated,
    }


async def _main() -> int:
    engine = get_engine()
    try:
        summary = await seed(engine, dict(os.environ))
    except SeedRefused as exc:
        print(f"e2e_full_seed: {exc}", file=sys.stderr)
        return 2
    finally:
        await engine.dispose()
    print(json.dumps(summary, ensure_ascii=False))
    if summary["web_revalidated"] is False:
        # 웹이 지난 실행의 API 응답을 캐시하고 있으면(next start는 디스크에 둔다) 옛 기록을 본다
        print("e2e_full_seed: 웹 캐시를 지우지 못했어요 — 웹을 띄우고 다시 돌려요", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
