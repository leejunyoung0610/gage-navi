# 업종(인허가 종류) 더하기 런북 (T-111)

인허가 종류 하나를 **표시 전용**(층 연대기·타임라인·건물 단면에 보이고 기준율 통계에는 들어가지 않음)으로 더하는 절차다. ADR-033 "전 업종 확장은 닫지 않는다"(2026-12-07 사용자 결정)에 따라 **코드를 고치지 않고** 등록표 줄·동기화·적재만으로 넓힌다. 기준율에 넣는 것(`base_rate_group`)은 이 런북 밖이다 — 정의·판정 기준을 먼저 사전 등록하고 `method_version`을 올린다(docs/10 §7.2, ADR-033).

T-111(미용업·이용업·PC방, 2026-12-08)이 이 절차로 들어갔다. 명령은 로컬 기준(`cd services/api && uv run python -m jobs.<이름> …`)이고 운영 VM에서는 `deploy/job.sh <이름> …`다(docs/runbooks/monthly-refresh.md 머리말).

## 1. 원천 파일 받기 (🧑)

1. 공공데이터포털에서 그 종류의 **서울특별시 파일**을 내려받는다. 데이터셋 번호(포털 페이지 주소의 숫자)와 이용허락범위를 포털 화면에서 확인한다 — 웹 검색으로 찾은 번호는 쓰지 않는다(CLAUDE.md, AGENTS.md §2.3)
2. `data/raw/<다운로드일>/`에 원래 이름(`<분류>_<원천 이름>_서울특별시.csv`) 그대로 둔다. 원본은 커밋하지 않는다
3. `data/README.md` 표에 줄을 더한다: 출처(데이터셋 번호), 파일, 다운로드일, 데이터 기준일, 이용허락범위, 행 수

## 2. 형식 실측

```
uv run python -m jobs.measure_license_files --dir ../../data/raw/<다운로드일> \
  --legal-dong '../../data/raw/2026-10-12/국토교통부_전국 법정동_20260630.csv' \
  --food-dir ../../data/raw/<식품 3종 다운로드일>
```

- 등록표에 아직 없는 종류의 파일은 식품 3종 형식으로 읽어 잰다. `reports/license_files/<다운로드일>.md`에서 본다:
  - 컬럼 목록 — 식품 3종 파일(docs/03 D1)과 이름이 다른 컬럼(면적·업태 등), 없는 컬럼
  - **주소에 층·호가 남아 있는지**(비식별 처리된 종류는 층 이력에 쓸 수 없다 — ADR-033 데이터 위험), 원천 층 컬럼이 따로 있는지
  - 영업상태 값 — 알려진 다섯 값(docs/03 D1.1 영업상태 매핑) 밖이면 DV5로 멈춘다. 새 값은 매핑을 먼저 정한다(🧑)
  - `관리번호`가 파일 안에서 겹치는지와 `(개방자치단체코드, 관리번호)`로는 겹치지 않는지
  - 날짜 자리표시 값, 좌표 상자(DV8), 폐업일 없는 폐업(DV10)
- 결과와 해석을 docs/03 D1.1 표에 한 열로 더한다(숫자는 리포트에서 옮긴다)

## 3. 등록표 줄 (`services/api/app/location/license_kinds.toml`)

```toml
[[kind]]
code = "<영문 소문자 코드>"
name = "<원천 개방서비스 이름 그대로>"
dataset = "<포털 데이터셋 번호>"      # 확인 전이면 "" + TODO(🔎) 주석, 그 동안 active = false
group = "<업종 그룹 코드>"           # [[group]]에 있는 것. 새 그룹이면 [[group]] code·name(화면 이름 🧑)·shape(남은 모양 — docs/03 D1.1)을 더한다
active = false                       # 5단계에서 true
# base_rate_group 은 적지 않는다 — 표시 전용
# 아래는 파일이 식품 3종 파일과 다를 때만
columns = { "소재지면적" = "<이 파일의 면적 컬럼>" }
absent_columns = ["업태구분명"]
floor_columns = { ground = "<사용시작지상층 컬럼>", basement = "<사용시작지하층 컬럼>" }
mgmt_no_with_jurisdiction = true     # 관리번호가 관할마다 따로 매겨져 파일 안에서 겹칠 때만
```

- 키 뜻은 등록표 머리 주석. 이름을 바꿀 수 없는 컬럼 6개(`개방자치단체코드`·`관리번호`·`영업상태명`·`지번주소`·`도로명주소`·`데이터갱신시점`)가 다른 이름이면 등록표 읽기가 멈춘다 — 그때는 docs/03 D1.1 "이름을 바꿀 수 없는 컬럼"의 방법(코드 수정)이 먼저다
- 원천이 층을 컬럼으로 주면 docs/10 §3.1 규칙(주소가 먼저, 지하 먼저)을 쓴다. 건물 층수와 섞인 컬럼(노래연습장업·PC방의 `지상층수`)은 쓰지 않는다
- 화면 이름이 원천 이름과 달라야 하면 `label`(🧑)
- 2단계를 등록표 형식으로 다시 돌려(`measure_license_files`가 이제 등록표 형식으로 읽는다) 면적·업태·층 컬럼 칸과 DV 결과를 본다

