"""oyer-bench 공통 문항 형식(JSONL). 4지·5지선다와 O/X 를 한 형식으로 담는다. 표준 라이브러리만 쓴다."""
import json
import pathlib
import re

FORMATS = {"mcq4": ("1", "2", "3", "4"), "mcq5": ("1", "2", "3", "4", "5"), "ox": ()}
REQUIRED = ("id", "exam_id", "year", "subject", "q_num", "format", "question", "choices", "gold", "law_as_of", "source_portal", "license_class", "statute_refs")
OPTIONAL = ("category", "statements", "booklet", "source_sha256", "session", "notes",
            # 제1유형 묶음의 출처표시와 분할
            "split", "polarity", "agency", "exam_name", "exam_round", "source_url", "answer_url", "gold_source", "verified_on")

# 라이선스 등급. 공개 묶음에 넣을 수 있는 것은 REDISTRIBUTABLE 뿐이다.
KOGL1, NO_REDIST, UNVERIFIED, CC_BY = "KOGL_TYPE1_VERIFIED", "PARSER_ONLY_NO_REDIST", "UNVERIFIED_PARSER_ONLY", "CC-BY-4.0"
LICENSE_CLASSES = (KOGL1, NO_REDIST, UNVERIFIED, CC_BY)
REDISTRIBUTABLE = frozenset({KOGL1, CC_BY})
PORTALS = ("gosi.kr", "exam.scourt.go.kr", "q-net.or.kr", "moj.go.kr", "oyer-bench")


# 큐넷은 게시물마다 표시가 붙는다. 게시물에서 제1유형 표시를 직접 본 (시험, 연도, 과목)만 연다. 근거는 LICENSING_AUDIT.md.
QNET_KOGL1 = frozenset(
    (exam, year, subject)
    for exam, year, subjects in (
        ("공인노무사", 2021, ("경제학원론",)),
        ("공인노무사", 2023, ("경영학개론", "경제학원론")),
        ("공인노무사", 2024, ("노동법(1)", "노동법(2)", "민법", "사회보험법", "경영학개론", "경제학원론")),
        ("행정사", 2022, ("민법총칙", "행정법", "행정학개론")),
        ("변리사", 2023, ("산업재산권법", "민법개론")),
        ("변리사", 2024, ("산업재산권법", "민법개론")),
        ("변리사", 2026, ("산업재산권법", "민법개론")),
        ("감정평가사", 2024, ("민법", "감정평가관계법규")),
        ("세무사", 2024, ("세법학개론", "상법", "민법", "행정소송법")),
        ("공인중개사", 2024, ("민법 및 민사특별법", "공인중개사의 업무 및 부동산 거래신고에 관한 법령 및 중개실무", "부동산공법", "부동산공시에 관한 법령 및 부동산 관련 세법")),
    )
    for subject in subjects)


def license_for(portal: str, exam: str = "", year: int | None = None, subject: str | None = None) -> str:
    """2026-12-29 에 원문 게시물로 확인한 범위만 제1유형으로 본다. 근거는 LICENSING_AUDIT.md."""
    if portal == "oyer-bench":
        return CC_BY
    if portal == "gosi.kr":
        return NO_REDIST
    if portal == "moj.go.kr" and re.fullmatch(r"bar(?:[1-9]|1[0-5])", exam):
        return KOGL1
    if portal == "q-net.or.kr" and (exam, year, subject) in QNET_KOGL1:
        return KOGL1
    return UNVERIFIED


# ---------- 조문 태그 ----------

CANON = {"헌법": "대한민국헌법", "민소법": "민사소송법", "형소법": "형사소송법", "행소법": "행정소송법"}
_KNOWN = ("대한민국헌법", "헌법재판소법", "헌법", "민사소송법", "민사집행법", "민소법", "민법", "상법", "형사소송법", "형소법", "형법", "행정소송법", "행소법", "행정심판법",
          "행정절차법", "행정기본법", "국가배상법", "근로기준법", "노동조합 및 노동관계조정법", "부동산등기법", "주택임대차보호법", "상가건물 임대차보호법", "가사소송법", "국가공무원법", "지방자치법")
_LAW = "|".join(re.escape(x) for x in sorted(_KNOWN, key=len, reverse=True))
_REF = re.compile(
    r"(?P<private>(?:정관|규약|약관|계약서|단체협약|취업규칙)\s*제\s?\d+\s?조(?:의\d+)?)"  # 법령이 아니다
    rf"|[「｢『]\s*(?P<quoted>[^」｣』]{{2,60}}?)\s*[」｣』]|(?<![가-힣])(?P<known>{_LAW})(?=\s*제\s?\d|\s*상|\s*의|\s*에|\s|$)"
    r"|(?P<other>[가-힣]{2,20}법)(?=\s*제\s?\d+\s?조)"
    r"|제\s?(?P<num>\d+)\s?조(?:의(?P<branch>\d+))?(?:\s?제\s?(?P<para>\d+)\s?항)?")
SUBJECT_LAW = (("민법", "민법"), ("형사소송법", "형사소송법"), ("형법", "형법"), ("헌법", "대한민국헌법"), ("민사소송법", "민사소송법"), ("상법", "상법"))


def subject_law(subject: str) -> str | None:
    """과목 이름이 곧 법 이름일 때만. '민사법'처럼 여러 법을 묶은 과목은 없음."""
    return next((law for key, law in SUBJECT_LAW if key in subject), None)


