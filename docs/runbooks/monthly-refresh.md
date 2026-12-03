# 월 1회 데이터 갱신 런북 (T-114)

사람이 월 1회 공공데이터포털에서 세 파일을 내려받아 운영 VM에 적재한다(ADR-025, docs/03 §5). 자동화는 제안 티켓 T-100. 명령은 운영 VM 기준(`deploy/job.sh`, 저장소 루트에서)이고, 로컬에서는 `cd services/api && uv run --env-file ../../.env python -m jobs.<이름> …`으로 같은 잡을 부른다. 원본 파일은 컨테이너 안에서 `/repo/data/…`, 리포트는 `/repo/reports/…`다(`deploy/compose.prod.yml`).

한 단계가 끝나고 확인할 출력이 맞을 때 다음으로 간다. 실패하면 멈추고 출력을 남긴다. 메모리 감시·OOM 확인은 `deploy/README.md` 5단계와 같다(정규화가 잡 하나로 2GiB 넘게 쓴다).

> **통과·실패 기준값을 새로 만들지 않는다.** 데이터 검증(DV1~DV10, docs/50 §2)과 결론 유지 판정(docs/10 §7.3)은 잡이 이미 하는 것이고, 이 런북의 비교 표·자료 품질 표는 **기록만** 한다(2026-12-03 사용자 결정).

## 0. 내려받기 (🧑)

1. 공공데이터포털에서 서울특별시 파일 세 개의 최신판을 내려받는다: 15045016 `행정안전부_식품_일반음식점`, 15006730 `행정안전부_식품_휴게음식점`, 15044973 `행정안전부_식품_제과점영업`(`data/README.md` 표)
2. `data/raw/<다운로드일>/`에 원래 이름 그대로 둔다(`식품_일반음식점_서울특별시.csv` 등). 원본은 커밋하지 않는다
3. 로컬에서 VM으로 옮기는 방법은 `deploy/README.md` 3단계와 같다
4. `data/README.md` 표에 다운로드일·데이터 기준일·행 수를 한 줄씩 더한다(파일을 받은 사실 기록 — 기존 줄은 지우지 않는다)

## 1. 갱신 전 기록

```
deploy/job.sh refresh_summary snapshot --out /repo/reports/refresh/<다운로드일>-before.json
```

현재 스냅샷 번호, 행 수, 서울 기준율, 구 색 구간 수, 업종 수 등이 JSON으로 찍힌다(`jobs.refresh_summary`). 되돌릴 때 비교하려고 남긴다.

## 2. 적재·검증·정규화

```
deploy/job.sh ingest_licenses --mode full --type general_restaurant --file /repo/data/raw/<다운로드일>/식품_일반음식점_서울특별시.csv
deploy/job.sh ingest_licenses --mode full --type rest_restaurant --file /repo/data/raw/<다운로드일>/식품_휴게음식점_서울특별시.csv
deploy/job.sh ingest_licenses --mode full --type bakery --file /repo/data/raw/<다운로드일>/식품_제과점영업_서울특별시.csv
deploy/job.sh normalize_licenses
```

- 적재: 세 줄 모두 `"skipped": false`와 새 `snapshot_id`. `"skipped": true`면 같은 파일을 이미 적재한 것이다(새 달 파일이 맞는지 본다). 새 스냅샷 번호 세 개를 적어 둔다 — 되돌릴 때 쓴다
- 정규화: `"applied": true`, 세 스냅샷 모두 `"status": "validated", "failed": []`(DV1~DV10). `applied: false`면 **기존 데이터는 바뀌지 않았다**(한 트랜잭션) — 출력의 `failed` 검사를 보고 멈춘다. 이때는 되돌릴 것이 없다

## 3. 이력·통계

```
deploy/job.sh flag_stale_suspects
deploy/job.sh build_history
deploy/job.sh compute_base_rates
```

