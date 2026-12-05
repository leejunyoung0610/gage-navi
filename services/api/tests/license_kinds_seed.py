"""마이그레이션 0011이 넣는 `license_kind` 행 (T-130). 단위·통합 테스트가 함께 쓴다.

마이그레이션은 이미 적용된 DB가 있으므로 고치지 않는다. 등록표 값이 이와 달라지면(이름 정정 등)
`jobs.sync_license_kinds`가 고친다. 순서는 등록표 순서(code, name, group, base_rate_group, dataset).
"""

SEED_0011 = [
    ("general_restaurant", "일반음식점", "food", "food3", "15045016"),
    ("rest_restaurant", "휴게음식점", "food", "food3", "15006730"),
    ("bakery", "제과점영업", "food", "food3", "15044973"),
]
