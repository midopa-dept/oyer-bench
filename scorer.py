#!/usr/bin/env python3
"""oyer-bench 채점기. 모델을 부르지 않는다.

예측 JSONL: {"id": 문항 id, "pred": 3 | "O" | null, "citations": ["민법 제126조", "2020다12345"]}  (citations 는 없어도 된다)
답이 없는 문항은 오답으로 세고 그 수를 따로 적는다. 정답이 없는(gold=null) 문항은 분모에서 뺀다. 복수 정답은 하나만 맞혀도 정답이다.
"""
import argparse
import collections
from contextlib import closing, contextmanager, nullcontext
import json
import math
import pathlib
import re
import sqlite3
import sys

from schema import CANON, load_items, read_jsonl

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> list[float] | None:
    """Wilson 점수 구간."""
    if n == 0:
        return None
    p, z2 = k / n, z * z
    mid = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return [max(0.0, mid - half), min(1.0, mid + half)]


def mcnemar(b: int, c: int) -> dict:
    """b: A 만 맞힘, c: B 만 맞힘. 정확 양측 p(이항)와 연속성 보정 카이제곱."""
    n = b + c
    exact = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)
    chi2 = 0.0 if n == 0 else max(0, abs(b - c) - 1) ** 2 / n
    return {"a_only": b, "b_only": c, "discordant": n, "p_exact": exact, "chi2_cc": chi2, "p_chi2_cc": math.erfc(math.sqrt(chi2 / 2))}


def norm(pred, fmt: str):
    """예측값을 정답과 같은 꼴로. 읽을 수 없으면 None."""
    if fmt == "ox":
        return {"o": "O", "○": "O", "〇": "O", "x": "X", "×": "X", "true": "O", "false": "X"}.get(str(pred).strip().lower())
    if isinstance(pred, bool):
        return None
    if isinstance(pred, str):
        m = re.fullmatch(r"\s*(?:([1-5])\s*번?|([①-⑤]))\s*", pred)
        pred = None if not m else int(m[1]) if m[1] else "①②③④⑤".index(m[2]) + 1
    return pred if isinstance(pred, int) and 1 <= pred <= int(fmt[-1]) else None


def is_right(item: dict, pred) -> bool:
    p = norm(pred, item["format"])
    return p is not None and (p in item["gold"] if isinstance(item["gold"], list) else p == item["gold"])


def cell(flags: list[bool]) -> dict:
    k, n = sum(flags), len(flags)
    return {"n": n, "correct": k, "accuracy": round(k / n, 6) if n else None, "wilson95": [round(x, 6) for x in wilson(k, n)] if n else None}


def index_preds(items: list[dict], preds: list[dict]) -> dict:
    known, out = {i["id"] for i in items}, {}
    for p in preds:
        if p["id"] not in known:
            raise ValueError(f"문항에 없는 예측: {p['id']}")
        if p["id"] in out:
            raise ValueError(f"예측이 두 번 나온다: {p['id']}")
        out[p["id"]] = p
    return out


def groups(items: list[dict]) -> dict:
    keys = {"subject": lambda i: i["subject"], "category": lambda i: i.get("category"), "exam": lambda i: i["exam_id"], "format": lambda i: i["format"],
            "gold_ox": lambda i: i["gold"] if i["format"] == "ox" else None}
    out = {}
    for name, f in keys.items():
        by = collections.defaultdict(list)
        for i in items:
            if f(i) is not None:
                by[f(i)].append(i)
        if by:
            out[name] = by
    return out


def arm(items: list[dict], preds: dict) -> tuple[dict, dict]:
    right = {i["id"]: is_right(i, preds.get(i["id"], {}).get("pred")) for i in items}
    unread = sum(norm(preds.get(i["id"], {}).get("pred"), i["format"]) is None for i in items)
    out = {"overall": cell(list(right.values())), "no_answer": unread,
           "by": {g: {k: cell([right[i["id"]] for i in v]) for k, v in sorted(d.items())} for g, d in groups(items).items()}}
    ox = [i for i in items if i["format"] == "ox"]
    if ox:
        said = collections.Counter(norm(preds.get(i["id"], {}).get("pred"), "ox") for i in ox)
        rate = {g: c["accuracy"] for g, c in out["by"]["gold_ox"].items()}
        # 전부 O 라고 답해도 0.5 가 나오므로 치우침을 함께 적는다.
        out["ox_bias"] = {"said_O": said["O"], "said_X": said["X"], "balanced_accuracy": round(sum(rate.values()) / len(rate), 6)}
    return out, right


def score(items: list[dict], a: list[dict], b: list[dict] | None = None, lookup=None) -> dict:
    void = [i["id"] for i in items if i["gold"] is None]
    live = [i for i in items if i["gold"] is not None]
    if not live:
        raise ValueError("채점할 문항이 없다")
    pa = index_preds(items, a)
    out = {"n_items": len(items), "void_gold": void}
    out["a"], ra = arm(live, pa)
    if lookup:
        out["a"]["citations"] = citation_summary(live, pa, lookup)
    if b is not None:
        pb = index_preds(items, b)
        out["b"], rb = arm(live, pb)
        if lookup:
            out["b"]["citations"] = citation_summary(live, pb, lookup)

        def pair(ids):
            return {"n": len(ids), "both": sum(ra[i] and rb[i] for i in ids), "neither": sum(not ra[i] and not rb[i] for i in ids),
                    **mcnemar(sum(ra[i] and not rb[i] for i in ids), sum(rb[i] and not ra[i] for i in ids))}
        out["paired"] = {"overall": pair(list(ra)), "by": {g: {k: pair([i["id"] for i in v]) for k, v in sorted(d.items())} for g, d in groups(live).items()}}
    return out


