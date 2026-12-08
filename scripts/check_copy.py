#!/usr/bin/env python3
"""금지 표현 검사 (docs/40 §6 "검사 범위", docs/50 §7 Gate 1·§8 `web-check`, T-037).

    python scripts/check_copy.py      # 걸리거나 분석이 막히면 종료 코드 1
    make check-copy                   # make check·CI web-check에 들어 있다

목록은 docs/40 §6의 두 줄(`- **금지 표현**: …`, `- **보류 모듈 말**(…): …`)을
그대로 읽는다. 이 파일에 목록을 베끼지 않는다(`site-name.test.tsx`와 같은 방법).
줄을 못 읽으면 실패한다.

**사용자에게 보이는 문자열** (docs/40 §6 "검사 범위"와 같다 — 바꾸면 문서를 먼저 고친다)

- 대상 파일: `apps/web`의 `app/`·`components/`·`lib/` 아래 `.ts`·`.tsx`(manifest
  `app/manifest.ts` 포함), 공유 미리보기 이미지 글자 `apps/web/scripts/make-og.mjs`
  (docs/40 §12), 설명 템플릿 `services/api/app/rules/engine/explain_ko.py`
  (docs/20 §9 — 파일이 생기면. 지금은 없다)
- 보는 것: JSX 텍스트, 문자열 리터럴, 템플릿 리터럴의 글자 부분(`${…}` 밖),
  JSX 속성 값. 공백·줄바꿈은 한 칸으로 줄여 본다(화면에 그렇게 보인다).
  Python 템플릿은 docstring을 뺀 문자열 상수
- 빼는 것: 주석, 시험 파일(`*.test.*`·`*.spec.*`), 생성 파일 `lib/api/types.ts`,
  import·export 경로, 코드 이름(변수·함수·속성 이름은 문자열이 아니다),
  CSS·SVG 도형 값을 받는 JSX 속성(`NON_TEXT_ATTRS` — `style={{ clipPath:
  "polygon(0 0, 100% 50%, 0 100%)" }}` 같은 값). 그 밖의 변수에 담은 CSS 값은 검사한다
- 실행 때 끼우는 값(`${rate}%`의 `rate`)은 보지 않는다. 숫자·비율 문구는
  `lib/format.ts`가 만든다 — "100%"는 글자 그대로 쓴 경우만 걸린다

**보류 모듈 말**은 `SITE_NAME`·`SITE_TAGLINE`·`HOME_TITLE`(`lib/share.ts`)과
manifest `name`·`short_name`·`description`(`app/manifest.ts`)에만 적용한다
(2026-12-04 사용자 결정 — 넓혀 읽지 않는다. 화면 본문의 "3년 내 폐업률" 같은 통계
용어는 대상이 아니다). 상수·템플릿 리터럴을 이어 붙여 실제 글자를 만든 뒤 본다.
값을 찾지 못하거나 이어 붙이지 못하면(이름을 바꾸는 등) 실패한다.

TS·TSX·JS는 표준 라이브러리만으로 읽는 작은 어휘 분석기로 본다(타입 검사기가
아니다). 분석이 막히면(닫히지 않은 문자열 등) 그 파일을 오류로 보고한다 —
조용히 건너뛰지 않는다.
"""

from __future__ import annotations

import argparse
import ast
import html
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = Path("docs/40-frontend.md")
WEB = Path("apps/web")
WEB_DIRS = ("app", "components", "lib")
# apps/web 기준. 공유 미리보기 이미지 글자 (docs/40 §12)
WEB_EXTRA_FILES = (Path("scripts/make-og.mjs"),)
WEB_EXCLUDED = (Path("lib/api/types.ts"),)  # openapi-typescript 생성물 — 화면 문구가 아니다
PY_TEMPLATES = (Path("services/api/app/rules/engine/explain_ko.py"),)  # docs/20 §9 설명 템플릿
SOURCE_SUFFIXES = {".ts", ".tsx", ".mjs", ".js", ".jsx"}
JSX_SUFFIXES = {".tsx", ".jsx"}
TEST_NAME = re.compile(r"\.(test|spec)\.[^.]+$")

