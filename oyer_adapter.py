#!/usr/bin/env python3
"""공통 형식 문항을 oyer-harness 의 문항·정답 파일로 바꾼다.

하네스는 선지가 꼭 1..5 인 문항만 받고, 문항 파일에 정답이 섞이면 읽지 않는다. 그래서
- 4지선다는 5번을, O/X 는 3–5번을 빈 선지로 채운다. 빈 선지를 고르면 오답이다.
- 정답은 따로 *_key.json 에 적는다.
- 하네스는 '…?' 발문이 없는 문항을 읽지 못한다. O/X 문항은 하네스에 넘기는 stem 끝에만 발문을 붙인다(원본 question 은 그대로 둔다).
- 정답이 없거나 여럿인 문항은 하네스가 채점할 수 없으므로 빼고, 뺀 목록을 *_adapter.json 에 남긴다.
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import sys

from schema import load_items, write_jsonl

BLANK = "(빈 선지: 이 문항에는 없는 번호다)"
OX_CHOICES = {"1": "O (일치한다)", "2": "X (일치하지 않는다)"}
OX_ASK = "\n\n위 진술의 정오에 해당하는 선지로 옳은 것은?"
_ENDS_WITH_ASK = re.compile(r"것은\s*\?\s*$")  # '옳은 것은?', '옳지 않은 것은?'
CASE = re.compile(r"(?<!\d)(?:19|20)?\d{2}\s?(?:다카|다|도|두|누|므|스|마|카|헌가|헌나|헌라|헌마|헌바|헌사|후|추|그|모|오|초기|재다|재두)\s?\d{1,6}(?!\d)")


def polarity(question: str) -> str:
    ask = question.split("\n")[0]
    if re.search(r"모두\s*고른|모두\s*고르|올바르게\s*조합|바르게\s*연결|몇\s*개|개수|\(○\)", ask):
        return "combo"
    return "incorrect" if re.search(r"지\s*(?:않은|않는|아니한|아니하는)\s*것|아닌\s*것|틀린|잘못된", ask) else "correct"


def harness_question(item: dict, q_num: int) -> dict:
    ch = dict(OX_CHOICES) if item["format"] == "ox" else dict(item["choices"])
    ch = {str(k): ch.get(str(k), BLANK) for k in range(1, 6)}
    whole = item["question"] + "\n" + "\n".join(item["choices"].values())
    stem = item["question"]
    if item["format"] == "ox" and not _ENDS_WITH_ASK.search(stem):
        stem += OX_ASK
    return {"q_num": q_num, "exam": item["exam_id"], "subject": item["subject"], "sub_area": item.get("category") or item["subject"], "stem": stem, "options": ch,
            "polarity": polarity(item["question"]),
            "cited_statutes": [" ".join(x for x in (r["law"] or "(법령 미상)", r["article"], r["paragraph"]) if x) for r in item["statute_refs"]],
            "cited_cases": list(dict.fromkeys(re.sub(r"\s", "", c) for c in CASE.findall(whole)))}


def slug(s: str) -> str:
    """ASCII 만 남긴 이름. 한글 과목은 해시를 붙여 겹치지 않게 한다."""
    return (re.sub(r"[^0-9A-Za-z-]+", "", s) or "s") + "-" + hashlib.sha256(s.encode("utf-8")).hexdigest()[:6]


def to_oyer_harness_jsonl(items: list[dict], out_dir, one_file: bool | None = None) -> list[dict]:
    """(시험, 과목)마다 문항·정답·대응표 파일을 쓰고 그 목록을 낸다. 채점기는 한 파일에 한 과목만 받는다.
    O/X 는 법률이 여럿이어도 과목을 'O/X' 하나로 묶는다(one_file=None 일 때의 기본)."""
    out_dir = pathlib.Path(out_dir)
    groups = collections.defaultdict(list)
    for i in items:
        bundle = one_file if one_file is not None else i["format"] == "ox"
        groups[(i["exam_id"], "O/X" if bundle and i["format"] == "ox" else "전과목" if bundle else i["subject"])].append(i)
    made = []
    for (exam, subject), group in groups.items():
        rows, key, ids, dropped, padded = [], {}, {}, [], 0
        renumber = len({i["q_num"] for i in group}) != len(group)
        for n, i in enumerate(group, 1):
            gold = {"O": 1, "X": 2}.get(i["gold"], i["gold"]) if i["format"] == "ox" else i["gold"]
            if type(gold) is not int:
                dropped.append({"id": i["id"], "why": "정답 없음" if gold is None else "복수 정답"})
                continue
            q = n if renumber else i["q_num"]
            rows.append({**harness_question(i, q), "subject": subject})
            key[str(q)], ids[str(q)] = gold, i["id"]
            padded += i["format"] != "mcq5"
        if not rows:
            continue
        base = out_dir / f"{slug(exam)}_{slug(subject)}"
        qpath, kpath, mpath = (base.with_name(base.name + s) for s in ("_questions.jsonl", "_key.json", "_adapter.json"))
        write_jsonl(qpath, rows)
        kpath.write_text(json.dumps({"exam": f"{exam}/{subject}", "notice_ref": "oyer-bench", "answers": key}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        meta = {"exam_id": exam, "subject": subject, "questions": qpath.name, "key": kpath.name, "n": len(rows), "padded": padded, "dropped": dropped, "law_as_of": sorted({i["law_as_of"] or "" for i in group}), "ids": ids}
        mpath.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        made.append({**meta, "dir": str(out_dir)})
    return made


def predictions(meta: dict, rows: list[dict], items: dict[str, dict]) -> list[dict]:
    """하네스의 arm_*.jsonl 을 채점기의 예측 형식으로. 같은 문항이 여러 줄이면 성공한 마지막 줄을 쓴다."""
    last: dict[int, dict] = {}
    for r in rows:
        if r["q_num"] not in last or r.get("status") == "ok" or last[r["q_num"]].get("status") != "ok":
            last[r["q_num"]] = r
    out = []
    for q, r in sorted(last.items()):
        pid = meta["ids"].get(str(q))
        if pid is None:
            continue
        pick = r.get("final_choice")
        if items[pid]["format"] == "ox":
            pick = {1: "O", 2: "X"}.get(pick)
        out.append({"id": pid, "pred": pick})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("items", type=pathlib.Path)
    ap.add_argument("--out-dir", type=pathlib.Path, required=True)
    a = ap.parse_args(argv)
    for m in to_oyer_harness_jsonl(load_items(a.items), a.out_dir):
        print(f"{m['questions']}: {m['n']}문항, 빈 선지로 채움 {m['padded']}, 뺌 {len(m['dropped'])}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
