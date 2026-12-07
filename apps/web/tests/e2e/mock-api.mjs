/**
 * e2e용 가상 API 서버 (T-033). 응답 형식은 docs/30 §2, 값은 모두 가상 예시다.
 * 화면 폭 검사를 위해 긴 주소·긴 상호(띄어쓰기 없는 영문)·긴 목록을 넣었다.
 */
import { createServer } from "node:http";

const PORT = Number(process.env.MOCK_API_PORT ?? 4010);

export const PNU = "1121510700100470001"; // 가상 예시
// 홈 "예시 자리 보기"의 필지(lib/home.ts). 목 API는 이 필지에도 가상 층 데이터를 준다(실제 기록 아님)
export const EXAMPLE_PNU = "1144012000102470022";
const META = { request_id: "01JE2EMOCK0000000000000000", data_as_of: "2026-11-01" };
const LONG_LABEL = "가상특별시 가상구 아주긴이름의가상동 1234-5678";
const LONG_NAME = "VirtualExampleRestaurantWithAVeryLongNameWithoutSpaces가상가게";

// 업종 (docs/30 §2 `license_kinds`, T-132). 값은 등록표(services/api/app/location/license_kinds.toml)와 같게
const FOOD_GROUP = { code: "food", name: "음식점·제과점", shape: "circle" };
const KINDS = [
  { code: "general_restaurant", name: "일반음식점", label: "일반음식점", group: FOOD_GROUP },
  { code: "rest_restaurant", name: "휴게음식점", label: "휴게음식점", group: FOOD_GROUP },
  { code: "bakery", name: "제과점영업", label: "제과점", group: FOOD_GROUP },
];
// 표시 전용 종류 (T-111 — 기준율 그룹 없음). 그룹 이름·PC방 화면 이름은 2026-12-08 사용자 결정
const LIVING_GROUP = { code: "living", name: "미용·이용", shape: "triangle" };
const CULTURE_GROUP = { code: "culture", name: "노래방·PC방", shape: "diamond" };
const DISPLAY_KINDS = [
  { code: "beauty", name: "미용업", label: "미용업", group: LIVING_GROUP },
  { code: "barber", name: "이용업", label: "이용업", group: LIVING_GROUP },
  { code: "pc_room", name: "인터넷컴퓨터게임시설제공업", label: "PC방", group: CULTURE_GROUP },
];
const ALL_KINDS = [...KINDS, ...DISPLAY_KINDS]; // 등록표 순서

// 응답 license_kinds: 기록에 나오는 종류만, 등록표 순서로 한 번씩
const kindsOf = (rows) =>
  ALL_KINDS.filter((kind) => rows.some((r) => r.license_type === kind.code));

const record = (i, extra = {}) => ({
  record_id: i,
  name: i % 5 === 0 ? LONG_NAME : `가상가게 ${i}`,
  license_type: KINDS[0].code,
  biz_category: i % 3 === 0 ? null : "분식",
  opened_on: `${2000 + (i % 25)}-03-02`,
  closed_on: i % 4 === 0 ? null : `${2001 + (i % 25)}-08-30`,
  status: i % 4 === 0 ? "open" : "closed",
  tenure_days: 500,
  ho_list: i % 2 === 0 ? ["101"] : ["102"],
  bulk_closure: i % 7 === 0,
  bulk_closure_detail: i % 7 === 0 ? { jurisdiction_label: "가상구", closure_count: 412 } : null,
  ...extra,
});

const floorless = Array.from({ length: 25 }, (_, i) => ({ ...record(i + 1), ho_list: [] }));
const history = Array.from({ length: 30 }, (_, i) => ({
  ...record(i + 100),
  stale_suspect: i === 3,
}));

