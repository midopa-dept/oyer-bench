"""포털별 진입점. 글과 정답표를 받아 공통 형식의 문항을 낸다."""
import hashlib

from schema import UNVERIFIED, license_for, make_item

from .answers import parse_answers, parse_subject_answers
from .common import ParseError, parse_text


def build(text: str, answers, *, portal: str, exam_id: str, exam: str, year: int, n: int, law_as_of: str | None, subject=None, ranges=None, booklet=None, expect=None, session=None) -> list[dict]:
    """answers 는 정답표 글, {번호: 정답}, 또는 {과목: {번호: 정답}}. 정답이 없는 문항이 있으면 멈춘다."""
    qs = parse_text(text, n, subject=subject, ranges=ranges, expect=expect)
    if isinstance(answers, str):
        by_subject = parse_subject_answers(answers, n, list(dict.fromkeys(q["subject"] for q in qs)), booklet=booklet)
        answers = by_subject if by_subject is not None else parse_answers(answers, n, booklet=booklet)
    nested = bool(answers) and all(isinstance(v, dict) for v in answers.values())
    if not nested and len({q["q_num"] for q in qs}) != len(qs):
        raise ParseError("과목마다 번호가 다시 시작한다. 정답을 {과목: {번호: 정답}} 이나 'subject,q_num,gold' CSV 로 준다")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    out = []
    for q in qs:
        key = answers.get(q["subject"], {}) if nested else answers
        if q["q_num"] not in key:
            raise ParseError(f"{q['subject']} 문 {q['q_num']}: 정답이 없다")
        out.append(make_item(exam_id=exam_id, year=year, subject=q["subject"], q_num=q["q_num"], question=q["stem"], choices=q["choices"], gold=key[q["q_num"]], law_as_of=law_as_of,
                             source_portal=portal, license_class=license_for(portal, exam, year, q["subject"]), booklet=booklet, source_sha256=digest, session=session))
    return out


def parse_gosi(text, answers, *, year: int, grade: int, subject: str, law_as_of=None, booklet=None, expect=None) -> list[dict]:
    """사이버국가고시센터 7·9급 4지선다. 과목별 한 파일을 받는다."""
    return build(text, answers, portal="gosi.kr", exam_id=f"gosi-{grade}-{year}", exam=f"{grade}급", year=year, n=4, law_as_of=law_as_of, subject=subject, booklet=booklet, expect=expect)


def parse_scourt(text, answers, *, year: int, exam: str, n: int, law_as_of=None, subject=None, ranges=None, booklet=None, expect=None) -> list[dict]:
    """대법원 시험. 시험마다 선지 수가 다르므로 n 을 꼭 준다."""
    return build(text, answers, portal="exam.scourt.go.kr", exam_id=f"scourt-{exam}-{year}", exam=exam, year=year, n=n, law_as_of=law_as_of, subject=subject, ranges=ranges, booklet=booklet, expect=expect)


def parse_qnet(text, answers, *, year: int, exam: str, law_as_of=None, subject=None, ranges=None, booklet=None, expect=None, session=None) -> list[dict]:
    """큐넷 국가전문자격 1차 5지선다. '제N과목' 줄이 있으면 과목을 스스로 가른다."""
    return build(text, answers, portal="q-net.or.kr", exam_id=f"qnet-{exam}-{year}", exam=exam, year=year, n=5, law_as_of=law_as_of, subject=subject, ranges=ranges, booklet=booklet, expect=expect, session=session)


def parse_moj(text, answers, *, round_no: int, year: int, subject: str, law_as_of=None, expect=None) -> list[dict]:
    """변호사시험 선택형을 글로 받을 때. HWP 원본은 oyer-harness 의 parse_moj_hwp 로 읽고 from_harness 로 가져온다."""
    return build(text, answers, portal="moj.go.kr", exam_id=f"bar{round_no}", exam=f"bar{round_no}", year=year, n=5, law_as_of=law_as_of, subject=subject, expect=expect)


def from_harness(questions: list[dict], answers: dict, *, exam_id: str, year: int, law_as_of: str | None) -> list[dict]:
    """oyer-harness 의 변호사시험 문항(JSONL)과 정답(JSON)을 공통 형식으로. 정답이 없는 문항이 있으면 ValueError."""
    gold = {int(k): v for k, v in answers["answers"].items()}
    if missing := [q["q_num"] for q in questions if gold.get(q["q_num"]) is None]:
        raise ParseError(f"정답이 없는 문항: {missing}. 뺄 문항은 넘기기 전에 뺀다")
    out = []
    for q in questions:
        out.append(make_item(exam_id=exam_id, year=year, subject=q["subject"], q_num=q["q_num"], question=q["stem"], choices=q["options"], gold=gold[q["q_num"]], law_as_of=law_as_of,
                             source_portal="moj.go.kr", license_class=license_for("moj.go.kr", exam_id, year, q["subject"]), category=q.get("sub_area")))
    return out


__all__ = ["build", "parse_gosi", "parse_scourt", "parse_qnet", "parse_moj", "from_harness", "UNVERIFIED"]
