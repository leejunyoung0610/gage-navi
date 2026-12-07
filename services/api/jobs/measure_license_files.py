"""인허가 원천 파일 형식 실측 (T-131, docs/03 D1.1).

    python -m jobs.measure_license_files --dir data/raw/2026-12-06
        [--out reports/license_files/2026-12-06.md] [--legal-dong PATH] [--food-dir DIR]

폴더의 CSV마다 등록표에서 종류를 찾아(파일 이름 `<분류>_<원천 이름>_<시도>.csv`) 그 형식으로
읽고, 형식·값 분포와 그 파일만으로 돌린 `normalize()`·DV 결과를 리포트로 쓴다. 등록표에 없는
종류의 파일은 식품 3종 형식으로 읽는다. DB를 쓰지 않는다(적재 전 실측 —
docs/runbooks/add-license-kind.md 2단계).

- `--legal-dong`: 법정동코드 파일(docs/03 D3). 주면 PNU 실패율(DV6)까지 잰다
- `--food-dir`: 식품 3종 파일 폴더. 주면 식품 3종만 정규화한 기록과 `--dir`의 등록표 종류를
  섞어 정규화한 기록을 비교한다(T-131 수용 기준 — 폐업 처리 급증일은 섞으면 달라질 수 있다)

등록표가 적은 컬럼이 파일에 없으면(형식이 바뀜) 리포트를 쓰지 않고 종료 코드 1.
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from app.address.legal_dong_file import read_file as read_legal_dong
from app.address.pnu import LegalDongIndex
from app.location.ingest.file_measure import (
    FileMeasure,
    MixResult,
    compare_mixing,
    kind_for_file,
    measure_file,
    render_report,
    unregistered_kind,
)
from app.location.ingest.kind_format import KindFormatError, read_kind_file
from app.location.kinds import FOOD3, registry

REPO_ROOT = Path(__file__).resolve().parents[3]


def _label(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _index(path: Path | None) -> LegalDongIndex | None:
    if path is None:
        return None
    dongs, _ = read_legal_dong(path)
    return LegalDongIndex.from_rows((d.code, d.full_name, d.abolished) for d in dongs)


def _mix(food_dir: Path, files: list[Path], index: LegalDongIndex | None) -> MixResult:
    current = registry()
    food_kinds = current.members(FOOD3)
    food: list[pd.DataFrame] = []
    others: list[pd.DataFrame] = []
    for path in sorted(food_dir.glob("*.csv")):
        kind = kind_for_file(path, current)
        if kind is not None and kind.code in food_kinds:
            food.append(read_kind_file(path, kind))
    for path in files:
        kind = kind_for_file(path, current)
        if kind is not None and kind.code not in food_kinds:
            others.append(read_kind_file(path, kind))
    if not food:
        raise KindFormatError(f"{food_dir}에 식품 3종 파일이 없어요")
    return compare_mixing(
        pd.concat(food, ignore_index=True),
        pd.concat(others, ignore_index=True) if others else food[0].iloc[0:0],
        index if index is not None else LegalDongIndex({}, {}),
        food_kinds,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.measure_license_files", description="인허가 원천 파일 형식 실측 (T-131)"
    )
    parser.add_argument(
        "--dir", type=Path, required=True, help="원천 파일 폴더 data/raw/<다운로드일>"
    )
    parser.add_argument(
        "--out", type=Path, help="리포트 경로 (기본 reports/license_files/<폴더 이름>.md)"
    )
    parser.add_argument("--legal-dong", type=Path, help="법정동코드 파일 (DV6까지 잰다)")
    parser.add_argument("--food-dir", type=Path, help="식품 3종 파일 폴더 (섞어 정규화 비교)")
    args = parser.parse_args(argv)

    files = sorted(args.dir.glob("*.csv"))
    if not files:
        print(f"{args.dir}에 CSV 파일이 없어요", file=sys.stderr)
        return 1
    current = registry()
    index = _index(args.legal_dong)
    measures: list[FileMeasure] = []
    try:
        for path in files:
            kind = kind_for_file(path, current)
            measures.append(
                measure_file(
                    path,
                    kind if kind is not None else unregistered_kind(path),
                    registered=kind is not None,
                    index=index,
                )
            )
        mix = None if args.food_dir is None else _mix(args.food_dir, files, index)
    except KindFormatError as exc:
        print(f"형식 확인 실패: {exc}", file=sys.stderr)
        return 1

    out = args.out or REPO_ROOT / "reports" / "license_files" / f"{args.dir.name}.md"
    report = render_report(
        measures,
        source_dir=_label(args.dir),
        legal_dong=None if args.legal_dong is None else _label(args.legal_dong),
        mix=mix,
        food_dir=None if args.food_dir is None else _label(args.food_dir),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    line = {
        "job": "measure_license_files",
        "files": [
            {
                "file": measure.file_name,
                "kind": measure.kind.code,
                "rows": measure.rows,
                "failed": list(measure.validation["failed"]),
            }
            for measure in measures
        ],
        "mix_differing": None if mix is None else dict(mix.differing),
        "out": str(out),
    }
    print(json.dumps(line, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
