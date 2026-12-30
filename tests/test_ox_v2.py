"""Offline acceptance tests. The two local source snapshots are required."""
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "oyer_bench"))
import build_ox_v2 as ox

# oyer-lex-db v1.0.0. The index has different SQLite issue IDs. The archive has
# refreshed statute XML (spacing, dates, hashes) and adds the Patent Act.
# Any other database is held to the exact values recorded at generation time.
PUBLIC_INDEX_SHA256 = "a936b5847b04e24aca64e20fc6338036bdd8c113568aefcfbc8502ead2b67aaf"
PUBLIC_ARCHIVE_SHA256 = "48322e5cf78b6337ce332bcbcad8b2e782c06c69dba96c2d9abfcd9e9a3ecd81"
RELEASE_SHA256 = "ebf31a37722c38fd60ef492fa237a3ea9baa3e88c9a33af4622758ae4d0ae657"


def compact(s):
    return "".join(s.split())


class TestFilters(unittest.TestCase):
    def test_opinion_markers(self):
        for title in ("재판관 4인의 합헌의견", "[재판관 5인의 헌법불합치의견]",
                      "반대의견", "별개 의견", "[소수의견]", "보충의견", "反對意見",
                      "일부 위헌", "한정 위헌", "기각의견", "각하의견", "위헌의견"):
            with self.subTest(title=title):
                prefix, tail = ox.opinion_parts("본문이다." + title + "후속 문장이다.")
                self.assertEqual(prefix.rstrip("["), "본문이다.")
                self.assertIn("후속 문장이다.", tail)
        self.assertEqual(ox.court_summary("표지가 없다.", '["법정의견","반대의견"]'), ("", ""))
        self.assertEqual(ox.court_summary("본문이다.재판관 4인의 의견", '["법정의견"]')[0], "본문이다.")

    def test_stem_normalization(self):
        stems = {ox.stem_of((None, "한다", None, f"압수{dot}수색을 한다.")) for dot in ("ㆍ", "·", " ")}
        self.assertEqual(stems, {"압수수색을"})


