"""oyer-ox-flip: 결정론, 원천, 원문 일치, 가짜 X, 균형. DB 가 없으면 DB 시험은 건너뛴다."""
import collections
import hashlib
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import unittest

from tests import *  # noqa: F401,F403  (sys.path)
import build_ox_flip as b

DB = pathlib.Path(os.environ.get("OYER_BENCH_DB", b.DEFAULT_DB))
DATA = b.HERE / "data" / "oyer_ox_flip_v1.jsonl"
# oyer-lex-db v1.0.0 의 원본. 조문 XML 을 새로 받아 띄어쓰기와 해시가 일부 다르다. 다른 DB 는 생성 당시 값과 정확히 같아야 한다.
PUBLIC_ARCHIVE_SHA256 = "48322e5cf78b6337ce332bcbcad8b2e782c06c69dba96c2d9abfcd9e9a3ecd81"
PUBLIC_REBUILD_SHA256 = "8223569baa52d1b22e251cf79504b3818d9c8abb1579c652906935212eabc9f2"


def art(body, law="민법", article="제1조"):
    return {"law": law, "article": article, "sort": 1, "title": "", "body": body, "body_sha256": b.sha(body), "effective_from": "2020-01-01", "effective_to": None, "raw_sha256": "0" * 64, "source": "law.go.kr/law"}


class Rules(unittest.TestCase):
    def flips(self, s):
        return {v["rule"]: v["flipped"] for v in b.variants(s)}

    def test_each_family(self):
        cases = [
            ("duty_to_discretion", "이사는 총회의 의사록을 작성하여야 한다.", "이사는 총회의 의사록을 작성할 수 있다."),
            ("presume_to_deem", "공유자의 지분은 균등한 것으로 추정한다.", "공유자의 지분은 균등한 것으로 본다."),
            ("void_to_voidable", "불공정한 법률행위는 무효로 한다.", "불공정한 법률행위는 취소할 수 있다."),
            ("good_to_bad_faith", "그 취소는 선의의 제삼자에게 대항하지 못한다.", "그 취소는 악의의 제삼자에게 대항하지 못한다."),
            ("without_to_with_consent", "임차인은 임대인의 동의없이 임차물을 전대하지 못한다.", "임차인은 임대인의 동의를 얻어 임차물을 전대하지 못한다."),
            ("with_to_without_consent", "국무총리는 국회의 동의를 얻어 대통령이 임명한다.", "국무총리는 국회의 동의 없이 대통령이 임명한다."),
            ("mutatis_to_excluded", "소장에는 준비서면에 관한 규정을 준용한다.", "소장에는 준비서면에 관한 규정을 준용하지 아니한다."),
            ("prospective_to_retroactive", "계약을 해지한 때에는 계약은 장래에 대하여 그 효력을 잃는다.", "계약을 해지한 때에는 계약은 소급하여 그 효력을 잃는다."),
        ]
        for rule, s, want in cases:
            with self.subTest(rule):
                self.assertEqual(self.flips(s).get(rule), want)

    def test_number_only_when_single_and_not_penal(self):
        got = b.number_flip("채권은 10년간 행사하지 아니하면 소멸시효가 완성한다.")
        self.assertEqual(got[0], "10년")
        self.assertIn(got[1], ("5년", "20년"))
        for s in ("안 날부터 3년, 있은 날부터 10년간 행사하지 아니하면 소멸한다.", "그 자는 5년 이하의 징역에 처한다.", "삼년간 청구할 수 있고 1년 이내에 하여야 한다."):
            self.assertIsNone(b.number_flip(s), s)

    def test_number_ignores_article_numbers(self):
        self.assertEqual(b.number_flip("제146조에 따른 권리는 3년간 행사하여야 한다.")[0], "3년")

    def test_unsound_flips_are_refused(self):
        """읽어 보고 찾은 결함마다 하나씩."""
        self.assertNotIn("without_to_with_consent", self.flips("공유자는 다른 공유자의 승낙 없이 그 지분을 양도할 수 있다."))  # 물론해석으로 참
        self.assertNotIn("without_to_with_consent", self.flips("그 장소는 책임자의 승낙없이는 수색할 수 없다."))  # '얻어는'
        self.assertNotIn("discretion_to_duty", self.flips("취소소송은 법률상 이익이 있는 자가 제기할 수 있다."))  # 원고적격
        self.assertNotIn("duty_to_discretion", self.flips("대통령은 선거일 현재 40세에 달하여야 한다."))
        self.assertNotIn("discretion_to_duty", self.flips("고소가 있어야 공소를 제기할 수 있다."))

    def test_context_dependent_sentences_are_unusable(self):
        for s in ("전항의 규정은 채권자에게 이를 준용한다.", "그러나 제삼자의 권리를 해하지 못한다고 한다.", "제1항의 기간은 불변기간으로 하여야 한다.",
                  "다음 각 호의 경우에는 취소할 수 있다고 한다.", "변제자가 과실없이 채권자를 알 수 없는 경우에도 같다."):
            self.assertFalse(b.usable(s), s)
        self.assertTrue(b.usable("제398조제1항의 약정은 손해배상액의 예정으로 추정한다."))

    def test_sentences_are_verbatim_and_strip_notes(self):
        a = art("제5조(능력)\n①미성년자는 동의를 얻어야 한다. 그러나 그러하지 아니하다. <개정 2011.3.7>\n②행위는 취소할 수 있다.")
        got = list(b.sentences(a))
        self.assertEqual([p for p, _ in got], ["①", "①", "②"])
        self.assertTrue(all(s in a["body"] and "<" not in s for _, s in got))