// 기록이 많은 층(T-108 Lighthouse "기록이 많은 층 포함"): 실데이터 최대 2,370건·동시 영업 최대 194곳에 맞춘
// 가상 예시. 개업일은 2000~2026년에 고르게, 영업 기간은 2개월~약 4년
const pad = (n) => String(n).padStart(2, "0");
const bigHistory = Array.from({ length: 2370 }, (_, i) => {
  const openMonth = Math.floor((i * 322) / 2370); // 2000-01부터 약 26년 8개월
  const months = 2 + ((i * 37) % 48);
  const closeMonth = openMonth + months;
  const open = closeMonth >= 322;
  return {
    ...record(10000 + i),
    name: `가상가게 ${i}`,
    opened_on: `${2000 + Math.floor(openMonth / 12)}-${pad((openMonth % 12) + 1)}-15`,
    closed_on: open
      ? null
      : `${2000 + Math.floor(closeMonth / 12)}-${pad((closeMonth % 12) + 1)}-10`,
    status: open ? "open" : "closed",
    ho_list: [],
    bulk_closure: !open && i % 97 === 0,
    bulk_closure_detail:
      !open && i % 97 === 0 ? { jurisdiction_label: "가상구", closure_count: 412 } : null,
    stale_suspect: false,
  };
});

// 필지 응답 license_kinds: 층 미상 기록과 층 목록의 영업 중 업종(T-133)에 나오는 종류
const placeKindsOf = (rows, floors) =>
  ALL_KINDS.filter(
    (kind) =>
      rows.some((r) => r.license_type === kind.code) ||
      floors.some((f) => f.open_now_license_types.includes(kind.code)),
  );

// 건물 단면(T-133): 3층은 기록이 없어 "3층 기록 없음" 줄이 된다. 값은 모두 가상 예시
const placeFloors = [
  {
    floor: "B1",
    record_count: 3,
    open_now_count: 1,
    open_now_license_types: [KINDS[1].code],
    last_closed_on: "2019-08-30",
  },
  {
    floor: "1",
    record_count: 30,
    open_now_count: 8,
    open_now_license_types: KINDS.map((kind) => kind.code),
    last_closed_on: "2025-08-30",
  },
  {
    floor: "2",
    record_count: bigHistory.length,
    open_now_count: 100,
    open_now_license_types: [KINDS[0].code],
    last_closed_on: "2026-10-10",
  },
  {
    floor: "4",
    record_count: 2,
    open_now_count: 0,
    open_now_license_types: [],
    last_closed_on: "2008-08-30",
  },
];

const place = {
  pnu: PNU,
  jibun_label: LONG_LABEL,
  road_addr: "가상특별시 가상구 아주아주긴가상도로이름로 123번길 45",
  location: null,
  floors: placeFloors,
  records_without_floor: floorless.length,
  history_without_floor: floorless,
  license_kinds: placeKindsOf(floorless, placeFloors),
};

// 층이 많은 건물(T-133 — 지상 27층 + 지하 3층 = 30층이라 기록이 있는 층만 그린다). 가상 예시
export const TALL_PNU = "1121510700100470002";
const tallFloors = ["B3", "B1", "1", "2", "3", "15", "27", "RF"].map((floor, i) => ({
  floor,
  record_count: 2 + i,
  open_now_count: i % 3 === 0 ? 1 : 0,
  open_now_license_types: i % 3 === 0 ? [KINDS[i % KINDS.length].code] : [],
  last_closed_on: i % 2 === 0 ? `${2010 + i}-05-31` : null,
}));
const tallPlace = {
  pnu: TALL_PNU,
  jibun_label: "가상특별시 가상구 가상동 900",
  road_addr: "가상특별시 가상구 가상타워로 1",
  location: null,
  floors: tallFloors,
  records_without_floor: 0,
  history_without_floor: [],
  license_kinds: placeKindsOf([], tallFloors),
};

