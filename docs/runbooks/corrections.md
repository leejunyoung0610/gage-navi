# 정정 요청 처리 런북 (T-115)

관리자 화면은 아직 없다. 관리자 API(docs/30 §3 `/admin/v1/corrections`)를 `curl`로 불러 정정 요청을 확인하고 처리한다. 처리 기한·결과 통지·메일 신고 처리 방식은 docs/60 §3(2026-12-03 사용자 결정)을 따른다.

- **처리 기한**: 접수 후 **7일 이내 처리(목표)**. 약관 제5조와 정정 요청 시트에 같은 뜻으로 적혀 있다
- **결과 통지**: 화면 요청은 연락처를 받지 않으므로 결과를 알리지 않는다. 숨기면 기록이 화면에서 사라지고, 거절하면 그대로 보인다. 메일 신고는 메일로 회신한다(5절)
- **요청 본문(`message`)을 어디에도 옮기지 않는다** — 이슈, 메모, 채팅, 커밋, PR에 붙이지 않는다. 연락처 같은 개인정보가 들어 있을 수 있다(docs/60 §3·§5). 처리 기록은 DB의 `status`·`resolution_note`·시각이 전부다
- `resolution_note`(거절 사유·숨김 메모)는 1년 뒤에도 남는다. 요청자가 쓴 내용을 베껴 넣지 않고, 운영자의 판단만 짧게 쓴다

## 0. 준비

운영 API 주소를 `API`에 둔다. 로컬은 `make dev-api`(또는 `make dev`)를 띄운 뒤 `http://localhost:8000`.

```
API=https://<운영 API 도메인>      # 로컬: API=http://localhost:8000
JAR=$(mktemp)                     # 세션 쿠키를 둘 임시 파일. 끝나면 지운다(8절)
```

관리자 계정은 VM에서 `deploy/README.md`의 관리자 계정 단계(`dc run --rm api python -m jobs.set_admin_password <사용자명>` — 비밀번호 입력에 터미널이 필요해 `-T`를 붙이는 `deploy/job.sh`로는 부르지 않는다)로만 만든다(docs/30 §3, 비밀번호는 운영자만 입력). 로컬은 `cd services/api && uv run --env-file ../../.env python -m jobs.set_admin_password <사용자명>`.

## 1. 로그인

비밀번호가 셸 기록에 남지 않게 `read -s`로 받는다.

```
read -r -p '사용자명: ' U; read -rs -p '비밀번호: ' P; echo
jq -n --arg u "$U" --arg p "$P" '{username: $u, password: $p}' \
  | curl -sS -c "$JAR" -H 'X-Admin-Request: 1' -H 'Content-Type: application/json' \
      --data @- "$API/admin/v1/login"
unset P
```

- 확인: `{"data": {"username": "…", "expires_at": "…"}}`. 세션은 로그인 후 8시간, 마지막 요청 후 30분에 끝난다. 401이면 다시 로그인한다
- 5번 틀리면 15분 잠긴다(429 + `Retry-After`)
- 상태를 바꾸는 요청(`POST`)은 모두 `X-Admin-Request: 1` 헤더가 있어야 한다(없으면 403)
- 쿠키에 `Secure`가 붙어 있다. 로컬 `http://localhost`에서는 curl이 localhost를 안전한 출처로 보고 쿠키를 보낸다(9절 실행 기록에서 curl 8.7.1로 확인함)

## 2. 열린 요청 목록

```
curl -sS -b "$JAR" "$API/admin/v1/corrections?status=open&limit=100" \
  | jq '.data[] | {id, pnu, floor, record_id, kind, created_at}'
```

- 최근 접수 순이다. **가장 오래된 것부터** 처리한다(목록 맨 아래)
- 본문은 화면에서만 읽는다: `jq '.data[] | select(.id == <id>) | .message'`. 출력을 파일·채팅에 남기지 않는다
- 목록을 읽기 전에 서버가 처리 후 1년이 지난 요청의 `message`를 지운다(docs/30 §3)

## 3. 판단하기

