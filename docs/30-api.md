# 30. API 명세

- 기본 경로: 공개 `/api/v1`, 관리자 `/admin/v1`
- 형식: JSON(UTF-8). 날짜 `YYYY-MM-DD`, 시각 ISO 8601(+09:00 표기). 금액은 원 단위 정수. 퍼센트·비율은 문자열 소수(`"0.4340"`)
- 요청 모델은 Pydantic `extra="forbid"` — 알 수 없는 필드는 422
- OpenAPI는 FastAPI가 생성. 프론트 타입은 `pnpm gen:api`(openapi-typescript)로 생성하며, CI가 생성 결과와 커밋된 파일의 차이를 검사한다
- 아래 예시의 코드·수치·상호는 형식 설명용이다

## 1. 공통 응답

성공:
```json
{ "data": { }, "meta": { "request_id": "01J…", "data_as_of": "2026-11-01" } }
```
오류:
```json
{ "error": { "code": "NO_HISTORY", "message": "이 필지에는 인허가 기록이 없어요.", "details": {} }, "meta": { "request_id": "01J…" } }
```

| code | HTTP | 의미 |
|---|---|---|
| `VALIDATION_ERROR` | 422 | 입력 검증 실패 (`details.fields`) |
| `NOT_FOUND` | 404 | 리소스 없음 |
| `NO_HISTORY` | 404 | 필지·층은 유효하나 이력 없음 |
| `RATE_LIMITED` | 429 | 호출 제한 (`Retry-After` 헤더) |
| `UPSTREAM_UNAVAILABLE` | 502 | 도로명주소·지도 API 실패 |
| `SERVICE_UNAVAILABLE` | 503 | DB 등 내부 의존성 장애 (헬스체크 포함) |
| `UNAUTHORIZED` / `FORBIDDEN` | 401 / 403 | 관리자 인증 |
| `CONFLICT` | 409 | 규칙 승인 경합 등 |
| `INTERNAL` | 500 | 그 외 (메시지는 일반 문구, 상세는 Sentry) |

- **요청 ID** (T-023, 2026-10-14 사용자 지시): 요청마다 **한 번** 만든다(ULID 26자). 같은 값을 성공·오류 응답의 `meta.request_id`, 응답 헤더 `X-Request-ID`, 그 요청에서 남기는 모든 로그(`request_id=…`), Sentry 이벤트 태그(T-082)에 쓴다. 사용자가 오류 화면의 ID를 알려 주면 그 값으로 로그를 찾는다. 클라이언트가 보낸 `X-Request-ID`는 쓰지 않는다(위조·충돌 방지)
- **접속 로그** (T-023): 요청마다 한 줄 `request_id=… method=… path=… status=… latency_ms=…`(로거 `app.access`). 경로는 쿼리스트링을 뺀 것이고 본문은 남기지 않는다(docs/01 §6). **어떤 로그에도 클라이언트 IP를 남기지 않는다** — uvicorn 접속 로그의 클라이언트 주소는 `-`로 바꾼다(T-104, docs/60 §5)
- **`VALIDATION_ERROR`의 `details.fields`** (T-023): `{"<필드>": "<오류 종류>"}`. 필드는 요청 위치(`body`·`query`·`path`)를 뺀 경로를 `.`로 이은 것(`"message"`, `"items.0.code"`), 오류 종류는 Pydantic 오류 유형(`missing`, `string_too_long`, `extra_forbidden` 등) 또는 라우터가 정한 값(`invalid_format` 등). **입력값은 응답·로그에 되돌려 보내지 않는다**(FastAPI 기본 형식의 `input`을 쓰지 않는다 — 정정 요청 메시지에 연락처가 들어올 수 있다)
- **`INTERNAL`** (T-023): 처리되지 않은 예외는 `"일시적인 문제가 생겼어요. 잠시 후 다시 시도해 주세요."`로 응답한다. 로그에는 요청 ID·경로·예외 종류 이름만 남긴다(예외 메시지에 요청 값이 들어 있을 수 있다). DB 엔진도 오류 메시지에 SQL 인자를 넣지 않게 설정한다(`hide_parameters`)

**CORS** (T-032, 2026-10-19): 웹은 브라우저에서 공개 API를 바로 부른다(주소 검색·좌표 결과). 환경 변수 `CORS_ALLOWED_ORIGINS`(쉼표로 구분한 출처 목록, 예 `http://localhost:3000`)에 적힌 출처만 허용한다. 값이 없으면 어느 출처도 허용하지 않는다(기본값으로 `*`를 쓰지 않는다). 허용 메서드는 브라우저가 부르는 `GET`과 정정 요청(`POST /places/{pnu}/corrections`, T-033 정정 요청 시트)·측정 이벤트(`POST /measure/events`, T-104)의 `POST`이고, 허용 요청 헤더는 JSON 본문용 `Content-Type`뿐이다(T-033, 2026-10-19). 자격 증명(쿠키)은 허용하지 않는다. 운영 도메인 등록은 T-081

**호출 제한(IP 기준)**: 조회 120회/분(주소 검색 포함), 평가(`*/evaluate`) 20회/분, 정정 요청 5회/시간, 측정 이벤트 120회/분(조회와 따로 센다, T-104). IP는 프로세스 메모리에만 두고 제한 시간이 지나면 버린다(docs/60 §5).
**서버 렌더링 공유 한도** (ADR-031, 2026-10-21): 조회 요청의 헤더 `x-ssr-secret`이 환경 변수 `API_SSR_SECRET`과 같으면 IP 한도 대신 **서버 렌더링 요청 전체를 하나로 세는 600회/분**을 적용한다. 헤더가 없거나 틀리면 IP 기준이다(401이 아니다). `API_SSR_SECRET`이 없으면 헤더를 보지 않는다. 웹 서버(필지·층 페이지, 사이트맵)만 이 헤더를 보내고 값은 서버 전용 환경 변수다. 초과하면 IP 한도와 같은 429 `RATE_LIMITED` + `Retry-After`. 운영 VM 처리량 측정 뒤 낮출 수 있다(ADR-031 조건)
**압축**: 요청에 `Accept-Encoding: gzip`이 있고 응답 본문이 1,000바이트 이상이면 gzip으로 압축한다(T-022). 큰 목록(층 이력 `history`, 층 미상 기록 `history_without_floor`)을 자르지 않고 전부 내보내는 대신 압축한다.
**캐시**: 장소 조회 `Cache-Control: public, max-age=300` (API 앞에 CDN 없음) / 평가 `no-store`. 웹의 장소 페이지는 ISR(1일)이며, 관리자가 정정 요청으로 기록을 숨기면 API가 웹의 `POST /api/revalidate`(헤더 `x-revalidate-secret`)를 호출해 해당 `/place/{pnu}`·`/place/{pnu}/{floor}`를 즉시 재생성한다.

## 2. 공개 API

### `GET /api/v1/health`
`{"status": "ok", "db": "ok", "location_snapshot": "2026-11", "approved_rules": 14}`

- 공통 응답(§1)의 예외: 성공 응답을 `data`/`meta`로 감싸지 않는다 (모니터링 도구용). 오류는 §1 형식 그대로 503 `SERVICE_UNAVAILABLE`
- `location_snapshot`은 정규화까지 통과한(`validated`) 종류별 최신 스냅샷 중 **기준율 그룹 종류**(식품 3종)의 `source_updated_max` 중 가장 이른 값의 연-월(Asia/Seoul, `YYYY-MM`. 기준율 그룹 종류의 스냅샷이 없으면 모든 종류 — T-140, docs/50 §2). 식품 3종 합산 통계의 기준일과 같은 날짜에서 나온다(T-019). `validated` 스냅샷이 하나도 없으면 `null`
- `location_snapshot`·`approved_rules`는 값을 알 수 없으면 `null`. 채우는 시점: `location_snapshot`은 T-016(`data_snapshot` 기록), `approved_rules`는 T-055(규칙 버전 배포). 그 전에는 항상 `null`