def statute_refs(text: str, default_law: str | None = None) -> list[dict]:
    """조문 인용. 법 이름이 앞에 없으면 가장 가까운 앞 법, 그것도 없으면 default_law. 둘 다 없으면 law 는 None."""
    law, out, seen = default_law, [], set()
    for m in _REF.finditer(text or ""):
        if m["private"]:
            continue
        name = m["quoted"] or m["known"] or m["other"]
        if name:
            name = re.sub(r"\s+", " ", re.sub(r"^구\s+", "", name)).strip()
            if name.endswith(("법", "법률", "헌법", "규칙", "령")) and name not in ("같은 법", "동법", "위 법", "이 법", "같은법"):
                law = CANON.get(name, name)
            continue
        art = f"제{int(m['num'])}조" + (f"의{int(m['branch'])}" if m["branch"] else "")
        para = f"제{int(m['para'])}항" if m["para"] else None
        if (law, art, para) not in seen:
            seen.add((law, art, para))
            out.append({"law": law, "article": art, "paragraph": para})
    return out


def statements(text: str) -> dict[str, str]:
    """ㄱㄴㄷㄹ 보기. 줄 머리의 'ㄱ.' 만 센다."""
    out, cur = {}, None
    for line in text.split("\n"):
        if m := re.match(r"\s*([ㄱ-ㅎ])\s*[.．]\s*(.+)", line):
            cur = m[1]
            out[cur] = m[2].strip()
        elif cur and line.strip() and not re.match(r"\s*\[", line):
            out[cur] += " " + line.strip()
        else:
            cur = None
    return out


# ---------- 문항 ----------


def make_item(*, exam_id, year, subject, q_num, question, choices, gold, law_as_of, source_portal, license_class, format=None, **extra) -> dict:
    choices = {str(k): v for k, v in (choices or {}).items()}
    fmt = format or {4: "mcq4", 5: "mcq5", 0: "ox"}.get(len(choices))
    whole = question + "\n" + "\n".join(choices.values())
    refs = extra.pop("statute_refs", None)
    item = {"id": extra.pop("id", f"{exam_id}:{subject}:{q_num}"), "exam_id": exam_id, "year": year, "subject": subject, "q_num": q_num, "format": fmt,
            "question": question, "choices": choices, "gold": gold, "law_as_of": law_as_of, "source_portal": source_portal, "license_class": license_class,
            "statute_refs": statute_refs(whole, subject_law(subject)) if refs is None else refs, **{k: v for k, v in extra.items() if v}}
    if st := statements(question):
        item.setdefault("statements", st)
    validate(item)
    return item


def validate(item: dict) -> dict:
    """틀리면 ValueError. gold: 선다는 정수, 복수 정답은 정수 목록, 정답 없음은 None. O/X 는 'O'·'X'."""
    where = item.get("id", "?")
    if missing := [k for k in REQUIRED if k not in item]:
        raise ValueError(f"{where}: 빠진 칸 {missing}")
    if extra := set(item) - set(REQUIRED) - set(OPTIONAL):
        raise ValueError(f"{where}: 모르는 칸 {sorted(extra)}")
    fmt, gold = item["format"], item["gold"]
    if fmt not in FORMATS:
        raise ValueError(f"{where}: format {fmt!r}")
    if tuple(sorted(item["choices"])) != FORMATS[fmt] or not all(isinstance(v, str) and v.strip() for v in item["choices"].values()):
        raise ValueError(f"{where}: 선지가 {FORMATS[fmt]} 와 다르거나 비었다")
    if fmt == "ox":
        ok = gold in ("O", "X")
    else:
        n = len(FORMATS[fmt])
        many = gold if isinstance(gold, list) else [gold]
        ok = gold is None or (bool(many) and all(type(g) is int and 1 <= g <= n for g in many) and len(set(many)) == len(many))
    if not ok:
        raise ValueError(f"{where}: 정답 {gold!r}")
    if type(item["q_num"]) is not int or item["q_num"] < 1 or not str(item["question"]).strip():
        raise ValueError(f"{where}: 문항 번호나 발문이 비었다")
    if item["law_as_of"] is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["law_as_of"]):
        raise ValueError(f"{where}: law_as_of 는 YYYY-MM-DD")
    if item["source_portal"] not in PORTALS or item["license_class"] not in LICENSE_CLASSES:
        raise ValueError(f"{where}: 출처나 라이선스 등급을 모른다")
    return item


def from_ox(row: dict, q_num: int) -> dict:
    """Layer 3 문항을 공통 형식으로. 판례 문항은 article 이 없고 law_name 이 분야 이름이라, 발문에 적힌 조문만 쓴다(없으면 [])."""
    refs = [{"law": row["law_name"], "article": row["article"], "paragraph": None}] if row.get("article") else statute_refs(row["question"])
    return make_item(id=row["id"], exam_id=row["exam_id"], year=int(row["law_as_of"][:4]), subject=row["law_name"], q_num=q_num, format="ox", question=row["question"], choices={},
                     gold=row["gold"], law_as_of=row["law_as_of"], source_portal="oyer-bench", license_class=CC_BY, category=row["category"],
                     statute_refs=refs)


def assert_releasable(items: list[dict]) -> None:
    """공개 묶음의 문지기. 확인되지 않은 문항이 하나라도 있으면 멈춘다."""
    bad = [i["id"] for i in items if i["license_class"] not in REDISTRIBUTABLE]
    if bad:
        raise PermissionError(f"재배포가 확인되지 않은 문항 {len(bad)}개: {bad[:3]}")


def read_jsonl(path) -> list[dict]:
    return [json.loads(x) for x in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def load_items(path) -> list[dict]:
    """공통 형식이나 Layer 3 원본 JSONL 을 읽어 공통 형식으로 낸다."""
    rows = read_jsonl(path)
    items = [from_ox(r, n) if "law_name" in r and "original_sentence" in r else validate(r) for n, r in enumerate(rows, 1)]
    if len({i["id"] for i in items}) != len(items):
        raise ValueError("문항 id 가 겹친다")
    return items


def write_jsonl(path, rows) -> None:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