1. 대상 기록을 연다: `record_id`가 있으면 `$API/api/v1/places/<pnu>/floors/<floor>`(층이 없으면 `/api/v1/places/<pnu>`)에서 그 기록을 찾는다. 웹에서는 `/place/<pnu>/<floor>`
2. 판단 기준(docs/60 §3): **사실 오류가 확인되거나 권리 침해 우려가 있으면 숨긴다.** 확인할 수 없거나 원천 데이터와 화면이 같으면 거절하고 사유를 쓴다
   - 원천 데이터(행정안전부 인허가)와 화면이 같은지는 인허가 원본의 같은 관리번호 행으로 본다. 원천이 틀렸다고 보이면 숨김과 별도로 원천 기관 정정은 요청자 몫이다(서비스는 기관에 연락하지 않는다 — 약관 제2조)
   - `record_id`가 없는 요청(층·필지 전체)은 숨길 수 없다(422 `no_record`). 어느 기록인지 알 수 없으면 거절하고 사유에 "기록 특정 불가"를 쓴다
3. 숨김은 **그 기록 한 건**을 이력·통계에서 뺀다. 그 필지의 요약(`parcel`·`floor_summary`)은 같은 요청 안에서 다시 계산된다

## 4. 처리하기

**숨김** (`suppress_record` → `resolved`, 메모는 선택):

```
curl -sS -b "$JAR" -H 'X-Admin-Request: 1' -H 'Content-Type: application/json' \
  --data '{"action": "suppress_record", "note": "<판단 요지>"}' \
  "$API/admin/v1/corrections/<id>/resolve"
```

**거절** (`none` → `rejected`, 사유 필수 — 비었거나 공백뿐이면 422 `note_required`):

```
curl -sS -b "$JAR" -H 'X-Admin-Request: 1' -H 'Content-Type: application/json' \
  --data '{"action": "none", "note": "<거절 사유>"}' \
  "$API/admin/v1/corrections/<id>/resolve"
```

- 확인: `{"data": {"id": <id>, "status": "resolved"|"rejected", "revalidated": true|false}}`
- 409 `CONFLICT`면 이미 처리된 요청이다. 처리는 되돌리는 API가 없다(숨김 해제는 제안 티켓 — 필요하면 사용자에게 알린다)

## 5. 웹 재생성 확인 (숨김일 때)

1. 응답의 `revalidated`가 `true`면 웹 재생성 호출이 성공한 것이다. 확인: 웹 `/place/<pnu>/<floor>`를 새로 열어 그 기록이 없고, API `/api/v1/places/<pnu>/floors/<floor>`의 `history`에 그 `record_id`가 없다
2. `false`면 숨김은 이미 반영됐다(API에서는 바로 빠진다). 웹 재생성은 매일 04:00 `correction_maintenance`가 다시 부르고(`revalidation_pending`·`revalidated`), 그래도 안 되면 ISR로 1일 안에 갱신된다. 같은 날 반영이 필요하면 VM에서 바로 돌린다:
   ```
   deploy/job.sh correction_maintenance
   ```
   `revalidated == revalidation_pending`이면 끝. 다르면 `WEB_REVALIDATE_URL`·`REVALIDATE_SECRET`을 확인한다(`deploy/README.md` 웹 재생성)
3. 거절은 재생성하지 않는다(`revalidated: false`가 정상)

## 6. 새 요청 알아차리기 — 확인 주기와 경보

**기본 주기: 주 2회(월·목).** 경보가 생긴 뒤에도 이 주기를 지킨다(2026-12-03 사용자 결정).

VM에서 마지막 출력 한 줄을 본다:

```
tail -n 1 ~/gage-navi-jobs.log
```

```
{"job": "correction_maintenance", …, "open_requests": 2, "oldest_open_age_days": 3}
```

- `open_requests`: 열린 요청 수. `oldest_open_age_days`: 가장 오래된 열린 요청이 접수된 뒤 지난 시간을 24시간 단위로 내린 값(없으면 `null`). 본문·필지·요청 id는 출력에 없다
- `open_requests > 0`이면 1~5절대로 처리한다. 월·목 확인이면 요청은 늦어도 접수 4일째에 보게 된다 — 7일 목표 안에 처리할 시간이 남는다
- 이 줄은 매일 04:00 cron이 쓴다. 오늘 날짜 줄이 없으면 cron이 돌지 않은 것이다(`deploy/README.md` cron)

