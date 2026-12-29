"""공공누리 제1유형 묶음: 문항 수, 정답, 출처표시, 분할, 해시."""
import collections
import hashlib
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src" / "oyer_bench"))

import build_kogl_bundle as b  # noqa: E402
import schema  # noqa: E402

DATA = ROOT / "data"
FILES = ("bar_kogl_train_dev.jsonl", "bar_kogl_blind_test.jsonl", "qnet_kogl_exams_v1.jsonl")


class Bundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = json.loads((DATA / "kogl_bundle.meta.json").read_text(encoding="utf-8"))
        cls.files = {name: schema.load_items(DATA / name) for name in FILES}
        cls.items = [i for v in cls.files.values() for i in v]

    def test_counts_and_hashes_match_meta(self):
        self.assertEqual({k: len(v) for k, v in self.files.items()}, {"bar_kogl_train_dev.jsonl": 1637, "bar_kogl_blind_test.jsonl": 150, "qnet_kogl_exams_v1.jsonl": 682})
        self.assertEqual(self.meta["total_items"], len(self.items))
        for name, items in self.files.items():
            m = self.meta["files"][name]
            self.assertEqual(m["sha256"], hashlib.sha256((DATA / name).read_bytes()).hexdigest(), name)
            self.assertEqual(m["items"], len(items), name)
            self.assertEqual(m["counts"], b.counts(items), name)

    def test_only_verified_type1(self):
        schema.assert_releasable(self.items)
        for i in self.items:
            self.assertEqual(i["license_class"], schema.KOGL1, i["id"])
            exam = f"bar{i['exam_round']}" if i["source_portal"] == "moj.go.kr" else i["exam_name"]
            self.assertEqual(schema.license_for(i["source_portal"], exam, i["year"], i["subject"]), schema.KOGL1, i["id"])

    def test_attribution_on_every_item(self):
        for i in self.items:
            for k in ("agency", "exam_name", "exam_round", "year", "subject", "source_url", "answer_url", "gold_source", "split", "polarity"):
                self.assertTrue(i.get(k), (i["id"], k))
            self.assertEqual(i["verified_on"], b.VERIFIED_ON)
            self.assertIn(i["polarity"], ("normal", "combo"))
            self.assertRegex(i["source_url"], r"^https://www\.(moj\.go\.kr|q-net\.or\.kr)/")

    def test_every_item_has_a_gold(self):
        # 정수 하나로 통일한다: 목록이 섞이면 HuggingFace datasets 가 파일을 읽지 못한다.
        for i in self.items:
            self.assertTrue(type(i["gold"]) is int and 1 <= i["gold"] <= 5, i["id"])
            self.assertEqual(i["format"], "mcq5", i["id"])

    def test_splits_do_not_mix(self):
        rounds = {name: {i["exam_round"] for i in v if i["source_portal"] == "moj.go.kr"} for name, v in self.files.items()}
        self.assertEqual(rounds["bar_kogl_train_dev.jsonl"], {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15})
        self.assertEqual(rounds["bar_kogl_blind_test.jsonl"], {14})
        for name, split in zip(FILES, ("train_dev", "blind_test", "unassigned")):
            self.assertEqual({i["split"] for i in self.files[name]}, {split})
        self.assertEqual(len({i["id"] for i in self.items}), len(self.items))
        texts = lambda name: {re.sub(r"\s", "", i["question"] + "".join(i["choices"].values())) for i in self.files[name]}
        self.assertFalse(texts("bar_kogl_blind_test.jsonl") & texts("bar_kogl_train_dev.jsonl"))

    def test_qnet_gold_is_the_transcribed_key(self):
        have = {(i["exam_name"], i["year"], i["subject"], i["q_num"]): i["gold"] for i in self.files["qnet_kogl_exams_v1.jsonl"]}
        want = {(p["exam"], p["year"], p["subjects"][0][0], q): g for p in b.PARTS for q, g in b.keys(p).items() if type(g) is int}
        want = {key: g for key, g in want.items() if key not in b.QNET_EXCLUDE}
        self.assertEqual(have, want)
        self.assertEqual({i["gold_source"] for i in self.files["qnet_kogl_exams_v1.jsonl"]}, {b.TRANSCRIBED})

    def test_no_page_furniture_or_local_paths(self):
        for i in self.files["qnet_kogl_exams_v1.jsonl"]:
            text = i["question"] + "\n" + "\n".join(i["choices"].values())
            self.assertIsNone(re.search(r"[AB]\s?형\s*\(|\d\s?교시|책형|제\s*\d\s*과목|[\ue000-\uf8ff\ufffd]", text), i["id"])
        for path in DATA.glob("*kogl*"):
            self.assertIsNone(re.search(r"/(?:Users|Volumes|private|tmp)/", path.read_text(encoding="utf-8")), path.name)

    def test_no_exam_end_marker_in_any_jsonl(self):
        for path in DATA.glob("*.jsonl"):
            self.assertIsNone(re.search(r"이하부터는\s*여백", path.read_text(encoding="utf-8")), path.name)

    def test_structure_guard(self):
        b.check_structure(self.items)
        item = lambda choices: {"id": "x", "question": "발문", "choices": dict(zip("12345", choices))}
        with self.assertRaises(ValueError):
            b.check_structure([item(["가" * 401, "① 가", "② 나", "③ 다", "라" * 20])])
        with self.assertRaises(ValueError):
            b.check_structure([item(["가", "나", "다", "라", "마\n[보기]\n이하부터는 여백입니다"])])
        b.check_structure([item(["가" * 401, "나" * 10, "다" * 10, "라", "마"])])

    def test_excluded_items_stay_out(self):
        reasons = collections.Counter(x["reason"] for x in self.meta["excluded"])
        self.assertEqual(reasons["전항 정답"], 2)
        self.assertEqual(reasons["복수 정답"], 4)
        self.assertEqual(reasons["2-column multi-line choice layout"], 2)
        self.assertEqual(reasons["inline statute paragraph symbol split stem/choices"], 4)
        self.assertEqual(sum(reasons.values()), 15)
        gone = {f"bar6:공법:{q}" for q in (5, 8, 12, 31)} | {f"qnet-세무사-2024:세법학개론:{q}" for q in (65, 67)}
        self.assertFalse(gone & {i["id"] for i in self.items})
        for x in self.meta["excluded"]:
            key = (x["exam"], x.get("round") or x.get("year"), x["q_num"])
            if x["exam"] != "변호사시험":
                self.assertFalse([i for i in self.items if (i["exam_name"], i["year"], i["q_num"]) == key and i["subject"] == x["subject"]], key)


if __name__ == "__main__":
    unittest.main()
