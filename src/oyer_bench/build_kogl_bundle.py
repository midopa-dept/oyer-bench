#!/usr/bin/env python3
"""공공누리 제1유형 기출 묶음(data/bar_kogl_*.jsonl, data/qnet_kogl_exams_v1.jsonl)을 만든다.

내려받기는 하지 않는다. 두 곳을 입력으로 받는다.
- --harness-data: oyer-harness 가 법무부 HWP 에서 읽어 둔 변호사시험 문항·정답(bar{N}/ 와 bar15_*)
- --qnet-dir: 큐넷 게시물의 첨부를 '<artlSeq>_<fileSeq>.bin' 이름으로 받아 둔 폴더. 주소는 SOURCES 에 있고 내용은 SHA-256 으로 대조한다.

큐넷 최종정답은 모두 그림이라 아래 KEYS 는 공식 정답 그림을 보고 옮겨 적은 것이다(gold_source 에 표시).
큐넷 PDF 를 읽으려면 pypdf 가 있어야 한다.
"""
import argparse
import collections
import hashlib
import io
import json
import pathlib
import re
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from oyer_adapter import polarity  # noqa: E402
from parsers import exams, pdf_text  # noqa: E402
from parsers.common import parse_text, strip_footer  # noqa: E402
from schema import KOGL1, assert_releasable, license_for, make_item, write_jsonl  # noqa: E402

VERIFIED_ON = "2026-12-29"
MOJ, HRDK = "법무부", "한국산업인력공단"
TRANSCRIBED = "official_answer_image_transcribed"
TABLE = "official_answer_table"

# ---------- 변호사시험 ----------

BAR_ROUNDS = {"train_dev": (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15), "blind_test": (14,)}
BAR_SUBJECTS = ("public", "civil", "criminal")
# 법무부 게시물의 시험 날짜를 확인해 둔 회차만. 나머지는 None 으로 둔다.
BAR_LAW_AS_OF = {4: "2015-01-05", 5: "2016-01-04", 6: "2017-01-10", 8: "2019-01-08", 9: "2020-01-07", 10: "2021-01-05", 14: "2025-01-14", 15: "2026-01-06"}
_MOJ = "https://www.moj.go.kr/bbs/moj/150/{}/artclView.do"
BAR_POSTS = {**{n: (568844, 568844) for n in range(1, 13)}, 14: (591294, 592142), 15: (602397, 603464)}
# (회차, 파일 과목, 번호): 빼는 까닭
BAR_EXCLUDE = {
    (4, "public", 26): "지문의 고시 표 머리가 추출에서 빠졌다",
    (6, "public", 24): "지문의 별표 표 머리가 추출에서 빠졌다",
    # 발문에 인용한 조문의 ①② 를 선지 표시로 읽어 발문과 선지가 갈라졌다.
    **{(6, "public", q): "inline statute paragraph symbol split stem/choices" for q in (5, 8, 12, 31)},
}
BAR_NOT_BUNDLED = {
    "bar11-bar13": "moj.go.kr 첨부 내려받기가 쿠키를 요구하는 307 재지정(자동 접근 차단)으로 응답해 우회하지 않고 멈췄다",
}


def check_structure(items: list[dict]) -> None:
    """깨진 문항이 묶음에 들어가지 않게 멈춘다: 선지 하나가 400자를 넘고 셋 이상이 10자 미만이거나, 시험지 끝 표시가 남은 것."""
    for i in items:
        sizes = [len(v) for v in i["choices"].values()]
        if sizes and max(sizes) > 400 and sum(n < 10 for n in sizes) >= 3:
            raise ValueError(f"{i['id']}: 선지 하나가 다른 선지를 삼켰다 {sizes}")
        if re.search(r"이하부터는\s*여백", i["question"] + "\n".join(i["choices"].values())):
            raise ValueError(f"{i['id']}: 시험지 끝 표시가 남았다")


