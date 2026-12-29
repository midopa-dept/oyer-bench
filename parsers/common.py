"""시험지 글 → 문항. PDF 에서 뽑은 글과 붙여넣은 글을 같은 방식으로 읽는다."""
import re
import unicodedata

CIRCLED = "①②③④⑤"
_DINGBAT = str.maketrans("➀➁➂➃➄❶❷❸❹❺", CIRCLED * 2)


class ParseError(ValueError):
    pass


# 쪽 머리말·꼬리말. 줄 전체가 맞을 때만 지운다.
NOISE = [re.compile(p) for p in (
    r"\s*[-–—]?\s*\d{1,3}\s*[-–—]?\s*", r"\s*\d{1,3}\s*/\s*\d{1,3}\s*", r"20\d\d년도?\s*.{0,60}\(\s*\d+\s*[-–]\s*\d+\s*\)\s*",
    r"\s*(?:20\d\d년도?\s.*)?(?:[가-힣A-Z]\s*책형|[AB]\s*형|\d\s*책형)\s*(?:\d+\s*쪽|전체\s*\d+\s*쪽)?\s*", r".{0,40}책형\s+\d+\s*쪽\s*", r"\s*\d+\s*쪽\s*")]


# 과목 마지막 문항의 선지에 딸려 오는 시험지 끝 표시. 앞에 '[보기]' 줄이 붙어 나오기도 한다.
_FOOTER = re.compile(r"(?:\n\[보기\]\s*)?\n?이하부터는\s*여백입니다\.?\s*$")


def strip_footer(text: str) -> str:
    """끝에 붙은 '이하부터는 여백입니다'만 뗀다. 없으면 그대로 돌려준다."""
    out, found = _FOOTER.subn("", text)
    return out.rstrip() if found else text


def normalize(text: str) -> str:
    """글자 꼴을 고르고 쪽 표시를 지운다. ㄱㄴㄷ 이 바뀌지 않도록 NFC 만 쓴다."""
    text = unicodedata.normalize("NFC", text).translate(_DINGBAT)
    text = re.sub(r"[\u00a0\u2009\u3000\t]", " ", text).replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    lines = [re.sub(r" {2,}", " ", x).strip() for x in text.split("\n")]
    return "\n".join(x for x in lines if x and not any(p.fullmatch(x) for p in NOISE))


def join_wrapped(lines: list[str]) -> str:
    """줄바꿈을 빈칸으로 잇되, 보기·자료 표시와 ㄱㄴㄷ 은 새 줄로 둔다. PDF 가 낱말 중간에서 끊은 곳은 되살릴 수 없다."""
    out = ""
    for x in lines:
        fresh = re.match(r"(?:[ㄱ-ㅎ]\s*[.．]|[○◦•∙※]|\[|<|〈|-\s|\(\s?[가-하]\s?\))", x)
        out += ("" if not out else "\n" if fresh else " ") + x
    return re.sub(r"[｢「]\s+", "「", re.sub(r"\s+[｣」]", "」", out)).replace("｢", "「").replace("｣", "」").strip()


def choice_marks(body: str, n: int) -> list[int] | None:
    """①…n 이 순서대로 나오는 자리. 발문에 ① 이 먼저 나올 수 있으므로 끝에서 가장 가까운 온전한 묶음을 쓴다."""
    want = CIRCLED[:n]
    ones = [m.start() for m in re.finditer(r"(?:(?<=\s)|^)①", body)]
    for start in reversed(ones):
        at, ok = [start], True
        for c in want[1:]:
            # 표시 앞은 빈칸이나 줄바꿈이어야 한다: '제1항②' 같은 인용을 선지로 보지 않는다.
            m = re.compile(r"(?<=\s)" + c).search(body, at[-1] + 1)
            if not m:
                ok = False
                break
            at.append(m.start())
        if ok:
            return at
    return None


