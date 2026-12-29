"""4지·5지 파서와 정답표. 글은 모두 시험용으로 지은 것이고 실제 기출이 아니다."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import schema
from parsers import exams, pdf_text
from parsers.answers import parse_answers, parse_subject_answers
from parsers.common import ParseError, parse_text
from parsers import common

GOSI = """2099년도 가상 시험 행정법총론 가책형 1쪽
1. 가상 행정행위에 대한 설명으로 옳은 것은?
① 첫째 설명은 두 줄에
걸쳐 있다.
② 둘째
③ 셋째
④ 「행정절차법」 제21조제1항에 따른 통지
문 2. 다음 중 옳은 것만을 모두 고르면?
ㄱ. 가상의 처분은 취소할 수 있다.
ㄴ. 「행정소송법」 제20조의 기간은 가상이다.
ㄷ. 부관은
붙일 수 없다.
① ㄱ ② ㄱ, ㄴ ③ ㄴ, ㄷ ④ ㄱ, ㄴ, ㄷ
- 1 -
\f3. 다음 목록에 관한 설명으로 옳지 않은 것은?
1. 목록의 첫 줄
4. 목록의 넷째 줄
① 가 ② 나 ③ 다 ④ 라
"""

FIVE = """제1과목: 민법
1. 민법 제126조에 관한 설명으로 옳은 것은? (제1항①은 인용이다)
① 하나 ② 둘 ③ 셋 ④ 넷
⑤ 다섯
※ 다음 사례를 읽고 물음에 답하시오. (문 2～문 3)
甲은 乙에게 가상의 물건을 팔았다.
2. 위 사례에서 옳은 것은?
① a ② b ③ c ④ d ⑤ e
3. 위 사례에서 민법 제839조의2와 관련하여 옳지 않은 것은?
① a ② b ③ c ④ d ⑤ e
제2과목: 가상법
1. 가상법에 관한 설명으로 옳은 것은?
① a ② b ③ c ④ d ⑤ e
"""


class FourChoice(unittest.TestCase):
    def setUp(self):
        self.items = exams.parse_gosi(GOSI, "문번 1 2 3\n정답 ④ ② ①", year=2099, grade=9, subject="행정법총론", law_as_of="2099-04-01", expect=3)

    def test_shape(self):
        self.assertEqual([(i["q_num"], i["gold"], i["format"]) for i in self.items], [(1, 4, "mcq4"), (2, 2, "mcq4"), (3, 1, "mcq4")])
        self.assertEqual(self.items[0]["choices"]["1"], "첫째 설명은 두 줄에 걸쳐 있다.")
        self.assertEqual({i["license_class"] for i in self.items}, {schema.NO_REDIST})

    def test_combo_and_inline_choices(self):
        q = self.items[1]
        self.assertEqual(q["statements"], {"ㄱ": "가상의 처분은 취소할 수 있다.", "ㄴ": "「행정소송법」 제20조의 기간은 가상이다.", "ㄷ": "부관은 붙일 수 없다."})
        self.assertEqual(q["choices"], {"1": "ㄱ", "2": "ㄱ, ㄴ", "3": "ㄴ, ㄷ", "4": "ㄱ, ㄴ, ㄷ"})

    def test_numbered_list_inside_question_is_not_a_question(self):
        self.assertIn("4. 목록의 넷째 줄", self.items[2]["question"])

    def test_page_marks_are_removed(self):
        text = " ".join(i["question"] + "".join(i["choices"].values()) for i in self.items)
        self.assertNotIn("책형", text)
        self.assertNotIn("- 1 -", text)

    def test_statute_tags(self):
        self.assertEqual(self.items[0]["statute_refs"], [{"law": "행정절차법", "article": "제21조", "paragraph": "제1항"}])
        self.assertEqual(self.items[1]["statute_refs"][0]["law"], "행정소송법")


class FiveChoice(unittest.TestCase):
    def setUp(self):
        self.key = {"민법": {1: 5, 2: 1, 3: [2, 3]}, "가상법": {1: None}}
        self.items = exams.parse_qnet(FIVE, self.key, year=2099, exam="가상자격", law_as_of="2099-05-01", expect=4)

    def test_sections_restart_numbering(self):
        self.assertEqual([(i["subject"], i["q_num"], i["gold"]) for i in self.items], [("민법", 1, 5), ("민법", 2, 1), ("민법", 3, [2, 3]), ("가상법", 1, None)])

    def test_shared_passage_goes_to_its_questions_only(self):
        self.assertEqual(self.items[0]["choices"]["5"], "다섯")
        for i in self.items[1:3]:
            self.assertIn("甲은 乙에게", i["question"])
        self.assertNotIn("甲은 乙에게", self.items[3]["question"])

    def test_circled_number_in_stem(self):
        self.assertIn("제1항①은 인용이다", self.items[0]["question"])

    def test_branch_article(self):
        self.assertIn({"law": "민법", "article": "제839조의2", "paragraph": None}, self.items[2]["statute_refs"])

    def test_unknown_exam_is_not_redistributable(self):
        self.assertEqual({i["license_class"] for i in self.items}, {schema.UNVERIFIED})
        with self.assertRaises(PermissionError):
            schema.assert_releasable(self.items)

    def test_flat_key_with_restarting_numbers_is_refused(self):
        with self.assertRaises(ParseError):
            exams.parse_qnet(FIVE, {1: 1, 2: 1, 3: 1}, year=2099, exam="가상자격")


class Broken(unittest.TestCase):
    def test_missing_choice_and_count(self):
        with self.assertRaises(ParseError):
            parse_text("1. 물음\n① a ② b ③ c", 4, subject="x")
        with self.assertRaises(ParseError):
            parse_text("1. 물음\n① a ② b ③ c ④ d", 4, subject="x", expect=2)
        with self.assertRaises(ParseError):
            parse_text("1. 물음\n① a ② b ③ c ④ d", 4)  # 과목 없음

    def test_missing_answer(self):
        with self.assertRaises(ParseError):
            exams.parse_gosi(GOSI, {1: 1, 2: 2}, year=2099, grade=9, subject="행정법총론")

    def test_ranges(self):
        t = "\n".join(f"{n}. 물음\n① a ② b ③ c ④ d ⑤ e" for n in range(1, 5))
        self.assertEqual([q["subject"] for q in parse_text(t, 5, ranges=[("민법총칙", 1, 2), ("행정법", 3, 4)])], ["민법총칙", "민법총칙", "행정법", "행정법"])


class AnswerTables(unittest.TestCase):
    def test_grid_rows(self):
        self.assertEqual(parse_answers("문번 1 2 3 4\n정답 ① ② ③ ④\n문번 5 6 7\n정답 ④ ④ ①", 4, expect=7), {1: 1, 2: 2, 3: 3, 4: 4, 5: 4, 6: 4, 7: 1})

    def test_grid_with_digit_answers(self):
        self.assertEqual(parse_answers("문번 11 12 13\n정답 5 1 3", 5), {11: 5, 12: 1, 13: 3})

    def test_booklet_rows_need_a_choice(self):
        t = "문번 1 2 3\n가 ① ② ③\n나 ③ ② ①"
        self.assertEqual(parse_answers(t, 4, booklet="나"), {1: 3, 2: 2, 3: 1})
        with self.assertRaises(ParseError):
            parse_answers(t, 4)

    def test_booklet_sections(self):
        t = "[A형]\n1 ① 2 ②\n[B형]\n1 ③ 2 ④"
        self.assertEqual(parse_answers(t, 4, booklet="B"), {1: 3, 2: 4})
        with self.assertRaises(ParseError):
            parse_answers(t, 4)

    def test_pairs_multi_void(self):
        self.assertEqual(parse_answers("1. ③\n2. ①, ④\n3. 정답 없음\n4. 모두 정답", 4), {1: 3, 2: [1, 4], 3: None, 4: [1, 2, 3, 4]})

    def test_csv(self):
        self.assertEqual(parse_answers("q_num,gold\n1,3\n2,\"1,4\"\n3,정답 없음\n", 4), {1: 3, 2: [1, 4], 3: None})

    def test_errors(self):
        for text, kw in (("그림뿐인 정답표", {}), ("1. ③\n1. ④", {}), ("1. ⑤", {}), ("문번 1 2 3\n정답 ① ②", {}), ("1. ③", {"expect": 2})):
            with self.assertRaises(ParseError, msg=text):
                parse_answers(text, 4, **kw)


def q(num, stem=None, n=4):
    return f"{num}. {stem or f'가상 물음 {num}로 옳은 것은?'}\n" + " ".join(f"{c} 보기{num}" for c in "①②③④⑤"[:n]) + "\n"


class FirstQuestion(unittest.TestCase):
    """표지의 번호 줄이 1번을 가로채지 않는다."""

    def check(self, preamble, n=4):
        got = parse_text(preamble + q(1, n=n) + q(2, n=n) + q(3, n=n), n, subject="x")
        self.assertEqual([x["q_num"] for x in got], [1, 2, 3])
        self.assertEqual(got[0]["stem"], "가상 물음 1로 옳은 것은?")

    def test_cover_instructions(self):
        self.check("응시자 유의사항\n1. 답안지에 이름을 쓴다.\n2. 시험 시간은 가상이다.\n3. 문제지를 가져가지 않는다.\n")

    def test_leading_two(self):
        self.check("2. 가상의 둘째 안내문이다.\n")
        self.check("2. 가상의 둘째 안내문이다.\n3. 가상의 셋째 안내문이다.\n", n=5)

    def test_cover_with_choice_marks_is_refused(self):
        with self.assertRaises(ParseError):
            parse_text("1. 표기는 ① ② ③ ④ 가운데 하나로 한다.\n" + q(1) + q(2), 4, subject="x")

    def test_first_question_missing_choices(self):
        with self.assertRaises(ParseError):
            parse_text("1. 가상 물음은?\n① a ② b ③ c\n" + q(2) + q(3), 4, subject="x")

    def test_gap_and_restart_are_refused(self):
        for tail in (q(4) + q(5), q(1) + q(2)):
            with self.assertRaises(ParseError, msg=tail):
                parse_text(q(1) + q(2) + tail, 4, subject="x")


class LeadPassage(unittest.TestCase):
    """첫 문항 앞의 묶음 지문을 버리지 않는다."""

    def check(self, head):
        got = parse_text(f"{head}\n甲은 가상의 사람이다.\n{q(1)}{q(2)}{q(3)}", 4, subject="x")
        for x in got[:2]:
            self.assertIn("甲은 가상의 사람이다.", x["stem"])
        self.assertNotIn("甲", got[2]["stem"])

    def test_heads(self):
        for head in ("※ 다음 사례를 읽고 물음에 답하시오. (문 1～문 2)", "※ 아래 글에 관한 물음이다. (문 1~2)", "[1~2] 다음 글을 읽고 물음에 답하시오.",
                     "[1∼2]", "다음 글을 읽고 물음에 답하시오. (1～2)", "【문 1-2】 다음 지문"):
            with self.subTest(head):
                self.check(head)

    def test_passage_between_questions(self):
        got = parse_text(q(1) + "※ 다음 글을 읽고 답하시오. (문 2～문 3)\n乙의 글이다.\n" + q(2) + q(3), 4, subject="x")
        self.assertEqual(["乙" in x["stem"] for x in got], [False, True, True])
        self.assertNotIn("乙", "".join(got[0]["choices"].values()))

    def test_unranged_passage_is_refused(self):
        for text in ("※ 다음 글을 읽고 물음에 답하시오.\n글\n" + q(1) + q(2), q(1) + "※ 다음 사례를 읽고 물음에 답하시오.\n사례\n" + q(2)):
            with self.assertRaises(ParseError, msg=text):
                parse_text(text, 4, subject="x")


class SubjectHeaders(unittest.TestCase):
    def test_bare_subject_line_does_not_leak_into_choices(self):
        text = q(1) + q(2) + "가상행정법\n" + q(3) + "가상행정학(지방행정 포함)\n" + q(4)
        got = parse_text(text, 4, ranges=[("가상민법", 1, 2), ("가상행정법", 3, 3), ("가상행정학", 4, 4)])
        self.assertEqual([x["choices"]["4"] for x in got], ["보기1", "보기2", "보기3", "보기4"])


class Spacing(unittest.TestCase):
    def test_merge(self):
        layout = "1.가상 물음에  관한 설명\n① ｢가상법｣상  할의무를   진다 ,그리고"
        plain = "1. 가상물음에관한설명\n ① ｢\n가상법｣\n상 할 의무를 진다, 그리고"
        self.assertEqual(pdf_text.merge_spacing(layout, plain), "1. 가상 물음에  관한 설명\n① ｢가상법｣상  할 의무를   진다 , 그리고")


class RunningHeads(unittest.TestCase):
    def test_repeated_page_heads_do_not_reach_the_last_choice(self):
        pages = [f"2099년도 가상 채용 필기시험 가 상 법\n책형 {k}쪽\n{q(k)}이어지는 말이다." for k in (1, 2, 3)]
        got = parse_text("\n\f".join(pdf_text.drop_running_heads(pages)).replace("이어지는 말이다.", ""), 4, subject="x")
        self.assertEqual([x["choices"]["4"] for x in got], ["보기1", "보기2", "보기3"])

    def test_body_lines_stay(self):
        pages = ["본문 첫 줄은 하나뿐이다\n① 선지는 되풀이되어도 남는다\n있다.", "둘째 쪽의 다른 본문 줄\n① 선지는 되풀이되어도 남는다\n있다.", "셋째 쪽의 또 다른 본문 줄\n① 선지는 되풀이되어도 남는다\n있다."]
        self.assertEqual(pdf_text.drop_running_heads(pages), pages)


class Answers(unittest.TestCase):
    def test_answer_row_with_consecutive_numbers(self):
        for row, want in (("정답 1 2 3", [1, 2, 3]), ("정답 2 3 4", [2, 3, 4]), ("답 3 4 5", [3, 4, 5]), ("1 2 3", [1, 2, 3])):
            with self.subTest(row):
                self.assertEqual(parse_answers(f"문번 1 2 3\n{row}", 5), dict(zip([1, 2, 3], want)))
                self.assertEqual(parse_answers(f"번호 6 7 8\n{row}", 5), dict(zip([6, 7, 8], want)))

    def test_unlabelled_number_rows(self):
        self.assertEqual(parse_answers("1 2 3 4 5\n5 4 3 2 1\n6 7 8 9 10\n1 2 3 4 5", 5), dict(zip(range(1, 11), [5, 4, 3, 2, 1, 1, 2, 3, 4, 5])))

    def test_booklet_rows_with_suffix(self):
        t = "문 번 1 2 3\nA형 1 2 3\nB형 3 2 1"
        self.assertEqual(parse_answers(t, 4, booklet="B"), {1: 3, 2: 2, 3: 1})
        with self.assertRaises(ParseError):
            parse_answers(t, 4)

    def test_number_answer_pairs_under_subject_titles(self):
        sheet = "가상 시험 정답표\n과목 가상법 책형 ㉯ 책형\n문번 정답 문번 정답\n1 3 4 1\n2 4 5 2,3\n3 1\n가상 시험 정답표\n영역 가상논리 책형 ㉯ 책형\n문번 정답\n1 2\n2 2\n"
        want = {1: 3, 2: 4, 3: 1, 4: 1, 5: [2, 3]}
        self.assertEqual(parse_subject_answers(sheet, 4, ["가상법"]), {"가상법": want})
        with self.assertRaises(ParseError):
            parse_answers(sheet, 4)  # 과목을 가르지 않으면 1번의 정답이 둘이다

    def test_one_row_per_subject(self):
        sheet = "가상 시험 최종정답\n1 가상계획학 나 3 2 2 2 3 4 4 1 2 3 1 4\n19 가상민법 (가상 편 제외) 나 2 4 1,3 1 4 3 4 4 2 2 1 2\n"
        got = parse_subject_answers(sheet, 4, ["가상민법"])["가상민법"]
        self.assertEqual((len(got), got[1], got[3], got[12]), (12, 2, [1, 3], 2))
        with self.assertRaises(ParseError):
            parse_subject_answers(sheet, 4, ["가상행정법"])
        with self.assertRaises(ParseError):
            parse_subject_answers(sheet, 4, ["가상민법"], booklet="가")

    def test_by_subject(self):
        want = {"가상법(1)": {1: 1, 2: 2}, "가상법(2)": {1: 3, 2: 4}}
        sheet = "제1과목: 가상법(1)\n1. ① 2. ②\n❍ 가상법 (2)\n문번 1 2\n정답 ③ ④"
        self.assertEqual(parse_subject_answers(sheet, 4, list(want)), want)
        table = "subject,q_num,gold\n가상법(1),1,1\n가상법(1),2,2\n가상법(2),1,3\n가상법(2),2,4\n"
        self.assertEqual(parse_subject_answers(table, 4, list(want)), want)
        self.assertIsNone(parse_subject_answers("1. ① 2. ②", 4, list(want)))
        with self.assertRaises(ParseError):
            parse_subject_answers("가상법(1)\n1. ① 2. ②", 4, list(want))
        with self.assertRaises(ParseError):
            parse_answers(table, 4)

    def test_restarting_subjects_with_csv_key(self):
        paper = "제1과목: 가상법(1)\n" + q(1, n=5) + q(2, n=5) + "제2과목: 가상법(2)\n" + q(1, n=5) + q(2, n=5)
        key = "subject,q_num,gold\n가상법(1),1,1\n가상법(1),2,2\n가상법(2),1,3\n가상법(2),2,4\n"
        got = exams.parse_qnet(paper, key, year=2099, exam="가상자격", expect=4)
        self.assertEqual([x["gold"] for x in got], [1, 2, 3, 4])


class Schema(unittest.TestCase):
    def test_from_harness_fails_closed(self):
        qs = [{"q_num": n, "subject": "민사법", "stem": "물음", "options": {str(k): "가" for k in range(1, 6)}} for n in (1, 2)]
        for answers in ({"1": 3}, {"1": 3, "2": None}):
            with self.assertRaises(ValueError, msg=answers):
                exams.from_harness(qs, {"answers": answers}, exam_id="bar99", year=2099, law_as_of=None)

    def test_qnet_license_is_per_exam_year_subject(self):
        ok = lambda *a: schema.license_for("q-net.or.kr", *a) == schema.KOGL1
        self.assertTrue(ok("공인노무사", 2021, "경제학원론"))
        self.assertTrue(ok("공인노무사", 2024, "민법"))
        self.assertTrue(ok("변리사", 2024, "민법개론"))
        for args in (("공인노무사", 2021, "민법"), ("공인노무사", 2023, "민법"), ("공인노무사", 2021), ("변리사", 2022, "민법개론"), ("행정사", 2023, "행정법")):
            self.assertFalse(ok(*args), args)

    def test_validate(self):
        good = exams.parse_gosi(GOSI, {1: 1, 2: 2, 3: 3}, year=2099, grade=7, subject="헌법")[0]
        for change in ({"gold": 5}, {"gold": True}, {"gold": []}, {"format": "mcq5"}, {"extra": 1}, {"law_as_of": "2099.1.1"}, {"license_class": "아마 괜찮음"}, {"q_num": 0}):
            with self.assertRaises(ValueError, msg=change):
                schema.validate({**good, **change})

    def test_license_table_never_guesses(self):
        self.assertEqual(schema.license_for("gosi.kr", "9급", 2025), schema.NO_REDIST)
        self.assertEqual(schema.license_for("exam.scourt.go.kr", "법무사", 2025), schema.UNVERIFIED)
        self.assertEqual(schema.license_for("moj.go.kr", "bar15"), schema.KOGL1)
        self.assertEqual(schema.license_for("moj.go.kr", "bar16"), schema.UNVERIFIED)
        self.assertEqual(schema.license_for("q-net.or.kr", "변리사", 2013), schema.UNVERIFIED)
        self.assertEqual(schema.license_for("q-net.or.kr", "공인노무사", 2019), schema.UNVERIFIED)

    def test_refs(self):
        got = schema.statute_refs("구 「형법」 제10조 및 제12조, 민법 제3조의 해석, 같은 법 제5조의2제3항")
        self.assertEqual([(r["law"], r["article"], r["paragraph"]) for r in got], [("형법", "제10조", None), ("형법", "제12조", None), ("민법", "제3조", None), ("민법", "제5조의2", "제3항")])
        self.assertIsNone(schema.statute_refs("제3조에 따르면")[0]["law"])
        self.assertEqual(schema.statute_refs("「상법」 제5조와 A 회사 정관 제40조"), [{"law": "상법", "article": "제5조", "paragraph": None}])
        self.assertEqual(schema.statute_refs("제3조에 따르면", schema.subject_law("민법총칙"))[0]["law"], "민법")

    def test_from_harness(self):
        q = {"q_num": 1, "exam": "제99회 변호사시험", "subject": "민사법", "sub_area": "민법", "stem": "｢민법｣ 제2조", "options": {str(k): "가" * k for k in range(1, 6)}}
        i = exams.from_harness([q], {"answers": {"1": 3}}, exam_id="bar99", year=2099, law_as_of="2099-01-01")[0]
        self.assertEqual((i["gold"], i["format"], i["category"], i["license_class"]), (3, "mcq5", "민법", schema.UNVERIFIED))


class Cli(unittest.TestCase):
    def test_parse_exam(self):
        root = pathlib.Path(schema.__file__).parent
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "p.txt").write_text(GOSI, encoding="utf-8")
            (d / "a.csv").write_text("q_num,gold\n1,4\n2,2\n3,1\n", encoding="utf-8")
            cmd = [sys.executable, "-B", str(root / "parse_exam.py"), "--portal", "gosi", "--grade", "9", "--subject", "행정법총론", "--year", "2099", "--paper", str(d / "p.txt"), "--answers", str(d / "a.csv"), "--out", str(d / "o.jsonl")]
            subprocess.run([*cmd, "--expect", "3"], check=True, capture_output=True)
            self.assertEqual(len(schema.load_items(d / "o.jsonl")), 3)
            self.assertEqual(subprocess.run([*cmd, "--expect", "4"], capture_output=True).returncode, 1)


class Footer(unittest.TestCase):
    def test_strip_footer(self):
        for tail in ("\n[보기]\n이하부터는 여백입니다", "\n[보기] 이하부터는 여백입니다", " 이하부터는 여백입니다.", "\n이하부터는여백입니다  "):
            self.assertEqual(common.strip_footer("ㄱ, ㄴ" + tail), "ㄱ, ㄴ", repr(tail))
        for keep in ("이하부터는 여백입니다라는 문구", "끝 빈칸 "):
            self.assertEqual(common.strip_footer(keep), keep)

    def test_last_choice_drops_footer(self):
        text = "1. 옳은 것은?\n① 가\n② 나\n③ 다\n④ 라\n⑤ 마\n[보기]\n이하부터는 여백입니다"
        self.assertEqual(common.parse_text(text, 5, subject="민법")[0]["choices"]["5"], "마")


class FromOxRefs(unittest.TestCase):
    ROW = {"id": "x1", "exam_id": "oyer-ox-v2", "law_as_of": "2000-01-01", "law_name": "헌법", "article": None, "gold": "O",
           "category": "possibility", "original_sentence": "가", "question": "판시 요지에 부합하면 O, 다르면 X\n\n가"}

    def test_precedent_domain_is_not_a_law(self):
        self.assertEqual(schema.from_ox(self.ROW, 1)["statute_refs"], [])

    def test_precedent_refs_come_from_question(self):
        row = {**self.ROW, "law_name": "민사", "question": "민법 제103조에 관한 판시다. 제104조도 같다."}
        self.assertEqual(schema.from_ox(row, 1)["statute_refs"], [{"law": "민법", "article": "제103조", "paragraph": None},
                                                               {"law": "민법", "article": "제104조", "paragraph": None}])
        bare = {**row, "question": "제5조의 요건을 갖추어야 한다."}
        self.assertIsNone(schema.from_ox(bare, 1)["statute_refs"][0]["law"])

    def test_statute_item_keeps_its_article(self):
        row = {**self.ROW, "law_name": "민법", "article": "제2조", "question": "제9조를 본다."}
        self.assertEqual(schema.from_ox(row, 1)["statute_refs"], [{"law": "민법", "article": "제2조", "paragraph": None}])


if __name__ == "__main__":
    unittest.main()