### `GET /api/v1/address/search?q={검색어}&page={1}`
도로명주소 API 프록시. `q` 2자 이상.
```json
{"data": {"items": [{
  "road_addr": "서울특별시 광진구 능동로 120",
  "jibun_addr": "서울특별시 광진구 화양동 1",
  "building_name": "○○빌딩",
  "pnu": "1121510700100010000",
  "has_history": true,
  "related_pnus": ["1121510700100040001", "1121510700100040003"],
  "related_with_history": [{"pnu": "1121510700100040001", "jibun_label": "서울특별시 광진구 화양동 4-1"}]
}], "page": 1, "total": 3}}
```
`has_history`: `parcel` 테이블 존재 여부. `parcel`은 이력에 보이는 기록 `H`로 만든다 — T-111부터 표시 전용 종류만 있는 필지도 `true`다(docs/10 §7.0).

- `related_pnus`(T-022, 2026-10-14): 같은 건물의 관련지번(대표 지번이 아닌 다른 필지) PNU 목록. 검색 호출에 `addInfoYn=Y`를 켜서 **같은 한 번의 호출**로 받은 `relJibun`에서 만든다. 새 호출·새 API는 없다
  - `relJibun`은 법정동 **이름**만 준다(`서울특별시 광진구 자양동 225-79,화양동 4-1,4-3`). 이름이 바뀔 때만 적혀 있어 앞 항목의 이름을 이어 쓰고, 이름 낱말이 시도로 시작하지 않으면 앞 이름의 끝 낱말을 그만큼 바꾼다(`화양동` → `서울특별시 광진구 화양동`). 그 이름으로 `legal_dong.full_name`을 찾아 코드를 정한다(docs/10 §2.1과 같은 조회: 현행 코드 하나 → 그 코드, 현행이 없고 폐지 코드 하나 → 그 코드, 그 밖에는 찾지 못함)
  - 코드를 찾지 못하거나 읽을 수 없는 항목은 뺀다(기본값으로 채우지 않는다, ADR-003). 대표 지번의 PNU와 같은 값과 중복은 빼고, `relJibun`에 나온 순서를 지킨다
  - `relJibun`이 없거나 형식이 달라도 검색은 실패시키지 않고 빈 목록이다(가이드: 추가 항목은 "추후 특정항목이 제거되거나 추가될 수 있다"). `pnu`가 `null`인 항목도 `related_pnus`는 따로 만든다
  - `related_with_history`(T-033, 2026-10-19): `related_pnus` 중 `parcel`에 있는(이력에 보이는 기록이 있는 — T-111부터 표시 전용 종류 포함) 필지만 `{pnu, jibun_label}`로, `related_pnus`의 순서대로. `jibun_label`은 `parcel.jibun_label`(필지 응답과 같은 값). `related_pnus`가 `[]`이면 `[]`, `null`이면 `null`. `has_history`와 같은 조회 한 번(`parcel`)으로 만들고 캐시하지 않는다. 필지 페이지의 "같은 건물의 다른 필지 기록"(docs/40 §4.3)이 쓴다

- 한 페이지 최대 10건(docs/40 §4.2). `total`은 도로명주소 API가 알려준 전체 건수
- 응답 필드로 PNU를 만들 수 없는 항목(법정동코드·산 여부·본번·부번 중 하나라도 없거나 형식이 다름)은 `pnu`와 `has_history`가 둘 다 `null`이다. 기본값으로 채우지 않는다(ADR-003)
- 검색어 정제: 도로명주소 API가 차단하는 특수문자(`% = < > [ ] ' " + ;`)와 SQL 예약어(낱말 단위)를 지우고 공백을 하나로 줄인 뒤 보낸다(`data/README.md` "도로명주소 검색 API 이용 조건"). 정제한 뒤 2자 미만이면 422
- 오류: 검색어가 짧거나 도로명주소 API가 검색어를 받지 않으면(시도명만 입력 등) 422 `VALIDATION_ERROR`(`details.fields.q`에 `too_short` 또는 도로명주소 API 오류코드), `page`가 1 미만이면 422(`details.fields.page`), 호출 제한 429, 도로명주소 API 실패·승인키 없음 502 `UPSTREAM_UNAVAILABLE`, `parcel`·`legal_dong` 조회 실패 503
- 캐시: 정제한 검색어와 페이지가 같으면 24시간 동안 도로명주소 API를 다시 부르지 않는다. 캐시에는 검색어 → 도로명주소 API 결과만 있다(요청한 사람에 관한 값 없음, 프로세스 메모리). `has_history`는 캐시하지 않고 매번 조회한다
- **검색어는 로그에 남기지 않는다.** 접속 로그는 쿼리스트링을 지운 경로만 쓴다
- `meta`에는 `request_id`만 있다(`data_as_of` 없음 — 이 응답의 주소는 도로명주소 API의 현재 값이다)

### `GET /api/v1/address/reverse?lat={위도}&lng={경도}`
좌표 → 그 지점의 필지와 주소 (T-032). "현재 위치로 찾기"와 "지도에서 고르기"(docs/40 §4.2)가 같이 쓴다.
```json
{"data": {
  "pnu": "1121510700100010000",
  "items": [{
    "road_addr": "서울특별시 광진구 능동로 120",
    "jibun_addr": "서울특별시 광진구 화양동 1",
    "building_name": "○○빌딩",
    "pnu": "1121510700100010000",
    "has_history": true,
    "related_pnus": ["1121510700100040001"]
  }]
}, "meta": {"request_id": "01J…"}}
```
항목은 주소 검색과 같은 `AddressItem`이다.

1. 카카오 `coord2regioncode`의 `region_type` `B`(법정동) 문서의 `code`(10자리)와, `coord2address`의 지번 주소 `mountain_yn`(산 여부)·`main_address_no`(본번)·`sub_address_no`(부번, 빈 문자열이면 0)로 PNU를 만든다(docs/10 §2.1과 같은 19자리). 이름으로 법정동을 찾지 않는다
2. 그 주소(도로명 주소가 있으면 도로명, 없으면 지번 주소 문자열)로 도로명주소 검색(§2 `address/search`와 같은 호출, 첫 페이지)을 한 번 더 부르고, **결과 중 `pnu`가 1의 PNU와 같은 항목만** 남긴다. "어느 것을 고를지" 규칙은 두지 않는다. 남은 항목의 `related_pnus`·`has_history`는 주소 검색과 같은 방법으로 만든다
3. 같은 항목이 여럿이면(한 필지에 건물 여러 개) 모두 돌려주고 사용자가 고른다
4. 같은 항목이 없거나 도로명주소 검색이 실패하면 카카오 응답으로 1건을 만든다: `road_addr`는 카카오 도로명 주소(없으면 `null` — "도로명 주소는 좌표에 따라 반환되지 않을 수 있습니다"), `jibun_addr`는 카카오 지번 주소, `building_name`은 카카오 건물명(없으면 `null`), **`related_pnus`·`related_with_history`는 `null`**(같은 건물의 다른 필지를 확인하지 못함 — 빈 목록 `[]`은 "확인했고 없음"이라 쓰지 않는다, ADR-003)
5. 법정동코드나 지번을 얻지 못하면(도로·하천·바다 등) `pnu`가 `null`이고 `items`는 빈 목록이다(UNKNOWN). 추측해서 채우지 않는다

- `AddressItem`의 `road_addr`와 `related_pnus`·`related_with_history`는 `null`일 수 있다(2026-10-19). **주소 검색(`address/search`)은 모두 항상 값을 준다** — `null`은 이 API의 4번 경우에만 나온다
- 오류: `lat`·`lng`가 없거나 숫자가 아니거나 범위(위도 −90~90, 경도 −180~180) 밖이면 422 `VALIDATION_ERROR`(`details.fields`), 호출 제한 429(조회 API 한도를 같이 쓴다), 카카오 실패·REST 키 없음 502 `UPSTREAM_UNAVAILABLE`, `parcel`·`legal_dong` 조회 실패 503
- **캐시하지 않는다.** 카카오 응답(가공한 값 포함)은 요청을 처리하는 동안 한 번만 쓰고 저장·캐시·로그하지 않는다(`data/README.md` "카카오 지도·로컬 API 이용 조건"). 2번의 도로명주소 검색도 이 경로에서는 캐시를 읽지도 쓰지도 않는다(검색어가 카카오 응답에서 나온다)
- **좌표는 로그에 남기지 않는다**(ADR-014). 접속 로그는 쿼리스트링을 지운 경로만 쓰고, 로그에는 실패 종류만 쓴다
- `meta`에는 `request_id`만 있다

