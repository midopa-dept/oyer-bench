"""Offline O/X v2. Rebuild from local snapshots, or use --check for read-only verification."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT.parent / "archive/legal_archive.db"
SEARCH = ROOT.parent / "index/legal_search_20270101-c.db"
OUT = ROOT / "data/oyer_ox_v2.jsonl"
AS_OF = "2026-12-29"
LICENSE = "CC-BY-4.0"
LAWS = "민법|상법|민사소송법|형법|형사소송법|대한민국헌법|행정소송법|행정절차법|국가배상법|민사집행법|부동산등기법|주택임대차보호법|상가건물 임대차보호법|근로기준법|행정기본법|헌법재판소법|어음법|수표법|채무자 회생 및 파산에 관한 법률|행정심판법|질서위반행위규제법|개인정보 보호법|특허법".split("|")
LAW_IDS = {1, 2, 14}
CASE_IDS = {4, 5, 6, 7, 8, 10, 15}
LIMITS = {"statute": 1200, "precedent": 1000}


def sha(s):
    return sha256(s.encode()).hexdigest()


def compact(s):
    return "".join(s.split())


def dump(rows):
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def connect(db, archive=False):
    suffix = "?mode=ro" + ("&immutable=1" if archive else "")
    con = sqlite3.connect(Path(db).resolve().as_uri() + suffix, uri=True)
    con.execute("pragma query_only=on")
    con.execute("pragma mmap_size=3000000000")
    return con


def sources(db):
    codes = dict(db.execute("SELECT source_id,code FROM sources"))
    ids = defaultdict(set)
    for h, sid in db.execute("SELECT raw_sha256,source_id FROM raw_documents"):
        ids[h].add(sid)
    return codes, ids


def origin(raw, codes, ids, allowed):
    if not ids[raw] or not ids[raw] <= allowed:
        raise ValueError("Missing or restricted source")
    sid = min(ids[raw])
    if re.search("openrail|hf/prec", codes[sid], re.I):
        raise ValueError("Restricted source")
    return dict(source_id=sid, source=codes[sid], raw_sha256=raw)


# Check every effective statute, including those outside the sampling frame.
def statutes(db, codes, ids):
    for law, art, title, body, digest, start, raw in db.execute("""
        SELECT name,article,title,body,body_sha256,effective_from,raw_sha256
        FROM statute_versions JOIN statutes USING(statute_id)
        WHERE effective_from<=? AND (effective_to IS NULL OR effective_to>?)
        ORDER BY name,sort,article,version_id""", (AS_OF, AS_OF)):
        if not ids[raw] or not ids[raw] <= LAW_IDS:
            if law in LAWS:
                raise ValueError((law, art))
            continue
        if sha(body) != digest:
            raise ValueError("Article hash mismatch")
        yield body, dict(source_type="statute", law_name=law, article=art,
                         article_title=title or "", body_sha256=digest, effective_from=start,
                         **origin(raw, codes, ids, LAW_IDS))


# An issue tagged 법정의견 can include several appended opinions. Cut at the
# first justice heading even if a name, a long issue caption or Hanja follows.
OPINION = re.compile(
    r"재\s*판\s*관|裁\s*判\s*官|(?:反對|別個|補充|少數|違憲|合憲)?意\s*見"
    r"|(?:반\s*대|별\s*개|보\s*충|소\s*수|개별|결론을\s*같이하는|인용|기각|각하|합헌|위헌|헌법\s*불합치)\s*의\s*견"
    r"|(?:일부|한정)\s*(?:위헌|합헌)|(?:[0-9]+\s*인|의)\s*의\s*견")
FRAGMENT = re.compile(r"^\s*(?:의|에|에서|은|는|을|를|으로|로|경우에|만일)\s|[/／]|어렵고|(?<![가-힣])법\s*제\d|이지[, ]+.*아니다\.")


def opinion_parts(text):
    marker = OPINION.search(text)
    return (text[:marker.start()], text[marker.start():]) if marker else (text, "")


def court_summary(holdings, structure):
    """Reject missing summaries and split decisions with no locatable boundary."""
    head, tail = opinion_parts(holdings or "")
    labels = json.loads(structure)
    main = {"법정의견", "다수의견"}
    if labels and (labels[0] not in main or (set(labels) - main and not tail)):
        return "", ""
    return head, tail


def precedents(db, index, codes, ids):
    # Neither database-local row ids nor a docket number alone identify a decision.
    decisions = {(c, n, d): (i, h) for i, c, n, d, h in db.execute("""
        SELECT decision_id,court,case_no,decision_date,raw_sha256 FROM decisions""")
        if ids[h] and ids[h] <= CASE_IDS}
    summaries = {did: court_summary(holdings, structure)
                 for did, holdings, structure in db.execute("""
                     SELECT decision_id,holdings,opinion_structure FROM decisions
                     WHERE court='헌법재판소'""")}
    units = {(i, h) for i, h in db.execute("""SELECT decision_id,holding FROM issue_units
             WHERE opinion_type IN ('법정의견','다수의견')""")}
    for court, case, date, uid, holding in index.execute("""
        SELECT p.court,p.case_no,p.decided_on,u.id,u.holding
        FROM issue_units u JOIN precedents p ON p.id=u.prec_id
        WHERE p.overruled_by IS NULL AND p.decided_on BETWEEN '1978-01-01' AND ?
        AND u.opinion_type IN ('법정의견','다수의견') AND length(u.holding)>=60
        ORDER BY u.id""", (AS_OF,)):
        key = court, case, date
        if key not in decisions or court not in ("대법원", "헌법재판소"):
            continue
        did, raw = decisions[key]
        if not re.fullmatch(r"\d{2,4}(?:다|다카|도|두|누|마|모|후|므|헌[가-힣])\d+", case):
            continue
        if (did, holding) not in units:
            continue
        body, excluded = holding, ""
        summary = None
        if court == "헌법재판소":
            body, excluded = opinion_parts(holding)
            summary, tail = summaries[did]
            if not summary:
                continue
            excluded += "\n" + tail
        if re.search(r"^\s*의\s*경우|\s[/／]\s", body):
            continue
        # Preserve the digest of the original issue, not the truncated prefix.
        src = dict(source_type="precedent", court=court, case_no=case, decided_on=date,
                   effective_from=date, issue_id=uid, decision_id=did,
                   body_sha256=sha(holding), article=None, **origin(raw, codes, ids, CASE_IDS))
        yield body, summary, compact(excluded), src


# Only first sentences of statute paragraphs. Do not detach provisos or depend on a previous paragraph.
HEAD = re.compile(r"^제\d+조(?:의\d+)?\s*(?:\([^)]*\))?\s*")
RELATIVE = re.compile(
    r"전\s?\d*\s?[항조]|각\s?[호항]|(?<!조)(?<!\d)제\d+항|이 경우|이 때|이때|본문|단서|전단|후단|다음|동항|동조|같은 [조항법]"
    r"|이 [조절장편관]|본 ?[조절장편관]|위의|위 |전문|후문|[<>\[\]]|별표|부칙|[도한] 같다\.$"
    r"|^(?:그러|다만|단[,\s]|이는|이에|이를|또|그|이\s(?!법|헌법)|\d+\.|[가-하]\.)")
TRAPS = re.compile(
    r"아니[한할하되]|아닌|않|못|없|아니면|아니고|불구하고|예외|반드시|만으로|단순히|특별한|단지|곧바로"
    r"|의견에|폐지되기 전|한하여|한해서|때만|경우에만|때에만|에 한해|에만 |야만 |야 .*할 수|도록 $|한한다|비로소|한편|만을 |만이 |오직")
CONTEXT = re.compile(
    r"원심|원판결|이 ?사건|피고|원고|청구인|항소심|상고|(?<![가-힣])갑|(?<![가-힣])병(?:은|이|의|이란)|(?:^|\s)[을병정](?:이|가|을|를|은|는|에게|의|과|와|로|에|\s)|(?<![가-힣])위 |앞서|이 경우|이러한|이와 같|위와 같|따라서|그러므로|심판대상|대상조항|당해|해당 조항|해당 법률|그와 같|사안|이유로|한 사례|볼 여지|아닌 한|않는 한|불구하고|예외적|반드시|만으로|단순히|특별한|단지|곧바로|한하여|경우에만|아니면|다만|아니라|없이는|않으면|불과|오로지|이하 |[<>…○甲乙丙①-⑳\[\]\n]|^(?:이에|이 |그|또|전 |그러|하지만|다음|한편|결국|나아가|또한|및 |다시|즉|반면|먼저|가령|동법|같은|위 |이는|이를|특히|이때|이른바|이들|여기|예컨대|[가-힣]\.)"
    r"|^(?:가령|그러|그|전술|관련|해당|후자|전자|다른|둘째|첫째|결국|특히|만약|이상|이른바|위와|한편|아울러|또는|내지|마찬가지|가사|뿐만|그렇|이같|이로|본 |이하|즉|다음)|전항|동법|위법한 이|이들|해당 규정|동 조|동조|이때|이 때|본건|본안사건|각하한|소외|공소외|종전의 판례|(?<![가-힣])이 법|이 조항"
    r"|^(?:바꾸어|이를테면|요컨대|다시 말해|같은|그런|이것|이런|저런|이렇|이같|더구나|더욱|위의|본래 |당초 |그렇|이로|동일한 이유|이 점|앞의|또한|이로써|한편|다시|그|이상의|이른|나아가|위와|이하|위 각|[0-9]+\.|대체로 이)|지 말|하였다고|전혀|결코|적어도|기록에|당사자 사이에 다툼|구체적 사정|특수한 사정|인정한 것|정당하다|해당한다고 본|소속의|회사로서는|주식회사 [가-힣]+지점|원판시|항고인|채권자 갑|[0-9]+만 ?원|[0-9]+시경|법원이 한|의 사례 |[0-9]+회나|명이 모여|조항|쟁점|지정상품|출원상표|인용상표|출원서비스표|선등록|출원발명|[a-zA-Z]{2}|^법의 |^오히려|^단서|^다른|그 밖에|그 결과|나머지|여기에|그와 같은|각 규정|이 규정|이 부분|그러한 경우|저러한|해당조문|동 규정|본래의 의미|당시의|이와같이|이 조문|그 결정|이 결정|이 판결|위 조항|여기서|앞에서|위 규정|본건|재판관|다수의견|법정의견|반대의견|별개의견|보충의견|이와 |해당조항|입법자는|당해|해당조문|이 사건|\b위와|심판대상|각 조항|본 조항|조항은|조항이|법률조항은|법률조항이|판시|사실관계|구 [가-힣]+법|같은 법|해당 사건|이상과|그러나|그러므로|그러하다|이처럼|[A-Z]씨|[가-힣]모씨")
NEGATIVE = re.compile(r"아니|아닌|안 된|않|없|못|아닐|아님|아니라|부정할|무효라고|위법하지|여지가|한정하여|경우라면|에 한해|로서만|설령|비록|더라도|이더라도|라고 하더라도")
PII = re.compile(r"/(?:Users|Volumes)/|[\w.+-]+@[\w.-]+\.\w+|(?<![a-z0-9])\d{6}[- ]?[1-8]\d{6}(?![a-z0-9])|(?<![a-z0-9])01[016789][- ]?\d{3,4}[- ]?\d{4}(?![a-z0-9])|[○〇●□]|홍길동")


def standalone(s):
    return (s.endswith("다.") and not PII.search(s)
            and s.count("(") == s.count(")") and s.count('"') % 2 == 0
            and s.count("“") == s.count("”") and s.count("‘") == s.count("’")
            and not re.search(r"다\..|다\([^)]*\)\. |[;…]|[①-⑳]", s))


def article_sentences(body):
    for line in HEAD.sub("", body.strip(), count=1).splitlines():
        m = re.match(r"^\s*([①-⑳]?)\s*", line)
        line = line[m.end():]
        s, end, tail = line.partition("다.")
        s += end
        if (18 <= len(s) <= 180 and standalone(s) and not RELATIVE.search(s)
                and not re.match(r"^(?:말로|서면으로|구두로) 하는 경우", s)
                and not re.match(r"\s*(다만|단,|그러나)", tail)):
            yield s, m[1]


def field(case, s):
    if "헌" in case:
        return "헌법"
    if re.search("도|감도|모|초기", case):
        return "형사"
    if re.search("두|누|구|아|무", case):
        return "행정"
    if "후" in case:
        return "특허"
    if re.search("(?<![가-힣])상법|상행위|상사채|보험|주식|주주|이사회|대표이사|어음|수표|운송인|회사|상인", s):
        return "상사"
    return "민사"


def pairs(cat, one, *others):
    return [(cat, one, other) for other in others]


LAW_PAIRS = [
    *pairs("effect_direction", "효력이 있다", "효력이 없다"),
    *pairs("effect_direction", "그 효력이 생긴다", "그 효력을 잃는다"),
    *pairs("presumption_deeming", "로 추정한다", "로 본다"),
    *pairs("application_exclusion", "적용한다", "적용하지 아니한다"),
    *pairs("duty_prohibition", "하여야 한다", "하여서는 아니 된다", "하여서는 아니된다"),
    *pairs("permission", "할 수 있다", "할 수 없다", "하지 못한다"),
    *pairs("duty_discretion", "하여야 한다", "할 수 있다"),
]
CASE_PAIRS = [
    *pairs("possibility", "할 수 있다", "할 수 없다"),
    *pairs("interpretation", "볼 수 있다", "볼 수 없다"),
    *pairs("possibility", "될 수 있다", "될 수 없다"),
    *pairs("possibility", "을 수 있다", "을 수 없다"),
    *pairs("possibility", "할 수 있는 것이다", "할 수 없는 것이다"),
    *pairs("possibility", "할 수 있다고 할 것이다", "할 수 없다고 할 것이다"),
    *pairs("interpretation", "볼 수 있다고 할 것이다", "볼 수 없다고 할 것이다"),
    *pairs("possibility", "질 수 있다", "질 수 없다"),
    *pairs("possibility", "줄 수 있다", "줄 수 없다"),
    *pairs("possibility", "갈 수 있다", "갈 수 없다"),
    *pairs("possibility", "둘 수 있다", "둘 수 없다"),
    *pairs("possibility", "설 수 있다", "설 수 없다"),
    *pairs("duty", "의무가 있다", "의무가 없다"),
    *pairs("duty", "권리가 있다", "권리가 없다"),
    *pairs("duty", "의무를 진다", "의무를 지지 않는다", "의무를 지지 아니한다"),
    *pairs("duty", "필요가 있다", "필요가 없다"),
    *pairs("liability", "책임이 있다", "책임이 없다"),
    *pairs("effect_direction", "효력이 있다", "효력이 없다"),
    *pairs("validity", "유효하다", "무효이다", "무효다"),
    *pairs("duty", "하여야 한다", "할 필요가 없다", "할 필요는 없다", "하여서는 아니 된다"),
    *pairs("possibility", "수 있다", "수 없다"),
    *pairs("possibility", "수 있는 것이다", "수 없는 것이다"),
    *pairs("possibility", "수 있다고 할 것이다", "수 없다고 할 것이다"),
    *pairs("scope", "대상이다", "대상이 아니다"),
    *pairs("scope", "대상에 해당한다", "대상에 해당하지 않는다", "대상에 해당하지 아니한다"),
    *pairs("doctrine", "하는 것이다", "하는 것이 아니다", "하는 것은 아니다"),
    *pairs("doctrine", "되는 것이다", "되는 것이 아니다", "되는 것은 아니다"),
    *pairs("doctrine", "한 것이다", "한 것이 아니다"),
    *pairs("doctrine", "인 것이다", "인 것이 아니다"),
    *pairs("doctrine", "있는 것이다", "있는 것이 아니다"),
    *pairs("qualification", "이다", "이 아니다"),
    *pairs("scope", "대상이 된다", "대상이 되지 않는다", "대상이 되지 아니한다"),
]
for name in ("해당", "성립", "구성", "부담", "존재", "위반", "위배", "인정", "적용", "허용", "포함", "발생", "소멸", "해석", "진행", "저촉", "침해"):
    for pos, neg in (("한다", "하지"), ("된다", "되지")):
        CASE_PAIRS += pairs(name, name + pos, name + neg + " 않는다", name + neg + " 아니한다")

PERIOD = re.compile(r"(\d+)(년|개월|월|일|주일|주간|주)(?=\s?(?:이내|내에|내로|간|이상|동안|전|이 |을 |의 |안에|까지|이전|부터))")
STEPS = {"년": [1, 2, 3, 5, 10, 20, 30], "개월": [1, 2, 3, 6], "월": [1, 2, 3, 6],
         "일": [3, 5, 7, 10, 14, 15, 20, 30, 60, 90], **{k: [1, 2, 3, 4] for k in ("주일", "주간", "주")}}


def periods(s, body):
    bare = re.sub(r"제\d+조(?:의\d+)?(?:제\d+항)?(?:제\d+호)?", "", s)
    m = PERIOD.search(bare)
    if (not m or len(re.findall(r"\d+", bare)) != 1 or s.count(m[0]) != 1
            or re.search(r"징역|금고|벌금|구류|자격정지|자격상실|과료|과태료|사형|무기|세 이상|세가|[일이삼사오육칠팔구십백]\s?(?:년|개월|주)", bare)):
        return
    unit = m[2]
    values = STEPS[unit]
    if int(m[1]) in values:
        for n in values:
            token = str(n) + unit
            if (abs(values.index(n) - values.index(int(m[1]))) == 1
                    and not re.search(r"(?<!\d)" + token, compact(body))):
                yield "period_number", m[0], token, s.replace(m[0], token)


def changes(s, body, case):
    if not case:
        yield from periods(s, body)
    for cat, a, b in CASE_PAIRS if case else LAW_PAIRS:
        for old, new in ((a, b), (b, a)):
            if not s.endswith(old + ".") or s.count(old) != 1:
                continue
            stem = s[:-len(old)-1]
            if TRAPS.search(stem) or re.search(r"아니$|한하여|하도록 $|아니면|(?<![가-힣])못 $", stem):
                continue
            if case:
                if cat == "doctrine" and re.search(r"항상|당연|모두|모든|언제나|일률|일체|일반적|바로 |반면|통상|일방|언제든|무조건|더욱|전적으로|전부|일단|이유|불과|충분|당연히", stem):
                    continue
                if NEGATIVE.search(stem) or stem.endswith(("무효라고 ", "부정", "무효라고도 ", "다고는 ", "라고는 ")):
                    continue
                if old.startswith("수 ") and (not stem.endswith(" ") or
                        any(s.endswith(t + ".") for _, left, right in CASE_PAIRS
                            for t in (left, right) if not t.startswith("수 "))):
                    continue
                if cat == "qualification" and (not re.search(r"[가-힣]{2}$", stem)
                        or not (ord(stem[-1]) - 0xAC00) % 28
                        or re.search(r"것$|적$|위함$|때문$|뿐$|따름$|대상$|뿐만|일반$|지가 $", stem)):
                    continue
            elif (cat == "duty_discretion" and re.search(
                    r"대항$|취소$|명확$|달$|공정$|적합$|성실$|상당$|충분$|정확$|동일$|타당$|필요$|있는 자가 제기$|가능$|적법$|정당$|하자$|적당$", stem)):
                continue
            if cat == "effect_direction" and "장래에 대하여" in s:
                continue
            yield cat, old, new, stem + new + "."


def pool(db, index):
    codes, ids = sources(db)
    rows, seen, arts = [], Counter(), set()
    for body, src in statutes(db, codes, ids):
        if src["law_name"] not in LAWS:
            continue
        key = src["law_name"], src["article"]
        if key in arts:
            raise ValueError("Overlapping versions")
        arts.add(key)
        for s, para in article_sentences(body):
            seen[compact(s)] += 1
            for cat, a, b, flip in changes(s, body, False):
                if compact(flip[:-1]) not in compact(body):
                    rows.append((cat, a, b, s, flip, dict(src, paragraph=para)))
    for body, summary, excluded, src in precedents(db, index, codes, ids):
        for sentence in re.split(r"(?<=다\.)\s+", body):
            s = re.sub(r"^(?:\d{1,2}\.\s*|\((?:\d+|[가-하])\)\s*|[가-하]\.\s*)(?=[가-힣‘“\"'])", "", sentence)
            tail = body[body.find(sentence)+len(sentence):]
            if FRAGMENT.search(s):
                continue
            if summary is not None and (s not in summary or compact(s) in excluded):
                continue
            if (not 60 <= len(s) <= 240 or not standalone(s) or CONTEXT.search(s) or not re.search(r"[가-힣][은는이가](?:\s|,)", s)
                    or re.match(r"\s*(다만|그러나|단,)", tail)):
                continue
            seen[compact(s)] += 1
            for cat, a, b, flip in changes(s, body, True):
                rows.append((cat, a, b, s, flip, dict(src, law_name=field(src["case_no"], s))))
    return [row for row in rows if seen[compact(row[3])] == 1]


def key_of(src):
    return src.get("case_no") or (src["law_name"], src["article"])


def stem_of(row):
    # U+318D is a word character in Python, unlike U+00B7.
    return re.sub(r"[\Wㆍ·]", "", row[3].replace(row[1], "", 1))


def pick(rows, kind):
    # One block = two distinct originals per direction, one O and one X each.
    # Process scarce contrasts before the large modal-verb buckets.
    groups = defaultdict(lambda: defaultdict(list))
    for row in sorted(rows, key=lambda r: sha(r[3])):
        cat, a, b, _, _, src = row
        if src["source_type"] == kind:
            groups[cat, *sorted((a, b))][a].append(row)
    stems = {r[3]: stem_of(r) for r in rows}
    used, counts, topics, result = set(), Counter(), Counter(), []
    caps = {"doctrine": 15, "qualification": 12, "permission": 70, "duty_discretion": 155, "possibility": 190}
    for group in sorted(groups, key=lambda k: (k[0] == "qualification", caps.get(k[0], 0), k)):
        cat, a, b = group
        for _ in range(caps.get(cat, 100)):
            block = []
            for token in (a, b):
                for n in range(2):
                    available = (r for r in groups[group][token] if stems[r[3]] not in used and counts[key_of(r[-1])] < 2)
                    def rank(r):
                        src = r[-1]
                        return (topics[src["law_name"]], counts[key_of(src)], -int(src["effective_from"][:4]))
                    row = min(available, key=rank, default=None)
                    if not row:
                        break
                    used.add(stems[row[3]])
                    counts[key_of(row[-1])] += 1
                    topics[row[-1]["law_name"]] += 1
                    block.append(row)
                if len(block) % 2 or not block:
                    break
            if len(block) != 4:
                for row in block:
                    used.remove(stems[row[3]])
                    counts[key_of(row[-1])] -= 1
                    topics[row[-1]["law_name"]] -= 1
                break
            for j in (0, 2):
                x = int(sha(block[j][3])[-1], 16) % 2
                result.extend((block[j+i], "X" if i == x else "O") for i in range(2))
    return result


def corpus_hits(db, index, targets):
    """Exact whitespace-insensitive substring search. Every target ends at its first 다."""
    ends = defaultdict(list)
    for x in targets:
        key = compact(x)
        if not key.endswith("다.") or key.count("다.") != 1:
            raise ValueError("Not a single sentence")
        ends[key[:-2][-12:]].append(key[:-2])
    hits = set()
    for con, query in (
        (db, """SELECT body FROM statute_versions WHERE effective_from<=?
                AND (effective_to IS NULL OR effective_to>?)"""),
        (index, "SELECT holding FROM issue_units"),
        (index, "SELECT body FROM precedents"),
    ):
        for (text,) in con.execute(query, (AS_OF, AS_OF) if con is db else ()):
            for part in compact(text or "").split("다.")[:-1]:
                for end in ends.get(part[-12:], ()):
                    if part.endswith(end):
                        hits.add(end + "다.")
    return hits


def item(row, gold):
    cat, old, other, orig, flip, src = row
    stat = src["source_type"] == "statute"
    text = orig if gold == "O" else flip
    if stat:
        cite = f"「{src['law_name']}」 {src['article']}{src['paragraph']} ({AS_OF} 시행 기준)"
        prompt = "조문의 요건·효과·기간 및 의무와 재량의 구분까지 일치해야 합니다."
    else:
        cite = f"{src['court']} {src['decided_on']} {src['case_no']} 판시 요지"
        prompt = "선고 당시 판시한 법리의 요건과 결론을 기준으로 판단하세요."
    entry = dict(**src, id="oxv2-" + sha(cite + "|" + text)[:20], exam_id="oyer-ox-v2",
                 format="ox", statement=text, gold=gold, law_as_of=AS_OF if stat else src["decided_on"],
                 question=f"{cite}에 부합하면 O, 다르면 X로 답하세요. {prompt}\n\n{text}",
                 original_sentence=orig, category=cat, original_span=old,
                 flipped_span=other if gold == "X" else None,
                 pair=sorted((old, other)), shown_phrase=old if gold == "O" else other,
                 license_class=LICENSE, license=LICENSE, source_key=cite)
    return dict(entry, sha256=sha(dump([entry])))


def baseline(items, normalized=False):
    buckets = defaultdict(Counter)
    for i in items:
        phrase = i["flipped_span"] or i["original_span"]
        if phrase != i["shown_phrase"] or phrase not in i["statement"]:
            raise ValueError("Incorrect surface token")
        buckets[compact(phrase) if normalized else phrase][i["gold"]] += 1
    return sum(max(c.values()) for c in buckets.values()) / len(items)


def summary(items):
    def counts(rows, key):
        return dict(sorted(Counter(i[key] for i in rows).items()))

    stats = {}
    for kind, limit in {**LIMITS, "all": sum(LIMITS.values())}.items():
        rows = [i for i in items if kind == "all" or i["source_type"] == kind]
        gold = counts(rows, "gold")
        if len(rows) < limit or gold != {"O": len(rows)//2, "X": len(rows)//2}:
            raise ValueError((kind, len(rows), gold))
        if baseline(rows) != .5 or baseline(rows, True) != .5:
            raise ValueError("Unbalanced tokens")
        stats[kind] = dict(n=len(rows), gold=gold, category=counts(rows, "category"),
                           source=counts(rows, "source"), surface_phrase_baseline=baseline(rows),
                           normalized_baseline=baseline(rows, True))
        if kind == "statute":
            stats[kind]["law"] = counts(rows, "law_name")
        if kind == "precedent":
            stats[kind].update(court=counts(rows, "court"), field=counts(rows, "law_name"))
    return stats


def build(archive=ARCHIVE, search=SEARCH):
    with closing(connect(archive, True)) as db, closing(connect(search)) as index:
        rows = pool(db, index)
        hits = corpus_hits(db, index, {r[4] for r in rows})
        rows = [r for r in rows if compact(r[4]) not in hits]
        items = [item(r, g) for kind in LIMITS for r, g in pick(rows, kind)]
        items.sort(key=lambda i: sha("order|" + i["id"]))
        _, origins = sources(db)
        overlap = sum(9 in origins[i["raw_sha256"]] for i in items)
        if overlap or any(not origins[i["raw_sha256"]] <= (
                CASE_IDS if i["source_type"] == "precedent" else LAW_IDS) for i in items):
            raise ValueError("Restricted origin")
    for key in ("id", "original_sentence", "statement"):
        if len({compact(i[key]).replace("ㆍ", "·") for i in items}) != len(items):
            raise ValueError("Duplicate " + key)
    meta = dict(version="2.0.1", law_as_of=AS_OF, license_class=LICENSE,
                attribution="국가법령정보센터 · 대법원 · 헌법재판소 · legalize-kr (MIT)",
                n=len(items), openrail_overlap=overlap, sha256=sha(dump(items)), **summary(items))
    if PII.search(dump(items + [meta])):
        raise ValueError("Identifier or path")
    return items, meta


BOOKS = [(184, "제1편 총칙"), (372, "제2편 물권"), (766, "제3편 채권"), (996, "제4편 친족"), (1118, "제5편 상속")]


def civil_cards(items):
    for n, i in enumerate(items, 1):
        stat = i["source_type"] == "statute"
        if stat and i["law_name"] != "민법":
            continue
        if not stat and not (i["law_name"] == "민사" or re.fullmatch(r"\d+다(?:카)?\d+", i["case_no"])
                             or re.search(r"(?<![가-힣])민법", i["original_sentence"])):
            continue
        refs = [i["article"]] if stat else re.findall(
            r"(?<![가-힣])민법\s*(제\d+조(?:의\d+)?)", i["original_sentence"])
        refs = list(dict.fromkeys(refs))
        for ref in refs or [None]:
            sort, book = None, None
            if ref:
                m = re.fullmatch(r"제(\d+)조(?:의(\d+))?", ref)
                number = int(m[1])
                sort = 100 * number + int(m[2] or 0)
                book = next(title for last, title in BOOKS if number <= last)
            correction = "" if i["gold"] == "O" else f" {i['flipped_span']} → {i['original_span']}"
            yield dict(card_id=i["id"] + "@" + (ref or i["case_no"]), article=ref,
                       article_sort=sort, book=book, kind="ox", front=i["statement"], choices={},
                       answer=i["gold"], back=f"{i['gold']}.{correction}\n{i['source_key']}\n{i['original_sentence']}",
                       tags=[i["category"], i["exam_id"], i["law_as_of"][:4], i["law_name"], i["source_type"]],
                       all_articles=refs, source=dict(id=i["id"], portal="oyer-bench", q_num=n,
                                                    law_as_of=i["law_as_of"]),
                       license_class=LICENSE, private_only=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", type=Path, default=ARCHIVE)
    ap.add_argument("--index", type=Path, default=SEARCH)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--cards-out", type=Path,
                    help="Also write the private Civil deck here; must be outside this repository")
    args = ap.parse_args(argv)
    deck = args.cards_out
    if deck and (deck.resolve().is_relative_to(ROOT) or deck.is_symlink()):
        raise ValueError("Private deck must stay outside this repository")
    items, meta = build(args.db, args.index)
    files = {OUT: dump(items), OUT.with_suffix(".meta.json"): json.dumps(
        meta, sort_keys=True, ensure_ascii=False, indent=2) + "\n"}
    if deck:
        cards = list(civil_cards(items))
        missing = sum(c["article"] is None for c in cards)
        count = len({c["source"]["id"] for c in cards})
        files[deck / "cards.jsonl"] = dump(cards)
        files[deck / "README.md"] = (
            f"# 민법 O/X 개인 복습용\n\n{count}문항에서 {len(cards)}장을 만들었다. 공개 묶음 밖에 보관한다.\n\n"
            "민법 조문과 민사 분류·다·다카 사건 및 민법을 명시한 판례를 담았다. 판례는 선고 당시의 판시 기준이다. "
            f"조문을 특정하지 못한 {missing}장은 조문·정렬값·편을 null로 두고 카드 ID에 사건번호를 붙였다. "
            "조문 번호를 추측하지 않았다. 뒷면의 근거와 원문을 확인한다.\n")
    for path, text in files.items():
        if path.is_symlink():
            raise ValueError("Unexpected symlink")
        if args.check:
            if path.read_bytes() != text.encode():
                raise SystemExit("Mismatch " + path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
    print("checked" if args.check else "built", len(items), meta["sha256"])


if __name__ == "__main__":
    main()
