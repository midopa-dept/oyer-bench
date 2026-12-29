"""민법 조문별 색인."""
import json
import pathlib
import tempfile
import unittest

from tests import *  # noqa: F401,F403
import export_civil_study_bank as x
import schema

DATA = pathlib.Path(schema.__file__).parent / "data" / "oyer_ox_flip_v1.jsonl"


def mcq(q, text, subject="민법총칙", gold=2):
    return schema.make_item(exam_id="t", year=2099, subject=subject, q_num=q, question=text, choices={k: f"보기{k}" for k in range(1, 5)}, gold=gold, law_as_of=None, source_portal="gosi.kr", license_class=schema.NO_REDIST)


class Keys(unittest.TestCase):
    def test_article_range(self):
        self.assertEqual(x.article_key("제839조의2"), (839, 2))
        self.assertEqual(x.article_key("제1118조"), (1118, 0))
        for bad in ("제1119조", "제0조", "민법", "제3조제1항"):
            self.assertIsNone(x.article_key(bad))

    def test_books(self):
        self.assertEqual([x.book_of(n)[:3] for n in (1, 184, 185, 372, 373, 766, 767, 996, 997, 1118)], ["제1편"] * 2 + ["제2편"] * 2 + ["제3편"] * 2 + ["제4편"] * 2 + ["제5편"] * 2)


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        schema.write_jsonl(self.dir / "e.jsonl", [mcq(1, "제839조의2와 제103조에 관한 물음"), mcq(2, "조문이 없는 물음"), mcq(3, "「형법」 제10조", subject="형법"), mcq(4, "「상법」 제5조와 민법 제2조", subject="상법", gold=[1, 3])])

    def test_multi_article_unindexed_and_other_law(self):
        cards, lost = x.convert([self.dir / "e.jsonl"])
        self.assertEqual([c["card_id"] for c in cards], ["t:상법:4@제2조", "t:민법총칙:1@제103조", "t:민법총칙:1@제839조의2"])
        self.assertEqual([i["id"] for i in lost], ["t:민법총칙:2"])
        self.assertTrue(all(c["private_only"] and tuple(c) == x.CARD_KEYS for c in cards))
        self.assertEqual(cards[0]["back"], "정답 1번. 보기1, 3번. 보기3")

    def test_ox_items_all_indexed_in_order(self):
        cards, lost = x.convert([DATA])
        civil = [r for r in schema.read_jsonl(DATA) if r["law_name"] == "민법"]
        self.assertEqual((len(cards), lost), (len(civil), []))
        self.assertEqual([c["article_sort"] for c in cards], sorted(c["article_sort"] for c in cards))
        self.assertTrue(all(c["front"] and "조문:" in c["back"] and not c["private_only"] for c in cards))

    def test_files_and_guard(self):
        out = x.export([DATA, self.dir / "e.jsonl"], self.dir / "o")
        index = json.loads((self.dir / "o" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(map(len, index.values())), out["cards"])
        self.assertIn("### 민법 제103조", (self.dir / "o" / "civil_code_cards.md").read_text(encoding="utf-8"))
        with self.assertRaises(PermissionError):
            x.export([DATA], self.dir / "study-cards" / "z")


if __name__ == "__main__":
    unittest.main()