### `GET /api/v1/places/{pnu}`
```json
{"data": {
  "pnu": "1121510700100470001",
  "jibun_label": "서울특별시 광진구 화양동 47-1",
  "road_addr": "서울특별시 광진구 ○○로 12",
  "location": {"lat": 37.54, "lng": 127.07},
  "floors": [{"floor": "B1", "record_count": 3, "open_now_count": 1,
              "open_now_license_types": ["rest_restaurant"], "last_closed_on": "2019-08-30"},
             {"floor": "1",  "record_count": 7, "open_now_count": 0,
              "open_now_license_types": [], "last_closed_on": "2023-02-28"}],
  "records_without_floor": 4,
  "history_without_floor": [{
    "record_id": 880, "name": "○○식당", "license_type": "general_restaurant", "biz_category": "한식",
    "opened_on": "1998-05-11", "closed_on": "2003-02-28", "status": "closed", "status_label": null,
    "tenure_days": 1754, "ho_list": [], "bulk_closure": false, "bulk_closure_detail": null
  }],
  "license_kinds": [{"code": "general_restaurant", "name": "일반음식점", "label": "일반음식점",
                     "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
                    {"code": "rest_restaurant", "name": "휴게음식점", "label": "휴게음식점",
                     "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}}]
}, "meta": {"request_id": "01J…", "data_as_of": "2026-11-01"}}
```
- 오류: PNU가 19자리 숫자가 아니면 422 `VALIDATION_ERROR`(`details.fields.pnu`), `parcel`에 없으면 404 `NO_HISTORY`(메시지 "이 필지에는 인허가 기록이 없어요." — T-111부터 식품 밖 종류도 적재해 "식품 업소"를 뺐다), DB 실패 503
- **기록의 범위** (T-111, docs/10 §7.0): 응답의 기록·층 목록은 이력에 보이는 **모든 종류**다(표시 전용 종류 포함). 업종 이름은 `license_kinds`
- `jibun_label`·`road_addr`·`location`은 `parcel`(docs/10 §7.1 빌드). `location`은 좌표가 없으면 `null`
- `floors`: `parcel.floors` 순서(B2, B1, 1, 2, …, RF)의 층마다 `floor_summary`의 `record_count`·`open_now_count`
  - (T-133, 2026-12-06 — 건물 단면 docs/40 §13.2) 층 한 줄에 쓰는 값 두 개를 더한다. 둘 다 그 층의 **이력에 보이는 기록 `H`**(층 이력 `history`와 같은 집합 — 숨김·고정 자리 없음 제외)에서 **요청 때 센다**. 테이블은 바꾸지 않는다(docs/04 그대로 — 필지당 `license_record (pnu, floor)` 인덱스 조회 한 번)
  - `open_now_license_types`: 그 층에서 `status = 'open'`인 기록의 업종 코드, 종류마다 한 번, 등록표 순서(등록표에 없는 코드는 그 뒤에 코드 문자열 순). 영업 중 기록이 없으면 `[]`. `open_now_count`와 같은 기록을 본다 — 신고 지연 의심(`stale_suspect`)을 빼지 않는다(docs/10 §7.1). 이름은 `license_kinds`에서 찾는다
  - `last_closed_on`: 그 층에서 `status = 'closed'`이고 폐업일이 있는 기록의 가장 늦은 `closed_on`. 없으면 `null`. 폐업 처리 몰린 날의 폐업도 그대로 센다 — 층 이력 `history`의 `closed_on`과 같은 값이고, 구분은 층 페이지의 배지가 한다(docs/40 §13.2 결정)
- `meta.data_as_of`: 이력 기준일 = 기준율 그룹 종류의 현재(`validated`) 스냅샷의 `source_updated_max` 중 가장 이른 날짜(Asia/Seoul. 그런 스냅샷이 없으면 모든 종류 — T-140) — `jobs.build_history`의 기본 기준일과 같다. 진행 일수 `tenure_days`도 이 날짜로 센다. 표시 전용 종류가 검증 실패로 지난 값에 남은 달에는 그 종류 기록이 이 날짜보다 앞 데이터다(docs/50 §2 — 응답에 종류별 기준일은 없다)
- `records_without_floor`: 층 정보가 없어 층 이력에 포함되지 않은 기록 수
- `history_without_floor`: 그 기록들의 목록(T-018에서 결정, 2026-10-13). `opened_on` 오름차순, 항목은 층 이력의 `history`와 같되 `stale_suspect`는 없다(층키가 있어야 판정한다). 숨김 기록(`record_suppression`)과 `no_fixed_place` 기록은 뺀다. 기준율(`base_rate`)·`notices`는 주지 않는다. `len(history_without_floor) = records_without_floor`
  - **응답 크기 제한은 두지 않는다**(T-022에서 결정, 2026-10-14). 층 이력 `history`도 같은 원칙으로 전부 내보낸다. 큰 응답은 압축하고(§1), 화면은 처음 일부만 그리고 나머지는 "전체 보기"로 그린다(데이터는 다 받는다, T-033)
  - 측정(2026-10 데이터): 층 미상 기록이 있는 필지 115,086곳, 필지당 99번째 백분위 16건, 최대 617건. 50건 넘는 필지 113곳, 100건 넘는 29곳, 200건 넘는 6곳. 압축 전후 크기는 아래 "응답 크기"
  - **응답 크기**(2026-10-14 측정, 개발 DB 2026-10 데이터, gzip은 서버 압축 그대로 전송된 바이트):

    | 응답 | 항목 수 | 압축 전 | gzip |
    |---|---|---|---|
    | 가장 큰 층 이력 (`/places/{pnu}/floors/{floor}`) | `history` 2,370건 | 670,545바이트 (약 655KB) | 55,295바이트 (약 54KB) |
    | 가장 큰 층 미상 목록 (`/places/{pnu}`) | `history_without_floor` 617건 | 166,492바이트 (약 163KB) | 16,303바이트 (약 16KB) |

  - (T-132, 2026-12-06) 업종 정보는 응답에 한 번(`license_kinds`)이라 기록 크기는 그대로다. 가상 API(`tests/e2e/mock-api.mjs`) 2,370건 층 페이지 HTML(로컬 프로덕션 빌드, fetch 캐시 비우고 잼): T-132 전 압축 전 901,569바이트·gzip 71,129바이트 → 응답에 한 번 901,745바이트·gzip 71,203바이트. 처음 구현(기록마다 `license_kind`)은 1,313,949바이트·gzip 73,731바이트였다

