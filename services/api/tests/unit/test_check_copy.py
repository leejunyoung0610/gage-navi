"""금지 표현 검사 `scripts/check_copy.py` (T-037, docs/40 §6 "검사 범위").

무엇을 화면 문자열로 보는지(주석·import 경로·CSS 속성 제외, 템플릿 글자 부분·JSX 텍스트
포함), "100%"를 숫자 형식 코드에서 잘못 잡지 않고 글자 그대로 쓴 문구에서는 잡는지, 보류
모듈 말을 서비스 이름·설명 문구·manifest·홈 제목에만 적용하는지 본다. 문구는 모두 가상
예시다. 마지막 시험들은 실제 저장소를 검사한다.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "scripts" / "check_copy.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_copy", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass가 모듈을 찾는다
    spec.loader.exec_module(module)
    return module


cc = _load()
DOC = (ROOT / "docs" / "40-frontend.md").read_text(encoding="utf-8")
BANNED = cc.list_from_doc(DOC, "금지 표현")
HELD = cc.list_from_doc(DOC, "보류 모듈 말")


def shown(source: str, *, jsx: bool = True) -> list[str]:
    """검사하는 글자(빼는 것 제외)."""
    return [t.text for t in cc.extract_source(source, jsx=jsx) if not t.skip]


def banned_in(source: str, *, jsx: bool = True) -> list[str]:
    return [w for text in shown(source, jsx=jsx) for w in cc.find_words(text, BANNED)]


# --- docs/40 §6 목록 ------------------------------------------------------------------------------


def test_lists_are_read_from_docs_40() -> None:
    # 목록을 이 파일에 베끼지 않는다 — 문서 줄을 제대로 읽었는지만 본다
    assert "망한 자리" in BANNED and "100%" in BANNED and "누구나" in BANNED
    assert {"정책자금", "폐업", "공고"} <= set(HELD)
    assert not set(BANNED) & set(HELD)


def test_list_line_format_matches_site_name_test() -> None:
    doc = "- **금지 표현**: 가, 나 다\n  - **보류 모듈 말**(2026-12-04 결정): 라,  마 ,\n"
    assert cc.list_from_doc(doc, "금지 표현") == ["가", "나 다"]
    assert cc.list_from_doc(doc, "보류 모듈 말") == ["라", "마"]


def test_missing_list_line_fails_closed() -> None:
    with pytest.raises(cc.CheckError):
        cc.list_from_doc("- **다른 목록**: 가", "금지 표현")


# --- 화면 문자열로 보는 것 ------------------------------------------------------------------------


def test_jsx_text_is_checked_with_whitespace_collapsed() -> None:
    source = """
export function A() {
  return (
    <p className="mt-2">
      이 자리는 망한
      자리예요
    </p>
  );
}
"""
    assert banned_in(source) == ["망한 자리"]


def test_string_and_template_parts_are_checked() -> None:
    source = 'const a = "대박 자리";\nconst b = `${n}곳 중 무조건 ${m}곳`;\n'
    assert banned_in(source, jsx=False) == ["대박", "무조건"]


def test_strings_inside_template_and_jsx_expressions_are_checked() -> None:
    source = 'const a = `${ok ? "누구나" : ""}`;\nconst B = () => <p>{x && "흉지"}</p>;\n'
    assert banned_in(source) == ["누구나", "흉지"]


def test_text_attributes_are_checked() -> None:
    source = '<button aria-label="승인 보장" title={"대출 확정"} />'
    assert banned_in("const x = " + source) == ["승인 보장", "대출 확정"]


def test_html_entities_in_jsx_are_decoded() -> None:
    found = banned_in("const x = <p>무조건&nbsp;해요 &amp; 저주</p>;")
    assert sorted(found) == sorted(["무조건", "저주"])


def test_line_numbers_point_at_the_literal() -> None:
    texts = cc.extract_source('// 첫 줄\nconst a = 1;\nconst b = "대박";\n', jsx=False)
    assert [(t.line, t.text) for t in texts] == [(3, "대박")]


# --- 빼는 것 --------------------------------------------------------------------------------------


def test_comments_are_not_checked() -> None:
    source = """
// 망한 자리 같은 말은 쓰지 않는다
/* 대박, 무조건 */
/** 누구나 */
export const A = () => (
  <div>
    {/* 흉지 */}
    <span>안전한 문구</span>
  </div>
);
"""
    assert banned_in(source) == []
    assert shown(source) == ["안전한 문구"]


def test_import_paths_and_identifiers_are_not_strings() -> None:
    source = """
import "./무조건.css";
import 대박 from "./대박";
export { 저주 } from "./저주";
const 누구나 = await import("./누구나");
const 흉지 = require("./흉지");
"""
    assert banned_in(source, jsx=False) == []


def test_css_and_svg_attribute_values_are_not_checked() -> None:
    source = """