// 새 업종이 함께 있는 건물 (T-111 화면 — 가상 예시). 1층: 식당 + 미용실 + PC방 등록취소·전출,
// 2층: 미용업·이용업만(기준율 그룹 기록이 없는 층 — 기준율 카드를 숨긴다)
export const MIXED_PNU = "1121510700100470003";
const mixedRecord = (id, extra) => ({
  ...record(id),
  name: `가상가게 ${id}`,
  ho_list: [],
  bulk_closure: false,
  bulk_closure_detail: null,
  stale_suspect: false,
  status_label: null,
  ...extra,
});
const mixedFloors = {
  1: [
    mixedRecord(20001, { name: "가상식당", biz_category: "한식", opened_on: "2016-04-01", closed_on: null, status: "open" }),
    mixedRecord(20002, { name: "가상분식", biz_category: "분식", opened_on: "2009-03-01", closed_on: "2013-02-28", status: "closed" }),
    mixedRecord(20003, { name: "가상미용실", license_type: "beauty", biz_category: "일반미용업", opened_on: "2013-06-01", closed_on: null, status: "open" }),
    mixedRecord(20004, { name: "가상PC방", license_type: "pc_room", biz_category: null, opened_on: "2003-05-01", closed_on: "2008-11-30", status: "other", status_label: "등록취소" }),
    mixedRecord(20005, { name: "가상PC방2", license_type: "pc_room", biz_category: null, opened_on: "2008-12-15", closed_on: null, status: "other", status_label: "전출" }),
  ],
  2: [
    mixedRecord(20011, { name: "가상헤어", license_type: "beauty", biz_category: "일반미용업", opened_on: "2018-02-01", closed_on: null, status: "open" }),
    mixedRecord(20012, { name: "가상이발소", license_type: "barber", biz_category: null, opened_on: "2001-07-01", closed_on: "2017-12-31", status: "closed" }),
  ],
}; // prettier-ignore
const mixedFloorData = (floor) => {
  const rows = mixedFloors[floor];
  return {
    ...floorData(floor, rows),
    pnu: MIXED_PNU,
    jibun_label: "가상특별시 가상구 가상동 300",
    summary: {
      record_count: rows.length,
      records_since_2005: rows.length - 1,
      open_now_count: rows.filter((r) => r.status === "open").length,
      median_closed_tenure_days: 1460,
      has_concurrent: floor === "1",
      max_concurrent: 1,
    },
    ho_groups: [],
    // 1층만 기간이 겹친다(식당·미용실) — 2층은 겹침 없음
    notices: floor === "1" ? ["multiple_units_possible"] : [],
    // 2층은 식품 기록이 없다 — API는 카드를 단독·0회로 준다(docs/10 §7.0), 화면이 숨긴다
    base_rate: { ...baseRate("1"), floor_scale: "single", prior_closures_now: floor === "2" ? 0 : 1, bucket: floor === "2" ? "0" : "1" },
  };
}; // prettier-ignore
const mixedPlaceFloors = [
  { floor: "1", record_count: 5, open_now_count: 2, open_now_license_types: ["general_restaurant", "beauty"], last_closed_on: "2013-02-28" },
  { floor: "2", record_count: 2, open_now_count: 1, open_now_license_types: ["beauty"], last_closed_on: "2017-12-31" },
]; // prettier-ignore
const mixedPlace = {
  pnu: MIXED_PNU,
  jibun_label: "가상특별시 가상구 가상동 300",
  road_addr: "가상특별시 가상구 가상로 300",
  location: null,
  floors: mixedPlaceFloors,
  records_without_floor: 0,
  history_without_floor: [],
  license_kinds: placeKindsOf([], mixedPlaceFloors),
};

const baseRate = (floor) =>
  floor === "B1"
    ? {
        display: false,
        hidden_reason: "not_confirmed_for_floor_scale",
        floor_scale: "large",
        prior_closures_now: 2,
        bucket: "2",
        primary: null,
        baseline: null,
        secondary: null,
        snapshot_label: "2026-11",
        method_version: "2026.10.1",
      }
    : {
        display: true,
        hidden_reason: null,
        floor_scale: "small",
        prior_closures_now: 9,
        bucket: "4+",
        primary: {
          scope_code: "11215",
          scope_label: "가상구",
          rate: "0.4310",
          ci: ["0.3920", "0.4710"],
          n: 612,
        },
        baseline: {
          scope_code: "11",
          bucket: "0",
          rate: "0.2950",
          ci: ["0.2810", "0.3090"],
          n: 4012,
        },
        secondary: {
          scope_code: "11",
          scope_label: "서울",
          rate: "0.4340",
          ci: ["0.4260", "0.4420"],
          n: 14532,
        },
        snapshot_label: "2026-11",
        method_version: "2026.10.1",
      };

const floorData = (floor, rows = history) => ({
  pnu: PNU,
  floor,
  jibun_label: LONG_LABEL,
  summary: {
    record_count: rows.length,
    records_since_2005: 20,
    open_now_count: 8,
    median_closed_tenure_days: 812,
    has_concurrent: true,
    max_concurrent: 5,
  },
  history: rows,
  license_kinds: kindsOf(rows),
  base_rate_kinds: KINDS, // 기준율 그룹(food3) 종류 (T-111)
  ho_groups:
    rows !== history
      ? []
      : [
          {
            ho: "101",
            record_ids: history.filter((r) => r.ho_list[0] === "101").map((r) => r.record_id),
          },
          {
            ho: "102",
            record_ids: history.filter((r) => r.ho_list[0] === "102").map((r) => r.record_id),
          },
        ],
  base_rate: baseRate(floor),
  notices: [
    "multiple_units_possible",
    "bulk_closure_present",
    "stale_suspect_present",
    "pre_2005_floor_missing",
  ],
  data_as_of: META.data_as_of,
});