- 미갱신 표시: `candidates`·`same_ho`·`same_area` 수
- 층 이력: `"as_of"`가 새 기준일
- 기준율: `"holds": true, "saved": true`. 층 규모 판정이 깨진 규모 줄(`층 규모 판정이 깨졌습니다: …`)은 종료 코드 0이면 정상(T-019b). `holds: false`(종료 코드 2)면 `base_rate`·`model_card`를 쓰지 않았다 — 화면은 앞 달 카드를 계속 쓴다(아래 "갱신 중 화면"). 멈추고 출력을 남긴 뒤 되돌릴지 정한다

## 4. 기록 (자료 품질·갱신 전후 비교)

```
deploy/job.sh record_data_quality
deploy/job.sh refresh_summary snapshot --out /repo/reports/refresh/<다운로드일>-after.json
deploy/job.sh refresh_summary compare /repo/reports/refresh/<다운로드일>-before.json /repo/reports/refresh/<다운로드일>-after.json --title "<다운로드일> 갱신" --append /repo/reports/refresh_log.md
```

- **자료 품질**(2026-12-02 사용자 결정, T-126 결과): `reports/data_quality/short_closures.csv`에 이번 기준일의 개업연도별 "개업 30일 안 폐업" 비율을 넣고(기준일 하나에 한 열, 같은 기준일이면 바꿔 넣는다) `reports/data_quality/README.md`(개업연도 × 기준일 표)를 다시 그린다. 손으로 옮겨 적지 않는다. 정의는 `analysis/short_records.py` 1절과 같고, 30일은 T-126에서 결과를 본 뒤 고른 값이다. **이 값으로 기준율 정의·판정을 바꾸지 않는다**
- **갱신 전후 비교**: 행 수·현재 카드 달·서울 기준율·구 색 구간별 수·업종 수·숨김·정정 요청 수를 나란히 둔 표가 `reports/refresh_log.md` 끝에 붙는다. 기준값 없이 기록만 한다
- `git status --short reports/`: 위 세 곳과 `reports/base_rates.md`·`reports/stale_suspect.md`(잡이 다시 쓴다)가 바뀐다. 운영 VM에서 바뀐 리포트를 저장소로 가져오는 방법은 T-037에서 정한다(지금은 VM의 작업 사본에 남는다)

## 5. 웹 다시 그리기

API 응답은 바로 바뀌지만 웹은 캐시를 쓴다: 층·필지 페이지 ISR 1일, 홈·방법론의 모형 카드 응답 1일, 구별·업종 응답 5분(docs/40 §2). 지금 `/api/revalidate`는 정정 요청이 고친 경로만 받는다(T-023). 그래서 갱신 뒤에는 **Vercel 대시보드에서 프로덕션 배포를 다시 배포(Redeploy)** 한다(🧑) — 새 배포는 캐시를 새로 채운다. 하지 않으면 길게는 하루 동안 앞 달 화면이 섞여 보인다(아래 "갱신 중 화면").

## 6. 확인

- [ ] 홈의 데이터 기준일(데이터 규모 구역)이 새 기준일이다
- [ ] `/stats/model-card`의 `model_card.data.snapshot_label`이 새 달이다
- [ ] `/stats/regions`의 `closure_rate_basis.snapshot_label`·`count_basis.data_as_of`, `/stats/biz-categories`의 `rate_basis.snapshot_label`·`count_basis.data_as_of`가 새 달·새 기준일이다
- [ ] 예시 자리 페이지(`/place/1144012000102470022/1`)가 열리고 기준일이 새 날짜다
- [ ] **정정 요청으로 숨긴 기록이 갱신 뒤에도 숨겨져 있다**: `record_suppression`의 기록이 그 층 페이지 이력에 없다. 숨김은 `license_record.id`를 가리키고 정규화는 `(license_type, mgmt_no)`로 덮어써 `id`가 그대로라 숨김이 유지된다. 확인 SQL(값은 출력하지 않고 건수만): `SELECT count(*) FROM record_suppression s JOIN license_record r ON r.id = s.record_id` = 갱신 전 숨김 수
- [ ] `reports/refresh_log.md`에 이번 표가 붙었고, `reports/data_quality/README.md`에 이번 기준일 열이 있다

## 7. 되돌리기