def bar_items(data: pathlib.Path, split: str) -> tuple[list[dict], list[dict]]:
    items, excluded = [], []
    for n in BAR_ROUNDS[split]:
        for sub in BAR_SUBJECTS:
            stem = data / f"bar{n}" / f"bar{n}_{sub}" if (data / f"bar{n}").is_dir() else data / f"bar{n}_{sub}"
            questions = [json.loads(x) for x in pathlib.Path(f"{stem}_questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
            answers = json.loads(pathlib.Path(f"{stem}_answers.json").read_text(encoding="utf-8"))
            keep = []
            for q in questions:
                why = BAR_EXCLUDE.get((n, sub, q["q_num"])) or (None if answers["answers"].get(str(q["q_num"])) is not None else "정답 없음")
                if why:
                    excluded.append({"exam": "변호사시험", "round": n, "file_subject": sub, "q_num": q["q_num"], "reason": why})
                else:
                    keep.append({**q, "options": {k: strip_footer(v) for k, v in q["options"].items()}})
            made = exams.from_harness(keep, answers, exam_id=f"bar{n}", year=2011 + n, law_as_of=BAR_LAW_AS_OF.get(n))
            post_q, post_a = BAR_POSTS[n]
            for q, item in zip(keep, made):
                item.update(split=split, polarity="combo" if q["polarity"] == "combo" else "normal", agency=MOJ, exam_name="변호사시험", exam_round=n,
                            source_url=_MOJ.format(post_q), answer_url=_MOJ.format(post_a), gold_source=TABLE, verified_on=VERIFIED_ON)
            items += made
    return items, excluded


# ---------- 큐넷 ----------

_POST = "https://www.q-net.or.kr/cst003.do?id=cst00302&gSite=L&gId={}&artlSeq={}&boardId=Q004"
GID = {"공인노무사": "05", "행정사": "31", "변리사": "51", "감정평가사": "60", "세무사": "22"}

# 받은 첨부의 SHA-256. 옮겨 적은 정답은 이 파일에 대한 것이므로 다르면 멈춘다.
SOURCE_SHA256 = {
    "5213344_2209811": "89a98c40821dd3feb8acd4a32c3b6fb1eb788d1485591203230c401f1964b067",
    "5213345_2209812": "61ceb922e8efdcc6ccba169cbda6da517061a956703aa990a0279bd5af53925c",
    "5213671_2210657": "7424ca402c323427729a0a2beae10b81820e159f729d7acbb4f91c8042d56a1a",
    "5210221_2203015": "79520b1f90bb3f01e6f641d511c5cbeeeddaf34267eb6a7f3cda5718029f4f00",
    "5210559_2203660": "b0bfd8c792e54b34264cb6fc9bcb706ebceb401561b0bb50b3e3278963acdafe",
    "5211681_2206403": "3e6de9a9d0336f7ab29d9f8b55b85ba007b727a38831f198c8764fea8ac9244d",
    "5211681_2206404": "61c7e71c47ca45800f3955844467dd9269e4ea9a9bee2a55051bb62595a8eeb0",
    "5212492_2208395": "8a12369fb6049bd04b82c2af1634fa64644f89a69d0dae4dd4700ccd46b2073c",
    "5212943_2209252": "04e0c296d39d49aa5e6da2647b2f4b8ec4b13f689d05b4c14dd97381e5d6779e",
    "5212943_2209253": "268e91dfc26f46920948eeefbe0bcf2c49e8a6225a90f1a91b6a1afa1ec1d85e",
    "5213207_2209463": "877c14c7fb001a7c99d7611a1e6ff006ce6f929453238cd1559b58358330ab6e",
    "5255124_2251015": "96f14627d36f1e06809bef94eaac7d873fd5a1af90a14330e935cf7023ee9177",
    "5263533_2257249": "128cc5a9be683fe6ab5cf6b710332eb70e5a06621f3cbac4927dd8ff5a72e011",
    "5213229_2209547": "d7d189a3d34a97a96e13452c35344bfad5dadf048e46faabe6a24ca843196f80",
    "5213229_2209548": "f8d1d74d255b9ecb103ebd08a7cb648db56c10595850c68b91fef4f38c088e1a",
    "5213371_2209866": "9097d7720f88191870c73cc5b1e7cfbe94bcbe85a74a9ee0a84c2c33d22e4f97",
    "5213275_2209688": "847b6b3235201b78a8269238e8a1c5fd602989215e1d636d3167794ebe7cf924",
    "5213673_2210660": "57e1b9ac69167f7a2562fd0156641d404973b1e2176f885a80c6e66904096b9a",
}

# 선지가 두 단에 두 줄씩 놓여 추출에서 둘째 줄이 옆 선지로 넘어간 문항. (시험, 연도, 과목, 번호): 빼는 까닭
QNET_EXCLUDE = {("세무사", 2024, "세법학개론", q): "2-column multi-line choice layout" for q in (65, 67)}

# 공식 최종정답 그림에서 옮겨 적었다. 'a,b' 는 복수 정답, 'all' 은 전항 정답. 둘 다 묶음에서 빼고 meta 의 excluded 에 남긴다.
# 한 파일의 gold 에 정수와 목록이 섞이면 pyarrow(HuggingFace datasets)가 파일을 읽지 못한다.
KEYS = {
    "nm2024-labor1": "1 2 4 2 3 4 2 3 2 1 5 4 3 1 3 2 4 5 5 5 3 4 1 4 3 1 2 1 3 5 2 3 3 1 5 4 4 2 1 5",
    "nm2024-labor2": "1 3 2,4 1 3 4 3 5 1 2 5 2 1 5 4 3 2 5 4 1 2 5 4 5 3 4 2 5 3 2 5 1 3 2 2 1 4 2 5 1",
    "nm2024-civil": "4 2 1 1 2 2 1 1 4 4 2 4 5 5 2 4 5 1 5 3 5 3 3 2 5 2 2 5 4 3 5 1 2 5 3 4 4 3 3 5",
    "nm2024-social": "5 1 2 2 4 4 4 4 1 1 5 3 1 4 3 2 5 1 3 2 3 1 5 2 3 2 3 5 5 4 2 4 4 5 5 5 1 4 3 2",
    "hj2022-civil": "2,4 2 2 5 3 3 5 1 4 2 4 4 1 2 3 2 1 5 4 5 2 3 3 1 3",
    "hj2022-admin": "5 3 2 1 5 5 1 4 4 4 5 3 3 3 3 1 2 2 4 1 4 5 2 5 4",
    "pt2023-ip": "3 4 5 4 5 5 4 1 3 5 1 2 3 4 all 2 5 2 2 4 3 3 4 3 5 1 1 4 5 4 3 2 4 5 2 5 5 4 2 1",
    "pt2023-civil": "3 1 3 5 2 2 4 4 5 2 5 1 4 1 1 5 3 4 3 4 5 1 2 2 1 3 5 4 2 2 1 4 3 3 2 5 4 5 3 1",
    "pt2024-ip": "2 4 5 2 1 3 4 1 5 5 3 4 2 3 5 1 3 4 2 5 5 5 1,3 5 3 2 4 4 1 3 1 1 3 2 5 4 5 2 3 4",
    "pt2024-civil": "1 3 4 5 1 2 3 1 5 4 3 3 5 3 2 4 4 1 5 5 4 2 1 2 2 2 3 3 4 4 2 5 1 1 1 4 5 5 3 4",
    "pt2026-ip": "4 2 1 3 5 5 1 2 3 4 4 4,5 1 2 5 4 1 5 2 3 2 1 5 4 4 1 3 3 5 2 2 2 5 1 4 2 5 5 3 3",
    "pt2026-civil": "3 2 2 4 3 4 5 1 2 2 2 1 2 3 3 3 4 3 5 5 4 1 1 2 4 5 4 5 3 1 2 5 4 5 4 3 4 1 3 1",
    "gp2024-civil": "4 4 5 1 3 3 2 2 4 5 5 4 4 5 2 1 3 2 1 1 4 4 5 3 2 1 2 3 2 5 4 5 3 2 3 1 1 2 2 1",
    "gp2024-regulation": "4 5 4 1 3 1 2 3 2 3 4 4 5 5 2 4 5 2 2 3 1 3 1 5 3 2 3 5 4 1 5 5 1 2 4 2 4 4 4 1",
    "sm2024-tax": "4 3 1 1 5 2 4 3 2 1 2 1 5 3 1 5 4 1 5 4 3 5 2 4 1 1 5 5 2 2 5 4 5 5 4 3 2 3 2 4",
    "sm2024-commercial": "5 3 1 2 5 4 3 1 4 1 3 2 5 1 5 2 4 3 3 2 5 4 4 2 all 1 2 4 5 3 1 2 5 4 2 3 5 1 2 4",
    "sm2024-civil": "1 5 1 3 3 4 5 3 3 4 1 4 5 4 2 1 1 5 5 4 3 2 3 3 3 5 2 3 2 1 5 5 2 2 4 3 5 4 4 5",
    "sm2024-litigation": "1 4 2 3 4 3 5 5 2 5 2 1 4 3 4 1 5 4 1 3 3 1 3 4 5 2 3 1 3 4 5 5 2 2 1 5 4 4 1 2",
}

_LAW41 = r"^\s*41\s*\. "
# cut: ("before"|"after", 줄 머리 정규식). 법 과목이 아닌 부분을 잘라낸다.
PARTS = (
    dict(key="nm2024-labor1", exam="공인노무사", year=2024, round=33, post=5213344, file="2209811", answers=(5213671, "2210657"), subjects=[("노동법(1)", 1, 40)]),
    dict(key="nm2024-labor2", exam="공인노무사", year=2024, round=33, post=5213344, file="2209811", answers=(5213671, "2210657"), subjects=[("노동법(2)", 41, 80)]),
    dict(key="nm2024-civil", exam="공인노무사", year=2024, round=33, post=5213345, file="2209812", answers=(5213671, "2210657"), subjects=[("민법", 1, 40)]),
    dict(key="nm2024-social", exam="공인노무사", year=2024, round=33, post=5213345, file="2209812", answers=(5213671, "2210657"), subjects=[("사회보험법", 41, 80)]),
    dict(key="hj2022-civil", exam="행정사", year=2022, round=10, post=5210221, file="2203015", answers=(5210559, "2203660"), subjects=[("민법총칙", 1, 25)]),
    dict(key="hj2022-admin", exam="행정사", year=2022, round=10, post=5210221, file="2203015", answers=(5210559, "2203660"), subjects=[("행정법", 26, 50)]),
    dict(key="pt2023-ip", exam="변리사", year=2023, round=60, post=5211681, file="2206403", answers=(5212492, "2208395"), subjects=[("산업재산권법", 1, 40)]),
    dict(key="pt2023-civil", exam="변리사", year=2023, round=60, post=5211681, file="2206404", answers=(5212492, "2208395"), subjects=[("민법개론", 1, 40)]),
    dict(key="pt2024-ip", exam="변리사", year=2024, round=61, post=5212943, file="2209252", answers=(5213207, "2209463"), subjects=[("산업재산권법", 1, 40)]),
    dict(key="pt2024-civil", exam="변리사", year=2024, round=61, post=5212943, file="2209253", answers=(5213207, "2209463"), subjects=[("민법개론", 1, 40)]),
    dict(key="pt2026-ip", exam="변리사", year=2026, round=63, post=5255124, file="2251015", member="산업재산권법", answers=(5263533, "2257249"), subjects=[("산업재산권법", 1, 40)]),
    dict(key="pt2026-civil", exam="변리사", year=2026, round=63, post=5255124, file="2251015", member="민법개론", answers=(5263533, "2257249"), subjects=[("민법개론", 1, 40)]),
    dict(key="gp2024-civil", exam="감정평가사", year=2024, round=35, post=5213229, file="2209547", answers=(5213371, "2209866"), subjects=[("민법", 1, 40)], cut=("before", r"^\s*경제학원론\s*$")),
    dict(key="gp2024-regulation", exam="감정평가사", year=2024, round=35, post=5213229, file="2209548", answers=(5213371, "2209866"), subjects=[("감정평가관계법규", 1, 40)], cut=("before", r"^\s*회\s*계\s*학\s*$")),
    dict(key="sm2024-tax", exam="세무사", year=2024, round=61, post=5213275, file="2209688", member="1교시", answers=(5213673, "2210660"), subjects=[("세법학개론", 41, 80)], cut=("after", _LAW41)),
    dict(key="sm2024-commercial", exam="세무사", year=2024, round=61, post=5213275, file="2209688", member="(상법)", answers=(5213673, "2210660"), subjects=[("상법", 41, 80)], cut=("after", _LAW41)),
    dict(key="sm2024-civil", exam="세무사", year=2024, round=61, post=5213275, file="2209688", member="(민법)", answers=(5213673, "2210660"), subjects=[("민법", 41, 80)], cut=("after", _LAW41)),
    dict(key="sm2024-litigation", exam="세무사", year=2024, round=61, post=5213275, file="2209688", member="(행정소송법)", answers=(5213673, "2210660"), subjects=[("행정소송법", 41, 80)], cut=("after", _LAW41)),
)


def keys(part: dict) -> dict:
    """{번호: 정답}. 전항 정답은 None."""
    first, last = part["subjects"][0][1], part["subjects"][-1][2]
    tokens = KEYS[part["key"]].split()
    if len(tokens) != last - first + 1:
        raise ValueError(f"{part['key']}: 정답 {len(tokens)}개, 문항 {last - first + 1}개")
    return {q: None if t == "all" else [int(x) for x in t.split(",")] if "," in t else int(t) for q, t in enumerate(tokens, first)}


def source(qnet: pathlib.Path, post: int, seq: str) -> bytes:
    name = f"{post}_{seq}"
    data = (qnet / f"{name}.bin").read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256[name]:
        raise ValueError(f"{name}: 받은 파일이 정답을 옮겨 적은 때의 것과 다르다")
    return data


def paper_text(data: bytes, member: str | None) -> str:
    if member:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = {i.filename if i.flag_bits & 0x800 else i.filename.encode("cp437").decode("cp949"): i for i in z.infolist()}
            found = [i for n, i in names.items() if member in n]
            if len(found) != 1:
                raise ValueError(f"압축에서 {member!r} 를 하나로 고를 수 없다: {sorted(names)}")
            data = z.read(found[0])
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "paper.pdf"
        p.write_bytes(data)
        return pdf_text.extract(p, layout=True)


def cut_text(text: str, cut) -> str:
    if not cut:
        return text
    side, pattern = cut
    m = re.search(pattern, text, re.M)
    if not m:
        raise ValueError(f"자를 자리를 찾지 못했다: {pattern}")
    return text[:m.start()] if side == "before" else text[m.start():]


def part_questions(qnet: pathlib.Path, part: dict, cache: dict) -> list[dict]:
    """한 과목의 문항. 같은 시험지의 다른 과목은 파싱한 뒤 버린다."""
    at = (part["post"], part["file"], part.get("member"))
    if at not in cache:
        cache[at] = paper_text(source(qnet, part["post"], part["file"]), part.get("member"))
    text = cut_text(cache[at], part.get("cut"))
    name, first, last = part["subjects"][0]
    if part["key"].startswith("nm2024"):
        # '제N과목' 줄이 있는 시험지. 세 번째 과목(선택 과목)은 법 과목이 아니라 자른다.
        if (m := re.search(r"^\s*제\s*3\s*과목", text, re.M)):
            text = text[:m.start()]
        got = [q for q in parse_text(text, 5, expect=80) if q["subject"] == name]
    elif part["key"].startswith("hj2022"):
        text = cut_text(text, ("before", r"^\s*행정학개\s*론\s*\("))
        got = [q for q in parse_text(text, 5, ranges=[("민법총칙", 1, 25), ("행정법", 26, 50)], expect=50) if q["subject"] == name]
    else:
        got = parse_text(text, 5, ranges=part["subjects"], expect=last - first + 1)
    if [q["q_num"] for q in got] != list(range(first, last + 1)):
        raise ValueError(f"{part['key']}: 문항 번호가 {first}..{last} 가 아니다")
    return got


def qnet_items(qnet: pathlib.Path) -> tuple[list[dict], list[dict], list[dict]]:
    items, excluded, sources, cache = [], [], [], {}
    for part in PARTS:
        exam, year, subject = part["exam"], part["year"], part["subjects"][0][0]
        gold = keys(part)
        source(qnet, *part["answers"])
        url = _POST.format(GID[exam], part["post"])
        answer_url = _POST.format(GID[exam], part["answers"][0])
        kind = license_for("q-net.or.kr", exam, year, subject)
        if kind != KOGL1:
            raise PermissionError(f"제1유형 확인 목록에 없다: {exam} {year} {subject}")
        qs = part_questions(qnet, part, cache)
        digest = SOURCE_SHA256[f"{part['post']}_{part['file']}"]
        for q in qs:
            if why := QNET_EXCLUDE.get((exam, year, subject, q["q_num"])):
                excluded.append({"exam": exam, "year": year, "subject": subject, "q_num": q["q_num"], "reason": why})
                continue
            if gold[q["q_num"]] is None or isinstance(gold[q["q_num"]], list):
                excluded.append({"exam": exam, "year": year, "subject": subject, "q_num": q["q_num"], "reason": "전항 정답" if gold[q["q_num"]] is None else "복수 정답",
                                 **({"gold": gold[q["q_num"]]} if gold[q["q_num"]] else {})})
                continue
            items.append(make_item(exam_id=f"qnet-{exam}-{year}", year=year, subject=subject, q_num=q["q_num"], question=q["stem"], choices=q["choices"], gold=gold[q["q_num"]],
                                   law_as_of=None, source_portal="q-net.or.kr", license_class=kind, source_sha256=digest, split="unassigned",
                                   polarity="combo" if polarity(q["stem"].split("\n\n")[-1]) == "combo" else "normal", agency=HRDK, exam_name=exam, exam_round=part["round"],
                                   source_url=url, answer_url=answer_url, gold_source=TRANSCRIBED, verified_on=VERIFIED_ON))
        sources.append({"exam": exam, "year": year, "subject": subject, "question_url": url, "answer_url": answer_url, "question_file": f"{part['post']}_{part['file']}",
                        "question_file_sha256": digest, "answer_file": "{}_{}".format(*part["answers"]), "answer_file_sha256": SOURCE_SHA256["{}_{}".format(*part["answers"])], "gold_source": TRANSCRIBED})
    return items, excluded, sources


# ---------- 쓰기 ----------


def counts(items: list[dict]) -> list[dict]:
    c = collections.Counter((i["exam_name"], i["exam_round"], i["year"], i["subject"], i["split"]) for i in items)
    return [{"exam": e, "round": r, "year": y, "subject": s, "split": sp, "items": n} for (e, r, y, s, sp), n in c.items()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--harness-data", type=pathlib.Path, required=True)
    ap.add_argument("--qnet-dir", type=pathlib.Path, required=True)
    ap.add_argument("--out-dir", type=pathlib.Path, default=ROOT / "data")
    a = ap.parse_args(argv)
    train, ex_train = bar_items(a.harness_data, "train_dev")
    blind, ex_blind = bar_items(a.harness_data, "blind_test")
    qnet, ex_qnet, sources = qnet_items(a.qnet_dir)
    files = {"bar_kogl_train_dev.jsonl": train, "bar_kogl_blind_test.jsonl": blind, "qnet_kogl_exams_v1.jsonl": qnet}
    meta = {"verified_on": VERIFIED_ON, "license": "KOGL Type-1 (공공누리 제1유형: 출처표시)", "license_url": "https://www.kogl.or.kr/info/licenseType1.do",
            "total_items": sum(map(len, files.values())), "files": {}, "excluded": ex_train + ex_blind + ex_qnet, "not_bundled": BAR_NOT_BUNDLED,
            "bar_posts": {str(n): {"question_url": _MOJ.format(BAR_POSTS[n][0]), "answer_url": _MOJ.format(BAR_POSTS[n][1])} for rounds in BAR_ROUNDS.values() for n in rounds},
            "qnet_sources": sources}
    for name, items in files.items():
        assert_releasable(items)
        check_structure(items)
        if len({i["id"] for i in items}) != len(items):
            raise ValueError(f"{name}: 문항 id 가 겹친다")
        write_jsonl(a.out_dir / name, items)
        meta["files"][name] = {"sha256": hashlib.sha256((a.out_dir / name).read_bytes()).hexdigest(), "items": len(items), "counts": counts(items)}
        print(f"{name}: {len(items)}문항")
    (a.out_dir / "kogl_bundle.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"합계 {meta['total_items']} · 뺀 문항 {len(meta['excluded'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