// 방법론 페이지(T-034). 긴 표가 화면 폭을 넘기지 않는지 보려고 모든 항목을 채웠다 — 가상 예시
const bucketRows = () =>
  ["0", "1", "2", "3", "4+"].map((bucket, i) => ({
    bucket,
    n: 10000 + i,
    events: 3000 + i,
    rate: `0.${30 + i * 5}00`,
    ci: [`0.${29 + i * 5}00`, `0.${31 + i * 5}00`],
  }));
const settingResult = (ok = true) => ({
  is_default: false,
  n: 123456,
  event_rate: "0.3500",
  buckets: bucketRows(),
  logit: { n: 120000, or_per_prior: 1.1, ci: [1.05, 1.15], p: 1e-10 },
  criterion_a: true,
  criterion_b: ok,
});
const scaleResult = (ok) => ({ ...settingResult(ok), holds: ok });
const modelCard = {
  data: {
    snapshot_label: "2026-11",
    license_group: "food3",
    as_of: "2026-11-01",
    cohort_from: "2005-01-01",
    cohort_to: "2023-11-02",
    n: 123456,
    event_rate: "0.3500",
  },
  default_setting: {
    bulk_exclusion: "surge_rule",
    convenience_store: "excluded",
    exclude_stale: "none",
    floor_unknown: "all",
  },
  base_rates: bucketRows(),
  logit: {
    n: 120000,
    or_per_prior: 1.1,
    ci: [1.05, 1.15],
    p: 1e-10,
    spec: "가상",
    se: "가상",
    with_other_floor_control: { or_per_prior: 1.12, ci: [1.1, 1.14], or_other_floor: 0.99 },
  },
  by_sigungu: Array.from({ length: 25 }, (_, i) => ({
    sigungu: `가상${i}구`,
    n: 5000 + i,
    or: i === 24 ? null : 0.95 + i * 0.01,
    ci: i === 24 ? null : [0.9 + i * 0.01, 1.0 + i * 0.01],
  })),
  out_of_time: { train: "2005-2014", test: "2015-2020", auc_base: 0.6, auc_with_prior: 0.605 },
  sensitivity: {
    bulk_exclusion: {
      none: settingResult(),
      surge_rule: { ...settingResult(), is_default: true },
      w0_citywide_100: settingResult(),
    },
    convenience_store: { excluded: settingResult(), included: settingResult() },
    exclude_stale: {
      none: settingResult(),
      same_ho: settingResult(),
      same_ho_or_area: settingResult(),
    },
    floor_unknown: {
      all: settingResult(),
      exclude_parcels_with_floorless_closure: settingResult(),
    },
    bulk_as_censored: {
      n: 123456,
      buckets: bucketRows().map((b) => ({ ...b, censored: 10, rate: 0.3, ci: [0.29, 0.31] })),
    },
    license_type: {
      general_restaurant: settingResult(),
      rest_restaurant: settingResult(),
      bakery: settingResult(),
    },
  },
  robustness: { holds: true, failures: [] },
  by_floor_scale: {
    single: scaleResult(true),
    small: scaleResult(true),
    large: scaleResult(false),
  },
  by_floor_scale_full_history: null,
  floor_record_count: null,
  single_with_open_neighbor: null,
  // 가상 예시 (T-109 속성별 폐업률)
  by_attribute: {
    floor_position: [
      { group: "basement", n: 5000, events: 2200, rate: "0.4400", ci: ["0.4263", "0.4538"] },
      { group: "ground", n: 9000, events: 3100, rate: "0.3444", ci: ["0.3347", "0.3543"] },
      { group: "upper", n: 4000, events: 1300, rate: "0.3250", ci: ["0.3106", "0.3397"] },
    ],
    area_band: [
      { group: "unknown", n: 300, events: 150, rate: "0.5000", ci: ["0.4437", "0.5563"] },
      { group: "lt10", n: 6000, events: 2700, rate: "0.4500", ci: ["0.4374", "0.4627"] },
      { group: "50+", n: 2000, events: 460, rate: "0.2300", ci: ["0.2121", "0.2490"] },
    ],
    open_year: [
      { group: "2005", n: 800, events: 250, rate: "0.3125", ci: ["0.2814", "0.3454"] },
      { group: "2023", n: 900, events: 400, rate: "0.4444", ci: ["0.4123", "0.4771"] },
    ],
    area_unknown: {
      n: 300,
      area_null: 200,
      area_zero_or_less: 100,
      closed_within_30_days: 120,
      closed_within_30_days_share: "0.4000",
    },
  },
};
const searchMatch = {
  measured_on: "2026-11-02",
  seed: 1,
  remeasure: false,
  population: 400000,
  sample_size: 2000,
  judged: { matched: 1900, rate: "0.9500", ci: ["0.9400", "0.9600"] },
  reference: { matched: 1880, rate: "0.9400", ci: ["0.9300", "0.9500"] },
  related_only: { count: 20, share: "0.0100" },
  failures: ["keyword_error", "transport_error", "no_result", "jibun_changed", "other"].map(
    (type) => ({ type, count: 20, share: "0.0100" }),
  ),
  by_open_year: ["1999년 이전", "2000~2009", "2010~2015", "2016~2020", "2021년 이후"].map(
    (band) => ({
      band,
      n: 400,
      matched: 380,
      rate: "0.9500",
      ci: ["0.9300", "0.9700"],
      reference_rate: "0.9400",
    }),
  ),
};