새 달 데이터나 잡에 문제가 있어 앞 달로 돌아가야 할 때. **`deploy/backup.sh` 덤프 전체 복원을 쓰지 않는다** — 그 사이에 들어온 정정 요청·숨김·방문 측정(도움이 됐나요 포함)까지 되돌린다.

```
deploy/job.sh rollback_snapshot --snapshot-id <새 일반> --snapshot-id <새 휴게> --snapshot-id <새 제과> --reason "<이유>"
deploy/job.sh flag_stale_suspects
deploy/job.sh build_history
deploy/job.sh compute_base_rates
```

그 뒤 5단계(웹 다시 배포)와 아래 확인.

- `jobs.rollback_snapshot`이 하는 일: 고른 스냅샷(종류별 현재 스냅샷이어야 한다)을 `rolled_back`으로 표시 → 앞 `validated` 스냅샷으로 다시 정규화(`id`가 그대로라 숨김·정정 요청이 유지된다) → 되돌린 스냅샷에만 있던 기록을 지운다(정정 요청·숨김이 가리키는 기록은 남기고 `kept_referenced_records`로 센다). 정정 요청·숨김·방문 측정·관리자 테이블은 바꾸지 않는다. 앞 스냅샷이 없거나 고른 스냅샷이 현재 스냅샷이 아니면 아무것도 바꾸지 않고 멈춘다. 다시 정규화가 검증에서 실패하면 표시를 되돌리고 멈춘다
- 확인할 출력: `"normalize_applied": true`, `"restored"`가 앞 스냅샷 번호, `deleted_records`·`kept_referenced_records` 수
- **현재 카드 고르기**(`app/core/snapshot.py`): 현재 스냅샷은 종류별 최신 `validated`(되돌린 스냅샷은 빠진다), 현재 모형 카드는 "현재 기준일의 달 이하 중 가장 늦은 달" 카드다. 되돌린 달 카드가 DB에 남아 있어도 고르지 않는다
- 되돌린 뒤 확인:
  - [ ] 홈 기준일, `/stats/model-card`의 `snapshot_label`, `/stats/regions`·`/stats/biz-categories`의 `snapshot_label`·`data_as_of`가 **모두 앞 스냅샷**으로 돌아왔다
  - [ ] 숨김(`record_suppression`)·정정 요청(`correction_request`) 수가 되돌리기 전과 같다(되돌린 스냅샷에만 있던 기록을 가리키는 것도 남아 있다)
  - [ ] `refresh_summary snapshot`을 다시 찍어 1단계 JSON과 비교한다(`compare … --title "<다운로드일> 되돌리기" --append /repo/reports/refresh_log.md`)
- 자료 품질 기록은 되돌리지 않는다(그 기준일의 파일을 받아 본 사실의 기록이다)

### 되돌린 파일을 다시 적용하기

코드 문제로 되돌렸다가 고친 뒤 **같은 파일**을 다시 적용할 때. 같은 해시의 파일은 보통 건너뛰지만(`"skipped": true`), 그 스냅샷이 `rolled_back`이면 옵션 없이는 멈춘다("다시 적용하려면 --reapply").

```
deploy/job.sh ingest_licenses --mode full --type general_restaurant --file /repo/data/raw/<다운로드일>/식품_일반음식점_서울특별시.csv --reapply
deploy/job.sh ingest_licenses --mode full --type rest_restaurant --file /repo/data/raw/<다운로드일>/식품_휴게음식점_서울특별시.csv --reapply
deploy/job.sh ingest_licenses --mode full --type bakery --file /repo/data/raw/<다운로드일>/식품_제과점영업_서울특별시.csv --reapply
```

새 스냅샷 번호로 다시 적재된다(되돌린 스냅샷은 `rolled_back`으로 남는다). 이어서 2단계의 `normalize_licenses`부터 그대로 한다. 되돌리기에서 지운 기록은 새 `id`로 다시 생긴다.

## 갱신 중 화면

<!-- T-114 로컬 실행 결과로 채운다 -->

## 실행 기록

<!-- T-114 로컬 실행 결과로 채운다 -->