# ---------- 인용 확인 ----------

_CASE = re.compile(r"\d{2,4}[가-힣]{1,3}\d{1,6}")
# 조 뒤의 항·호·목은 조문이 있는지 보는 데 쓰지 않지만, 붙어 있어도 읽어야 한다.
_ART = re.compile(r"[「｢]?(.+?)[」｣]?\s*(제\d+조(?:의\d+)?)(?:\s*제\d+항)?(?:\s*제\d+호(?:의\d+)?)?(?:\s*[가-하]목)?")


@contextmanager
def db_lookup(path):
    """with 블록 안에서만 쓰는 읽기 전용 조문·사건번호 조회 함수."""

    def find(cite: str, as_of: str | None):
        s = re.sub(r"\s+", " ", cite).strip()
        if m := _ART.fullmatch(s):
            law = CANON.get(m[1].strip(), m[1].strip())
            q = ("SELECT 1 FROM statute_versions v JOIN statutes s USING(statute_id) WHERE v.article=? AND (s.name=? OR s.statute_id IN "
                 "(SELECT statute_id FROM statute_names WHERE alias_key=?)) AND v.effective_from<=? AND (v.effective_to IS NULL OR v.effective_to>?) LIMIT 1")
            day = as_of or "9999-12-31"
            return "statute", con.execute(q, (m[2], law, re.sub(r"\s", "", law), day, day)).fetchone() is not None
        if m := _CASE.search(re.sub(r"\s", "", s)):
            return "case", con.execute("SELECT 1 FROM decision_case_nos WHERE case_no=? LIMIT 1", (m[0],)).fetchone() is not None
        return "unparsed", False

    uri = pathlib.Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        yield find


def citation_summary(items: list[dict], preds: dict, lookup) -> dict:
    """있는 인용인지와 문항의 조문을 짚었는지. 인용이 답을 뒷받침하는지는 재지 않는다."""
    kinds, ok, bad, on_point, with_cites = collections.Counter(), collections.Counter(), [], 0, 0
    for i in items:
        cites = preds.get(i["id"], {}).get("citations") or []
        with_cites += bool(cites)
        want = {re.sub(r"\s", "", f"{r['law']}{r['article']}") for r in i["statute_refs"]}
        hit = False
        for c in cites:
            kind, found = lookup(c, i["law_as_of"])
            kinds[kind] += 1
            ok[kind] += found
            if not found:
                bad.append({"id": i["id"], "citation": c, "kind": kind})
            elif kind == "statute" and (m := _ART.fullmatch(re.sub(r"\s+", " ", c).strip())):
                law = CANON.get(m[1].strip(), m[1].strip())
                hit = hit or re.sub(r"\s", "", law + m[2]) in want
        on_point += hit
    n = sum(kinds.values())
    return {"items_with_citations": with_cites, "total": n, "verified": sum(ok.values()), "verified_rate": round(sum(ok.values()) / n, 6) if n else None,
            "by_kind": {k: {"total": kinds[k], "verified": ok[k]} for k in sorted(kinds)}, "items_citing_target_article": on_point, "unverified": bad[:50]}


def to_markdown(r: dict) -> str:
    pct = lambda x: "–" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    arms = [x for x in ("a", "b") if x in r]
    lines = ["| 구분 | n | " + " | ".join(f"{x.upper()} 정답률 (Wilson 95%)" for x in arms) + (" | A만/B만 | McNemar p |" if "b" in r else " |"),
             "|---|---:|" + "---:|" * len(arms) + ("---:|---:|" if "b" in r else "")]

    def row(name, cells, p):
        body = " | ".join(f"{pct(c['accuracy'])} ({pct(c['wilson95'][0])}–{pct(c['wilson95'][1])})" for c in cells)
        lines.append(f"| {name} | {cells[0]['n']} | {body} |" + (f" {p['a_only']}/{p['b_only']} | {p['p_exact']:.4g} |" if p else ""))
    row("전체", [r[x]["overall"] for x in arms], r.get("paired", {}).get("overall"))
    for g, d in r["a"]["by"].items():
        for k in d:
            row(f"{g}: {k}", [r[x]["by"][g][k] for x in arms], r["paired"]["by"][g][k] if "b" in r else None)
    lines += [""] + [f"- {x.upper()}: 답 없음 {r[x]['no_answer']}" + (f", O {r[x]['ox_bias']['said_O']} · X {r[x]['ox_bias']['said_X']}" if "ox_bias" in r[x] else "")
                     + (f", 인용 확인 {r[x]['citations']['verified']}/{r[x]['citations']['total']}" if "citations" in r[x] else "") for x in arms]
    if r["void_gold"]:
        lines.append(f"- 정답이 없어 뺀 문항 {len(r['void_gold'])}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--items", type=pathlib.Path, required=True)
    ap.add_argument("--pred", type=pathlib.Path, required=True)
    ap.add_argument("--pred-b", type=pathlib.Path)
    ap.add_argument("--db", type=pathlib.Path, help="인용 확인에 쓸 legal_archive.db (읽기 전용)")
    ap.add_argument("--json", type=pathlib.Path)
    a = ap.parse_args(argv)
    items = load_items(a.items)
    pred = read_jsonl(a.pred)
    pred_b = read_jsonl(a.pred_b) if a.pred_b else None
    with db_lookup(a.db) if a.db else nullcontext() as lookup:
        r = score(items, pred, pred_b, lookup)
    if a.json:
        a.json.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(to_markdown(r))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