const A = () => (
  <svg viewBox="0 0 10 10" width="100%">
    <stop offset="100%" />
    <span
      className="w-[100%]"
      style={{ clipPath: "polygon(0 0, 100% 50%, 0 100%)", width: `${w}%` }}
    />
  </svg>
);
"""
    assert banned_in(source) == []


def test_css_value_outside_style_attributes_is_checked() -> None:
    # className·style 밖 변수에 담은 CSS 값은 문자열로 본다 (docs/40 §6 "검사 범위")
    assert banned_in('const arrow = "polygon(0 0, 100% 50%, 0 100%)";', jsx=False) == ["100%"]


# --- "100%" ---------------------------------------------------------------------------------------


def test_number_formatting_code_is_not_a_100_percent_literal() -> None:
    # lib/format.ts처럼 실행 때 값을 끼워 "%"를 붙이는 코드
    source = """
export function formatRate(rate: string): string {
  return `${permilleText(toPermille(rate))}%`;
}
export function formatRateRange(ci: [string, string]): string {
  return `${permilleText(toPermille(ci[0]))}~${permilleText(toPermille(ci[1]))}%`;
}
const pct = 100;
const label = `${pct}%`;
const rest = total % 100;
const ratio = (part * 100) / whole;
const shown = `(95% 신뢰구간 ${formatRateRange(ci)})`;
"""
    assert banned_in(source, jsx=False) == []


@pytest.mark.parametrize(
    "source",
    [
        'const label = "100% 승인돼요";',
        "const label = `${n}건 모두 100%예요`;",
        "const A = () => <span>100%</span>;",
        'const A = () => <Badge label="100%" />;',
    ],
)
def test_100_percent_literal_in_copy_is_caught(source: str) -> None:
    assert banned_in(source) == ["100%"]


# --- 어휘 분석이 헷갈리기 쉬운 곳 -----------------------------------------------------------------


def test_regex_comparison_and_generics_do_not_derail_the_lexer() -> None:
    source = """