## 4. DV 확인

2단계 리포트(등록표 형식으로 다시 잰 것)의 DV 줄에서 **실패 검사(DV1·2·3·5·6)가 없어야 한다.** 표시 전용 종류도 같은 기준을 받고, 하나라도 실패하면 월 갱신 정규화 전체(식품 3종 포함)가 반영되지 않는다(docs/50 §2).

- DV2 실패(관리번호 겹침) → 3단계 `mgmt_no_with_jurisdiction = true`로 풀리는지 다시 잰다
- DV6 실패(PNU 0.5% 이상) → 주소 표기 문제(옛 표기·행정동 이름 등, docs/10 §2.1)다. 파서를 고치는 것은 별도 티켓이고 **식품 3종 값이 바뀌지 않아야 한다**(식품 3종 불변 규칙, T-138·T-139). 고치기 전에는 `active = false`로 둔다(T-111 약국·안경업)
- DV10 경고는 막지 않는다. 비율을 docs/03 D1.1에 적는다

## 5. 적재 열기

1. 등록표에서 `active = true`. 등록표에 있는 식품 3종 밖 종류는 모두 픽스처가 있어야 시험이 통과한다(`test_fixtures_cover_every_candidate_kind_without_phone_numbers`) — `uv run python -m jobs.sample_license_fixtures --dir ../../data/raw/<다운로드일>`(전화번호를 지운 실제 행, 고른 이유는 `tests/unit/data/license_files/manifest.json`). 그 뒤 `make check`(등록표 검증·형식 시험·확장 시험이 함께 돈다)
2. 문서: docs/03 D1.1(종류·결정), `docs/runbooks/monthly-refresh.md` 0단계 표와 2단계 명령(그 종류 한 줄), `data/README.md`
3. PR → CI → 머지 → 배포

## 6. 동기화·적재·정규화 (운영 VM)

```
deploy/job.sh sync_license_kinds
deploy/job.sh ingest_licenses --mode full --type <코드> --file /repo/data/raw/<다운로드일>/<파일>
```

- 동기화 출력의 `inserted`에 새 코드가 있어야 한다. 적재가 "DB 업종 등록표(license_kind)에 …이(가) 없거나 꺼져 있어요"로 멈추면 동기화를 빠뜨린 것이다
- **새 종류만 적재하고 바로 정규화하지 않는다.** 정규화는 새로 적재된 종류(`loaded`)와 이미 반영된 종류(`validated`)가 섞이면 멈춘다(`check_mixed`). 다음 월 갱신 때 모든 종류의 새 파일과 함께 정규화하는 것이 기본이다(monthly-refresh 2단계). 월 갱신을 기다리지 않으려면 다른 종류들의 새 파일도 그날 함께 받아 적재한 뒤 정규화한다(그달 갱신과 같다)
- 정규화 뒤 3단계(미갱신 표시·층 이력·기준율)를 평소대로 돌린다. 기준율 잡 출력의 `snapshot_ids`에 새 종류의 스냅샷이 **없어야** 하고(표시 전용 — docs/10 §7.3), 모형 카드 값은 같은 식품 3종 파일이면 그대로다

## 7. 화면 확인

- [ ] 새 종류 기록이 있는 층의 `/api/v1/places/{pnu}/floors/{floor}`에 그 기록이 나오고, `license_kinds`에 그 종류의 `label`·`group`이 있다(등록표에 없으면 빠진다 — 배포가 끝났는지 본다)
- [ ] 그 필지의 `/api/v1/places/{pnu}`의 `floors[]`·`license_kinds`에 나온다(건물 단면)
- [ ] 층 페이지·필지 페이지 화면에 업종 이름과 함께 보인다(웹은 응답 값만 쓴다 — T-132). 층 페이지 "이 층 기록의 업종"에 그룹 모양·이름이 나오고, 그 종류만 있는 층은 기준율 카드 대신 숨김 문구가 나온다(docs/40 §4.4-2·3, T-111)
- [ ] `/stats/model-card`의 `coverage.record_count`가 늘었고 `coverage.license_kinds`에 새 종류가 있다(홈 데이터 규모·방법론 출처 문구). `model_card`·`base_rate_kinds`는 그대로다
- [ ] `/stats/biz-categories`의 업종 목록에 새 종류의 업태가 **없다**(업종별 지표는 기준율 그룹만 — docs/10 §7.6)
- [ ] 결과를 docs/80 그 티켓의 구현 메모와 `reports/refresh_log.md`(갱신 전후 비교)에 남긴다
