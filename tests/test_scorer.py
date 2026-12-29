"""Wilson·McNemar 값, 채점 규칙, 하네스 어댑터."""
from contextlib import closing, contextmanager, redirect_stdout
import gc
import io
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import warnings

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import oyer_adapter
import schema
import scorer

ROOT = pathlib.Path(schema.__file__).parent
HARNESS = pathlib.Path(os.environ.get("OYER_HARNESS_SRC") or ROOT / ".no-harness")


def item(q, gold, n=5, subject="민법", **kw):
    return schema.make_item(exam_id="t", year=2099, subject=subject, q_num=q, question=kw.pop("question", f"물음 {q}. 제{q}조"), choices={k: f"보기{k}" for k in range(1, n + 1)}, gold=gold,
                            law_as_of="2099-01-01", source_portal="q-net.or.kr", license_class=schema.UNVERIFIED, **kw)


class Math(unittest.TestCase):
    def test_wilson_known_values(self):
        for k, n, lo, hi in ((8, 10, 0.4901625, 0.9433178), (0, 10, 0.0, 0.2775328), (10, 10, 0.7224672, 1.0), (50, 100, 0.4038315, 0.5961685)):
            got = scorer.wilson(k, n)
            self.assertAlmostEqual(got[0], lo, places=6)
            self.assertAlmostEqual(got[1], hi, places=6)
        self.assertIsNone(scorer.wilson(0, 0))

    def test_mcnemar_known_values(self):
        r = scorer.mcnemar(1, 9)  # 2*(C(10,0)+C(10,1))/2^10
        self.assertAlmostEqual(r["p_exact"], 22 / 1024)
        self.assertAlmostEqual(r["chi2_cc"], 4.9)
        self.assertAlmostEqual(r["p_chi2_cc"], 0.0268567, places=6)
        self.assertEqual(scorer.mcnemar(0, 0)["p_exact"], 1.0)
        self.assertEqual(scorer.mcnemar(5, 5)["p_exact"], 1.0)
        self.assertEqual(scorer.mcnemar(3, 8)["p_exact"], scorer.mcnemar(8, 3)["p_exact"])


class Score(unittest.TestCase):
    def test_multi_void_missing(self):
        items = [item(1, 3), item(2, [1, 4]), item(3, None), item(4, 2)]
        r = scorer.score(items, [{"id": "t:민법:1", "pred": "③"}, {"id": "t:민법:2", "pred": 4}, {"id": "t:민법:3", "pred": 1}])
        self.assertEqual((r["a"]["overall"]["correct"], r["a"]["overall"]["n"], r["a"]["no_answer"]), (2, 3, 1))
        self.assertEqual(r["void_gold"], ["t:민법:3"])

    def test_groups_and_pair(self):
        items = [item(q, 1, subject="민법" if q < 6 else "형법", category="c") for q in range(1, 11)]
        a = [{"id": i["id"], "pred": 1 if i["q_num"] <= 5 else 2} for i in items]
        b = [{"id": i["id"], "pred": 1 if i["q_num"] >= 4 else 2} for i in items]
        r = scorer.score(items, a, b)
        self.assertEqual({k: v["accuracy"] for k, v in r["a"]["by"]["subject"].items()}, {"민법": 1.0, "형법": 0.0})
        p = r["paired"]["overall"]
        self.assertEqual((p["both"], p["neither"], p["a_only"], p["b_only"]), (2, 0, 3, 5))
        self.assertIn("McNemar", scorer.to_markdown(r))

    def test_ox_bias(self):
        ox = [schema.make_item(id=f"o{k}", exam_id="ox", year=2099, subject="민법", q_num=k, format="ox", question="문장", choices={}, gold=g, law_as_of=None, source_portal="oyer-bench", license_class=schema.CC_BY) for k, g in enumerate("OXOX", 1)]
        r = scorer.score(ox, [{"id": i["id"], "pred": "O"} for i in ox])["a"]
        self.assertEqual((r["overall"]["accuracy"], r["ox_bias"]["said_O"], r["ox_bias"]["balanced_accuracy"]), (0.5, 4, 0.5))

    def test_bad_predictions_stop(self):
        for preds in ([{"id": "없음", "pred": 1}], [{"id": "t:민법:1", "pred": 1}] * 2):
            with self.assertRaises(ValueError):
                scorer.score([item(1, 1)], preds)

    def test_norm(self):
        self.assertEqual([scorer.norm(x, "mcq4") for x in (4, "4번", "④", 5, "모름", True, None)], [4, 4, 4, None, None, None, None])
        self.assertEqual([scorer.norm(x, "ox") for x in ("○", "x", True, "O.", None)], ["O", "X", "O", None, None])

    def test_statute_citation_down_to_items(self):
        for cite in ("민법 제3조", "「민법」 제3조 제1항", "민법 제3조제1항제2호", "민법 제3조 제1항 제2호의2 가목", "「민법」 제839조의2 제2항"):
            with self.subTest(cite):
                self.assertEqual(scorer._ART.fullmatch(cite)[1], "민법")

    def test_citations(self):
        known = {"민법 제1조": ("statute", True), "민법 제999조": ("statute", True), "민법 제5000조": ("statute", False), "2099다1": ("case", False)}
        r = scorer.score([item(1, 1), item(2, 1)], [{"id": "t:민법:1", "pred": 1, "citations": ["민법 제1조", "2099다1"]}, {"id": "t:민법:2", "pred": 1, "citations": ["민법 제999조", "민법 제5000조"]}], lookup=lambda c, d: known[c])
        c = r["a"]["citations"]
        self.assertEqual((c["total"], c["verified"], c["items_citing_target_article"], len(c["unverified"])), (4, 2, 1, 2))


class ScorerCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.db = root / "자료 #1%.db"
        items, pred = root / "items.jsonl", root / "pred.jsonl"
        question = item(1, 1)
        schema.write_jsonl(items, [question])
        schema.write_jsonl(pred, [{"id": question["id"], "pred": 1, "citations": ["2099다1"]}])
        self.args = ["--items", str(items), "--pred", str(pred)]

    @contextmanager
    def checked_connection(self):
        connect = sqlite3.connect
        opened = []

        def track(*args, **kwargs):
            con = connect(*args, **kwargs)
            opened.append(con)
            return con

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            with mock.patch.object(scorer.sqlite3, "connect", track):
                yield
            self.assertEqual(len(opened), 1)
            with self.assertRaises(sqlite3.ProgrammingError):
                opened.pop().execute("SELECT 1")
            gc.collect()
            self.assertFalse([w for w in caught if issubclass(w.category, ResourceWarning)])

    def test_db_closed_after_success(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE decision_case_nos(case_no TEXT)")
        with self.checked_connection(), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(scorer.main(self.args + ["--db", str(self.db)]), 0)
        self.assertIn("인용 확인 0/1", out.getvalue())

    def test_db_closed_after_query_error(self):
        self.db.touch()
        with self.checked_connection(), self.assertRaisesRegex(sqlite3.OperationalError, "no such table"):
            scorer.main(self.args + ["--db", str(self.db)])

    def test_missing_db_is_not_created(self):
        with self.assertRaises(sqlite3.OperationalError):
            scorer.main(self.args + ["--db", str(self.db)])
        self.assertFalse(self.db.exists())

    def test_redirected_output_is_utf8(self):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scorer.py"), *self.args],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"}, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("민법", result.stdout.decode("utf-8"))
        self.assertEqual(result.stderr, b"")


class RedirectedCli(unittest.TestCase):
    """Windows 옛 코드 페이지로 출력을 돌려도 한글이 UTF-8 로 나온다."""
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / args[0]), *map(str, args[1:])],
                              env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}, capture_output=True)

    def test_help_is_utf8(self):
        for script, want in (("parse_exam.py", "내려받아 둔 시험지"), ("oyer_adapter.py", "공통 형식 문항을"), ("run_ood.py", "공통 형식 문항을")):
            with self.subTest(script):
                r = self.run_cli(script, "--help")
                self.assertEqual((r.returncode, r.stderr), (0, b""))
                self.assertIn(want, r.stdout.decode("utf-8"))

    def test_adapter_result_is_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp)
            schema.write_jsonl(path / "items.jsonl", [item(1, 4, n=4)])
            r = self.run_cli("oyer_adapter.py", path / "items.jsonl", "--out-dir", path / "out")
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        self.assertIn("1문항, 빈 선지로 채움 1", r.stdout.decode("utf-8"))

    def test_errors_are_utf8(self):
        for want, *args in (
            ("이 있어야 한다", "parse_exam.py", "--portal", "gosi", "--paper", "p", "--answers", "a", "--out", "o", "--year", "2026"),
            ("이 실행기가 정한다", "run_ood.py", "--harness-src", "h", "--items", "i", "--work", "w", "--", "--exam", "x"),
        ):
            with self.subTest(args[0]):
                r = self.run_cli(*args)
                self.assertEqual(r.returncode, 2)
                self.assertIn(want, r.stderr.decode("utf-8"))


class Adapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.items = [item(1, 4, n=4, question="옳지 않은 것은? 대법원 2020다12345 판결"), item(2, None, n=4), item(3, [1, 2], n=4), item(4, 1, n=5, subject="형법")]

    def test_padding_and_key_separation(self):
        made = oyer_adapter.to_oyer_harness_jsonl(self.items, self.dir)
        self.assertEqual([(m["subject"], m["n"], m["padded"], len(m["dropped"])) for m in made], [("민법", 1, 1, 2), ("형법", 1, 0, 0)])
        q = schema.read_jsonl(self.dir / made[0]["questions"])[0]
        self.assertEqual(q["options"]["5"], oyer_adapter.BLANK)
        self.assertEqual((q["polarity"], q["cited_cases"], q["cited_statutes"]), ("incorrect", ["2020다12345"], []))
        self.assertFalse({"gold", "answer"} & set(q))
        self.assertEqual(json.loads((self.dir / made[0]["key"]).read_text(encoding="utf-8"))["answers"], {"1": 4})

    def test_round_trip_predictions(self):
        m = oyer_adapter.to_oyer_harness_jsonl(self.items, self.dir)[0]
        rows = [{"q_num": 1, "status": "error", "final_choice": None}, {"q_num": 1, "status": "ok", "final_choice": 4}]
        self.assertEqual(oyer_adapter.predictions(m, rows, {i["id"]: i for i in self.items}), [{"id": "t:민법:1", "pred": 4}])

    @unittest.skipUnless((HARNESS / "oyer_harness" / "common.py").is_file(), "oyer-harness 가 없다")
    def test_harness_accepts_files_and_scores(self):
        """실제 하네스의 읽기 함수와 채점 함수에 넣어 본다."""
        made = oyer_adapter.to_oyer_harness_jsonl(self.items, self.dir)
        code = ("import sys,pathlib; sys.path.insert(0,sys.argv[1]); from oyer_harness.common import load_questions; from oyer_harness.score_ab import load_answers, exam_id\n"
                "for q,k in zip(sys.argv[2::2],sys.argv[3::2]):\n qs=load_questions(q); a=load_answers(k); assert {exam_id(x) for x in qs}=={a.exam} and {x['q_num'] for x in qs}==set(a), a.exam\nprint('ok')")
        paths = [str(self.dir / m[k]) for m in made for k in ("questions", "key")]
        r = subprocess.run([sys.executable, "-B", "-c", code, str(HARNESS), *paths], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "ok", r.stderr)

    @unittest.skipUnless((HARNESS / "oyer_harness" / "run_ab.py").is_file(), "oyer-harness 가 없다")
    def test_one_command_run_with_mock_model(self):
        schema.write_jsonl(self.dir / "items.jsonl", self.items)
        r = subprocess.run([sys.executable, "-B", str(ROOT / "run_ood.py"), "--harness-src", str(HARNESS), "--items", str(self.dir / "items.jsonl"), "--work", str(self.dir / "w"), "--", "--arm", "A", "--mock"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads((self.dir / "w" / "score.json").read_text(encoding="utf-8"))
        self.assertEqual((got["a"]["overall"]["n"], got["total_items"], len(got["dropped_by_adapter"])), (2, 4, 2))



# oyer-harness 의 analyze() 가 ValueError 를 내는 곳은 발문 찾기(common.ask_sentence) 하나다. 하네스가 없을 때 같은 식으로 확인한다.
_BOX_TITLE = r"(?:보\s*기|자\s*료|사\s*례)"
_BOX_OPEN = rf"[\[<〈]\s*{_BOX_TITLE}\s*[\]>〉]"
_BOX_RE = re.compile(rf"{_BOX_OPEN}(?:(?!{_BOX_OPEN}).)*?[\[<〈]\s*/\s*{_BOX_TITLE}\s*[\]>〉]", re.S)
_QUOTED = re.compile(r'''"[^"]*"|'[^']*'|“[^”]*”|‘[^’]*’|「[^」]*」''')


def finds_ask(stem: str) -> bool:
    outside = _BOX_RE.sub("\n", stem)
    outside = _QUOTED.sub(lambda m: " " if "?" in m[0] else m[0], outside)
    first, *boxes = re.split(rf"(?m)^[ \t]*{_BOX_OPEN}[ \t]*\r?$|(?<=\?)\s*{_BOX_OPEN}", outside)
    kept = [first]
    for box in boxes:
        rest = re.split(r"\r?\n[ \t]*\r?\n", box)[1:]
        kept.extend(p for p in rest if not re.match(r"\s*(?:[ㄱ-ㅎ]\s*\.|\*\s*참조)", p))
    outside = re.sub(r"(?m)^[ \t]*[ㄱ-ㅎ]\.[ \t]+.*$", "", "\n".join(kept))
    return bool(re.search(r'''[^?\n]*\?(?!["”’」'])''', outside))


def real_analyze():
    """OYER_HARNESS_SRC 나 나란히 받은 oyer-harness 의 analyze. 둘 다 없으면 None."""
    for src in (HARNESS, ROOT.parent / "oyer-harness" / "src"):
        if (src / "oyer_harness" / "harness.py").is_file():
            before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
            sys.path.insert(0, str(src))
            try:
                from oyer_harness.harness import analyze
                return analyze
            finally:
                sys.path.remove(str(src))
                sys.dont_write_bytecode = before
    return None


class PublicData(unittest.TestCase):
    FILES = ("bar_kogl_blind_test.jsonl", "bar_kogl_train_dev.jsonl", "oyer_ox_flip_v1.jsonl", "oyer_ox_v2.jsonl", "qnet_kogl_exams_v1.jsonl")

    def test_every_item_passes_the_harness_ask_check(self):
        paths = sorted((ROOT / "data").glob("*.jsonl"))
        self.assertEqual(tuple(p.name for p in paths), self.FILES)
        analyze, total = real_analyze(), 0
        for path in paths:
            for n, i in enumerate(schema.load_items(path), 1):
                raw = i["question"]
                q = oyer_adapter.harness_question(i, n)
                self.assertEqual(q["stem"], raw + oyer_adapter.OX_ASK if i["format"] == "ox" else raw, i["id"])
                self.assertEqual(i["question"], raw, i["id"])
                self.assertTrue(finds_ask(q["stem"]), i["id"])
                if analyze:
                    analyze(q)
                total += 1
        self.assertGreaterEqual(total, 4749)

    def test_ox_prompt_is_needed_and_added_once(self):
        ox = schema.make_item(exam_id="t", year=2099, subject="민법", q_num=1, format="ox", question="다음 문장이 맞으면 O, 다르면 X로 답하세요.\n\n가상의 문장이다.", choices={},
                              gold="O", law_as_of="2099-01-01", source_portal="oyer-bench", license_class=schema.CC_BY)
        self.assertFalse(finds_ask(ox["question"]))
        self.assertTrue(oyer_adapter.harness_question(ox, 1)["stem"].endswith(oyer_adapter.OX_ASK))
        for ask in ("옳은 것은?", "옳지 않은 것은? "):
            self.assertEqual(oyer_adapter.harness_question({**ox, "question": ask}, 1)["stem"], ask)
        if analyze := real_analyze():
            with self.assertRaises(ValueError):
                analyze({**oyer_adapter.harness_question(ox, 1), "stem": ox["question"]})
            self.assertEqual(analyze(oyer_adapter.harness_question(ox, 1))["polarity"], "correct")

if __name__ == "__main__":
    unittest.main()