class FalseX(unittest.TestCase):
    def test_flip_found_elsewhere_is_blocked(self):
        c = b.Corpus([art("갑은 을에게 통지하여야 한다.\n갑은 을에게 통지할 수  있다.", article="제1조"), art("병은 정을 해임할 수 있다.", article="제2조"), art("무는 기를 해임할 수 있다.", law="상법", article="제3조")])
        self.assertEqual(c.false_x("민법", "제1조", "갑은 을에게 통지할 수 있다."), "same_article")
        self.assertEqual(c.false_x("민법", "제1조", "병은 정을 해임할 수 있다."), "same_law")
        self.assertEqual(c.false_x("민법", "제1조", "무는 기를 해임할 수 있다."), "other_law")
        self.assertIsNone(c.false_x("민법", "제1조", "경은 신을 해임할 수 있다."))

    def test_number_used_in_same_article_is_dropped(self):
        body = "상인은 상업장부와 중요서류를 10년간 보존하여야 한다. 다만, 전표는 5년간, 부본은 20년간 보존하여야 한다."
        rows, stats = b.candidates([art(body, law="상법", article="제33조")])
        self.assertEqual(stats.get("number_in_same_article"), 1)
        self.assertFalse([r for r in rows if r["category"] == "period_number"])


class Source(unittest.TestCase):
    def make(self, code):
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.executescript("CREATE TABLE sources(source_id INTEGER, code TEXT); CREATE TABLE raw_documents(source_id INTEGER, raw_sha256 TEXT);"
                          "CREATE TABLE statutes(statute_id INTEGER, name TEXT); CREATE TABLE statute_versions(statute_id INTEGER, article TEXT, sort INTEGER, title TEXT, body TEXT, body_sha256 TEXT, effective_from TEXT, effective_to TEXT, raw_sha256 TEXT);")
        con.execute("INSERT INTO sources VALUES(1,?)", (code,))
        con.execute("INSERT INTO raw_documents VALUES(1,'r')")
        con.execute("INSERT INTO statutes VALUES(1,'민법')")
        con.execute("INSERT INTO statute_versions VALUES(1,'제1조',1,'','본문',?, '2020-01-01',NULL,'r')", (b.sha("본문"),))
        return con

    def test_forbidden_source_stops_the_build(self):
        self.assertEqual(len(b.load_articles(self.make("law.go.kr/law"))), 1)
        for code in ("hf/prec", "openrail/x", "legacy/legalize-kr-prec", "unknown"):
            with self.assertRaises(ValueError, msg=code):
                b.load_articles(self.make(code))

    def test_tampered_body_stops_the_build(self):
        con = self.make("law.go.kr/law")
        con.execute("UPDATE statute_versions SET body='바뀐 본문'")
        with self.assertRaises(ValueError):
            b.load_articles(con)