# CSS·SVG 도형 값을 받는 JSX 속성. "100%" 같은 CSS 값이 정상으로 들어간다 (docs/40 §6)
NON_TEXT_ATTRS = frozenset(
    "className style offset width height x y x1 x2 y1 y2 cx cy r rx ry d points viewBox "
    "transform".split()
)

# 보류 모듈 말 적용 대상 (docs/40 §6 적용 범위): (표시 이름, apps/web 기준 파일, 찾는 방법, 이름)
HELD_TARGETS = (
    ("SITE_NAME", Path("lib/share.ts"), "const", "SITE_NAME"),
    ("SITE_TAGLINE", Path("lib/share.ts"), "const", "SITE_TAGLINE"),
    ("HOME_TITLE", Path("lib/share.ts"), "const", "HOME_TITLE"),
    ("manifest name", Path("app/manifest.ts"), "property", "name"),
    ("manifest short_name", Path("app/manifest.ts"), "property", "short_name"),
    ("manifest description", Path("app/manifest.ts"), "property", "description"),
)


class CheckError(Exception):
    """검사를 끝낼 수 없다(목록 줄·대상 값을 못 찾음, 분석 막힘). 실패로 보고한다."""


# --- docs/40 §6 목록 -----------------------------------------------------------------------------


def list_from_doc(doc: str, label: str) -> list[str]:
    """`- **{label}**(…)?: a, b, …` 줄의 항목. site-name.test.tsx의 `listFromDocs`와 같은 규칙."""
    pattern = rf"^\s*- \*\*{re.escape(label)}\*\*(?:\([^)]*\))?: (.+)$"
    match = re.search(pattern, doc, re.MULTILINE)
    items = [item.strip() for item in match.group(1).split(",")] if match else []
    items = [item for item in items if item]
    if not items:
        raise CheckError(f"{DOC}에서 '{label}' 목록 줄을 찾지 못했어요")
    return items


# --- TS·TSX·JS 어휘 분석 -------------------------------------------------------------------------


@dataclass
class Tok:
    kind: str  # ident | punct | num | str | tpl | jsxtext | regex
    value: str  # str·jsxtext: 글자(이스케이프를 푼 값), tpl: "", 나머지: 원문
    line: int
    depth: int  # 템플릿 `${}`·JSX `{}` 안으로 들어간 깊이 (0 = 바깥 코드)
    skip: str | None = None  # 화면 문자열이 아닌 이유 (module, attr:className …)
    parts: list[str | list[Tok]] = field(default_factory=list)  # tpl: 글자 부분과 `${}` 안 토큰


class _NotJsx(Exception):
    """`<`가 JSX가 아니었다(비교·제네릭). 되돌아가 기호로 읽는다."""


PUNCTUATORS = sorted(
    [
        "...", "===", "!==", "**=", "<<=", ">>=", ">>>", "=>", "==", "!=", "<=", ">=", "&&", "||",
        "??", "?.", "++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "**", "<<", ">>",
    ],
    key=len,
    reverse=True,
)  # fmt: skip
# 이 낱말 뒤의 `/`·`<`는 정규식·JSX의 시작이다 (나눗셈·비교가 아니다)
EXPR_KEYWORDS = frozenset(
    {"return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "throw", "case", "do",
     "else", "yield", "await", "default"}
)  # fmt: skip
NOT_EXPR_PUNCT = frozenset({")", "]", "++", "--"})
JSX_NAME = re.compile(r"[A-Za-z_$][\w$:.\-]*")
NUMBER = re.compile(r"[0-9a-zA-Z_.]+")
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _is_ident_start(c: str) -> bool:
    return c.isalpha() or c in "_$" or ord(c) > 0x7F


def _is_ident_char(c: str) -> bool:
    return c.isalnum() or c in "_$" or ord(c) > 0x7F