_Q = re.compile(r"^(?:문\s*)?(\d{1,3})\s*(?:[.．]|\)|번)\s*(?=\S)|^문\s*(\d{1,3})\s*[.．]?\s*$|^(\d{1,3})\s*[.．]\s*$", re.M)
# 묶음 지문의 머리줄. '※ …(문 1～문 2)', '[1~2]', '다음 글을 읽고 물음에 답하시오 (1~2)'.
_SHARED = re.compile(r"^(?:[※\[【]|(?=.*(?:읽고|답하|물음에))(?:다음|아래)).*?(?:문\s*)?(\d{1,3})\s*번?\s*[~～∼\-–]\s*(?:문\s*)?(\d{1,3})\s*번?.*$", re.M)
# 범위 번호가 없는 묶음 지문. 어느 문항의 것인지 알 수 없으므로 조용히 버리지 않고 멈춘다.
_UNRANGED = re.compile(r"^※(?!.*\d\s*번?\s*[~～∼\-–]).*(?:다음|아래).{0,20}(?:글|지문|사례|사안|사실관계|자료|대화).*(?:읽고|답하|물음).*$", re.M)
_SECTION = re.compile(r"^제\s*\d+\s*과목\s*[:：.]?\s*(.+?)\s*$", re.M)


def _first_group(body: str, n: int, start: int, end: int) -> int | None:
    """start 뒤에서 ①…n 이 처음으로 다 나오는 묶음의 ① 자리. 끝(end)을 넘으면 없음."""
    for one in re.compile(r"(?:(?<=\s)|^)①", re.M).finditer(body, start, end):
        at = one.start()
        for c in CIRCLED[1:n]:
            m = re.compile(r"(?<=\s)" + c).search(body, at + 1, end)
            if not m:
                break
            at = m.start()
        else:
            return one.start()
    return None


def _starts(text: str, n: int) -> list[tuple[int, int, int]]:
    """(번호, 줄의 시작, 발문의 시작).

    첫 문항: 선지 한 묶음이 '다음 번호' 줄보다 앞에 있는 번호 줄이다. 문서 끝까지 뒤지면 표지의 유의사항 '1. 2.' 가 1번이 된다.
    그 뒤: 앞 문항의 선지가 다 나온 뒤의 '다음 번호'만 새 문항으로 본다."""
    found = [(int(m[1] or m[2] or m[3]), m.start(), m.end()) for m in _Q.finditer(text)]
    # 물음표가 있는 번호 줄이 발문이다. 유의사항이나 발문 속 목록에는 보통 없다.
    asks = [bool(re.search(r"[?？]", text[q[2]:found[i + 1][1] if i + 1 < len(found) else len(text)])) for i, q in enumerate(found)]
    first = None
    for i, (num, _, at) in enumerate(found):
        end = next((found[j][1] for j in range(i + 1, len(found)) if found[j][0] == num + 1 and (asks[j] or not asks[i])), len(text))
        group = _first_group(text, n, at, end)
        if group is None:
            continue
        # 물음표 없는 번호 줄과 선지 사이에 같거나 앞선 번호의 발문이 있으면 그쪽이 진짜 시작이다.
        if not asks[i] and any(found[j][0] <= num and asks[j] and found[j][1] < group for j in range(i + 1, len(found))):
            continue
        first = i
        break
    if first is None:
        return []
    num = found[first][0]
    if num > 1 and any(q[0] == num - 1 for q in found[:first]):
        raise ParseError(f"첫 문항을 정할 수 없다: 문 {num} 앞에 문 {num - 1} 줄이 있는데 선지를 찾지 못했다")
    # 물음표 없는 번호 줄을 골랐는데 뒤에 같은 번호의 발문이 또 있으면 어느 쪽인지 알 수 없다.
    if not asks[first] and any(found[j][0] == num and asks[j] and _first_group(text, n, found[j][2], len(text)) is not None for j in range(first + 1, len(found))):
        raise ParseError(f"첫 문항을 정할 수 없다: 문 {num} 줄이 여럿이다")
    out = [found[first]]
    for q in found[first + 1:]:
        if q[0] == out[-1][0] + 1 and choice_marks(text[out[-1][2]:q[1]], n):
            out.append(q)
    last = out[-1]
    for i, q in enumerate(found):
        # 마지막 문항의 선지가 다 끝난 뒤에 발문과 선지가 또 있으면, 번호가 끊겼거나 다시 시작한 것이다. 조용히 버리지 않는다.
        if q[1] > last[1] and asks[i] and choice_marks(text[last[2]:q[1]], n) and _first_group(text, n, q[2], len(text)) is not None:
            raise ParseError(f"문 {last[0]} 뒤에서 번호가 끊겼거나 다시 시작한다: 문 {q[0]} 를 이어 읽지 못한다")
    return out