// 업종 지표(T-119, docs/30 `GET /stats/biz-categories`). 업태 이름은 가상 예시, 숫자도 모두 가상 예시다.
// 응답 순서 = 칩 순서(상위 5개 + 더 보기 이름순). 폐업률은 일부러 칩 순서와 다르게 넣었다
const bizItem = (name, i, patch = {}) => ({
  name,
  featured: false,
  is_other: false,
  rare_recent: false,
  closure_rate: {
    status: "ok",
    n: 3000 + i,
    rate: (0.2 + ((i * 7) % 5) / 20).toFixed(4),
    ci: [(0.19 + ((i * 7) % 5) / 20).toFixed(4), (0.21 + ((i * 7) % 5) / 20).toFixed(4)],
    opened_year_min: 2005,
    opened_year_max: 2023,
  },
  survival: {
    status: "ok",
    n: 3500 + i,
    median_days: 1461 + i * 100,
    ci_days: [1400 + i * 100, 1500 + i * 100],
    opened_year_min: 2005,
    opened_year_max: 2026,
  },
  open_now: {
    seoul: 25 * (100 + i),
    by_region: Object.fromEntries(
      [
        "11110",
        "11140",
        "11170",
        "11200",
        "11215",
        "11230",
        "11260",
        "11290",
        "11305",
        "11320",
        "11350",
        "11380",
        "11410",
        "11440",
        "11470",
        "11500",
        "11530",
        "11545",
        "11560",
        "11590",
        "11620",
        "11650",
        "11680",
        "11710",
        "11740",
      ].map((code) => [code, 100 + i]),
    ),
  },
  ...patch,
});
const bizCategories = {
  parent: "11",
  method_version: "2026.10.1",
  evidence_key: "docs/10 §7.6",
  rate_basis: {
    snapshot_label: "2026-10",
    as_of: "2026-10-07",
    closure_cohort_from: "2005-01-01",
    closure_cohort_to: "2023-10-08",
    survival_cohort_from: "2005-01-01",
    survival_cohort_to: "2026-10-07",
    excluded_floor_scales: ["large"],
    min_n: 200,
  },
  count_basis: { data_as_of: "2026-10-07", recent_from: "2016-10-07" },
  region_codes: [],
  categories: [
    bizItem("가상한식", 1, { featured: true }),
    bizItem("가상커피", 2, { featured: true }),
    bizItem("가상호프", 3, { featured: true }),
    bizItem("가상양식", 4, { featured: true }),
    bizItem("가상휴게", 5, { featured: true }),
    bizItem("기타", 6, { is_other: true }),
    bizItem("기타 가상휴게", 9, { is_other: true }),
    bizItem("나가상옛", 7, { rare_recent: true }),
    bizItem("다가상긴", 8, {
      survival: { ...bizItem("x", 8).survival, status: "not_reached", median_days: null, ci_days: [3000, null] },
    }),
  ],
}; // prettier-ignore
bizCategories.region_codes = Object.keys(bizCategories.categories[0].open_now.by_region);