def _unescape(raw: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if c != "\\" or i + 1 >= len(raw):
            out.append(c)
            i += 1
            continue
        n = raw[i + 1]
        if n in ESCAPES:
            out.append(ESCAPES[n])
            i += 2
        elif n == "x" and re.fullmatch(r"[0-9a-fA-F]{2}", raw[i + 2 : i + 4]):
            out.append(chr(int(raw[i + 2 : i + 4], 16)))
            i += 4
        elif n == "u" and raw[i + 2 : i + 3] == "{":
            end = raw.index("}", i)
            out.append(chr(int(raw[i + 3 : end], 16)))
            i = end + 1
        elif n == "u" and re.fullmatch(r"[0-9a-fA-F]{4}", raw[i + 2 : i + 6]):
            out.append(chr(int(raw[i + 2 : i + 6], 16)))
            i += 6
        elif n in "\r\n":  # 줄 잇기
            i += 2
        else:
            out.append(n)
            i += 2
    return "".join(out)


class Lexer:
    """문자열·템플릿·JSX 텍스트·주석·정규식을 가르는 어휘 분석기. 결과는 `tokens`(나온 순서)."""

    def __init__(self, src: str, *, jsx: bool) -> None:
        self.src = src
        self.jsx = jsx
        self.tokens: list[Tok] = []
        self._line_starts = [0] + [m.end() for m in re.finditer(r"\n", src)]

    def run(self) -> list[Tok]:
        self._code(0, None, 0, None)
        return self.tokens

    def _line(self, i: int) -> int:
        lo, hi = 0, len(self._line_starts)
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if self._line_starts[mid] <= i:
                lo = mid
            else:
                hi = mid
        return lo + 1

    def _fail(self, i: int, what: str) -> CheckError:
        return CheckError(f"{self._line(i)}번째 줄: {what}")

    def _add(self, kind: str, value: str, i: int, depth: int, skip: str | None) -> Tok:
        tok = Tok(kind, value, self._line(i), depth, skip)
        self.tokens.append(tok)
        return tok

    def _skip_comment(self, i: int) -> int | None:
        """주석이면 끝 다음 위치, 아니면 None."""
        src = self.src
        if src.startswith("//", i):
            end = src.find("\n", i)
            return len(src) if end < 0 else end
        if src.startswith("/*", i):
            end = src.find("*/", i + 2)
            if end < 0:
                raise self._fail(i, "닫히지 않은 주석")
            return end + 2
        return None

    def _code(self, i: int, end: str | None, depth: int, skip: str | None) -> int:
        """코드를 읽는다. `end`가 `}`이면 짝이 맞는 `}` 다음 위치를 돌려준다."""
        src = self.src
        braces = 0
        prev: Tok | None = None
        prev2: Tok | None = None

        def expr_start() -> bool:
            if prev is None:
                return True
            if prev.kind == "punct":
                return prev.value not in NOT_EXPR_PUNCT
            if prev.kind == "ident":
                return prev.value in EXPR_KEYWORDS
            return False

        while i < len(src):
            c = src[i]
            if c.isspace():
                i += 1
                continue
            after_comment = self._skip_comment(i)
            if after_comment is not None:
                i = after_comment
                continue
            start = len(self.tokens)
            new: Tok  # 이번 걸음의 토큰 — 다음 `/`·`<` 판단의 "앞 토큰"
            if c in "'\"":
                tok_skip = skip
                if prev is not None and prev.kind == "ident" and prev.value in ("from", "import"):
                    tok_skip = "module"
                elif (
                    prev is not None
                    and prev.value == "("
                    and prev2 is not None
                    and prev2.kind == "ident"
                    and prev2.value in ("import", "require")
                ):
                    tok_skip = "module"
                i, new = self._string(i, depth, tok_skip)
            elif c == "`":
                i, new = self._template(i, depth, skip)
            elif c == "/" and expr_start():
                i, new = self._regex(i, depth)
            elif c == "<" and self.jsx and expr_start() and self._jsx_may_start(i):
                try:
                    i = self._jsx_element(i, depth, skip)
                    new = Tok("jsx", "", self._line(i), depth)  # JSX 요소 뒤는 값 뒤와 같다
                except _NotJsx:
                    del self.tokens[start:]
                    new = self._add("punct", "<", i, depth, None)
                    i += 1
            elif c.isdigit() or (c == "." and src[i + 1 : i + 2].isdigit()):
                m = NUMBER.match(src, i)
                assert m
                new = self._add("num", m.group(), i, depth, None)
                i = m.end()
            elif _is_ident_start(c):
                j = i + 1
                while j < len(src) and _is_ident_char(src[j]):
                    j += 1
                new = self._add("ident", src[i:j], i, depth, None)
                i = j
            else:
                p = next((p for p in PUNCTUATORS if src.startswith(p, i)), c)
                if p == "{":
                    braces += 1
                elif p == "}":
                    if end == "}" and braces == 0:
                        return i + 1
                    braces -= 1
                new = self._add("punct", p, i, depth, None)
                i += len(p)
            prev2, prev = prev, new
        if end is not None:
            raise self._fail(i, f"닫히지 않은 '{{' (깊이 {depth})")
        return i

    def _string(self, i: int, depth: int, skip: str | None) -> tuple[int, Tok]:
        src, quote = self.src, self.src[i]
        j = i + 1
        while j < len(src):
            c = src[j]
            if c == "\\":
                j += 2
                continue
            if c == quote:
                return j + 1, self._add("str", _unescape(src[i + 1 : j]), i, depth, skip)
            if c == "\n":
                break
            j += 1
        raise self._fail(i, "닫히지 않은 문자열")

    def _template(self, i: int, depth: int, skip: str | None) -> tuple[int, Tok]:
        src = self.src
        tok = self._add("tpl", "", i, depth, skip)
        j = i + 1
        chunk_start = j
        while j < len(src):
            c = src[j]
            if c == "\\":
                j += 2
                continue
            if c == "`":
                tok.parts.append(_unescape(src[chunk_start:j]))
                return j + 1, tok
            if src.startswith("${", j):
                tok.parts.append(_unescape(src[chunk_start:j]))
                first = len(self.tokens)
                j = self._code(j + 2, "}", depth + 1, skip)
                tok.parts.append(self.tokens[first:])
                chunk_start = j
                continue
            j += 1
        raise self._fail(i, "닫히지 않은 템플릿 리터럴")

    def _regex(self, i: int, depth: int) -> tuple[int, Tok]:
        src = self.src
        j = i + 1
        in_class = False
        while j < len(src):
            c = src[j]
            if c == "\\":
                j += 2
                continue
            if c == "\n":
                break
            if c == "[":
                in_class = True
            elif c == "]":
                in_class = False
            elif c == "/" and not in_class:
                j += 1
                while j < len(src) and _is_ident_char(src[j]):
                    j += 1
                return j, self._add("regex", src[i:j], i, depth, None)
            j += 1
        raise self._fail(i, "닫히지 않은 정규식")

    def _jsx_may_start(self, i: int) -> bool:
        nxt = self.src[i + 1 : i + 2]
        return nxt == ">" or (nxt != "" and _is_ident_start(nxt))

    def _ws(self, i: int) -> int:
        src = self.src
        while i < len(src):
            if src[i].isspace():
                i += 1
                continue
            after = self._skip_comment(i)
            if after is None:
                return i
            i = after
        return i

    def _jsx_element(self, i: int, depth: int, skip: str | None) -> int:
        """`<`에서 시작하는 JSX 요소 하나. JSX가 아니면 `_NotJsx`."""
        src = self.src
        i = self._ws(i + 1)
        name = ""
        if src[i : i + 1] != ">":
            m = JSX_NAME.match(src, i)
            if not m:
                raise _NotJsx
            name = m.group()
            i = self._ws(m.end())
            if src[i : i + 1] == "," or src.startswith("extends", i):
                raise _NotJsx  # 제네릭 `<T,>`·`<T extends …>`
        # 속성
        while True:
            i = self._ws(i)
            if i >= len(src):
                raise _NotJsx
            if src.startswith("/>", i):
                return i + 2
            if src[i] == ">":
                i += 1
                break
            if src[i] == "{":  # {...spread}
                i = self._code(i + 1, "}", depth + 1, skip)
                continue
            m = JSX_NAME.match(src, i)
            if not m:
                raise _NotJsx
            attr = m.group()
            attr_skip = f"attr:{attr}" if attr in NON_TEXT_ATTRS else skip
            i = self._ws(m.end())
            if src[i : i + 1] != "=":
                continue  # 값 없는 속성
            i = self._ws(i + 1)
            c = src[i : i + 1]
            if c in ("'", '"'):
                end = src.find(c, i + 1)
                if end < 0:
                    raise _NotJsx
                self._add("str", html.unescape(src[i + 1 : end]), i, depth, attr_skip)
                i = end + 1
            elif c == "{":
                i = self._code(i + 1, "}", depth + 1, attr_skip)
            elif c == "<":
                i = self._jsx_element(i, depth, attr_skip)
            else:
                raise _NotJsx
        # 자식
        while i < len(src):
            c = src[i]
            if c == "{":
                i = self._code(i + 1, "}", depth + 1, skip)
            elif c == "<":
                j = self._ws(i + 1)
                if src[j : j + 1] == "/":
                    j = self._ws(j + 1)
                    m = JSX_NAME.match(src, j)
                    closing = m.group() if m else ""
                    j = self._ws(m.end() if m else j)
                    if closing != name or src[j : j + 1] != ">":
                        raise _NotJsx
                    return j + 1
                i = self._jsx_element(i, depth, skip)
            else:
                j = i
                while j < len(src) and src[j] not in "<{":
                    j += 1
                text = src[i:j]
                if text.strip():
                    self._add("jsxtext", html.unescape(text), i, depth, skip)
                i = j
        raise _NotJsx


def lex(source: str, *, jsx: bool) -> list[Tok]:
    return Lexer(source, jsx=jsx).run()


# --- 화면 문자열 모으기 ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Text:
    line: int
    text: str  # 공백을 한 칸으로 줄인 글자
    skip: str | None = None


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def texts_from_tokens(tokens: list[Tok]) -> list[Text]:
    out: list[Text] = []
    for tok in tokens:
        if tok.kind in ("str", "jsxtext"):
            out.append(Text(tok.line, _normalize(tok.value), tok.skip))
        elif tok.kind == "tpl":
            for part in tok.parts:
                if isinstance(part, str):
                    out.append(Text(tok.line, _normalize(part), tok.skip))
    return [t for t in out if t.text]


def extract_source(source: str, *, jsx: bool) -> list[Text]:
    """TS·TSX·JS 파일의 문자열 (빼는 것은 `skip`에 이유가 있다)."""
    return texts_from_tokens(lex(source, jsx=jsx))


def extract_python(source: str) -> list[Text]:
    """Python 템플릿 파일의 문자열 상수 (docstring·주석 제외, f-string의 글자 부분 포함)."""
    tree = ast.parse(source)
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    out: list[Text] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings and _normalize(node.value):
                out.append(Text(node.lineno, _normalize(node.value)))
    return out


# --- 보류 모듈 말 대상 값 -------------------------------------------------------------------------


def _top(tokens: list[Tok]) -> list[Tok]:
    return [t for t in tokens if t.depth == 0]


def _until(tokens: list[Tok], k: int, stops: set[str]) -> list[Tok]:
    """`k`부터 괄호 밖의 `stops` 기호 앞까지."""
    level = 0
    out: list[Tok] = []
    for tok in tokens[k:]:
        if tok.kind == "punct":
            if tok.value in "([{":
                level += 1
            elif tok.value in ")]}":
                if level == 0 and tok.value in stops:
                    break
                level -= 1
            elif level == 0 and tok.value in stops:
                break
        out.append(tok)
    return out


def _const_expr(tokens: list[Tok], name: str) -> list[Tok] | None:
    top = _top(tokens)
    for k in range(len(top) - 2):
        if top[k].value in ("const", "let") and top[k + 1].value == name:
            j = k + 2
            while j < len(top) and top[j].value != "=":  # 타입 표기 `: string` 건너뜀
                j += 1
            return _until(top, j + 1, {";"})
    return None


def _property_expr(tokens: list[Tok], name: str) -> list[Tok] | None:
    top = _top(tokens)
    for k in range(1, len(top) - 1):
        if (
            top[k].kind == "ident"
            and top[k].value == name
            and top[k + 1].value == ":"
            and top[k - 1].value in ("{", ",")
        ):
            return _until(top, k + 2, {",", "}"})
    return None


def _imports(tokens: list[Tok]) -> dict[str, tuple[str, str]]:
    """`import { A, B as C } from "m"` → {"A": ("m", "A"), "C": ("m", "B")}."""
    top = _top(tokens)
    out: dict[str, tuple[str, str]] = {}
    for k, tok in enumerate(top):
        if tok.value != "import" or k + 1 >= len(top) or top[k + 1].value != "{":
            continue
        names = _until(top, k + 2, {"}"})
        after = k + 2 + len(names)
        if after + 2 >= len(top) or top[after + 1].value != "from":
            continue
        module = top[after + 2].value
        idents = [t.value for t in names if t.kind == "ident" and t.value != "type"]
        i = 0
        while i < len(idents):
            if i + 2 < len(idents) and idents[i + 1] == "as":
                out[idents[i + 2]] = (module, idents[i])
                i += 3
            else:
                out[idents[i]] = (module, idents[i])
                i += 1
    return out


class Resolver:
    """apps/web 파일의 상수·템플릿을 이어 붙여 글자를 만든다. 못 만들면 `CheckError`."""

    def __init__(self, web: Path) -> None:
        self.web = web
        self._tokens: dict[Path, list[Tok]] = {}

    def tokens(self, rel: Path) -> list[Tok]:
        if rel not in self._tokens:
            path = self.web / rel
            if not path.is_file():
                raise CheckError(f"{WEB / rel}이 없어요")
            self._tokens[rel] = lex(
                path.read_text(encoding="utf-8"), jsx=rel.suffix in JSX_SUFFIXES
            )
        return self._tokens[rel]

    def _module_file(self, module: str) -> Path:
        if not module.startswith("@/"):
            raise CheckError(f"'{module}'에서 가져온 값은 이어 붙일 수 없어요")
        for suffix in (".ts", ".tsx"):
            rel = Path(module[2:] + suffix)
            if (self.web / rel).is_file():
                return rel
        raise CheckError(f"'{module}' 파일이 없어요")

    def ident(self, rel: Path, name: str, seen: frozenset[tuple[Path, str]]) -> str:
        if (rel, name) in seen:
            raise CheckError(f"{WEB / rel}의 {name}이 자기 자신을 가리켜요")
        seen = seen | {(rel, name)}
        expr = _const_expr(self.tokens(rel), name)
        if expr is not None:
            return self.expr(rel, expr, seen, f"{name}")
        imported = _imports(self.tokens(rel)).get(name)
        if imported is None:
            raise CheckError(f"{WEB / rel}에서 {name}을 찾지 못했어요")
        module, exported = imported
        return self.ident(self._module_file(module), exported, seen)

    def expr(self, rel: Path, toks: list[Tok], seen: frozenset[tuple[Path, str]], what: str) -> str:
        """`"a"`, `` `a${B}` ``, `B`, `"a" + B`만 다룬다. 그 밖의 식은 실패."""
        toks = list(toks)
        if len(toks) >= 2 and toks[-2].value == "as" and toks[-1].value == "const":
            toks = toks[:-2]
        if not toks:
            raise CheckError(f"{WEB / rel}의 {what} 값이 비었어요")
        pieces: list[str] = []
        for n, tok in enumerate(toks):
            if n % 2 == 1:
                if tok.value != "+":
                    raise CheckError(f"{WEB / rel}의 {what}: 이어 붙일 수 없는 식")
                continue
            if tok.kind == "str":
                pieces.append(tok.value)
            elif tok.kind == "tpl":
                for part in tok.parts:
                    if isinstance(part, str):
                        pieces.append(part)
                    else:
                        inner = [t for t in part if t.depth == tok.depth + 1]
                        pieces.append(self.expr(rel, inner, seen, what))
            elif tok.kind == "ident":
                pieces.append(self.ident(rel, tok.value, seen))
            else:
                raise CheckError(f"{WEB / rel}의 {what}: 이어 붙일 수 없는 식")
        if len(toks) % 2 == 0:
            raise CheckError(f"{WEB / rel}의 {what}: 이어 붙일 수 없는 식")
        return "".join(pieces)

    def target(self, rel: Path, how: str, name: str) -> str:
        tokens = self.tokens(rel)
        expr = _const_expr(tokens, name) if how == "const" else _property_expr(tokens, name)
        if expr is None:
            raise CheckError(f"보류 모듈 말 검사 대상 {name}을 {WEB / rel}에서 찾지 못했어요")
        return self.expr(rel, expr, frozenset(), name)


def held_target_values(web: Path) -> list[tuple[str, Path, str]]:
    """(표시 이름, apps/web 기준 파일, 이어 붙인 글자)."""
    resolver = Resolver(web)
    return [(label, rel, resolver.target(rel, how, name)) for label, rel, how, name in HELD_TARGETS]


# --- 검사 ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    path: str  # 저장소 기준
    line: int
    word: str
    text: str
    rule: str  # 금지 표현 | 보류 모듈 말

    def format(self) -> str:
        snippet = self.text if len(self.text) <= 80 else self.text[:77] + "…"
        return f'{self.path}:{self.line}: {self.rule} "{self.word}" — "{snippet}"'


@dataclass
class Report:
    hits: list[Hit] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    files: int = 0
    texts: int = 0

    @property
    def ok(self) -> bool:
        return not self.hits and not self.errors


def find_words(text: str, words: list[str]) -> list[str]:
    normalized = _normalize(text)
    return [word for word in words if word in normalized]


def web_files(web: Path) -> list[Path]:
    """apps/web 기준 검사 대상 파일 (정렬)."""
    files: set[Path] = set()
    for top in WEB_DIRS:
        for path in (web / top).rglob("*"):
            rel = path.relative_to(web)
            if (
                path.is_file()
                and path.suffix in SOURCE_SUFFIXES
                and not TEST_NAME.search(path.name)
                and not path.name.endswith(".d.ts")
                and rel not in WEB_EXCLUDED
            ):
                files.add(rel)
    for extra in WEB_EXTRA_FILES:
        if (web / extra).is_file():
            files.add(extra)
    return sorted(files)


def check(root: Path = ROOT) -> Report:
    report = Report()
    try:
        doc = (root / DOC).read_text(encoding="utf-8")
        banned = list_from_doc(doc, "금지 표현")
        held = list_from_doc(doc, "보류 모듈 말")
    except (OSError, CheckError) as exc:
        report.errors.append(str(exc))
        return report

    web = root / WEB
    for rel in web_files(web):
        report.files += 1
        shown = (WEB / rel).as_posix()
        try:
            source = (web / rel).read_text(encoding="utf-8")
            texts = extract_source(source, jsx=rel.suffix in JSX_SUFFIXES)
        except CheckError as exc:
            report.errors.append(f"{shown}: 분석하지 못했어요 — {exc}")
            continue
        for text in texts:
            if text.skip:
                continue
            report.texts += 1
            for word in find_words(text.text, banned):
                report.hits.append(Hit(shown, text.line, word, text.text, "금지 표현"))

    for rel in PY_TEMPLATES:
        path = root / rel
        if not path.is_file():
            report.notes.append(f"{rel.as_posix()} 없음 — 설명 템플릿이 생기면 검사한다(T-047)")
            continue
        report.files += 1
        try:
            texts = extract_python(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            report.errors.append(f"{rel.as_posix()}: 분석하지 못했어요 — {exc}")
            continue
        for text in texts:
            report.texts += 1
            for word in find_words(text.text, banned):
                report.hits.append(Hit(rel.as_posix(), text.line, word, text.text, "금지 표현"))

    try:
        targets = held_target_values(web)
    except CheckError as exc:
        report.errors.append(str(exc))
        return report
    for label, rel, value in targets:
        for word in find_words(value, banned + held):
            rule = "금지 표현" if word in banned else "보류 모듈 말"
            report.hits.append(Hit(f"{(WEB / rel).as_posix()} ({label})", 0, word, value, rule))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="docs/40 §6 금지 표현 검사 (T-037)")
    parser.add_argument("--root", type=Path, default=ROOT, help="저장소 루트 (기본: 이 파일 위)")
    args = parser.parse_args(argv)
    report = check(args.root)
    for hit in report.hits:
        print(hit.format())
    for error in report.errors:
        print(f"오류: {error}")
    for note in report.notes:
        print(f"참고: {note}")
    print(
        f"check_copy: 파일 {report.files}개, 문자열 {report.texts}개, "
        f"걸린 곳 {len(report.hits)}건, 오류 {len(report.errors)}건"
    )
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