class Shipped(unittest.TestCase):
    """배포하는 파일 자체를 본다. DB 가 없어도 된다."""

    @classmethod
    def setUpClass(cls):
        cls.items = [json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines()]

    def test_size_ids_balance(self):
        n = len(self.items)
        self.assertTrue(300 <= n <= 500, n)
        self.assertEqual(len({i["id"] for i in self.items}), n)
        self.assertEqual(len({i["statement"] for i in self.items}), n)
        self.assertEqual(collections.Counter(i["gold"] for i in self.items), {"O": n // 2, "X": n // 2})
        by = collections.defaultdict(collections.Counter)
        for i in self.items:
            by[i["category"]][i["gold"]] += 1
        self.assertEqual(set(by), set(b.CATEGORIES))
        self.assertTrue(all(c["O"] == c["X"] >= 20 for c in by.values()), by)

    def test_strata_cover_all_laws(self):
        laws = collections.Counter(i["law_name"] for i in self.items)
        self.assertEqual(set(laws), set(b.LAWS))
        self.assertGreaterEqual(min(laws.values()), 10)
        self.assertLessEqual(max(laws.values()) / len(self.items), 0.25)

    def test_required_fields_and_hash(self):
        for i in self.items:
            for k in ("law_name", "article", "law_as_of", "source_key", "category", "original_span", "flipped_span", "gold", "difficulty", "sha256"):
                self.assertIn(k, i)
            self.assertEqual(i["flipped_span"] is None, i["gold"] == "O")
            self.assertEqual(i["sha256"], b.sha(b.canon({k: v for k, v in i.items() if k != "sha256"})))

    def test_no_openrail_or_precedent_source(self):
        self.assertTrue({i["source"] for i in self.items} <= b.ALLOWED_SOURCES)
        self.assertNotIn("openrail", DATA.read_text(encoding="utf-8").lower())

    def test_phrase_alone_does_not_give_the_answer(self):
        self.assertLessEqual(b.surface_baseline(self.items), 0.55)


@unittest.skipUnless(DB.is_file(), "자료 DB 가 없다")
class WithDb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        con = b.connect(DB)
        cls.articles = b.load_articles(con)
        con.close()
        cls.text = DATA.read_text(encoding="utf-8")
        cls.items = [json.loads(x) for x in cls.text.splitlines()]
        with DB.open("rb") as f:
            cls.public = hashlib.file_digest(f, "sha256").hexdigest() == PUBLIC_ARCHIVE_SHA256

    def test_db_is_read_only(self):
        con = b.connect(DB)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("CREATE TABLE x(a)")
        con.close()

    def test_rebuild_is_byte_identical_across_hash_seeds(self):
        """생성 당시 DB 로는 배포 파일과, 공개 DB 로는 정해진 재생성 결과와 바이트까지 같다."""
        code = "import build_ox_flip as b,sys; sys.stdout.write(b.sha(b.dump(b.build(sys.argv[1])[0])))"
        out = {subprocess.run([sys.executable, "-B", "-c", code, str(DB)], cwd=b.HERE, env={**os.environ, "PYTHONHASHSEED": s}, capture_output=True, text=True, check=True).stdout for s in ("0", "1", "77")}
        self.assertEqual(out, {PUBLIC_REBUILD_SHA256 if self.public else b.sha(self.text)})

    def test_every_item_against_db(self):
        """공개 DB 에서는 본문 해시와 띄어쓰기 차이만 허용한다. 그 밖의 지적은 하나도 없어야 한다."""
        body = {(a["law"], a["article"]): a["body"] for a in self.articles}
        hashes, spacing = set(), set()
        for i in self.items:
            text = body[i["law_name"], i["article"]]
            self.assertIn("".join(i["original_sentence"].split()), "".join(text.split()), i["id"])
            if hashlib.sha256(text.encode()).hexdigest() != i["body_sha256"]:
                hashes.add(f"{i['id']}: 원천이나 본문 해시가 다르다")
            if i["original_sentence"] not in text:
                spacing.add(f"{i['id']}: 원문이 조문에 그대로 있지 않다")
        self.assertEqual((len(self.items), len(hashes), len(spacing)), (414, 58, 34) if self.public else (414, 0, 0))
        self.assertEqual(sorted(b.audit(self.items, self.articles)), sorted(hashes | spacing))

    def test_verbatim_and_false_x_independently(self):
        """생성기의 함수를 쓰지 않고 SQL 로 직접 확인한다."""
        con = b.connect(DB)
        rows = con.execute("SELECT s.name, v.article, v.body FROM statute_versions v JOIN statutes s USING(statute_id) WHERE v.effective_from<=? AND (v.effective_to IS NULL OR v.effective_to>?)", (b.LAW_AS_OF,) * 2).fetchall()
        con.close()
        body = {(n, a): t for n, a, t in rows if n in b.LAWS}
        everything = "\n".join("".join(t.split()) for t in body.values())
        text = (lambda s: "".join(s.split())) if self.public else str
        for i in self.items:
            self.assertIn(text(i["original_sentence"]), text(body[(i["law_name"], i["article"])]))
            if i["gold"] == "O":
                self.assertEqual(i["statement"], i["original_sentence"])
            else:
                self.assertNotIn("".join(i["statement"].split()), everything)

    def test_audit_catches_damage(self):
        """해시를 다시 맞춰도 내용 검사에서 걸려야 한다."""
        flagged = {x.split(":")[0] for x in b.audit(self.items, self.articles)}
        for gold in "OX":
            i = next(x for x in self.items if x["gold"] == gold and x["id"] not in flagged)
            rest = [x for x in self.items if x is not i]
            for change in ({"gold": "X" if gold == "O" else "O"}, {"statement": i["statement"][:-3]}, {"source": "hf/prec"}, {"article": "제9999조"}):
                bad = {k: v for k, v in {**i, **change}.items() if k != "sha256"}
                found = b.audit([{**bad, "sha256": b.sha(b.canon(bad))}, *rest], self.articles)
                self.assertTrue([x for x in found if x.startswith(i["id"])], (gold, change))


if __name__ == "__main__":
    unittest.main()
