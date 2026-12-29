#!/usr/bin/env python3
"""내려받아 둔 시험지(PDF·TXT)와 정답표(TXT·CSV)를 공통 형식 JSONL 로 바꾼다. 내려받기는 하지 않는다."""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # python -I 로도 돈다

from parsers import exams, pdf_text  # noqa: E402
from parsers.common import ParseError  # noqa: E402
from schema import write_jsonl  # noqa: E402


def read(path: pathlib.Path, *, layout: bool = False) -> str:
    return pdf_text.extract(path, layout=layout) if path.suffix.lower() == ".pdf" else path.read_text(encoding="utf-8")


def ranges(s: str):
    """'민법총칙:1-25,행정법:26-50'"""
    out = []
    for part in s.split(","):
        name, span = part.rsplit(":", 1)
        a, b = span.split("-")
        out.append((name.strip(), int(a), int(b)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--portal", choices=["gosi", "scourt", "qnet", "moj"], required=True)
    ap.add_argument("--paper", type=pathlib.Path, required=True)
    ap.add_argument("--answers", type=pathlib.Path, required=True, help="정답표 글이나 'q_num,gold' CSV. 과목마다 번호가 1부터면 'subject,q_num,gold'")
    ap.add_argument("--layout", action="store_true", help="한 단짜리 PDF 에서 띄어쓰기를 살려 뽑는다(pypdf)")
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--law-as-of", help="시험일 YYYY-MM-DD")
    ap.add_argument("--subject")
    ap.add_argument("--ranges", type=ranges)
    ap.add_argument("--exam", help="시험 이름(예: 공인노무사, 법무사)")
    ap.add_argument("--grade", type=int, help="gosi: 7 또는 9")
    ap.add_argument("--round", type=int, help="moj: 회차")
    ap.add_argument("--choices", type=int, choices=[4, 5], help="scourt: 선지 수")
    ap.add_argument("--booklet")
    ap.add_argument("--expect", type=int, help="문항 수. 다르면 멈춘다")
    a = ap.parse_args(argv)
    need = {"gosi": ("grade", "subject"), "scourt": ("exam", "choices"), "qnet": ("exam",), "moj": ("round", "subject")}[a.portal]
    if missing := [f"--{x}" for x in need if getattr(a, x) is None]:
        ap.error(f"{a.portal} 에는 {', '.join(missing)} 이 있어야 한다")
    common = {"year": a.year, "law_as_of": a.law_as_of, "expect": a.expect}
    try:
        text, key = read(a.paper, layout=a.layout), read(a.answers)
        if a.portal == "gosi":
            items = exams.parse_gosi(text, key, grade=a.grade, subject=a.subject, booklet=a.booklet, **common)
        elif a.portal == "scourt":
            items = exams.parse_scourt(text, key, exam=a.exam, n=a.choices, subject=a.subject, ranges=a.ranges, booklet=a.booklet, **common)
        elif a.portal == "qnet":
            items = exams.parse_qnet(text, key, exam=a.exam, subject=a.subject, ranges=a.ranges, booklet=a.booklet, **common)
        else:
            items = exams.parse_moj(text, key, round_no=a.round, subject=a.subject, **common)
    except ParseError as e:
        print(f"읽지 못했다: {e}", file=sys.stderr)
        return 1
    write_jsonl(a.out, items)
    print(f"{len(items)}문항 → {a.out.name} · 라이선스 {sorted({i['license_class'] for i in items})}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
