"""인허가 원천 컬럼 이름 — 정규화 입력의 내부 이름 (docs/03 D1, T-131).

내부 이름은 식품 3종 파일의 원문 컬럼명 그대로다. 다른 종류의 파일이 같은 값을 다른 이름으로 주거나
컬럼이 없으면 등록표(`license_kinds.toml`)의 `columns`·`absent_columns`로 맞춘다
(`app/location/ingest/kind_format.py`). 등록표 검증·적재·정규화가 함께 쓰므로 다른 모듈을 import하지
않는 상수만 둔다.
"""

JURISDICTION = "개방자치단체코드"
MGMT_NO = "관리번호"
OPENED_ON = "인허가일자"
STATUS = "영업상태명"
CLOSED_ON = "폐업일자"
AREA = "소재지면적"
NAME = "사업장명"
CATEGORY = "업태구분명"
JIBUN_ADDR = "지번주소"
ROAD_ADDR = "도로명주소"
X = "좌표정보(X)"
Y = "좌표정보(Y)"
SOURCE_UPDATED_AT = "데이터갱신시점"
# 등록취소 기록의 끝 날짜(폐업일자가 없을 때, 2026-12-06 사용자 결정). 식품 3종 정규화는 읽지 않는다
CANCELLED_ON = "인허가취소일자"

# 정규화 입력에 늘 있는 컬럼 (docs/03 D1 사용 컬럼). 순서는 정규화 잡이 원본 행을 읽는 순서다
SOURCE_COLUMNS = (
    JURISDICTION,
    MGMT_NO,
    OPENED_ON,
    STATUS,
    CLOSED_ON,
    AREA,
    NAME,
    CATEGORY,
    JIBUN_ADDR,
    ROAD_ADDR,
    X,
    Y,
    SOURCE_UPDATED_AT,
)
# 파일에 있으면 읽고, 없으면 빈 값으로 둔다
OPTIONAL_COLUMNS = (CANCELLED_ON,)
# 등록표 `columns`로 이름을 바꿀 수 없는 컬럼 (T-139, docs/03 D1.1). 종류별 형식
# (`kind_format.column_plan`)을 거치지 않고 원천 행을 이 내부 이름 그대로 읽는 곳이 있다:
# 적재(`license_file.iter_rows` 필수 컬럼, `ingest_file`의 관리번호·데이터갱신시점,
# `has_seoul_address`의 주소·관할 코드), 형식 실측의 영업상태 집계(`file_measure`),
# 픽스처 잡(`jobs.sample_license_fixtures`), PNU 실측 잡(`jobs.measure_pnu`).
# 이름을 바꾸면 등록표 검증은 통과하고 그 뒤에 멈추거나(필수 컬럼) 말없이 다른 값을
# 읽는다(관할 코드가 비어 옛 표기 서울 행 판정이 달라진다). 바꿔야 하는 종류가 생기면
# 위 곳이 모두 `column_plan`으로 읽게 고친 뒤 여기서 뺀다
FIXED_NAME_COLUMNS = frozenset(
    {JURISDICTION, MGMT_NO, STATUS, JIBUN_ADDR, ROAD_ADDR, SOURCE_UPDATED_AT}
)
# 등록표 `columns`로 이름을 바꿀 수 있는 컬럼
REMAPPABLE = (frozenset(SOURCE_COLUMNS) | frozenset(OPTIONAL_COLUMNS)) - FIXED_NAME_COLUMNS
# 등록표 `absent_columns`로 "이 종류의 파일에는 없다"고 적을 수 있는 컬럼. 나머지(관할·관리번호·
# 인허가일자·영업상태·사업장명·주소·데이터갱신시점)가 없으면 기록을 만들 수 없다
MAY_BE_ABSENT = frozenset({CLOSED_ON, AREA, CATEGORY, X, Y, CANCELLED_ON})

# 층 컬럼(원천이 층을 컬럼으로 따로 주는 종류, docs/10 §3.1). 원천 이름은 종류마다 등록표
# `floor_columns`에 있고, 정규화 입력에서는 아래 내부 이름을 쓴다. 등록표에 없는 종류는 빈 값이다
FLOOR_COLUMN_GROUND = "floor_column_ground"
FLOOR_COLUMN_BASEMENT = "floor_column_basement"
FLOOR_COLUMNS = (FLOOR_COLUMN_GROUND, FLOOR_COLUMN_BASEMENT)