@unittest.skipUnless(ox.ARCHIVE.is_file() and ox.SEARCH.is_file(), "source DB snapshots absent")
class TestOXv2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = ox.OUT.read_text(encoding="utf8")
        cls.meta_text = ox.OUT.with_suffix(".meta.json").read_text(encoding="utf8")
        cls.meta = json.loads(cls.meta_text)
        cls.rows = list(map(json.loads, cls.text.splitlines()))
        cls.archive = ox.connect(ox.ARCHIVE, True)
        cls.addClassCleanup(cls.archive.close)
        cls.search = ox.connect(ox.SEARCH)
        cls.addClassCleanup(cls.search.close)
        with ox.SEARCH.open("rb") as index:
            cls.public_index = file_digest(index, "sha256").hexdigest() == PUBLIC_INDEX_SHA256
        with ox.ARCHIVE.open("rb") as archive:
            cls.public_archive = file_digest(archive, "sha256").hexdigest() == PUBLIC_ARCHIVE_SHA256
        cls.laws = [i for i in cls.rows if i["source_type"] == "statute"]
        cls.cases = [i for i in cls.rows if i["source_type"] == "precedent"]

    def test_numbers_and_balance(self):
        self.assertEqual(len(self.laws) + len(self.cases), len(self.rows))
        available = {name for (name,) in self.archive.execute("""SELECT DISTINCT name FROM statutes
                     JOIN statute_versions USING(statute_id) WHERE effective_from<='2026-12-29'
                     AND (effective_to IS NULL OR effective_to>'2026-12-29')""")}
        shipped = {i["law_name"] for i in self.laws}
        self.assertEqual(shipped, set(ox.LAWS) - {"특허법"})
        self.assertEqual(len(shipped), 22)
        self.assertLessEqual(shipped, available)
        self.assertEqual(available.intersection(ox.LAWS) - shipped,
                         {"특허법"} if self.public_archive else set())
        self.assertEqual({i["court"] for i in self.cases}, {"대법원", "헌법재판소"})
        for rows, limit in [(self.laws, 1200), (self.cases, 1000), (self.rows, 2200)]:
            self.assertGreaterEqual(len(rows), limit)
            self.assertEqual(Counter(i["gold"] for i in rows), {"O": len(rows)//2, "X": len(rows)//2})
            for normalize in (str, compact):
                counts = defaultdict(Counter)
                for i in rows:
                    token = i["original_span"] if i["gold"] == "O" else i["flipped_span"]
                    self.assertEqual(token, i["shown_phrase"])
                    self.assertIn(token, i["statement"])
                    counts[normalize(token)][i["gold"]] += 1
                self.assertEqual(sum(max(c.values()) for c in counts.values()) / len(rows), .5)
        groups = defaultdict(Counter)
        for i in self.rows:
            groups[i["source_type"], i["category"], tuple(i["pair"])][i["original_span"], i["gold"]] += 1
        for (_, _, pair), cells in groups.items():
            self.assertEqual(set(cells), {(t, g) for t in pair for g in "OX"})
            self.assertEqual(len(set(cells.values())), 1)

    def test_scope_and_one_edit(self):
        for key in ("id", "statement", "original_sentence"):
            self.assertEqual(len({compact(i[key]) for i in self.rows}), len(self.rows))
        self.assertLessEqual(max(Counter((i["law_name"], i["article"]) for i in self.laws).values()), 2)
        self.assertLessEqual(max(Counter(i["case_no"] for i in self.cases).values()), 2)
        for i in self.rows:
            orig, old = i["original_sentence"], i["original_span"]
            self.assertEqual(orig.count(old), 1)
            self.assertTrue(i["question"].endswith("\n\n" + i["statement"]))
            if i["gold"] == "O":
                self.assertIsNone(i["flipped_span"])
                self.assertEqual(orig, i["statement"])
            else:
                self.assertNotEqual(i["flipped_span"], old)
                self.assertEqual(sorted([old, i["flipped_span"]]), i["pair"])
                self.assertEqual(orig.replace(old, i["flipped_span"]), i["statement"])

    def test_origins_against_archive(self):
        src = defaultdict(set)
        for h, sid in self.archive.execute("SELECT raw_sha256,source_id FROM raw_documents"):
            src[h].add(sid)
        codes = dict(self.archive.execute("SELECT source_id,code FROM sources"))
        overlap = 0
        for i in self.rows:
            allow = {1, 2, 14} if i["source_type"] == "statute" else {4, 5, 6, 7, 8, 10, 15}
            actual = src[i["raw_sha256"]]
            overlap += int(9 in actual)
            self.assertTrue(actual and actual <= allow)
            self.assertIn(i["source_id"], actual)
            self.assertEqual(codes[i["source_id"]], i["source"])
            self.assertEqual(i["license_class"], "CC-BY-4.0")
        self.assertEqual(overlap, 0)
        self.assertEqual(self.meta["openrail_overlap"], 0)
        for bad in ({9}, {9, 5}, set()):
            with self.assertRaises(ValueError):
                ox.origin("sample", codes, {"sample": bad}, ox.CASE_IDS)

    def test_law_verbatim_and_dates(self):
        laws = defaultdict(list)
        for name, art, date, h, body in self.archive.execute("""
            SELECT name,article,effective_from,raw_sha256,body FROM statute_versions JOIN statutes USING(statute_id)
            WHERE effective_from<='2026-12-29' AND (effective_to IS NULL OR effective_to>'2026-12-29')"""):
            laws[name, art].append((date, h, body))
        same_source = same_spacing = 0
        for i in self.laws:
            versions = laws[i["law_name"], i["article"]]
            self.assertEqual(len(versions), 1, i["id"])
            date, h, body = versions[0]
            self.assertIn(compact(i["original_sentence"]), compact(body), i["id"])
            same_source += (date, h, sha256(body.encode()).hexdigest()) == (
                i["effective_from"], i["raw_sha256"], i["body_sha256"])
            same_spacing += i["original_sentence"] in body
            if i["gold"] == "X":
                self.assertNotIn(compact(i["statement"][:-1]), compact(body))
                if i["category"] == "period_number":
                    self.assertNotRegex(compact(body), r"(?<!\d)" + i["flipped_span"])
        # test_x_no_corpus_match checks X statements against every law in the archive.
        self.assertEqual((len(self.laws), same_source, same_spacing),
                         (1280, 152, 1242) if self.public_archive else (1280, 1280, 1280))

    def test_source_lookup_answers_every_item(self):
        """Why v2 is closed-book: no language model is needed once the named source can be opened.
        The lookup reads only the source named in the question, never the edit fields."""
        strip = lambda s: re.sub(r"[\sㆍ·]", "", s or "")  # noqa: E731
        right = 0
        for i in self.rows:
            if i["source_type"] == "statute":
                self.assertIn(i["law_name"], i["question"])
                self.assertIn(i["article"], i["question"])
                texts = self.archive.execute("""SELECT body FROM statute_versions JOIN statutes USING(statute_id)
                    WHERE name=? AND article=? AND effective_from<='2026-12-29'
                    AND (effective_to IS NULL OR effective_to>'2026-12-29')""", (i["law_name"], i["article"])).fetchall()
            else:
                self.assertIn(i["case_no"], i["question"])
                texts = self.archive.execute("SELECT holdings FROM decisions WHERE court=? AND case_no=? AND decision_date=?",
                                             (i["court"], i["case_no"], i["decided_on"])).fetchall()
            self.assertTrue(texts, i["id"])
            found = any(strip(i["statement"]) in strip(t) for t, in texts)
            right += ("O" if found else "X") == i["gold"]
        self.assertEqual((right, len(self.rows)), (2280, 2280))

    def indexed_holding(self, item):
        key = item["court"], item["case_no"], item["decided_on"]
        rows = self.search.execute("""SELECT u.id, u.holding FROM issue_units u
            JOIN precedents p ON u.prec_id=p.id
            WHERE p.court=? AND p.case_no=? AND p.decided_on=? AND p.overruled_by IS NULL
            AND u.opinion_type IN ('법정의견','다수의견') AND u.holding IS NOT NULL""", key)
        matches = [(uid, text) for uid, text in rows if sha256(text.encode()).hexdigest() == item["body_sha256"]]
        self.assertEqual(len(matches), 1, item["id"])
        uid, text = matches[0]
        if not self.public_index:
            self.assertEqual(uid, item["issue_id"], item["id"])
        return text

    def test_holding_verbatim_both_snapshots(self):
        units = {(d, h) for d, h in self.archive.execute("""SELECT decision_id,holding FROM issue_units
                 WHERE opinion_type IN ('법정의견','다수의견')""")}
        for i in self.cases:
            key = i["court"], i["case_no"], i["decided_on"]
            self.assertEqual(i["effective_from"], key[2])
            self.assertLessEqual(key[2], "2026-12-29")
            self.assertEqual(self.archive.execute("""SELECT court,case_no,decision_date,raw_sha256
                FROM decisions WHERE decision_id=?""", (i["decision_id"],)).fetchone(), (*key, i["raw_sha256"]))
            holding = self.indexed_holding(i)
            self.assertIn((i["decision_id"], holding), units)
            self.assertIn(i["original_sentence"], holding)
            self.assertTrue(60 <= len(i["original_sentence"]) <= 240)
            self.assertNotRegex(i["original_sentence"], r"원심|이 ?사건|피고|원고|청구인|항소심|상고|이 경우|만으로|반드시|예외적|단순히|불구하고|않는 한|아닌 한")

    def test_excluded_opinion_sentences(self):
        # Sentences from separate opinions, including the pre-flip text of X items.
        # Changing an id, gold or surface form must not bypass this test.
        fingerprints = {
            "2018헌바504": "2c38d023a75f3f6933c0e0195701de4eddd3abc7d04a6a94657b242df6693cff",
            "2017헌마1209": "8c2e00006fbc8b80293bc7de5ba4da806cc4965dcc8d522b1057ca01fe31953b",
            "2016헌마116": "bd9076ff3f68d10c6b251687fa2321d537f7ca12fc35c3f447538fe40786bf79",
            "2020헌마1025": "a749ed42ff2dcda048bbc89b5104e19e60acad8a6794dee0abaeb3b4da181a9f",
            "2015헌바278": "09503a16d769f0e7076a60751dee2cd10fb317e2d838b784e53b85640f437765",
            "2017헌바401": "d636b0ffc6276c8b8af0a3cbb9ca84f73165a3005a6fab9f7f844c08e5cf7d68",
            "2016헌바447": "b0e36b16b625ecad8839d81b86b8f0278d03860ad4f8d32f66bbd9f679b68e1e",
            "2002헌가2": "6c22e5190a042e9213422c9e168f55507e5f47a2064c880c801c2646246e272a",
            "98헌가5": "9a2fd354300f302b0663e10046c3a3f3f5e27e0bd4442aa301db197176e8907f",
            "99헌바81": "c6b74886d5f1959725c9cb3f7ec2e5212aae8e6c84b9959dfaff9b3a5512463e",
            "2020헌가1": "9dc193ba570c483aed1c779a82a2b9f47e6d7c7a10f55bf1b8156f85f90d1f07",
        }
        observed = {sha256(i[k].encode()).hexdigest() for i in self.rows
                    for k in ("original_sentence", "statement")}
        for case, digest in fingerprints.items():
            self.assertNotIn(digest, observed, case)
            full, = self.archive.execute("""SELECT holdings FROM decisions
                WHERE court='헌법재판소' AND case_no=?""", (case,)).fetchone()
            # Positive control: the flagged original really occurs in this excluded tail.
            tail = full[full.index("재판관"):]
            sentences = re.split(r"(?<=다\.)\s*", tail)
            clean = (re.sub(r"^\(\d+\)\s*", "", s.strip()) for s in sentences)
            self.assertIn(digest, {sha256(s.encode()).hexdigest() for s in clean}, case)

    def test_cc_full_summary_boundary(self):
        # Independent scan on whitespace-free source text, without generator helpers.
        marker = re.compile(r"재판관|裁判官|意見|(?:별개|소수|보충|반대|개별|위헌|합헌|헌법불합치"
                            r"|각하|인용|기각|의|\d+인)의견|(?:일부|한정)(?:위헌|합헌)")
        cc = [i for i in self.cases if i["court"] == "헌법재판소"]
        self.assertTrue(cc)
        for i in cc:
            with self.subTest(case=i["case_no"], item=i["id"]):
                full, structure = self.archive.execute("""SELECT holdings,opinion_structure
                    FROM decisions WHERE decision_id=? AND court='헌법재판소'""",
                    (i["decision_id"],)).fetchone()
                unit = self.indexed_holding(i)
                self.assertIn(i["original_sentence"], full)
                labels = json.loads(structure)
                if labels:
                    self.assertIn(labels[0], {"법정의견", "다수의견"})
                    if set(labels) - {"법정의견", "다수의견"}:
                        self.assertRegex(compact(full), marker)
                for raw in (full, unit):
                    text = compact(raw)
                    match = marker.search(text)
                    cut = match.start() if match else len(text)
                    original = compact(i["original_sentence"])
                    self.assertIn(original, text[:cut])
                    self.assertNotIn(original, text[cut:])

    def test_fragments_and_middle_dots(self):
        for i in self.cases:
            self.assertNotRegex(i["original_sentence"], r"^\s*의\s*경우|[/／]|어렵고|(?<![가-힣])법\s*제\d|이지[, ]+.*아니다\.")
        self.assertNotIn("oxv2-1fe428df687cd886c756", {i["id"] for i in self.rows})
        self.assertNotIn("oxv2-7f69d92d42ca3443a306", {i["id"] for i in self.rows})
        self.assertLessEqual(sum(i["case_no"] in {"2016도348", "2025도17532"} for i in self.cases), 1)
        for key in ("statement", "original_sentence"):
            texts = {re.sub(r"[\Wㆍ·]", "", i[key]) for i in self.rows}
            self.assertEqual(len(texts), len(self.rows))
        stems = {re.sub(r"[\Wㆍ·]", "", i["original_sentence"].replace(i["original_span"], "", 1))
                 for i in self.rows}
        self.assertEqual(len(stems), len(self.rows))

    def test_x_no_corpus_match(self):
        targets = [i["statement"] for i in self.rows if i["gold"] == "X"]
        controls = [self.laws[0]["original_sentence"], self.cases[0]["original_sentence"]]
        self.assertEqual(ox.corpus_hits(self.archive, self.search, targets + controls), set(map(compact, controls)))

    def test_public_files(self):
        # Includes the original issue IDs even when validating against the rebuilt index.
        self.assertEqual(sha256(ox.OUT.read_bytes()).hexdigest(), RELEASE_SHA256)
        self.assertEqual(sha256(self.text.encode()).hexdigest(), self.meta["sha256"])
        for text in (self.text, self.meta_text):
            self.assertNotRegex(text, r"(?i)/(?:Users|Volumes|private|home)/|hf/prec|[\w.+-]+@[\w.-]+\.\w+|01[016789]-\d{3,4}-\d{4}|\d{6}-[1-8]\d{6}|[○●□]")
            self.assertNotRegex(text, ox.PII)
        for i in self.rows:
            self.assertEqual(i["sha256"], ox.sha(ox.dump([{k: v for k, v in i.items() if k != "sha256"}])))

    def test_private_export(self):
        cards = list(ox.civil_cards(self.rows))
        self.assertEqual(len({c["card_id"] for c in cards}), len(cards))
        self.assertTrue(all(c["private_only"] for c in cards))
        self.assertTrue({i["id"] for i in self.rows if i["law_name"] in ("민사", "민법")
                         or re.fullmatch(r"\d+다(?:카)?\d+", i.get("case_no", ""))}
                        <= {c["source"]["id"] for c in cards})
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), \
                mock.patch.object(ox, "build", return_value=(self.rows, self.meta)), \
                mock.patch.object(ox, "OUT", Path(tmp) / "data" / ox.OUT.name):
            deck = Path(tmp) / "cards"
            ox.main(["--cards-out", str(deck)])
            self.assertEqual((deck / "cards.jsonl").read_bytes(), ox.dump(cards).encode())
            ox.main(["--check", "--cards-out", str(deck)])
            with self.assertRaises(ValueError):
                ox.main(["--cards-out", str(ROOT / "data" / "cards")])
