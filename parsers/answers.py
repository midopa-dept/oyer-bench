"""정답표 → {문항 번호: 정답}. 정답은 정수, 복수 정답은 정수 목록, '정답 없음'은 None."""
import csv
import io
import re

from .common import CIRCLED, ParseError, normalize

_ALL = re.compile(r"(?:모두|전항|전원)\s*(?:정답|인정)")
_NONE = re.compile(r"정답\s*없음|해당\s*없음")
_ANS = rf"(?:[{CIRCLED}](?:\s*[,·/]\s*[{CIRCLED}])*|모두\s*정답|전항\s*정답|전원\s*정답|정답\s*없음)"


def value(s: str, n: int):
    s = s.strip()
    if _NONE.search(s):
        return None
    if _ALL.search(s):
        return list(range(1, n + 1))
    got = [CIRCLED.index(c) + 1 if c in CIRCLED else int(c) for c in re.findall(rf"[{CIRCLED}]|\d+", s)]
    if not got or any(not 1 <= g <= n for g in got) or len(set(got)) != len(got):
        raise ParseError(f"정답을 읽을 수 없다: {s!r}")
    return got[0] if len(got) == 1 else got


def _pick_booklet(text: str, booklet: str | None) -> str:
    """'가책형' 'A형' 같은 줄로 나뉜 정답표에서 하나만. 책형 줄이 있는데 고르지 않으면 멈춘다."""
    heads = list(re.finditer(r"^.*?(?:책형\s*[:：]?\s*([가-하\dA-D])\b|([가-하\dA-D])\s*책?형)\s*\]?\s*$", text, re.M))
    if not heads:
        if booklet:
            raise ParseError(f"책형 {booklet} 을 찾지 못했다")
        return text
    labels = [m[1] or m[2] for m in heads]
    if booklet is None:
        if len(set(labels)) == 1:
            return text
        raise ParseError(f"책형이 여럿이다: {labels}. booklet 을 준다")
    if booklet not in labels:
        raise ParseError(f"책형 {booklet} 이 없다: {labels}")
    i = labels.index(booklet)
    return text[heads[i].end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]


_HEAD = re.compile(r"\s*(문\s*번(?:\s*호)?|문\s*항(?:\s*번\s*호)?|번\s*호|정\s*답|답|[가-하A-D]\s*(?:책?형)?(?=\s))?\s*(.*)$")


_PAIR_HEAD = re.compile(r"(?:\s*(?:문\s*번|문\s*항|번\s*호)\s+(?:정\s*답|답))+\s*")
_PAIR = rf"(\d{{1,3}})\s+({_ANS}|[1-5](?:,\s?[1-5])*)"


def _pairs(text: str, n: int) -> dict:
    """'문번 정답 문번 정답' 머리줄 아래의 '1 3 21 1' 줄. 번호와 정답이 번갈아 온다."""
    out, on = {}, False
    for line in text.split("\n"):
        if _PAIR_HEAD.fullmatch(line):
            on = True
        elif on and re.fullmatch(rf"(?:\s*{_PAIR})+\s*", line):
            for q, a in re.findall(_PAIR, line):
                _put(out, int(q), value(a, n))
        else:
            on = False
    return out


def _grid(text: str, n: int, booklet: str | None) -> dict:
    """'문번 1 2 3 …' 줄과 바로 아래 '정답 ② ③ …'(또는 '가 ② ③ …') 줄.

    줄 머리를 먼저 본다. '정답 1 2 3' 은 숫자가 이어져도 번호 줄이 아니다."""
    out, nums, labels_seen = {}, None, set()
    for line in text.split("\n"):
        head = _HEAD.match(line)
        label, rest = (head[1] or ""), head[2]
        kind = re.sub(r"\s", "", label)
        ints = [int(x) for x in re.findall(r"(?<!\S)\d{1,3}(?!\S)", rest)]
        if kind not in ("정답", "답") and not re.search(f"[{CIRCLED}]", line):
            run = len(ints) >= 3 and ints == list(range(ints[0], ints[0] + len(ints)))
            # 머리말 없는 '1 2 3' 이 번호 줄 바로 아래에서 번호를 잇지 않으면 정답 줄이다.
            if kind.startswith(("문", "번")) and ints or run and not label and (nums is None or max(ints) > 5 or ints[0] == nums[-1] + 1):
                nums = ints
                continue
        if nums is None:
            continue
        cells = re.findall(_ANS + r"|(?<!\S)[1-5](?!\S)", rest)
        if not cells:
            continue
        if kind not in ("", "정답", "답"):
            book = kind.replace("책형", "").replace("형", "")
            labels_seen.add(book)
            if booklet is None or book != booklet:
                continue
        if len(cells) != len(nums):
            raise ParseError(f"번호 {len(nums)}개에 정답 {len(cells)}개")
        for q, c in zip(nums, cells):
            _put(out, q, value(c, n))
        nums = None
    if not out and labels_seen:
        raise ParseError(f"책형이 여럿이다: {sorted(labels_seen)}. booklet 을 준다")
    return out


def _put(out: dict, q: int, v) -> None:
    if q in out and out[q] != v:
        raise ParseError(f"문 {q} 의 정답이 둘이다: {out[q]} · {v}")
    out[q] = v


