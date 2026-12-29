#!/usr/bin/env python3
"""공통 형식 문항을 oyer-harness 로 한 번에 풀고 채점한다.

예) python run_ood.py --harness-src <oyer-harness>/src --items items.jsonl --work out --law-as-of 2026-12-29 -- --arm A --base-url http://127.0.0.1:8080/v1

하네스의 파일은 고치지 않는다. 회차표(exams.json)에 없는 시험이므로 이 프로세스 안에서만 시험 하나를 등록한다.
`--` 뒤의 인자는 하네스의 run_ab 에 그대로 넘긴다.
"""
import argparse
import json
import pathlib
import sys

from oyer_adapter import predictions, to_oyer_harness_jsonl
from schema import load_items, read_jsonl, write_jsonl
from scorer import score, to_markdown

RESERVED = {"--questions", "--exam", "--out-dir"}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    own, rest = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--harness-src", type=pathlib.Path, required=True, help="oyer_harness 꾸러미가 든 src 폴더")
    ap.add_argument("--items", type=pathlib.Path, required=True)
    ap.add_argument("--work", type=pathlib.Path, required=True)
    ap.add_argument("--law-as-of", help="조문 기준일. 안 적으면 문항의 law_as_of")
    ap.add_argument("--cutoff", help="판례 상한(이 날 앞 선고분만). 안 적으면 조문 기준일")
    a = ap.parse_args(own)
    if clash := sorted(RESERVED & {x.split("=")[0] for x in rest}):
        ap.error(f"{', '.join(clash)} 는 이 실행기가 정한다")
    sys.dont_write_bytecode = True  # 하네스 폴더에 __pycache__ 를 남기지 않는다
    sys.path.insert(0, str(a.harness_src.resolve()))
    from oyer_harness import run_ab
    from oyer_harness.profile import Exam
    import hashlib

    items = load_items(a.items)
    by_id = {i["id"]: i for i in items}
    preds: dict[str, list] = {"A": [], "B": []}
    dropped = []
    for m in to_oyer_harness_jsonl(items, a.work / "input"):
        dropped += m["dropped"]
        day = a.law_as_of or (m["law_as_of"][0] if len(m["law_as_of"]) == 1 else "")
        if not day:
            ap.error(f"{m['exam_id']}: 문항에 기준일이 없거나 여럿이다. --law-as-of 를 준다")
        cut = a.cutoff or day
        exam = Exam(m["exam_id"], cut, day, hashlib.sha256(json.dumps([m["exam_id"], cut, day]).encode()).hexdigest())
        run = a.work / "runs" / pathlib.Path(m["questions"]).stem
        original, run_ab.load_exam = run_ab.load_exam, lambda name, path=None, exam=exam: exam
        try:
            rc = run_ab.main(["--questions", str(a.work / "input" / m["questions"]), "--exam", m["exam_id"], "--out-dir", str(run), *rest])
        finally:
            run_ab.load_exam = original
        if rc:
            print(f"하네스가 {rc} 로 끝났다: {m['questions']}", file=sys.stderr)
            return rc
        for arm in "AB":
            if (f := run / f"arm_{arm.lower()}.jsonl").is_file():
                preds[arm] += predictions(m, read_jsonl(f), by_id)
    gone = {d["id"] for d in dropped}
    # --limit·--ids 로 일부만 풀었을 때 안 푼 문항을 오답으로 세지 않는다.
    asked = {p["id"] for arm in preds.values() for p in arm}
    scored = [i for i in items if i["id"] not in gone and i["id"] in asked]
    for arm, rows in preds.items():
        if rows:
            write_jsonl(a.work / f"pred_{arm}.jsonl", rows)
    arms = [preds[x] for x in "AB" if preds[x]]
    if not arms:
        print("하네스 결과가 없다", file=sys.stderr)
        return 1
    result = {**score(scored, *arms), "dropped_by_adapter": dropped, "asked": len(asked), "total_items": len(items)}
    (a.work / "score.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(to_markdown(result))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