const re = /^['"]+\\/$/g;
const half = a / 2 / b;
const f = <T,>(x: T) => x;
function g<T extends object>(x: T): Array<T> { return [x]; }
if (a < b && c > d) { void 0; }
const s = useState<string | null>(null);
const msg = "무조건";
"""
    assert banned_in(source) == ["무조건"]


def test_unterminated_string_is_an_error_not_a_pass() -> None:
    with pytest.raises(cc.CheckError):
        cc.extract_source('const a = "닫히지 않음;\n', jsx=False)


def test_python_templates_skip_docstrings() -> None:
    source = '''"""설명 템플릿 — 대박 같은 말은 쓰지 않는다"""

TEMPLATES = {
    "rule.met": "무조건 받을 수 있어요",  # 누구나 (주석)
    "rule.unknown": f"{name} 확인이 필요해요",
}
'''
    texts = [t.text for t in cc.extract_python(source)]
    assert "무조건 받을 수 있어요" in texts
    assert not any("대박" in t or "누구나" in t for t in texts)


# --- 실제 파일 배치로 검사 (가상 예시 저장소) -----------------------------------------------------


SHARE = """
export const SITE_NAME = "가상가게";
export const SITE_TAGLINE = "{tagline}";
export const HOME_TITLE = `${{SITE_NAME}}: ${{SITE_TAGLINE}}`;
"""
MANIFEST = """
import type {{ MetadataRoute }} from "next";
import {{ SITE_NAME, SITE_TAGLINE }} from "@/lib/share";
export default function manifest(): MetadataRoute.Manifest {{
  return {{
    name: SITE_NAME,
    short_name: SITE_NAME,
    // 주석의 정책자금은 보지 않는다
    description: `${{SITE_TAGLINE}}. {description}`,
    icons: [{{ src: "/icons/a.png", sizes: "192x192" }}],
  }};
}}
"""


def make_repo(
    root: Path,
    *,
    tagline: str = "가상 예시 설명 문구",
    description: str = "가상 예시: 그 층의 가게 이력을 보여 드려요.",
    files: dict[str, str] | None = None,
) -> Path:
    (root / "docs").mkdir()
    (root / "docs" / "40-frontend.md").write_text(DOC, encoding="utf-8")
    web = root / "apps" / "web"
    for rel, text in {
        "lib/share.ts": SHARE.format(tagline=tagline),
        "app/manifest.ts": MANIFEST.format(description=description),
        "components/.keep.ts": "",
        **(files or {}),
    }.items():
        path = web / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def test_clean_repo_passes(tmp_path: Path) -> None:
    report = cc.check(make_repo(tmp_path))
    assert report.ok, (report.hits, report.errors)
    assert report.notes  # 설명 템플릿 파일 없음 — 참고로만


def test_held_words_apply_only_to_name_tagline_manifest_and_home_title(tmp_path: Path) -> None:
    body = "export const A = () => <p>3년 내 폐업률 · 폐업 처리 몰린 날 · 신청</p>;\n"
    report = cc.check(make_repo(tmp_path, files={"components/Rate.tsx": body}))
    assert report.ok, report.hits  # 화면 본문의 통계 용어는 대상이 아니다 (2026-12-04 사용자 결정)


def test_held_word_in_tagline_is_caught_in_tagline_and_home_title(tmp_path: Path) -> None:
    report = cc.check(make_repo(tmp_path, tagline="가상 예시 폐업 도우미"))
    labels = sorted(h.path for h in report.hits)
    assert labels == [
        "apps/web/app/manifest.ts (manifest description)",
        "apps/web/lib/share.ts (HOME_TITLE)",
        "apps/web/lib/share.ts (SITE_TAGLINE)",
    ]
    assert {h.rule for h in report.hits} == {"보류 모듈 말"}


def test_held_word_in_manifest_description_is_caught(tmp_path: Path) -> None:
    report = cc.check(make_repo(tmp_path, description="가상 예시: 정책자금도 찾아 드려요."))
    assert {h.path for h in report.hits} == {"apps/web/app/manifest.ts (manifest description)"}
    assert {h.word for h in report.hits} == {"정책자금", "자금"}  # "자금"도 목록에 있다


def test_missing_held_target_fails_closed(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    share = root / "apps/web/lib/share.ts"
    share.write_text(share.read_text(encoding="utf-8").replace("HOME_TITLE", "HOME_HEAD"))
    report = cc.check(root)
    assert not report.ok
    assert any("HOME_TITLE" in e for e in report.errors)


def test_unresolvable_held_target_fails_closed(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    share = root / "apps/web/lib/share.ts"
    text = share.read_text(encoding="utf-8")
    share.write_text(text.replace('"가상가게"', "pickName()"), encoding="utf-8")
    assert not cc.check(root).ok


def test_banned_word_hit_reports_file_and_line(tmp_path: Path) -> None:
    files = {
        "components/Hero.tsx": "export const Hero = () => (\n  <h1>대박 자리</h1>\n);\n",
        "components/Hero.test.tsx": 'it("x", () => expect("대박").toBeTruthy());\n',  # 시험 파일
        "lib/api/types.ts": 'export type X = "무조건";\n',  # 생성 파일
        "scripts/make-og.mjs": 'const TEXT = { home: "누구나 아는 자리" };\n',  # 공유 이미지 글자
    }
    report = cc.check(make_repo(tmp_path, files=files))
    assert [h.format() for h in report.hits] == [
        'apps/web/components/Hero.tsx:2: 금지 표현 "대박" — "대박 자리"',
        'apps/web/scripts/make-og.mjs:1: 금지 표현 "누구나" — "누구나 아는 자리"',
    ]
    assert cc.main(["--root", str(tmp_path)]) == 1


def test_lexer_error_is_reported_per_file(tmp_path: Path) -> None:
    report = cc.check(make_repo(tmp_path, files={"lib/broken.ts": 'const a = "닫히지 않음;\n'}))
    assert [e.split(":")[0] for e in report.errors] == ["apps/web/lib/broken.ts"]


def test_python_template_file_is_checked_when_present(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    template = root / "services/api/app/rules/engine/explain_ko.py"
    template.parent.mkdir(parents=True)
    template.write_text('TEMPLATES = {"k": "승인 보장해요"}  # 가상 예시\n', encoding="utf-8")
    report = cc.check(root)
    assert [(h.path, h.word) for h in report.hits] == [
        ("services/api/app/rules/engine/explain_ko.py", "승인 보장")
    ]
    assert report.notes == []


# --- 실제 저장소 ----------------------------------------------------------------------------------


def test_real_repository_has_no_banned_copy() -> None:
    report = cc.check(ROOT)
    assert report.errors == []
    assert [h.format() for h in report.hits] == []
    assert report.files > 50 and report.texts > 1000  # 대상 파일을 실제로 읽었다


def test_real_held_targets_resolve_to_runtime_values() -> None:
    values = {label: value for label, _, value in cc.held_target_values(ROOT / "apps" / "web")}
    # site-name.test.tsx가 실행 값으로 확인하는 관계와 같다
    assert values["HOME_TITLE"] == f"{values['SITE_NAME']}: {values['SITE_TAGLINE']}"
    assert values["manifest name"] == values["manifest short_name"] == values["SITE_NAME"]
    assert values["manifest description"].startswith(f"{values['SITE_TAGLINE']}.")
