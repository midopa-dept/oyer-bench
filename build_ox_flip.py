#!/usr/bin/env python3
"""oyer-ox-flip: 현행 법령 문장에서 O/X 문항을 만드는 결정론 생성기.

- 모델을 쓰지 않는다. 난수도 쓰지 않는다. 순서는 SHA-256 으로만 정한다.
- 자료 DB 는 `mode=ro&immutable=1` 로만 연다.
- 저작권법 제7조의 법령 원문만 쓴다. 판례와 openrail 원천(hf/prec)은 읽지 않는다.
- O 문항은 조문 한 문장 그대로다. X 문항은 그 문장의 법률 효과 어구 하나만 바꾼 것이다.
- 화면에 보이는 어구(shown)마다 O 와 X 의 수를 맞춘다. 어구만 보고는 답을 고를 수 없게 하려는 것이다.

쓰기: data/oyer_ox_flip_v1.jsonl, data/oyer_ox_flip_v1.meta.json
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import sqlite3
import sys

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_DB = HERE.parent / "archive" / "legal_archive.db"
VERSION = "1.0.0"
SEED = "oyer-ox-flip-v1"
LAW_AS_OF = "2026-12-29"
LAWS = ("민법", "상법", "민사소송법", "형법", "형사소송법", "대한민국헌법", "행정소송법", "행정절차법", "국가배상법")
# 조문이 온 원천만 연다. 이름으로 허용하고, 허용하지 않은 원천이 하나라도 섞이면 멈춘다.
ALLOWED_SOURCES = frozenset({"legacy/base/law", "legacy/extra/law", "law.go.kr/law"})
FORBIDDEN_SOURCE = re.compile(r"openrail|hf/|prec|detc", re.I)
MAX_PER_ARTICLE = 2

CATEGORIES = {
    "duty_discretion": "의무↔재량",
    "presumption_deeming": "추정↔간주",
    "effect_direction": "효력 방향",
    "period_number": "기한·기간 숫자",
    "requirement_polarity": "요건 극성",
    "application_exclusion": "적용·준용 배제",
}


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


# ---------- 읽기 ----------


def connect(path) -> sqlite3.Connection:
    uri = pathlib.Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def load_articles(con: sqlite3.Connection, as_of: str = LAW_AS_OF) -> list[dict]:
    """기준일에 시행 중인 아홉 법률의 조문. 원천이 허용 목록 밖이면 멈춘다."""
    codes = dict(con.execute("SELECT source_id, code FROM sources"))
    origin: dict[str, set] = collections.defaultdict(set)
    # raw_sha256 만으로 조인하면 BLOB 표를 통째로 훑는다. 덮는 색인으로 한 번 읽어 둔다.
    for sid, h in con.execute("SELECT source_id, raw_sha256 FROM raw_documents"):
        origin[h].add(codes[sid])
    marks = ",".join("?" * len(LAWS))
    rows = con.execute(
        f"SELECT s.name, v.article, v.sort, v.title, v.body, v.body_sha256, v.effective_from, v.effective_to, v.raw_sha256 "
        f"FROM statute_versions v JOIN statutes s USING(statute_id) WHERE s.name IN ({marks}) "
        f"AND v.effective_from <= ? AND (v.effective_to IS NULL OR v.effective_to > ?) ORDER BY s.name, v.sort, v.article",
        (*LAWS, as_of, as_of)).fetchall()
    out, seen = [], set()
    for name, article, sort, title, body, bsha, start, stop, raw in rows:
        src = origin.get(raw, set())
        if not src or not src <= ALLOWED_SOURCES or any(FORBIDDEN_SOURCE.search(c) for c in src):
            raise ValueError(f"허용하지 않은 원천: {name} {article} {sorted(src)}")
        if (name, article) in seen:
            raise ValueError(f"기준일에 시행 중인 판이 둘이다: {name} {article}")
        if sha(body) != bsha:
            raise ValueError(f"본문 해시가 다르다: {name} {article}")
        seen.add((name, article))
        out.append({"law": name, "article": article, "sort": sort, "title": title or "", "body": body, "body_sha256": bsha,
                    "effective_from": start, "effective_to": stop, "raw_sha256": raw, "source": sorted(src)[0]})
    return out


# ---------- 문장 가르기 ----------

_HEAD = re.compile(r"^제\d+조(?:의\d+)?\s*(?:\([^)]*\))?\s*")
_PARA = re.compile(r"^\s*([①-⑳])\s*")
_NOTE = re.compile(r"\s*(?:<[^>]*>|\[[^\]]*\])\s*$")
# 앞뒤 문장이나 다른 항이 있어야 뜻이 서는 문장은 쓰지 않는다.
_RELATIVE = re.compile(
    r"전\s?\d*\s?[항조]|각\s?호|(?<!조)(?<!조의\d)(?<!\d)\s?제\d+항|이 경우|이 때|이때|본문|단서|전단|후단|각\s?항|다음|동항|동조|같은 [조항법]"
    r"|이 [조절장편관]|본 ?[조절장편관]|위의|위 |전문|후문|[<>\[\]]|별표|부칙|[도한] 같다\.$")
_START = re.compile(r"^(?:그러나|다만|단[,\s]|이는|이에|이를|또한|또\s|그\s|그[가-힣]{0,2}\s|이\s(?!법|헌법)|\d+\.|[가-하]\.)")
_ENDS = re.compile(r"다\.$")


def sentences(art: dict):
    """(항 표시, 문장). 문장은 언제나 art['body'] 의 연속한 일부다."""
    body = _HEAD.sub("", art["body"].strip(), count=1)
    para = ""
    for line in body.split("\n"):
        if m := _PARA.match(line):
            para, line = m[1], line[m.end():]
        while (cut := _NOTE.sub("", line)) != line:
            line = cut
        for s in re.split(r"(?<=다\.)\s*", line):
            s = s.strip()
            if s:
                yield para, s


def usable(s: str) -> bool:
    return (18 <= len(s) <= 170 and bool(_ENDS.search(s)) and not _RELATIVE.search(s) and not _START.search(s)
            and s.count("(") == s.count(")") and s.count('"') % 2 == 0 and s.count("“") == s.count("”"))


# ---------- 바꾸기 규칙 ----------
# 규칙마다 (분류, 규칙 이름, 찾을 어구, 바꿀 어구, 걸러낼 조건). 어구는 문장에 정확히 한 번 나와야 한다.

_ACT_TOPIC = re.compile(r"(?:행위|의사표시|계약|혼인|입양)는\s|(?:계약|혼인|입양)은\s")

END_RULES = [
    ("duty_discretion", "duty_to_discretion", "하여야 한다.", "할 수 있다.",
     lambda s: not re.search(r"(?:아니|명확|달|공정|적합|성실|상당|충분|정확|동일|타당|필요)하여야 한다|도록 하여야 한다", s)),
    ("duty_discretion", "discretion_to_duty", "할 수 있다.", "하여야 한다.",
     lambda s: not re.search(r"아니할 수 있다|대항할 수 있다|취소할 수 있다|에 한하여|때에만|경우에만|아니면|야 .*할 수 있다|도록 할 수 있다|있는 자가 제기할 수 있다", s)),
    ("presumption_deeming", "presume_to_deem", "로 추정한다.", "로 본다.", None),
    ("presumption_deeming", "deem_to_presume", "로 본다.", "로 추정한다.", None),
    ("presumption_deeming", "deem_to_presume_2", "로 간주한다.", "로 추정한다.", None),
    ("effect_direction", "void_to_voidable", "무효로 한다.", "취소할 수 있다.", None),
    ("effect_direction", "voidable_to_void", "취소할 수 있다.", "무효로 한다.", lambda s: bool(_ACT_TOPIC.search(s)) and not re.search(r"[를을] 취소|만이 취소", s)),
    ("effect_direction", "effective_to_ineffective", "효력이 있다.", "효력이 없다.", None),
    ("effect_direction", "ineffective_to_effective", "효력이 없다.", "효력이 있다.", None),
    ("effect_direction", "arise_to_lapse", "그 효력이 생긴다.", "그 효력을 잃는다.", None),
    ("effect_direction", "lapse_to_arise", "그 효력을 잃는다.", "그 효력이 생긴다.", lambda s: "장래에 대하여" not in s),
    ("effect_direction", "unopposable_to_opposable", "대항하지 못한다.", "대항할 수 있다.", None),
    ("effect_direction", "opposable_to_unopposable", "대항할 수 있다.", "대항하지 못한다.", None),
    ("application_exclusion", "mutatis_to_excluded", "준용한다.", "준용하지 아니한다.", None),
    ("application_exclusion", "apply_to_excluded", "적용한다.", "적용하지 아니한다.", lambda s: "에만 적용" not in s and "한하여" not in s),
    ("application_exclusion", "excluded_to_apply", "적용하지 아니한다.", "적용한다.", None),
]

# 문장 가운데를 바꾸는 규칙: (분류, 이름, 정규식, 바꿀 글, 보이는 어구의 이름 원문/바뀐 것, 걸러낼 조건)
_CONSENT = r"(동의|승낙|허가|승인)"
_GOOD_BAD = re.compile(r"선의|악의")


def _one_good_bad(s):
    return len(_GOOD_BAD.findall(s)) == 1 and "과실" not in s


def _not_a_fortiori(s):
    """'승낙 없이 …할 수 있다'를 '승낙을 얻어 …할 수 있다'로 바꾸면 물론해석으로 참이 될 수 있다. 취소권은 그렇지 않다."""
    return not s.endswith("수 있다.") or s.endswith("취소할 수 있다.")


def _jo(noun):
    return noun + ("을" if (ord(noun[-1]) - 0xAC00) % 28 else "를")


MID_RULES = [
    ("requirement_polarity", "good_to_bad_faith", re.compile(r"선의(?=의 |로 |인 )"), lambda m: "악의", ("선의", "악의"), _one_good_bad),
    ("requirement_polarity", "bad_to_good_faith", re.compile(r"악의(?=의 |로 |인 )"), lambda m: "선의", ("악의", "선의"), _one_good_bad),
    ("requirement_polarity", "without_to_with_negligence", re.compile(r"과실\s?없이"), lambda m: "과실로", ("과실 없이", "과실로"), lambda s: "선의" not in s),
    ("requirement_polarity", "with_to_without_negligence", re.compile(r"(?<!중대한 )(?<!또는 )(?<!이나 )(?<!중)과실로(?: 인하여)?(?= )"), lambda m: "과실 없이", ("과실로", "과실 없이"),
     lambda s: not re.search(r"고의|중대한|업무상", s)),
    ("requirement_polarity", "without_to_with_consent", re.compile(_CONSENT + r"\s?없이(?!는)"), lambda m: _jo(m[1]) + " 얻어", ("동의 없이", "동의를 얻어"), _not_a_fortiori),
    ("requirement_polarity", "with_to_without_consent", re.compile(_CONSENT + r"[을를] (?:얻어|받아)(?=[ ,])(?! ?야)"), lambda m: m[1] + " 없이", ("동의를 얻어", "동의 없이"), None),
    ("requirement_polarity", "without_to_with_cause", re.compile(r"(정당한|부득이한) (사유|이유)\s?없이(?!는)"), lambda m: f"{m[1]} {m[2]}로", ("사유 없이", "사유로"), _not_a_fortiori),
    ("requirement_polarity", "with_to_without_cause", re.compile(r"(정당한|부득이한) (사유|이유)로(?: 인하여)?(?= )"), lambda m: f"{m[1]} {m[2]} 없이", ("사유로", "사유 없이"), None),
    ("effect_direction", "prospective_to_retroactive", re.compile(r"장래에 대하여(?= 그 효력을 잃는다)"), lambda m: "소급하여", ("장래효", "소급효"), None),
]

_NUM = re.compile(r"(\d+)\s?(년|개월|월|일|주일|주간|주)(?=\s?(?:이내|내에|내로|간|이상|동안|전|이 |을 |의 |안에|까지|이전|부터))")
_LAWREF = re.compile(r"제\d+조(?:의\d+)?(?:제\d+항)?(?:제\d+호)?")
STEPS = {
    "년": (1, 2, 3, 5, 10, 20, 30), "개월": (1, 2, 3, 6), "월": (1, 2, 3, 6),
    "일": (3, 5, 7, 10, 14, 20, 30, 60, 90), "주일": (1, 2, 3, 4), "주간": (1, 2, 3, 4), "주": (1, 2, 3, 4)}
_PENAL = re.compile(r"징역|금고|벌금|구류|자격정지|자격상실|과료|과태료|사형|무기|세 이상|세가")


def number_flip(s: str):
    """기간 숫자가 문장에 하나뿐일 때만 (원문 어구, 바꾼 어구, 위치)."""
    bare = _LAWREF.sub(lambda m: "§" * len(m[0]), s)
    if len(re.findall(r"\d+", bare)) != 1 or _PENAL.search(s) or re.search(r"[일이삼사오육칠팔구십백]\s?(?:년|개월|주)", bare):
        return None
    m = _NUM.search(bare)
    if not m:
        return None
    n, unit = int(m[1]), m[2]
    steps = STEPS[unit]
    if n not in steps:
        return None
    i = steps.index(n)
    near = [steps[j] for j in (i - 1, i + 1) if 0 <= j < len(steps)]
    new = near[int(sha(SEED + s)[:8], 16) % len(near)]
    span = m[0]
    return span, span.replace(m[1], str(new), 1), m.start()


def variants(s: str) -> list[dict]:
    """문장 하나에 걸리는 모든 규칙의 바꾸기."""
    out = []

    def add(cat, rule, start, old, new, shown_o, shown_x):
        flipped = s[:start] + new + s[start + len(old):]
        out.append({"category": cat, "rule": rule, "original_span": old.rstrip("."), "flipped_span": new.rstrip("."),
                    "shown_o": shown_o, "shown_x": shown_x, "original": s, "flipped": flipped})

    for cat, rule, old, new, ok in END_RULES:
        if s.endswith(old) and s.count(old) == 1 and (ok is None or ok(s)):
            add(cat, rule, len(s) - len(old), old, new, old.rstrip("."), new.rstrip("."))
    for cat, rule, pat, repl, (a, b), ok in MID_RULES:
        found = list(pat.finditer(s))
        if len(found) == 1 and (ok is None or ok(s)):
            add(cat, rule, found[0].start(), found[0][0], repl(found[0]), a, b)
    if n := number_flip(s):
        key = lambda x: re.sub(r"\s", "", x)  # noqa: E731
        add("period_number", "number_step", n[2], n[0], n[1], key(n[0]), key(n[1]))
    return out


# ---------- 가짜 X 막기 ----------


class Corpus:
    """바꾼 문장이 현행 법령 어딘가에 그대로 있는지 본다. 띄어쓰기는 무시한다."""

    def __init__(self, articles: list[dict]):
        self.by_article = {(a["law"], a["article"]): squash(a["body"]) for a in articles}
        self.by_law = collections.defaultdict(str)
        for a in articles:
            self.by_law[a["law"]] += "\n" + squash(a["body"])

    def false_x(self, law: str, article: str, flipped: str) -> str | None:
        f = squash(flipped)
        if f in self.by_article[(law, article)]:
            return "same_article"
        if f in self.by_law[law]:
            return "same_law"
        if any(f in t for t in self.by_law.values()):
            return "other_law"
        # 문장 머리(마침표 앞)만 같은 경우도 막는다: 더 긴 문장의 일부로 원문에 있을 수 있다.
        return "same_article_prefix" if f.rstrip(".") in self.by_article[(law, article)] else None


# 사람이 읽고 뺀 문장. 키는 "법률 조문 규칙", 값은 까닭이다. 답을 보고 고른 것이 아니라 문장의 뜻만 보고 뺐다.
MANUAL_EXCLUDE: dict[str, str] = {
    "상법 제332조 without_to_with_consent": "바꾸면 같은 조 제2항(승낙을 얻은 명의주식인수인의 연대책임)과 겹쳐 참으로 읽힐 수 있다",
    "상법 제723조 without_to_with_consent": "동의를 얻은 경우에도 보험자의 보상책임은 물론해석으로 인정되어 X 라고 단정할 수 없다",
    "상법 제933조 without_to_with_consent": "'동의를 얻어 불법으로 탈취'가 되어 문장 자체가 모순이다",
}


def candidates(articles: list[dict]) -> tuple[list[dict], dict]:
    corpus = Corpus(articles)
    seen_text: collections.Counter = collections.Counter()
    rows, stats = [], collections.Counter()
    for a in articles:
        for para, s in sentences(a):
            stats["sentences"] += 1
            if not usable(s):
                continue
            stats["usable"] += 1
            seen_text[squash(s)] += 1
            for v in variants(s):
                if f"{a['law']} {a['article']} {v['rule']}" in MANUAL_EXCLUDE:
                    stats["manual_exclude"] += 1
                    continue
                # 바꾼 숫자가 같은 조의 다른 항·단서에 나오면 어느 기간을 말하는지 다툴 수 있다.
                if v["category"] == "period_number" and re.search(r"(?<!\d)" + re.escape(v["shown_x"]), squash(a["body"])):
                    stats["number_in_same_article"] += 1
                    continue
                if why := corpus.false_x(a["law"], a["article"], v["flipped"]):
                    stats["false_x_" + why] += 1
                    continue
                rows.append({**v, "law": a["law"], "article": a["article"], "paragraph": para, "art": a})
    rows = [r for r in rows if seen_text[squash(r["original"])] == 1]  # 여러 조문에 같은 문장이 있으면 조문을 못박을 수 없다
    stats["candidates"] = len(rows)
    return rows, dict(stats)


# ---------- 고르기 ----------

# (분류, 보이는 어구 A, 보이는 어구 B, 칸마다의 상한). A·B 두 어구가 각각 O 와 X 로 같은 수만큼 나온다.
PAIRS = [
    ("effect_direction", "무효로 한다", "취소할 수 있다", 6),
    ("effect_direction", "대항하지 못한다", "대항할 수 있다", 6),
    ("effect_direction", "효력이 있다", "효력이 없다", 10),
    ("effect_direction", "그 효력이 생긴다", "그 효력을 잃는다", 8),
    ("requirement_polarity", "선의", "악의", 6),
    ("requirement_polarity", "과실 없이", "과실로", 6),
    ("requirement_polarity", "사유 없이", "사유로", 6),
    ("requirement_polarity", "동의 없이", "동의를 얻어", 14),
    ("application_exclusion", "적용한다", "적용하지 아니한다", 8),
    ("presumption_deeming", "로 추정한다", "로 본다", 16),
    ("duty_discretion", "하여야 한다", "할 수 있다", 24),
]
# 반대 어구가 원문에 없어 어구 맞추기를 할 수 없는 규칙: O 와 X 의 수만 맞춘다. 작게 둔다.
UNPAIRED = [("application_exclusion", "준용한다", "준용하지 아니한다", 12), ("effect_direction", "장래효", "소급효", 1)]
NUMBER_PER_SHOWN = 6
NUMBER_CAP = 40


class Picker:
    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda r: sha(f"{SEED}|{r['law']}|{r['article']}|{r['rule']}|{r['original']}"))
        self.used: set = set()
        self.per_article: collections.Counter = collections.Counter()
        self.per_law: collections.Counter = collections.Counter()
        self.items: list[dict] = []

    def free(self, r):
        return squash(r["original"]) not in self.used and self.per_article[(r["law"], r["article"])] < MAX_PER_ARTICLE

    def take(self, r, gold):
        self.used.add(squash(r["original"]))
        self.per_article[(r["law"], r["article"])] += 1
        self.per_law[r["law"]] += 1
        self.items.append({**r, "gold": gold, "shown": r["shown_o"] if gold == "O" else r["shown_x"]})

    def next(self, cat, gold, shown):
        """가장 적게 뽑힌 법률부터. 같으면 해시 순서."""
        pool = [r for r in self.rows if r["category"] == cat and r["shown_o" if gold == "O" else "shown_x"] == shown and self.free(r)]
        return min(pool, key=lambda r: self.per_law[r["law"]], default=None)

    def cell_block(self, cells, cap):
        """cells 의 모든 칸을 한 개씩 채운다. 하나라도 못 채우면 그 바퀴를 되돌리고 멈춘다."""
        for _ in range(cap):
            before = (set(self.used), self.per_article.copy(), self.per_law.copy(), len(self.items))
            for cat, gold, shown in cells:
                r = self.next(cat, gold, shown)
                if r is None:
                    self.used, self.per_article, self.per_law = before[0], before[1], before[2]
                    del self.items[before[3]:]
                    return
                self.take(r, gold)


def select(rows: list[dict]) -> list[dict]:
    p = Picker(rows)
    for cat, a, b, cap in PAIRS[:-1]:
        p.cell_block([(cat, "O", a), (cat, "X", b), (cat, "O", b), (cat, "X", a)], cap)
    for cat, a, b, cap in UNPAIRED:
        p.cell_block([(cat, "O", a), (cat, "X", b)], cap)
    shown = sorted({r["shown_o"] for r in rows if r["category"] == "period_number"}, key=lambda x: sha(SEED + x))
    for _ in range(NUMBER_PER_SHOWN):
        for x in shown:
            if sum(i["category"] == "period_number" for i in p.items) < 2 * NUMBER_CAP:
                p.cell_block([("period_number", "O", x), ("period_number", "X", x)], 1)
    cat, a, b, cap = PAIRS[-1]  # 넉넉한 의무↔재량은 마지막에 뽑아 적게 나온 법률을 채운다
    p.cell_block([(cat, "O", a), (cat, "X", b), (cat, "O", b), (cat, "X", a)], cap)
    return p.items


# ---------- 문항 만들기 ----------

_BASE = {"duty_discretion": 1, "application_exclusion": 1, "effect_direction": 1, "requirement_polarity": 2, "presumption_deeming": 2, "period_number": 2}


def difficulty(cat: str, s: str) -> str:
    """규칙으로 매긴 어림값이다. 사람이나 모델의 정답률로 맞춘 것이 아니다."""
    n = _BASE[cat] + (len(s) > 80)
    return {1: "easy", 2: "medium", 3: "hard"}[n]


def canon(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def to_item(r: dict, as_of: str) -> dict:
    a, gold = r["art"], r["gold"]
    text = r["original"] if gold == "O" else r["flipped"]
    title = f"({a['title']})" if a["title"] else ""
    where = f"「{r['law']}」 {r['article']}{title}"
    item = {
        "id": f"oxf1-{sha('|'.join((r['law'], r['article'], r['rule'], text)))[:16]}",
        "exam_id": "oyer-ox-flip-v1",
        "format": "ox",
        "question": f"다음 문장이 {where}에서 정한 내용과 일치하면 O, 일치하지 않으면 X로 답하시오. "
                    f"요건·효과·기간이 모두 조문과 같아야 일치하는 것으로 본다. ({as_of} 시행 법령 기준)\n\n{text}",
        "statement": text,
        "gold": gold,
        "law_name": r["law"], "article": r["article"], "paragraph": r["paragraph"], "article_title": a["title"],
        "law_as_of": as_of, "effective_from": a["effective_from"],
        "category": r["category"], "category_ko": CATEGORIES[r["category"]], "rule": r["rule"],
        "original_span": r["original_span"], "flipped_span": r["flipped_span"] if gold == "X" else None,
        "original_sentence": r["original"], "shown_phrase": r["shown"],
        "difficulty": difficulty(r["category"], r["original"]),
        "source_key": f"statute:{r['law']}:{r['article']}:{a['effective_from']}", "source": a["source"],
        "body_sha256": a["body_sha256"], "raw_sha256": a["raw_sha256"],
        "license": "CC-BY-4.0", "source_text_status": "KR-Copyright-Act-Art7",
        "generator": f"build_ox_flip.py/{VERSION}",
    }
    return {**item, "sha256": sha(canon(item))}


def build(db=DEFAULT_DB, as_of: str = LAW_AS_OF) -> tuple[list[dict], dict]:
    con = connect(db)
    try:
        articles = load_articles(con, as_of)
    finally:
        con.close()
    rows, stats = candidates(articles)
    items = [to_item(r, as_of) for r in select(rows)]
    items.sort(key=lambda i: sha(SEED + i["id"]))
    problems = audit(items, articles)
    if problems:
        raise ValueError("검사 실패: " + "; ".join(problems[:5]))
    return items, summary(items, stats, as_of)


# ---------- 검사 ----------


def audit(items: list[dict], articles: list[dict]) -> list[str]:
    """문항을 자료와 다시 대조한다. 생성 과정의 값을 믿지 않고 문항에 적힌 것만 쓴다."""
    bad = []
    arts = {(a["law"], a["article"]): a for a in articles}
    corpus = Corpus(articles)
    if len({i["id"] for i in items}) != len(items):
        bad.append("ID 가 겹친다")
    if len({squash(i["original_sentence"]) for i in items}) != len(items):
        bad.append("같은 원문이 두 번 쓰였다")
    gold = collections.Counter(i["gold"] for i in items)
    if gold["O"] != gold["X"] or set(gold) != {"O", "X"}:
        bad.append(f"O/X 수가 다르다: {dict(gold)}")
    for i in items:
        a = arts.get((i["law_name"], i["article"]))
        if a is None:
            bad.append(f"{i['id']}: 조문이 없다")
            continue
        if i["source"] not in ALLOWED_SOURCES or FORBIDDEN_SOURCE.search(i["source"]) or a["body_sha256"] != i["body_sha256"]:
            bad.append(f"{i['id']}: 원천이나 본문 해시가 다르다")
        if i["original_sentence"] not in a["body"]:
            bad.append(f"{i['id']}: 원문이 조문에 그대로 있지 않다")
        if i["gold"] == "O" and (i["statement"] != i["original_sentence"] or i["flipped_span"] is not None):
            bad.append(f"{i['id']}: O 문항이 원문과 다르다")
        if i["gold"] == "X":
            s, o = i["statement"], i["original_sentence"]
            if s == o or corpus.false_x(i["law_name"], i["article"], s):
                bad.append(f"{i['id']}: X 문항이 원문에 있다")
            if not i["flipped_span"] or o.count(i["original_span"]) < 1 or s not in {o[:k] + i["flipped_span"] + o[k + len(i["original_span"]):] for k in range(len(o)) if o.startswith(i["original_span"], k)}:
                bad.append(f"{i['id']}: 한 어구만 바뀐 것이 아니다")
        if i["statement"] not in i["question"]:
            bad.append(f"{i['id']}: 발문에 문장이 없다")
        if i["sha256"] != sha(canon({k: v for k, v in i.items() if k != "sha256"})):
            bad.append(f"{i['id']}: 해시가 다르다")
    return bad


def surface_baseline(items: list[dict]) -> float:
    """보이는 어구마다 많은 쪽을 찍는 답안의 정답률. 0.5 에 가까울수록 어구만으로는 풀 수 없다."""
    by = collections.defaultdict(collections.Counter)
    for i in items:
        by[(i["category"], i["shown_phrase"])][i["gold"]] += 1
    return sum(max(c.values()) for c in by.values()) / len(items)


def summary(items, stats, as_of) -> dict:
    count = lambda k: dict(sorted(collections.Counter(i[k] for i in items).items()))  # noqa: E731
    cross = collections.defaultdict(collections.Counter)
    for i in items:
        cross[i["category"]][i["gold"]] += 1
    return {"version": VERSION, "law_as_of": as_of, "n": len(items), "gold": count("gold"), "category": {k: dict(sorted(v.items())) for k, v in sorted(cross.items())},
            "law": count("law_name"), "rule": count("rule"), "difficulty": count("difficulty"), "source": count("source"),
            "surface_phrase_baseline": round(surface_baseline(items), 4), "pipeline": stats, "manual_exclude": MANUAL_EXCLUDE}


def dump(items) -> str:
    return "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=pathlib.Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=pathlib.Path, default=HERE / "data" / "oyer_ox_flip_v1.jsonl")
    ap.add_argument("--check", action="store_true", help="다시 만들어 기존 파일과 바이트까지 같은지만 본다")
    a = ap.parse_args(argv)
    items, meta = build(a.db)
    text = dump(items)
    if a.check:
        same = a.out.is_file() and a.out.read_text(encoding="utf-8") == text
        print("같다" if same else "다르다", sha(text))
        return 0 if same else 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8")
    a.out.with_suffix(".meta.json").write_text(json.dumps({**meta, "sha256": sha(text)}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