// 구별 지표(T-121, docs/30 `GET /stats/regions`). 구 코드·이름은 지도 칸 배치용이고 숫자는 모두 가상 예시다.
// 반올림 각주(표시 상한이 서울과 같게 보임), 표본이 적어요, 폐업 처리 몰린 날 제외 수를 하나씩 넣었다
const SIGUNGU = [
  ["11110", "종로구"],
  ["11140", "중구"],
  ["11170", "용산구"],
  ["11200", "성동구"],
  ["11215", "광진구"],
  ["11230", "동대문구"],
  ["11260", "중랑구"],
  ["11290", "성북구"],
  ["11305", "강북구"],
  ["11320", "도봉구"],
  ["11350", "노원구"],
  ["11380", "은평구"],
  ["11410", "서대문구"],
  ["11440", "마포구"],
  ["11470", "양천구"],
  ["11500", "강서구"],
  ["11530", "구로구"],
  ["11545", "금천구"],
  ["11560", "영등포구"],
  ["11590", "동작구"],
  ["11620", "관악구"],
  ["11650", "서초구"],
  ["11680", "강남구"],
  ["11710", "송파구"],
  ["11740", "강동구"],
];
const regionRate = (i) => {
  if (i === 4) return { status: "insufficient_sample", n: 150, rate: null, ci: null, band: null };
  // 서울 가상 값 0.3512(35.1%). i === 9는 상한 0.3514 → 표시 35.1%로 같게 보인다
  if (i === 9)
    return { status: "ok", n: 9000, rate: "0.3401", ci: ["0.3288", "0.3514"], band: "lower" };
  const band = ["lower", "similar", "higher"][i % 3];
  const rate = band === "lower" ? 0.3 + i * 0.001 : band === "similar" ? 0.35 : 0.4 + i * 0.001;
  const fmt = (x) => x.toFixed(4);
  return {
    status: "ok",
    n: 8000 + i,
    rate: fmt(rate),
    ci: [fmt(rate - 0.01), fmt(rate + 0.01)],
    band,
  };
};
const regionCounts = (i) => ({
  records: 20000 + i * 100,
  open_now: 3000 + i * 10,
  opened_in_month: 40 + i,
  closed_in_month: 30 + i,
  closed_bulk_excluded: i === 0 ? 2 : 0,
});
const sum = (key) => SIGUNGU.reduce((acc, _, i) => acc + regionCounts(i)[key], 0);
const regions = {
  level: "sigungu",
  parent: "11",
  method_version: "2026.10.1",
  evidence_key: "docs/10 §7.5",
  closure_rate_basis: {
    snapshot_label: "2026-10",
    as_of: "2026-10-07",
    cohort_from: "2005-01-01",
    cohort_to: "2023-10-08",
    excluded_floor_scales: ["large"],
    min_n: 200,
  },
  count_basis: { data_as_of: "2026-10-07", month: "2026-09" },
  seoul: {
    code: "11",
    name: "서울특별시",
    closure_rate: { status: "ok", n: 222222, rate: "0.3512", ci: ["0.3492", "0.3532"], band: null },
    counts: Object.fromEntries(
      ["records", "open_now", "opened_in_month", "closed_in_month", "closed_bulk_excluded"].map(
        (key) => [key, sum(key)],
      ),
    ),
  },
  regions: SIGUNGU.map(([code, name], i) => ({
    code,
    name,
    closure_rate: regionRate(i),
    counts: regionCounts(i),
  })),
};

function send(res, status, body) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
  });
  res.end(JSON.stringify(body));
}

