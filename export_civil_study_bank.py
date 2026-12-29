#!/usr/bin/env python3
"""민법 문항을 조문(제1조–제1118조)별 학습 카드로 바꾼다. 읽기만 하고, --out 폴더에만 쓴다.

쓰기: cards.jsonl(카드), index.json(조문 → 카드), unindexed.json(조문을 못 찾은 문항), civil_code_cards.md(편·조문 순 읽기용)
카드는 개인 학습용이다. 재배포가 확인되지 않은 시험 문항이 섞일 수 있으므로 공개 저장소에 넣지 않는다.
"""
import argparse
import collections
import json
import os
import pathlib
import re
import sys

from schema import REDISTRIBUTABLE, load_items, read_jsonl, write_jsonl

LAST_ARTICLE = 1118
BOOKS = ((1, 184, "제1편 총칙"), (185, 372, "제2편 물권"), (373, 766, "제3편 채권"), (767, 996, "제4편 친족"), (997, 1118, "제5편 상속"))
CARD_KEYS = ("card_id", "article", "article_sort", "book", "kind", "front", "choices", "answer", "back", "tags", "all_articles", "source", "license_class", "private_only")


def article_key(article: str) -> tuple[int, int] | None:
    """'제839조의2' → (839, 2). 민법 범위 밖이면 None."""
    m = re.fullmatch(r"제(\d+)조(?:의(\d+))?", article)
    if not m or not 1 <= int(m[1]) <= LAST_ARTICLE:
        return None
    return int(m[1]), int(m[2] or 0)


def book_of(n: int) -> str:
    return next(name for a, b, name in BOOKS if a <= n <= b)


def civil_articles(item: dict) -> list[str]:
    got = {r["article"] for r in item["statute_refs"] if r["law"] == "민법" and article_key(r["article"])}
    return sorted(got, key=article_key)


def ox_back(row: dict) -> str:
    if row["gold"] == "O":
        return f"O. {row['article']} 그대로다.\n조문: {row['original_sentence']}"
    return f"X. 바뀐 어구: {row['flipped_span']} → 조문의 어구: {row['original_span']}\n조문: {row['original_sentence']}"


def cards_for(item: dict, ox: dict | None) -> list[dict]:
    arts = civil_articles(item)
    gold = item["gold"]
    if ox:
        front, back, answer = ox["statement"], ox_back(ox), gold
    else:
        many = gold if isinstance(gold, list) else [gold]
        front, answer = item["question"], gold
        back = "정답 없음" if gold is None else "정답 " + ", ".join(f"{g}번. {item['choices'][str(g)]}" for g in many)
    tags = [x for x in (item.get("category"), item["exam_id"], str(item["year"]), item["subject"]) if x]
    return [{"card_id": f"{item['id']}@{a}", "article": a, "article_sort": article_key(a)[0] * 100 + article_key(a)[1], "book": book_of(article_key(a)[0]), "kind": item["format"],
             "front": front, "choices": item["choices"], "answer": answer, "back": back, "tags": tags, "all_articles": arts,
             "source": {"id": item["id"], "portal": item["source_portal"], "q_num": item["q_num"], "law_as_of": item["law_as_of"]},
             "license_class": item["license_class"], "private_only": item["license_class"] not in REDISTRIBUTABLE} for a in arts]


def is_civil(item: dict) -> bool:
    return "민법" in item["subject"] or any(r["law"] == "민법" for r in item["statute_refs"])


def convert(paths) -> tuple[list[dict], list[dict]]:
    cards, lost = [], []
    for p in paths:
        raw = {r["id"]: r for r in read_jsonl(p) if "original_sentence" in r}
        for item in load_items(p):
            if not is_civil(item):
                continue
            got = cards_for(item, raw.get(item["id"]))
            cards += got
            if not got:
                lost.append({"id": item["id"], "subject": item["subject"], "q_num": item["q_num"], "why": "글에 민법 조문 번호가 없다"})
    cards.sort(key=lambda c: (c["article_sort"], c["kind"], c["card_id"]))
    if len({c["card_id"] for c in cards}) != len(cards):
        raise ValueError("카드 id 가 겹친다")
    return cards, lost


def markdown(cards: list[dict]) -> str:
    out = ["# 민법 조문별 학습 카드", "", f"카드 {len(cards)}장. 개인 학습용이다. 공개 저장소에 넣지 않는다.", ""]
    book = art = None
    for c in cards:
        if c["book"] != book:
            book = c["book"]
            out += [f"## {book}", ""]
        if c["article"] != art:
            art = c["article"]
            out += [f"### 민법 {art}", ""]
        # 앞뒤를 접어 둔다. 문항 글의 '#'·'|' 는 제목이나 표가 되지 않게 인용으로 넣는다.
        out += [f"> {x}" if x else ">" for x in c["front"].split("\n")]
        if c["choices"]:
            out += [">"] + [f"> {'①②③④⑤'[int(k) - 1]} {v}  " for k, v in sorted(c["choices"].items())]
        out += ["", "<details><summary>답</summary>", "", *(x + "  " for x in c["back"].split("\n")), "", f"`{c['card_id']}`", "", "</details>", ""]
    return "\n".join(out)


def export(paths, out_dir) -> dict:
    out_dir = pathlib.Path(out_dir)
    protected = os.environ.get("OYER_BENCH_PROTECTED_DIR") or "study-cards"
    if protected in out_dir.resolve().parts:
        raise PermissionError(f"{protected} 에는 직접 쓰지 않는다. 다른 폴더에 만들고 확인한 뒤 옮긴다")
    cards, lost = convert(paths)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "cards.jsonl", cards)
    index = collections.defaultdict(list)
    for c in cards:
        index[c["article"]].append(c["card_id"])
    (out_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out_dir / "unindexed.json").write_text(json.dumps(lost, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out_dir / "civil_code_cards.md").write_text(markdown(cards), encoding="utf-8")
    return {"cards": len(cards), "articles": len(index), "unindexed": len(lost), "private_only": sum(c["private_only"] for c in cards),
            "by_book": dict(collections.Counter(c["book"] for c in cards))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", type=pathlib.Path, nargs="+", help="공통 형식 JSONL 이나 oyer_ox_flip JSONL")
    ap.add_argument("--out", type=pathlib.Path, required=True,
                    help="출력 폴더. study-cards(또는 OYER_BENCH_PROTECTED_DIR 로 준 이름) 아래는 거부한다")
    a = ap.parse_args(argv)
    print(json.dumps(export(a.inputs, a.out), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