**경보 (T-082, 안전망)**: `oldest_open_age_days ≥ 3`이면 `correction_maintenance`가 ERROR 로그를 남기고 Sentry가 운영자 메일로 보낸다(2026-12-03 사용자 결정 기준 3일). 경보는 주 2회 확인을 놓쳤을 때 잡는 안전망이고, 확인을 대신하지 않는다. **Gate 1은 이 경보를 연결한 뒤에 공개한다**(docs/50 §7). T-082 전에는 경보가 없으므로 주 2회 확인만이 신호다.

## 7. 서비스 메일로 온 권리 침해 신고

관리자 API는 정정 요청 id로만 숨길 수 있다. 메일 신고는 운영자가 **공개 정정 요청 API로 대신 접수**한 뒤 1~5절과 같이 처리한다. 코드는 바꾸지 않는다(2026-12-03 사용자 결정).

1. 메일에서 대상(주소·층·상호·기간)을 확인하고 화면에서 기록을 찾아 `pnu`·`floor`·`record_id`를 정한다. 특정할 수 없으면 메일로 되묻는다(이때도 DB에는 아무것도 넣지 않는다)
2. 대신 접수한다. `message`에는 **접수일과 요지만** 쓴다 — 신고자 이름·연락처·메일 주소·메일 본문을 넣지 않는다. 접수일로 1년 동안 메일과 맞춰 찾는다:
   ```
   curl -sS -H 'Content-Type: application/json' \
     --data '{"floor": "<층>", "record_id": <id>, "kind": "remove_request", "message": "서비스 메일 신고(권리 침해), 접수 YYYY-MM-DD"}' \
     "$API/api/v1/places/<pnu>/corrections"
   ```
   응답의 `data.id`가 정정 요청 id다. (호출 제한 5회/시간/IP)
3. 2~5절대로 숨기거나 거절한다. `note`에도 신고자 정보를 넣지 않는다
4. **결과를 메일로 회신한다**(숨김: 기록을 내렸다 / 거절: 사유). 회신에 다른 사람의 정보를 넣지 않는다
5. 메일함: 받은 메일과 보낸 회신에 정정 요청 id와 처리일을 표시해 둔다(라벨·폴더 등). **처리 후 1년이 지나면 둘 다 지운다** — 매월 1일, 처리일이 1년 넘은 신고 메일을 찾아 지운다(`/privacy`에 적힌 보관 기간, docs/60 §3·§5)
6. 메일 내용을 이슈·채팅·커밋에 옮기지 않는다

권리 침해가 아닌 메일(장애, 일반 문의)은 이 절차가 아니다 — 메일로 답하고 같은 1년 보관 기준을 따른다.

## 8. 끝내기

```
curl -sS -b "$JAR" -H 'X-Admin-Request: 1' -X POST "$API/admin/v1/logout"   # 204
rm -f "$JAR"; unset U
```

## 9. 실행 기록

| 날짜 | 환경 | 처리 | 결과 |
|---|---|---|---|
| 2026-12-03 | 로컬(API :8001 이 브랜치 코드, 웹 `pnpm dev` :3000, 로컬 DB 2026-10 스냅샷, curl 8.7.1) | 필지 `1111010100100590005` 1층에 요청 2건 접수 — #3 `wrong_info`(가상 내용), #4 메일 신고 대신 접수(`remove_request`, "서비스 메일 신고(권리 침해), 접수 2026-12-03"). 로컬 전용 관리자 계정으로 1~8절 진행 | 처리 전 `open_requests: 2, oldest_open_age_days: 0` → #4 숨김 `{"status": "resolved", "revalidated": true}` → #3 사유 없이 거절 422 `note_required` → 사유 넣어 거절 `{"status": "rejected", "revalidated": false}` → API `history`의 기록 3건이 2건(숨긴 #4 기록 빠짐), 웹 층 페이지에서도 그 상호가 사라짐(개발 서버라 매 요청 새로 그려 재생성 효과 자체는 운영 VM에서 다시 본다 — T-037 `e2e-full`) → 처리 후 `open_requests: 0, oldest_open_age_days: null` → 로그아웃 204. 로컬 관리자 계정은 지웠다. 숨김은 로컬 DB에 남는다(해제 API 없음) |