createServer((req, res) => {
  const url = new URL(req.url ?? "/", `http://localhost:${PORT}`);
  const path = url.pathname;
  // 정정 요청(T-036): 브라우저가 JSON 본문으로 바로 보내므로 사전 요청(OPTIONS)에 답한다 (docs/30 §1 CORS)
  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST",
      "Access-Control-Allow-Headers": "Content-Type",
    });
    return res.end();
  }
  // 측정 이벤트(T-104): 본문 없이 204 (docs/30 `POST /measure/events`)
  if (req.method === "POST" && path === "/api/v1/measure/events") {
    res.writeHead(204, { "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store" });
    return res.end();
  }
  if (req.method === "POST" && path === `/api/v1/places/${PNU}/corrections`) {
    return send(res, 201, { data: { id: 55 }, meta: { request_id: META.request_id } });
  }
  if (path === "/api/v1/health") {
    return send(res, 200, {
      status: "ok",
      db: "ok",
      location_snapshot: "2026-11",
      approved_rules: null,
    });
  }
  if (path === "/api/v1/address/search") {
    return send(res, 200, {
      data: {
        items: [
          {
            road_addr: place.road_addr,
            jibun_addr: LONG_LABEL,
            building_name: null,
            pnu: PNU,
            has_history: true,
            related_pnus: ["1121510700100040003"],
            related_with_history: [
              {
                pnu: "1121510700100040003",
                jibun_label: "가상특별시 가상구 아주긴이름의가상동 4-3",
              },
            ],
          },
        ],
        page: 1,
        total: 1,
      },
      meta: { request_id: META.request_id },
    });
  }
  if (path === "/api/v1/stats/model-card") {
    return send(res, 200, {
      data: {
        method_version: "2026.10.1",
        model_card: modelCard,
        base_rate_kinds: KINDS,
        search_match: searchMatch,
        // 가상 예시 (홈 데이터 규모, T-107)
        coverage: {
          record_count: 98765,
          parcel_count: 4321,
          data_as_of: "2026-10-07",
          record_breakdown: {
            total: 99000,
            without_pnu: 100,
            no_fixed_place: 140,
            without_pnu_and_no_fixed_place: 10,
            suppressed: 5,
          },
          // 이력에 보이는 기록의 업종 (T-111, 등록표 순서)
          license_kinds: ALL_KINDS,
        },
      },
      meta: { request_id: META.request_id },
    });
  }
  if (path === "/api/v1/stats/biz-categories") {
    return send(res, 200, { data: bizCategories, meta: { request_id: META.request_id } });
  }
  if (path === "/api/v1/stats/regions") {
    return send(res, 200, { data: regions, meta: { request_id: META.request_id } });
  }
  const floorMatch = /^\/api\/v1\/places\/(\d{19})\/floors\/([^/]+)$/.exec(path);
  if (floorMatch && floorMatch[1] === MIXED_PNU && mixedFloors[floorMatch[2]]) {
    return send(res, 200, { data: mixedFloorData(floorMatch[2]), meta: META });
  }
  if (floorMatch && floorMatch[1] === PNU && ["B1", "1"].includes(floorMatch[2])) {
    return send(res, 200, { data: floorData(floorMatch[2]), meta: META });
  }
  if (floorMatch && floorMatch[1] === PNU && floorMatch[2] === "4") {
    return send(res, 200, { data: floorData("4", history.slice(0, 2)), meta: META });
  }
  if (
    floorMatch &&
    floorMatch[1] === TALL_PNU &&
    tallFloors.some((f) => f.floor === floorMatch[2])
  ) {
    const data = { ...floorData(floorMatch[2], history.slice(0, 3)), pnu: TALL_PNU };
    return send(res, 200, { data, meta: META });
  }
  if (floorMatch && floorMatch[1] === PNU && floorMatch[2] === "2") {
    return send(res, 200, { data: floorData("2", bigHistory), meta: META });
  }
  if (floorMatch && floorMatch[1] === EXAMPLE_PNU && floorMatch[2] === "1") {
    return send(res, 200, { data: { ...floorData("1"), pnu: EXAMPLE_PNU }, meta: META });
  }
  if (path === `/api/v1/places/${PNU}`) return send(res, 200, { data: place, meta: META });
  if (path === `/api/v1/places/${TALL_PNU}`) {
    return send(res, 200, { data: tallPlace, meta: META });
  }
  if (path === `/api/v1/places/${MIXED_PNU}`) {
    return send(res, 200, { data: mixedPlace, meta: META });
  }
  return send(res, 404, {
    error: {
      code: "NO_HISTORY",
      message: "이 필지에는 인허가 기록이 없어요.",
      details: {},
    },
    meta: { request_id: META.request_id },
  });
}).listen(PORT, () => console.log(`mock api :${PORT}`));