def split_questions(text: str, n: int) -> list[dict]:
    """[{q_num, stem, choices}]. 번호가 건너뛰거나 선지가 모자라면 멈춘다."""
    starts = _starts(text, n)
    if not starts:
        raise ParseError("문항을 찾지 못했다")
    shared: list[tuple[int, int, str]] = []
    preamble = text[:starts[0][1]]
    if lead := lead_passage(preamble, starts[0][0]):
        shared.append(lead)
    elif _UNRANGED.search(preamble):
        raise ParseError(f"문 {starts[0][0]} 앞의 묶음 지문에 문항 범위가 없다")
    out = []
    for i, (num, _, at) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(text)
        body = text[at:end]
        marks = choice_marks(body, n)
        if marks is None:
            raise ParseError(f"문 {num}: 선지 {n}개를 찾지 못했다")
        # 마지막 선지 뒤에 붙은 '※ (문 16～문 17)' 묶음 지문은 다음 문항들의 것이다.
        tail = body[marks[-1]:]
        m = _SHARED.search(tail)
        if m and num < int(m[1]) <= int(m[2]) <= int(m[1]) + 5:
            shared.append((int(m[1]), int(m[2]), join_wrapped(tail[m.start():].strip().split("\n"))))
            body = body[:marks[-1] + m.start()]
        elif _UNRANGED.search(tail):
            raise ParseError(f"문 {num} 뒤의 묶음 지문에 문항 범위가 없다")
        cuts = [*marks, len(body)]
        choices = {str(k + 1): strip_footer(join_wrapped(body[cuts[k] + 1:cuts[k + 1]].strip().split("\n"))) for k in range(n)}
        if empty := [k for k, v in choices.items() if not v]:
            raise ParseError(f"문 {num}: 빈 선지 {empty}")
        stem = join_wrapped(body[:marks[0]].strip().split("\n"))
        if passage := next((p for a, b, p in shared if a <= num <= b), None):
            stem = passage + "\n\n" + stem
        out.append({"q_num": num, "stem": stem, "choices": choices})
    return out


def lead_passage(preamble: str, first: int) -> tuple[int, int, str] | None:
    """첫 문항 앞의 묶음 지문을 (첫 번호, 끝 번호, 지문)으로. preamble 은 첫 문항 줄 앞의 글이다."""
    for m in reversed(list(_SHARED.finditer(preamble))):
        a, b = int(m[1]), int(m[2])
        if a == first and a <= b <= a + 5:
            return a, b, join_wrapped(preamble[m.start():].strip().split("\n"))
    return None


def drop_headers(text: str, names) -> str:
    """'행정법', '행정학개론(지방자치행정 포함)' 처럼 과목 이름만 적힌 줄을 지운다. 바로 뒤가 문항 번호일 때만."""
    want = {re.sub(r"\s", "", x) for x in names}
    lines = text.split("\n")
    keep = [x for i, x in enumerate(lines) if not (i + 1 < len(lines) and re.sub(r"\s|\([^()]*\)$", "", x) in want and re.match(r"(?:문\s*)?\d{1,3}\s*[.．)]", lines[i + 1]))]
    return "\n".join(keep)


def sections(text: str) -> list[tuple[str | None, str]]:
    """'제1과목: 노동법(1)' 줄로 나눈 (과목, 글). 그런 줄이 없으면 하나로 낸다."""
    heads = list(_SECTION.finditer(text))
    if not heads:
        return [(None, text)]
    return [(m[1].strip(), text[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]) for i, m in enumerate(heads)]


def parse_text(text: str, n: int, *, subject: str | None = None, ranges=None, expect: int | None = None) -> list[dict]:
    """[{subject, q_num, stem, choices}]. ranges 는 [(과목, 첫 번호, 끝 번호)] — 과목 줄이 없는 시험지에 쓴다."""
    out = []
    text = normalize(text)
    if ranges:
        text = drop_headers(text, [s for s, _, _ in ranges])
    for name, body in sections(text):
        qs = split_questions(body, n)
        for q in qs:
            sub = next((s for s, a, b in ranges or () if a <= q["q_num"] <= b), None) or subject or name
            if not sub:
                raise ParseError("과목을 알 수 없다. subject 나 ranges 를 준다")
            out.append({"subject": sub, **q})
    keys = [(q["subject"], q["q_num"]) for q in out]
    if len(set(keys)) != len(keys):
        raise ParseError("같은 과목에 같은 번호가 두 번 나온다")
    if expect is not None and len(out) != expect:
        raise ParseError(f"문항이 {expect}개가 아니라 {len(out)}개다")
    return out