- **`license_kinds`** (T-132, ADR-033 — 업종 이름·그룹은 서버 값으로 화면에 보낸다): 이 응답의 기록(`history_without_floor`)에 나오는 업종(인허가 종류)을 **응답에 한 번** 준다. 층 이력 응답에도 같은 필드가 있다(그 응답의 `history` 기준)
  - (T-133) 필지 응답은 층 목록의 영업 중 업종(`floors[].open_now_license_types`)도 함께 넣는다 — 기록 목록과 층 목록에 나오는 종류의 합집합
  - 기록에는 종류 코드 `license_type`만 있다. 화면은 `license_kinds`로 코드 → 항목을 찾아 이름을 쓴다(웹에 업종 상수를 두지 않는다 — `apps/web/tests/unit/license-kinds.test.ts`)
  - 항목 `{code, name, label, group: {code, name, shape}}`: `code` = 종류 코드, `name` = 원천 개방서비스 이름(`일반음식점`, `제과점영업`), `label` = 화면 이름 — 등록표 키 `label`, 없으면 `name`과 같다(지금 `label`을 따로 둔 종류는 `bakery` "제과점"과 `pc_room` "PC방"), `group` = 업종 그룹(docs/40 §13.3)
  - `group.shape`(T-111): 화면이 그룹 이름 앞에 그리는 모양 — `circle`·`triangle`·`square`·`diamond`·`star` 중 하나, 그룹마다 다르다(등록표 `[[group]]`의 `shape`, docs/03 D1.1). 그룹을 색이 아니라 글자와 모양으로 가른다(docs/40 §1-5·§13.3). 웹은 모양 이름 → 그림만 갖고 어느 그룹이 어느 모양인지는 이 값으로만 안다
  - 순서는 등록표 순서, 같은 종류는 한 번만. 기록이 없으면 `[]`
  - 값은 API 프로세스가 읽은 **저장소 등록표**(`app/location/license_kinds.toml`, `kinds.registry()`)에서 만든다. DB 사본 `license_kind`는 참조 무결성용이라 `label`이 없다(docs/04 §2)
  - 기록의 종류가 등록표에 없으면(DB를 새 등록표로 동기화했는데 API 프로세스는 아직 옛 등록표인 배포 사이 등) **그 종류는 목록에 넣지 않는다**. 기록은 `license_type` 코드 그대로 나가고 응답은 200이다. 이름을 지어내지 않고(ADR-003) 오류로 만들지도 않는다 — 그 요청에서 찾지 못한 코드만 경고 로그(`places: license kind not in registry (…)`)에 남긴다. 화면은 그 기록의 업종 이름을 비우고 코드를 보여 주지 않는다(docs/40 §4.4-5)
  - (2026-12-06 T-132 구현 중 변경) 처음에는 기록마다 `license_kind` 객체를 붙였다. 가상 2,370건 층 페이지 HTML이 압축 전 +46%가 돼 응답에 한 번으로 바꿨다 — 업종이 늘어도(T-111) 기록 크기는 그대로다. 이때 Lighthouse 모바일(DevTools 조절) LCP는 세 상태(T-132 전·기록마다·응답에 한 번) 모두 측정 오차 안이었다 — 바꾼 이유는 같은 정보의 되풀이와 업종 확장이다(PR #75)
- `floors`가 비어 있고 `records_without_floor > 0`인 필지도 정상 응답이다(층 정보가 하나도 없는 필지)

### `GET /api/v1/places/{pnu}/floors/{floor}`
```json
{"data": {
  "pnu": "1121510700100470001", "floor": "1", "jibun_label": "서울특별시 광진구 화양동 47-1",
  "summary": {"record_count": 7, "records_since_2005": 5, "open_now_count": 1,
              "median_closed_tenure_days": 812, "has_concurrent": false, "max_concurrent": 1},
  "history": [{
    "record_id": 1032, "name": "○○분식", "license_type": "general_restaurant", "biz_category": "분식",
    "opened_on": "2011-03-02", "closed_on": "2013-08-30", "status": "closed", "status_label": null,
    "tenure_days": 912,
    "ho_list": ["101"], "bulk_closure": true, "stale_suspect": false,
    "bulk_closure_detail": {"jurisdiction_label": "광진구", "closure_count": 412}
  }],
  "ho_groups": [{"ho": "101", "record_ids": [1032, 2210]}],
  "license_kinds": [{"code": "general_restaurant", "name": "일반음식점", "label": "일반음식점",
                     "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}}],
  "base_rate_kinds": [
    {"code": "general_restaurant", "name": "일반음식점", "label": "일반음식점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
    {"code": "rest_restaurant", "name": "휴게음식점", "label": "휴게음식점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
    {"code": "bakery", "name": "제과점영업", "label": "제과점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}}
  ],
  "base_rate": {
    "display": true, "hidden_reason": null, "floor_scale": "single",
    "prior_closures_now": 4, "bucket": "4+",
    "primary":   {"scope_code": "11215", "scope_label": "광진구", "rate": "0.4310", "ci": ["0.3920", "0.4710"], "n": 612},
    "baseline":  {"scope_code": "11215", "bucket": "0", "rate": "0.2950", "ci": ["0.2810", "0.3090"], "n": 4012},
    "secondary": {"scope_code": "11", "scope_label": "서울", "rate": "0.4340", "ci": ["0.4260", "0.4420"], "n": 14532},
    "snapshot_label": "2026-11", "method_version": "2026.10.1"
  },
  "notices": ["multiple_units_possible", "bulk_closure_present"],
  "data_as_of": "2026-11-01"
}}
```
- 오류: PNU 형식 422(`details.fields.pnu`), 층 형식(`B1`~`B9`, `1`~`99`, `RF`)이 아니면 422(`details.fields.floor`), 필지 또는 그 층의 `floor_summary`가 없으면 404 `NO_HISTORY`, DB 실패 503. `meta.data_as_of`는 필지 응답과 같다
- `summary`: `floor_summary`(docs/10 §7.1)
- `history`: 층 이력(docs/10 §7.1). 응답 크기 제한 없음(위 필지 응답과 같은 원칙). 한 층키의 기록은 최대 2,370건이다(2026-10 데이터)
- `license_kinds`(T-132): 필지 응답의 `license_kinds`와 같다 — 이 층 이력 `history`에 나오는 종류, 등록표 순서, 등록표에 없는 종류는 빠진다
- `base_rate_kinds`(T-111, 2026-12-08): 기준율 카드가 쓰는 기록의 업종 — 기준율 그룹(`food3`)에 속한 종류, 등록표 순서. `/stats/model-card`의 `base_rate_kinds`와 같은 값이고 항목 모양은 `license_kinds`와 같다. 이 층 기록과 상관없이 늘 준다(등록표 값)
  - 화면은 이것으로 두 가지를 정한다(docs/40 §4.4-3): (1) `history`에 이 종류의 기록이 하나도 없으면(표시 전용 종류만 있는 층 — 2026-12 실측 33,992곳, docs/80 T-111) 기준율 카드를 숨긴다 — 그 층의 `base_rate`는 `G` 기록 없이 단독·0회 버킷으로 나가기 때문이다(docs/10 §7.0). (2) 카드에 쓰는 기준 문구("{그룹 이름} 기록 기준")의 그룹 이름
  - 층마다 따로 세는 값을 더하지 않고 `history`에서 센다 — `history`가 이 층의 `H` 전부이고(자르지 않는다), 기준율 그룹 기록 = `H ∩ G`(docs/10 §7.0)
  - 이 필드가 생기기 전 응답(캐시 1일)에는 없다 — 화면은 그때 카드를 지금처럼 보여 주고 기준 문구만 뺀다
- `bulk_closure_detail`(T-022, 2026-10-14): `bulk_closure = true`인 기록에 `closure_surge_day`의 그날(셈 묶음 = 기록 종류의 셈 묶음 — 등록표 `base_rate_group`, 없으면 `display_only`(docs/10 §5, T-111), 관할 = 기록의 `jurisdiction_code`, 날짜 = `closed_on`) `jurisdiction_label`·`closure_count`. 건수는 그 셈 묶음의 종류만 센 값이다(식품 기록이면 식품 3종 건수). 화면 배지 설명 "이날 {관할 이름}에서 … 처리됐어요({n}건)"(docs/40 §4.4)에 쓴다. `bulk_closure = false`이면 `null`. 관할 이름을 정할 수 없었으면(`jurisdiction_label`이 NULL) `jurisdiction_label: null`이고 건수는 그대로 준다. 필지 응답의 `history_without_floor`에도 같은 필드가 있다
- `status_label`(T-111, 2026-12-08): 기록 상태의 화면 이름. **`status = 'other'`인 기록만 값이 있다** — 원문 `영업상태명` `취소/말소/만료/정지/중지` → `"등록취소"`, `제외/삭제/전출` → `"전출"`(docs/03 D1.1, 2026-12-06 사용자 결정. 두 원문이 모두 `other`라 화면이 원문 없이는 가를 수 없다). 그 밖의 상태(`open`·`closed`·`suspended`)는 `null`이다 — 화면이 `status`로 이름을 정한다(지금처럼). 식품 3종은 `other`를 받지 않으므로(DV5) 늘 `null`이다. 필지 응답의 `history_without_floor`에도 같은 필드가 있다. 원문(`status_raw`)은 내보내지 않는다
  - 등록취소 기록의 `closed_on`은 화면용 끝 날짜다(폐업일자, 없으면 인허가취소일자 — docs/03 D1.1). `other` 기록의 `tenure_days`는 `closed_on − opened_on`이고, 끝 날짜를 모르면(`closed_on`이 없으면) `null`이다 — 폐업인데 폐업일이 없는 기록과 같다(ADR-003. 영업 중·휴업만 끝을 기준일로 본다 — 웹 `recordEnd`와 같은 규칙). 기간을 어떻게 그릴지는 화면 PR
- `ho_groups`: 이 층 이력에서 `ho_list`의 같은 원소를 가진 기록이 2건 이상인 호마다 1개, `record_ids`는 이력 순서. `ho` 문자열 오름차순
- `base_rate`: 기준율 모형 카드가 아직 계산되지 않았으면(`method_version='w0'`이 아닌 `model_card`가 없으면) `null`. 쓰는 카드는 그런 카드 중 가장 최근 것(`id` 최대)이고, `base_rate` 행은 그 카드와 같은 `snapshot_label`·`method_version`이다
  - `prior_closures_now`: 이 층의 현재 과거 폐업 횟수(docs/10 §7.2 "화면의 이 층의 현재 과거 폐업 횟수": `F`에서 급증일 폐업과 숨김 기록(`record_suppression`)을 뺀 폐업 수 — 화면 이력과 같은 기록만 센다), `bucket`은 그 버킷(`0`~`3`, `4+`). `display`와 상관없이 준다. `F`는 기준율 그룹(`food3`) 기록이라 `history`의 표시 전용 종류 폐업은 세지 않는다(T-111, docs/10 §7.0) — 표시 전용 종류만 있는 층은 0이다
  - 기준율 선택(`display=true`): `primary` = 같은 규모·같은 버킷의 시군구(PNU 앞 5자리) 행이 `n ≥ 200`이면 그 행, 아니면 서울(`11`) 행. `secondary` = `primary`가 시군구일 때만 서울 행, 아니면 `null`. `baseline` = `primary`와 같은 범위의 같은 규모 `0` 버킷 행이 `n ≥ 200`이면 그 행, 아니면 서울 `0` 버킷 행
  - `snapshot_label`·`method_version`: 쓴 카드의 값. `display=false`여도 준다
- `floor_scale`: 이 층의 규모 `single`(동시에 영업한 최대 점포 수 1) / `small`(2~9) / `large`(10 이상). `summary.max_concurrent`로 정한다(docs/10 §7.2). `summary.max_concurrent`는 기준율 그룹 기록만으로 센 값이고 `summary`의 다른 값은 모든 종류다(T-111, docs/10 §7.0) — 그래서 표시 전용 종류와 함께 영업한 층은 `has_concurrent = true`인데 `max_concurrent = 1`일 수 있다. `primary`·`baseline`·`secondary`는 **이 규모의 기준율**(`base_rate.floor_scale`)이다 (T-019b, 응답 구현은 T-022)
- `display=false`이면 `hidden_reason`은 둘 중 하나다. 이때 `primary`·`baseline`·`secondary`는 `null`
  - `"not_confirmed_for_floor_scale"`: 이 규모에서 결론 유지 판정 (a)(b)가 깨졌다(최신 `model_card.payload.by_floor_scale.{규모}.holds = false`, docs/10 §7.3). 화면 문구는 docs/40 §4.4. 규모로 나누지 않은 값으로 대신하지 않는다. 이 값이 먼저다
  - `"insufficient_sample"`: 이 규모의 해당 버킷 n < 200(시군구·서울 모두). 행이 없는 경우도 여기에 든다
- `notices` 값과 발생 조건: docs/10 §7.1
- `stale_suspect`는 같은 호 근거만이다. 면적 근거 `stale_area_match`는 응답에 넣지 않는다 (docs/10 §6)
- 숨김 처리된 기록(`record_suppression`)은 응답에서 제외
- 응답에 전화번호 등 개인정보 필드 없음

### `POST /api/v1/places/{pnu}/corrections`
요청 `{"floor": "1", "record_id": 1032, "kind": "wrong_info", "message": "…"}` → 201 `{"data": {"id": 55}, "meta": {"request_id": "01J…"}}`. 연락처 필드 없음.
- `kind`: `wrong_info` | `remove_request` | `other`. `message`: 1~1,000자(필수). `floor`(층 형식, docs/10 §3)·`record_id`는 선택
- `record_id`를 주면 그 필지에서 이력에 보이는 기록이어야 한다(아니면 422 `details.fields.record_id = "not_in_place"`). `floor`도 주면 기록의 층과 같아야 한다(아니면 `details.fields.floor = "not_record_floor"`)
- 필지가 없으면 404 `NO_HISTORY`. 호출 제한 5회/시간(IP), `Cache-Control: no-store`
- **요청 본문은 로그에 남기지 않는다.** 자유 입력 `message`에 연락처 같은 개인정보가 들어올 수 있다. 처리 후 1년이 지나면 `message`를 지운다(docs/60 §5, docs/04)

### `POST /api/v1/measure/events`
방문 측정·"도움이 됐나요" 이벤트(T-104, ADR-027, docs/40 §10, docs/70 §5). 요청 `{"event": "first_visit", "date": "2026-11-03"}` → **204**(본문 없음), `Cache-Control: no-store`
- `event`: `first_visit` | `revisit_7d` | `helpful_yes` | `helpful_no`. `date`: `YYYY-MM-DD`(한국 시간). `revisit_7d`의 `date`는 **첫 방문 날짜**, 나머지는 이벤트가 난 날짜
- 다른 필드는 받지 않는다(422 `extra_forbidden`). 식별자·주소·필지·층·User-Agent를 받지 않고 읽지 않는다
- 날짜 범위(서버의 한국 시간 오늘 `T` 기준, 브라우저·서버 시계와 자정 경계 오차로 하루 여유): `first_visit`·`helpful_*`는 `T−1 ≤ date ≤ T+1`, `revisit_7d`는 `T−8 ≤ date ≤ T`. 벗어나면 422 `details.fields.date = "out_of_range"`
- 처리: `measure_daily_count`(docs/04)의 `(date, event)` 합계를 1 늘린다. 이벤트 한 건씩 저장하지 않는다. **요청 본문·결과를 로그에 남기지 않는다**
- **인증이 없다.** 직접 요청으로 숫자를 부풀릴 수 있다(docs/70 §5 측정 한계). 호출 제한 120회/분(IP, 메모리), 429. DB 오류는 503 `SERVICE_UNAVAILABLE`

### `GET /api/v1/stats/model-card`
방법론 페이지(docs/40 §4.9)·홈(docs/40 §4.1) 데이터. 모형 카드와 검색 일치율, 데이터 규모를 함께 준다(T-034, 2026-10-19 사용자 결정 — 화면이 한 번에 읽는다. `coverage`는 T-107, 2026-12-01)
```json
{"data": {
  "method_version": "2026.10.1",
  "model_card": {"data": {"snapshot_label": "2026-10", "as_of": "2026-10-07"}, "base_rates": [], "logit": {}, "out_of_time": {}},
  "base_rate_kinds": [
    {"code": "general_restaurant", "name": "일반음식점", "label": "일반음식점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
    {"code": "rest_restaurant", "name": "휴게음식점", "label": "휴게음식점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
    {"code": "bakery", "name": "제과점영업", "label": "제과점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}}
  ],
  "coverage": {"record_count": 702057, "parcel_count": 157898, "data_as_of": "2026-10-07",
               "record_breakdown": {"total": 704116, "without_pnu": 748, "no_fixed_place": 1354,
                                    "without_pnu_and_no_fixed_place": 43, "suppressed": 0},
               "license_kinds": [
                 {"code": "general_restaurant", "name": "일반음식점", "label": "일반음식점", "group": {"code": "food", "name": "음식점·제과점", "shape": "circle"}},
                 {"code": "beauty", "name": "미용업", "label": "미용업", "group": {"code": "living", "name": "미용·이용", "shape": "triangle"}}
               ]},
  "search_match": {
    "measured_on": "2026-10-14", "seed": 20261013, "remeasure": false,
    "population": 407816, "sample_size": 2000,
    "judged": {"matched": 1917, "rate": "0.9585", "ci": ["0.9488", "0.9664"]},
    "reference": {"matched": 1885, "rate": "0.9425", "ci": ["0.9314", "0.9519"]},
    "related_only": {"count": 32, "share": "0.0160"},
    "failures": [{"type": "jibun_changed", "count": 31, "share": "0.0155"}],
    "by_open_year": [{"band": "1999년 이전", "n": 170, "matched": 156, "rate": "0.9176", "ci": ["0.8665", "0.9503"], "reference_rate": "0.9000"}]
  }},
 "meta": {"request_id": "01J…"}}
```
- `model_card`: 최신 `model_card.payload`(docs/10 §7.3 형식 그대로). 고르는 카드는 `places/{pnu}/floors/{floor}`의 `base_rate`와 같다(`method_version='w0'`이 아닌 카드 중 `id` 최대). 없으면 `model_card`·`method_version`이 `null`
  - `by_attribute`(T-109): 속성별 3년 내 폐업률(docs/10 §7.3). T-109 전 카드에는 없다(`null`). `by_attribute.area_unknown` = 면적 미상 그룹 설명용 `{n, area_null, area_zero_or_less, closed_within_30_days, closed_within_30_days_share}`(2026-12-02, 결과를 본 뒤 더함). `share`는 소수 4자리 문자열
- `base_rate_kinds` (T-132): 기준율 그룹(`food3`)에 속한 업종, 등록표 순서. 항목 모양은 장소 응답 `license_kinds`의 항목과 같다(등록표 값)
  - `model_card.sensitivity.license_type`(인허가 종류별 결과)의 키와 같은 종류·같은 순서다. 그 결과는 사전 등록한 응답 모양이라 키를 등록표에서 만들지 않고 고정해 두고, 테스트가 등록표와 같은지 본다(`test_card_license_types_match_the_response_model`)
  - 방법론의 "참고: 인허가 종류별" 표는 이 순서로 행을 그리고, 행 이름은 `name`(원천 이름 — T-132 전 표 문구 그대로)이다(docs/40 §4.9). 결과가 없는 종류는 행을 그리지 않는다
  - 모형 카드(DB)가 아니라 등록표에서 만들므로 `model_card`가 `null`이어도 준다. 모형 카드 payload(`model_card.payload`)에는 넣지 않는다 — 저장된 카드를 다시 계산하지 않고 이름만 바꿀 수 있게
- `search_match`: 최신 `search_match_result.payload`(`id` 최대, docs/04). 없으면 `null`. 정의는 docs/50 §7
  - `judged` = 판정용 일치(대표 지번이 같거나 관련지번에 있다), `reference` = 참고용 일치(대표 지번만). `rate`·`ci`(Wilson 95%)는 소수 4자리 문자열
  - `related_only` = 관련지번으로만 일치한 건(`judged.matched − reference.matched`)
  - `failures` = 판정용으로 일치하지 않은 건의 유형별 건수(`keyword_error`·`transport_error`·`no_result`·`jibun_changed`·`other`, docs/50 §7 순서, 0건 포함)
  - `by_open_year` = 개업연도 구간별(`1999년 이전`·`2000~2009`·`2010~2015`·`2016~2020`·`2021년 이후`, 개업일 없는 기록이 있으면 `개업일 없음`). 표본이 없는 구간은 빠진다
  - 건별 결과(기록 키·주소)는 내보내지 않는다
- `coverage` (T-107): 홈의 데이터 규모·기준일. 요청 때 센다. 두 숫자 모두 **이력에 보이는 기록 `H`**(docs/10 §7.1 — `pnu`가 있고 `no_fixed_place = false`이며 `record_suppression`에 없는 기록, 장소 응답과 같은 집합)로 센다(2026-12-01 사용자 결정)
  - `record_count` = `H` 건수. T-111부터 `H`에 표시 전용 종류(기준율 그룹이 없는 종류)도 들어간다(docs/10 §7.0 — 화면에 보이는 기록 수)
  - `parcel_count` = `H`의 서로 다른 `pnu` 수(= 필지 페이지가 열리는 필지 수)
  - `record_breakdown` (T-109, 2026-12-02): 방법론 페이지의 기록 수 계산 식. 요청 때 `license_record`에서 센다
    - `total` = `license_record` 전체, `without_pnu` = `pnu` 없음, `no_fixed_place` = `no_fixed_place = true`, `without_pnu_and_no_fixed_place` = 둘 다, `suppressed` = `pnu`가 있고 고정 자리가 있지만 `record_suppression`에 있는 기록
    - 항상 `record_count = total − without_pnu − no_fixed_place + without_pnu_and_no_fixed_place − suppressed`(테스트로 검사)
  - 같은 날 로컬 DB에서 잰 차이(2026-12-01): `license_record` 전체 704,116건 = `H` 702,057건 + `pnu` 없음 748건 + 고정 자리 없음 1,354건 − 둘 다 43건. 고정 자리가 없는 기록만 있는 `pnu` 84곳은 `parcel`에 없어 필지 수(157,898)에 들지 않는다(전체 `pnu` 157,982곳)
  - `data_as_of` = 장소 응답의 `data_as_of`와 같은 값(기준율 그룹 종류의 검증된 최신 스냅샷의 원천 갱신 시점 중 가장 이른 날, 한국 시간 — T-140)
  - `license_kinds` (T-111, 2026-12-08): `H`에 기록이 1건 이상 있는 업종, 등록표 순서, 항목 모양은 장소 응답 `license_kinds`와 같다. 홈 데이터 규모 문구와 방법론 출처·한계 문구의 업종 목록을 등록표 값으로 만든다(docs/40 §13.6 — 범위를 웹에 박지 않는다). 요청 때 센다(`record_count`와 같은 집합) — 등록표 `active`가 아니라 실제로 화면에 보이는 기록의 종류다(`active = false`로 적재를 멈춰도 남은 기록은 보인다). 등록표에 없는 종류(배포 사이)는 넣지 않는다(장소 응답과 같은 규칙)
  - 검증된 스냅샷이 없으면 `null`
- `Cache-Control: public, max-age=300`. DB 오류는 503 `SERVICE_UNAVAILABLE`

### `GET /api/v1/stats/regions?level=sigungu&parent=11`
홈(docs/40 §4.1)의 구별 지표와 시트 핵심 숫자 4개(T-124, 2026-12-03). 정의는 docs/10 §7.5(사전 등록)
```json
{"data": {
  "level": "sigungu", "parent": "11", "method_version": "2026.10.1", "evidence_key": "docs/10 §7.5",
  "closure_rate_basis": {"snapshot_label": "2026-10", "as_of": "2026-10-07",
                         "cohort_from": "2005-01-01", "cohort_to": "2023-10-08",
                         "excluded_floor_scales": ["large"], "min_n": 200},
  "count_basis": {"data_as_of": "2026-10-07", "month": "2026-09"},
  "seoul": {"code": "11", "name": "서울특별시",
            "closure_rate": {"status": "ok", "n": 200000, "rate": "0.3200", "ci": ["0.3180", "0.3220"], "band": null},
            "counts": {"records": 700000, "open_now": 100000, "opened_in_month": 1000,
                       "closed_in_month": 900, "closed_bulk_excluded": 0}},
  "regions": [{"code": "11110", "name": "종로구",
               "closure_rate": {"status": "ok", "n": 8000, "rate": "0.3000", "ci": ["0.2900", "0.3100"], "band": "lower"},
               "counts": {"records": 30000, "open_now": 5000, "opened_in_month": 50,
                          "closed_in_month": 40, "closed_bulk_excluded": 0}}]
 },
 "meta": {"request_id": "01J…"}}
```
(값은 형식 설명용이다)
- `level`은 `sigungu`, `parent`는 `11`(서울)만 지원한다. 그 밖의 값은 422 `VALIDATION_ERROR`(`details.fields.level` 또는 `details.fields.parent` = `"unsupported_value"`)
- `regions`: 서울 자치구 25곳(`legal_dong`의 폐지되지 않은 `11…` 시군구), **`code` 오름차순**. 폐업률 순으로 줄 세우지 않고 순위·점수 필드가 없다(ADR-005)
- `closure_rate`(3년 내 폐업률): 최신 모형 카드(`model-card`와 같은 카드)의 `by_region`에서 읽는다
  - `status` = `ok` / `insufficient_sample`(n < 200 — 화면 "표본이 적어요"). `insufficient_sample`이면 `rate`·`ci`·`band`가 `null`이고 `n`만 있다
  - `band`(구만): `lower` 서울보다 낮음 / `similar` 비슷함 / `higher` 서울보다 높음(docs/10 §7.5 표). 서울은 항상 `null`
  - `rate`·`ci`는 소수 4자리 문자열. 구 `n`의 합 = 서울 `n`
  - 모형 카드가 없거나 `by_region`이 없으면 `closure_rate_basis`와 모든 `closure_rate`가 `null`
- `counts`(셈 3개 — 기록 수 / 지금 영업 중 / 기준일 전 한 달 개업·폐업): 요청 때 이력에 보이는 기록 `H`에서 센다(`coverage`와 같은 집합). 표본 하한을 적용하지 않는다. 구 값의 합 = 서울 값
  - `count_basis.month` = 기준일(`data_as_of`)이 속한 달의 바로 앞 달(`YYYY-MM`). `opened_in_month`·`closed_in_month`는 그 달의 개업·폐업(신고 기준), `closed_in_month`는 폐업 처리 몰린 날 폐업을 뺀 수이고 뺀 수는 `closed_bulk_excluded`
  - 검증된 스냅샷이 없으면 `count_basis`와 모든 `counts`가 `null`
- 호출 제한은 조회와 같고(120회/분), `Cache-Control: public, max-age=300`. DB 오류는 503 `SERVICE_UNAVAILABLE`

### `GET /api/v1/stats/biz-categories?parent=11`
홈(docs/40 §4.1)의 업종 탭·시트 업종 구역(T-119, 2026-12-03). 정의는 docs/10 §7.6(사전 등록)
```json
{"data": {
  "parent": "11", "method_version": "2026.10.1", "evidence_key": "docs/10 §7.6",
  "rate_basis": {"snapshot_label": "2026-10", "as_of": "2026-10-07",
                 "closure_cohort_from": "2005-01-01", "closure_cohort_to": "2023-10-08",
                 "survival_cohort_from": "2005-01-01", "survival_cohort_to": "2026-10-07",
                 "excluded_floor_scales": ["large"], "min_n": 200},
  "count_basis": {"data_as_of": "2026-10-07", "recent_from": "2016-10-08"},
  "region_codes": ["11110", "11140"],
  "categories": [
    {"name": "한식", "featured": true, "is_other": false, "rare_recent": false,
     "closure_rate": {"status": "ok", "n": 80000, "rate": "0.3000", "ci": ["0.2970", "0.3030"],
                      "opened_year_min": 2005, "opened_year_max": 2023},
     "survival": {"status": "ok", "n": 100000, "median_days": 2000, "ci_days": [1950, 2050],
                  "opened_year_min": 2005, "opened_year_max": 2026},
     "open_now": {"seoul": 30000, "by_region": {"11110": 1200, "11140": 1300}}}
  ]
 },
 "meta": {"request_id": "01J…"}}
```
(값은 형식 설명용이다)
- `parent`는 `11`(서울)만 지원한다. 그 밖의 값은 422 `VALIDATION_ERROR`(`details.fields.parent` = `"unsupported_value"`)
- `categories`: 이력에 보이는 기록 `H`(docs/10 §7.5)에 1건 이상 있는 업태(원문 이름 그대로, 빈 업태 없음). **기준율 그룹(`food3`) 기록만 센다** — `open_now`·`rare_recent`·칩 순서도 같다(T-111, docs/10 §7.0·§7.6: 업종 칩마다 기준율 코호트의 폐업률이 붙어서. 표시 전용 종류의 업태는 나오지 않는다). **화면에 그릴 순서 그대로**다 — `featured = true`(상위 칩) 최대 5개가 서울 지금 영업 중 수 많은 순(같으면 이름 코드 포인트 순, `is_other` 업태 제외), 그 뒤 나머지(`featured = false`, "더 보기")가 이름 코드 포인트 순. 폐업률·생존 기간 순으로 줄 세우지 않고 순위·점수 필드가 없다(ADR-005)
  - `is_other`: 이름이 `기타`이거나 `기타 `로 시작(2026-12-03 개정, docs/10 §7.6 — 화면 "원천 분류상 기타예요"). `rare_recent`: `H` 중 `recent_from`(데이터 기준일 − 3,652일) 이후 개업이 그 업태 기록의 1% 미만(화면 각주)
- `closure_rate`(3년 내 폐업률)·`survival`(절반이 닫기까지 기간): 최신 모형 카드의 `by_biz_category`에서 읽는다. 서울 전체 값이다
  - `closure_rate.status` = `ok` / `insufficient_sample`(n < 200) / `excluded_from_base_rate`(편의점 — 화면 "기준율 통계에서 빼는 업태예요"). `ok`가 아니면 `rate`·`ci`·개업연도가 `null`이고 `n`만 있다(편의점은 0)
  - `survival.status` = `ok` / `not_reached`(생존이 50% 아래로 내려가지 않음 — 화면 "아직 절반이 닫히지 않았어요", `median_days` `null`, 개업연도는 있다) / `insufficient_sample` / `excluded_from_base_rate`. `ci_days`는 `[아래, 위]` 일수, 끝을 구할 수 없으면 그 끝이 `null`(화면 "구할 수 없음")
  - 카드에 없는 업태(코호트 기록이 없음)는 `n` 0, `insufficient_sample`
  - 모형 카드가 없거나 `by_biz_category`가 없으면 `rate_basis`와 모든 `closure_rate`·`survival`이 `null`
- `open_now`(지금 영업 중 수): 요청 때 `H` 중 `status='open'`을 센다(docs/10 §7.5 셈과 같은 규칙). `by_region`은 `region_codes`(서울 자치구 25곳, `code` 오름차순)의 모든 구를 담고(0 포함) **구 값의 합 = `seoul`**. 인허가 기록을 센 사실 값이고 순위·밀집도 필드가 없다(docs/00 §5.2 예외). 검증된 스냅샷이 없으면 `count_basis`와 모든 `open_now`·`rare_recent`가 `null`이고 `featured`는 모두 `false`
- 호출 제한은 조회와 같고(120회/분), `Cache-Control: public, max-age=300`. DB 오류는 503 `SERVICE_UNAVAILABLE`

### `GET /api/v1/sitemap/sigungu`
웹 사이트맵 색인(docs/40 §9) 데이터. 사이트맵에 넣을 층 페이지 — `floor_summary.record_count ≥ 2`인 층 — 이 있는 시군구(PNU 앞 5자리)와 층 수(T-035, 2026-10-19 사용자 결정)
```json
{"data": {"sigungu": [{"code": "11215", "floor_count": 1234}]}, "meta": {"request_id": "01J…"}}
```
- `floor_summary.record_count`는 숨김 기록을 뺀 값이다(숨김 처리 때 그 필지의 요약을 다시 만든다, docs/10 §7.1). 그래서 숨긴 기록 때문에 2건이 되는 층은 들어가지 않는다
- `code` 오름차순. 층 페이지가 하나도 없는 시군구는 빠진다

### `GET /api/v1/sitemap/sigungu/{code}`
그 시군구의 사이트맵 층 페이지 목록. 조건은 위와 같다
```json
{"data": {"code": "11215", "floors": [{"pnu": "1121510700100470001", "floor": "1"}]}, "meta": {"request_id": "01J…"}}
```
- `code`: 숫자 5자리(아니면 422 `details.fields.code = "invalid_format"`). 해당 층이 없으면 빈 목록
- `pnu`, `floor` 문자열(바이트) 오름차순
- 두 API 모두 호출 제한은 조회와 같고(120회/분), `Cache-Control: public, max-age=300`. DB 오류는 503 `SERVICE_UNAVAILABLE`

### `GET /api/v1/programs?module=funding|closure`
```json
{"data": {"items": [{
  "program_id": "sbiz.general_stability", "name": "…", "agency": "소상공인시장진흥공단",
  "availability": "OPEN", "budget_limited": true, "official_url": "https://…",
  "rule_version": 3, "checked_on": "2026-11-20", "under_review": false
}]}}
```
`under_review`: 열린 `change_event` 존재.

### `GET /api/v1/programs/{program_id}`
위 항목 + `rule_summary`(조건 목록을 템플릿 문장으로) + `evidence`(키별 인용문·위치).

### `GET /api/v1/evidence/{program_id}/{rule_version}/{ev_key}`
`{"quote": "…", "loc": "p3:l12-14", "document": {"file_name": "….pdf"}, "announcement": {"title": "…", "url": "https://…"}, "checked_on": "2026-11-20"}`

`loc` 형식 (문서 형식별, ADR-024):

| 형식 | `loc` | 예 | 뜻 |
|---|---|---|---|
| PDF | `p{쪽}:l{줄}` | `p3:l12-14` | 3쪽의 12~14번째 줄. 쪽은 1부터 |
| HWP | `s{섹션}:l{줄}` | `s0:l120-123` | 섹션 0의 120~123번째 줄. HWP는 쪽 정보가 없어 본문 섹션(`BodyText/Section{n}`, 0부터)을 쓴다 |

줄 번호는 그 쪽·섹션 안에서 1부터 세고, 한 줄이면 `l12`, 범위면 `l12-14`.

### `GET /api/v1/funding/credit-bands`
`{"data": {"bands": [{"id": "cs_0_799", "lo": 0, "hi": 799, "label": "799점 이하"}, {"id": "cs_800_899", …}], "rule_versions": {…}}}`

### `POST /api/v1/funding/evaluate`
요청:
```json
{
  "profile": { "schema_version": 1, "...": "docs/21 §3 필드" },
  "as_of": "2026-11-20",
  "plans": ["need_cover", "max_limit"]
}
```
- `profile.owner.credit_score`는 `{"band_id": "cs_800_899"}` 또는 `null`. 정확한 점수 필드는 받지 않는다. 현재 구간 목록에 없는 ID는 `meta.warnings`에 `credit_band_stale` (docs/20 §3.2)
- 응답 `data` = docs/20 §1 `Evaluation` + `explanations`(완성 문장). `meta` = `{as_of, engine_version, dsl_version, rule_versions, rate_bases_as_of, warnings}`
- 서버는 요청 본문을 저장·로그하지 않는다

### `POST /api/v1/closure/evaluate`
`funding/evaluate`와 같은 형식. `plans` 기본 `["max_benefit", "certainty_first"]`.

## 3. 관리자 API (`/admin/v1`, 세션 쿠키 필요)

**인증** (T-023, docs/01 §6)
- 계정은 API 서버에서 사람이 직접 실행하는 명령으로만 만든다: `python -m jobs.set_admin_password <사용자명>`(없으면 만들고, 있으면 비밀번호를 바꾼다). 비밀번호는 화면에 보이지 않는 입력으로 두 번 받고, 출력·로그·파일에 남기지 않는다. 비밀번호를 바꾸면 그 관리자의 세션을 전부 지운다. 환경 변수로 만드는 초기 계정은 없다
- `POST /login` `{"username", "password"}` → 200 `{"data": {"username", "expires_at"}}` + 쿠키 `gn_admin_session`(`HttpOnly; Secure; SameSite=Strict; Path=/admin/v1; Max-Age=28800`). 쿠키 값은 무작위 32바이트 토큰이고 DB(`admin_session`)에는 SHA-256 해시만 둔다. 세션은 **로그인 후 8시간** 또는 **마지막 요청 후 30분**이 지나면 만료
- 틀린 사용자명·비밀번호는 같은 401 `UNAUTHORIZED`. 첫 실패부터 10분 안에 5번 틀리면 15분 잠금 — 잠긴 동안은 맞는 비밀번호도 429 `RATE_LIMITED` + `Retry-After`. 실패 횟수·잠금은 DB(`admin_user`)에 둔다
- `POST /logout` → 204, 서버에서 세션을 지운다
- 세션 쿠키가 없거나 만료되면 401 `UNAUTHORIZED`
- **CSRF**: 상태를 바꾸는 요청(`POST`·`PATCH`·`PUT`·`DELETE`, `/login` 포함)은 헤더 `X-Admin-Request: 1`이 있어야 한다. 없으면 403 `FORBIDDEN`(쿠키 `SameSite=Strict`와 함께, 다른 사이트의 폼 전송은 이 헤더를 붙일 수 없다)


| Method | Path | 설명 |
|---|---|---|
| POST | `/login`, `/logout` | 세션 (로그인 실패 5회/10분 → 15분 잠금) |
| GET | `/queue?status=pending` | 검수 대기 `extraction_item` |
| GET | `/extraction-items/{id}` | 추출 결과 + 문서 텍스트·`line_index` + `auto_checks` |
| PATCH | `/extraction-items/{id}` | 본문 `{"json_patch": [RFC 6902 ops], "seconds_spent": 42}` → `review_log` 기록 |
| POST | `/extraction-items/{id}/approve` | `{"program_id", "valid_from", "valid_to"?}` → 승인 전 검증(docs/20 §11) → 새 규칙 버전 |
| POST | `/extraction-items/{id}/reject` | `{"reason"}` |
| POST | `/announcements/{id}/extract` | 재추출 |
| POST | `/documents/{id}/manual-text` | 변환 실패 문서 수동 텍스트 |
| GET | `/changes` · POST `/changes/{id}/resolve` | 변경 감지 처리 |
| POST | `/eval/run` | `{"split": "dev"|"test", "prompt_version"?}` → `eval_run` |
| GET | `/eval/runs` | 지표 이력 |
| GET | `/corrections` · POST `/corrections/{id}/resolve` | `{"action": "suppress_record"|"none", "note"}` → 숨김 시 웹 재생성 호출 |
| PUT | `/rate-bases` | `{"name": "policy_base_rate", "annual_pct": "3.00", "as_of": "2026-11-01", "source_url": "https://…"}` → `rate_base` 테이블 |
| POST | `/rules/{rule_id}/second-review` | `{"note", "seconds_spent"}` → `review_log(review_kind='second_review')`. 첫 승인 후 24시간 미만이면 409 |

`test` split 평가는 하루 1회로 제한하고 실행 기록을 남긴다(과적합 방지, docs/50 §5).

**정정 요청 처리** (T-023)
- `GET /corrections?status=open|resolved|rejected&limit=100` — 최근 접수 순. `status`를 빼면 전부, `limit` 1~500. 항목: `id, pnu, floor, record_id, kind, message, status, resolution_note, created_at, resolved_at, revalidated_at`. 목록을 읽기 전에 처리 후 1년이 지난 요청의 `message`를 지운다(`jobs.correction_maintenance`와 같은 함수)
- `POST /corrections/{id}/resolve` `{"action", "note"}`(`note` 1,000자 이하. `suppress_record`는 선택, `none`(→ `rejected`)은 거절 사유로 필수 — 비었거나 공백뿐이면 422 `{"fields": {"note": "note_required"}}`) → 200 `{"data": {"id", "status", "revalidated"}}`
  - `suppress_record` → `status='resolved'`, `record_suppression(record_id, reason=kind, request_id)`. 같은 트랜잭션에서 그 필지의 `parcel`·`floor_summary`를 월간 `jobs.build_history`와 **같은 빌드 함수로** 다시 만든다(docs/10 §7.1). 요청에 `record_id`가 없으면 422 `details.fields.action = "no_record"`. 이미 숨긴 기록이면 숨김은 그대로 두고 요청만 처리한다
  - `none` → `status='rejected'`. 숨기지 않고 재생성도 하지 않는다
  - `status`가 `open`이 아니면 409 `CONFLICT`
  - **웹 재생성은 커밋 뒤에** 호출한다: `WEB_REVALIDATE_URL`에 `POST`, 헤더 `x-revalidate-secret: REVALIDATE_SECRET`, 본문 `{"paths": ["/place/{pnu}", "/place/{pnu}/{floor}"]}`(숨긴 기록에 층이 없으면 첫 경로만). 실패(연결 오류·2xx 아님)하면 최대 3번까지 시도하고, 그래도 실패하면 `revalidated: false`로 응답하고 경고 로그(요청 id·실패 종류)를 남긴다. `revalidated_at`이 비어 있는 숨김 처리 요청은 `jobs.correction_maintenance`가 다시 호출한다. 재생성이 실패해도 숨김 처리는 취소하지 않는다(웹 페이지는 ISR 1일 안에 갱신된다)
- (T-115) `jobs.correction_maintenance` 출력에 `open_requests`(열린 요청 수)와 `oldest_open_age_days`(가장 오래된 열린 요청의 접수 뒤 경과 시간을 24시간 단위로 내림, 열린 요청이 없으면 `null`)를 더한다. 본문·필지·요청 id는 쓰지 않는다. 처리 절차는 `docs/runbooks/corrections.md`
- (T-115) 숨김을 되돌리는 관리자 API는 없다. `python -m jobs.unsuppress_record <record_id> --reason "…"`(`store.unsuppress`)가 한 트랜잭션에서 `record_suppression` 삭제 → 그 필지 `rebuild_parcel` → 숨김 처리한 요청의 `resolution_note`에 "숨김 해제 YYYY-MM-DD, 사유 …" 덧붙임 → `revalidated_at` 비움(위 재시도 경로)을 하고, 커밋 뒤 웹 재생성을 한 번 부른다. API로 감싸는 일은 제안 티켓