def parse_answers(text: str, n: int, *, booklet: str | None = None, expect: int | None = None) -> dict:
    """가로 표, '1. ③' 짝, CSV(번호,정답)를 읽는다. expect 를 주면 1..expect 가 모두 있어야 한다."""
    text = normalize_answers(text)
    if re.match(r"\s*(?:subject|과목)\s*,", text):
        raise ParseError("과목 칸이 있는 정답표다. parse_subject_answers 로 읽는다")
    if re.match(r"\s*(?:q_num|문번|번호)\s*,", text):
        out: dict = {}
        for row in list(csv.reader(io.StringIO(text)))[1:]:
            if row:
                _put(out, int(row[0]), value(",".join(row[1:]), n))
    else:
        # 줄마다 책형이 붙은 표: '가 ① ②…' 또는 'B형 3 2 1'. '답'·'정답' 줄은 책형이 아니다.
        rows_labelled = bool(re.search(rf"^\s*[가나다라A-D]\s*(?:(?:책?형)?\s+[{CIRCLED}]|책?형(?:\s+[1-5]){{2,}}\s*$)", text, re.M))
        body = text if rows_labelled else _pick_booklet(text, booklet)
        out = _pairs(body, n) or _grid(body, n, booklet)
        if not out:
            for m in re.finditer(rf"(?<![\d제])(\d{{1,3}})\s*(?:번|[.．)])?\s*({_ANS})", body):
                _put(out, int(m[1]), value(m[2], n))
    if not out:
        raise ParseError("정답을 하나도 찾지 못했다. 그림으로 된 PDF 라면 'q_num,gold' CSV 로 적어 준다")
    if expect is not None and sorted(out) != list(range(1, expect + 1)):
        raise ParseError(f"정답이 1..{expect} 를 채우지 않는다: {len(out)}개")
    return out


def _subject_key(name: str) -> str:
    """'❍ 노동법(1)', '제1과목: 노동법(1)', '[노동법 1]' 을 같은 것으로."""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", re.sub(r"제\s*\d+\s*과목", "", name))


_CELL = rf"(?:[{CIRCLED}1-5](?:,[{CIRCLED}1-5])*)"
# '51 행정법 나 1 3 4 …': 연번, 과목, 책형, 1번부터의 정답. 열 번호 줄은 글로 뽑히지 않을 수 있다.
_ROW = re.compile(rf"\s*\d{{1,3}}\s+(\S.*?)\s+([가나다라A-D])\s+({_CELL}(?:\s+{_CELL}){{9,}})\s*")


def _matrix(text: str, n: int, subjects, booklet: str | None) -> dict | None:
    """과목마다 한 줄인 정답표. 그런 줄이 없으면 None."""
    rows = [m for line in text.split("\n") if (m := _ROW.fullmatch(line))]
    if not rows:
        return None
    out = {}
    for s in subjects:
        want = _subject_key(s)
        hits = [m for m in rows if want in (_subject_key(m[1]), _subject_key(re.sub(r"\(.*?\)", "", m[1])))]
        if booklet:
            hits = [m for m in hits if m[2] == booklet]
        if len({(m[1], m[2], m[3]) for m in hits}) != 1:
            raise ParseError(f"정답표에서 과목 {s!r} 의 줄을 하나로 고를 수 없다: {sorted({(m[1], m[2]) for m in hits})}")
        out[s] = {q: value(c, n) for q, c in enumerate(hits[0][3].split(), 1)}
    return out


def parse_subject_answers(text: str, n: int, subjects, *, booklet: str | None = None) -> dict | None:
    """과목마다 번호가 다시 시작하는 정답표 → {과목: {번호: 정답}}.

    'subject,q_num,gold' CSV 거나, 과목 이름만 적힌 줄(또는 '제N과목' 줄) 아래에 그 과목의 정답이 있는 글이어야 한다.
    과목 줄이 하나도 없으면 None. 일부 과목만 있으면 멈춘다."""
    text = normalize_answers(text)
    if (got := _matrix(text, n, subjects, booklet)) is not None:
        return got
    if re.match(r"\s*(?:subject|과목)\s*,", text):
        out: dict = {}
        for row in list(csv.reader(io.StringIO(text)))[1:]:
            if row:
                _put(out.setdefault(row[0].strip(), {}), int(row[1]), value(",".join(row[2:]), n))
    else:
        keys = {_subject_key(s): s for s in subjects}
        blocks, cur = {}, None
        for line in text.split("\n"):
            # '과목 헌법 책형 ㉯ 책형', '영역 언어논리 책형 …' 꼴의 표 머리
            titled = re.match(r"\s*(?:과\s*목|영\s*역)\s+(.+?)(?:\s+책\s*형.*)?$", line)
            k = _subject_key(titled[1] if titled else line)
            if k in keys and not re.search(f"[{CIRCLED}]", line):
                cur = blocks.setdefault(keys[k], [])
            elif titled or re.match(r"\s*제\s*\d+\s*과목", line):
                cur = None
            elif cur is not None:
                cur.append(line)
        if not blocks:
            return None
        out = {s: parse_answers("\n".join(b), n, booklet=booklet) for s, b in blocks.items()}
    if missing := [s for s in subjects if s not in out]:
        raise ParseError(f"정답표에 없는 과목: {missing}")
    return out


def normalize_answers(text: str) -> str:
    """정답표에서는 숫자만 있는 줄이 쪽 번호가 아니라 값일 수 있으므로 줄을 지우지 않는다."""
    keep = [re.sub(r"\s+", " ", x.replace("\u00a0", " ")).strip() for x in re.split(r"[\n\f]", text)]
    return "\n".join(x for x in keep if x)


__all__ = ["parse_answers", "parse_subject_answers", "value", "normalize"]
