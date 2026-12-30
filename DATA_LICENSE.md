# 이용 조건

`oyer-bench`에는 세 가지 조건이 섞여 있다. 파일마다 다르다. 코드는 GitHub 저장소에만 있고 Hugging Face 데이터셋에는 없다.

| 대상 | 조건 |
|---|---|
| 코드 저장소 [`midopa-dept/oyer-bench`](https://github.com/midopa-dept/oyer-bench)의 코드(`*.py`) | MIT. [LICENSE](LICENSE) |
| `data/oyer_ox_flip_v1.*`, `data/oyer_ox_v2.*`(이 프로젝트가 만든 O/X 문항) | CC BY 4.0 |
| `data/bar_kogl_*.jsonl`, `data/qnet_kogl_exams_v1.jsonl`(국가시험 기출) | 공공누리 제1유형: 출처표시 |
| `data/oyer_ox_v2.jsonl`의 판례 592문항이 거쳐 온 `legalize-kr/precedent-kr`의 저장소 구조·메타데이터 | MIT([고지](#판례-메타데이터-legalize-krprecedent-kr-mit)) |

MIT와 CC BY 4.0은 기출 문항에 미치지 않는다. 기출 문항의 권리는 각 기관에 있고 공공누리 제1유형 조건으로만 쓸 수 있다.

## O/X 문항: CC BY 4.0

문항의 선택과 배열, 바꾼 문장, 발문, 분류에 붙는다. <https://creativecommons.org/licenses/by/4.0/deed.ko>

조문 원문은 저작권법 제7조에 따라 보호받지 못하는 저작물이며 이 라이선스의 대상이 아니다. 조문은 국가법령정보센터(<https://www.law.go.kr>)의 자료에서 왔다. X 문항의 문장은 실제 조문이나 판시와 다르므로 그대로 인용하지 않는다. `oyer_ox_v2`의 원천별 고지는 [REPORT_OX_V2.md](REPORT_OX_V2.md)를 함께 본다.

표시 예: "oyer-ox-flip v1 (oyer-bench), CC BY 4.0"

## 판례 메타데이터: legalize-kr/precedent-kr (MIT)

`data/oyer_ox_v2.jsonl`에서 `source`가 `legacy/legalize-kr-prec`인 592문항은 <https://github.com/legalize-kr/precedent-kr>(리비전 `9495fbb325e9`)을 거쳐 받은 판례에서 만들었다. 원 저장소 README의 "라이선스" 절은 다음과 같다.

> - 판례 원문: 공공저작물 (대한민국 정부 저작물)
> - 저장소 구조, 메타데이터: MIT

2026-12-29에 확인한 그 리비전에는 `LICENSE` 파일과 저작권 표시 줄(연도, 권리자)이 없다. 그래서 권리자 이름을 여기서 지어 적지 않고 원 저장소를 출처로 밝힌다. MIT 허가 고지는 다음과 같다.

```text
MIT License

Source: legalize-kr/precedent-kr (https://github.com/legalize-kr/precedent-kr)
No copyright line is published upstream at revision 9495fbb325e9.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 국가시험 기출: 공공누리 제1유형

조건 원문: <https://www.kogl.or.kr/info/licenseType1.do>. 출처를 표시하면 상업적 이용과 변경을 할 수 있다. 기관이 이용자를 후원하거나 특별한 관계가 있는 것처럼 보이게 해서는 안 된다. 어기면 이용허락이 끝난다. 확인한 날은 2026-12-29다.

### 법무부 (변호사시험)

> 본 저작물은 법무부에서 2012–2021년, 2025년, 2026년 작성하여 공공누리 제1유형으로 개방한 '변호사시험 선택형 문제와 정답'을 이용하였으며, 해당 저작물은 법무부 누리집(<https://www.moj.go.kr>)에서 무료로 내려받을 수 있습니다.

문항의 `source_url`, `answer_url`은 다음 게시물이다. 모두 공공누리 제1유형 표시를 확인했다.

| 회차 | `source_url` | `answer_url` |
|---|---|---|
| 1–10회 | <https://www.moj.go.kr/bbs/moj/150/568844/artclView.do> | 같은 게시물 |
| 14회 | <https://www.moj.go.kr/bbs/moj/150/591294/artclView.do> | <https://www.moj.go.kr/bbs/moj/150/592142/artclView.do> |
| 15회 | <https://www.moj.go.kr/bbs/moj/150/602397/artclView.do> | <https://www.moj.go.kr/bbs/moj/150/603464/artclView.do> |

원본 HWP 파일이 붙은 게시물이 위와 다른 회차는 다음과 같다.

| 회차 | 선택형 문제지 | 정답 |
|---|---|---|
| 8회 | <https://www.moj.go.kr/bbs/moj/150/487121/artclView.do> | <https://www.moj.go.kr/bbs/moj/150/487124/artclView.do>(정답가안) |
| 9회 | <https://www.moj.go.kr/bbs/moj/150/519023/artclView.do> | <https://www.moj.go.kr/bbs/moj/150/519030/artclView.do>(정답가안) |
| 10회 | <https://www.moj.go.kr/bbs/moj/150/541728/artclView.do> | <https://www.moj.go.kr/bbs/moj/150/541731/artclView.do>(정답가안) |
| 14회 | 위 `source_url` | <https://www.moj.go.kr/bbs/moj/150/591292/artclView.do>(정답가안) |
| 15회 | 위 `source_url` | <https://www.moj.go.kr/bbs/moj/150/602396/artclView.do>(정답가안) |

14회와 15회의 `answer_url` 게시물에는 첨부가 없다. 확정 정답이 정답가안과 같다고 알리는 글이다. 9회는 통합 게시물의 확정 정답을 쓴다(형사법 31번 정답 없음, 묶음에서 제외). 9회 정답만 따로 올린 게시물(519521)에는 공공누리 제4유형이 표시되어 있어 근거로 삼지 않았고, 제1유형으로 개방한 통합 게시물(568844)을 근거로 한다.

11–13회는 넣지 않았다. `moj.go.kr`의 첨부 내려받기가 쿠키를 요구하는 307(cookie wall)로 응답했고 우회하지 않았다.

### 한국산업인력공단 (큐넷 국가전문자격 1차)

> 본 저작물은 한국산업인력공단에서 2022–2024년, 2026년 작성하여 공공누리 제1유형으로 개방한 '국가전문자격 1차 시험문제지와 최종정답'을 이용하였으며, 해당 저작물은 큐넷(<https://www.q-net.or.kr>)에서 무료로 내려받을 수 있습니다.

| 시험 | 연도 | 문제지 게시물 `artlSeq` | 정답 게시물 `artlSeq` | `gId` |
|---|---|---|---|---|
| 공인노무사(33회) | 2024 | 5213344, 5213345 | 5213671 | 05 |
| 행정사(10회) | 2022 | 5210221 | 5210559 | 31 |
| 변리사(60회) | 2023 | 5211681 | 5212492 | 51 |
| 변리사(61회) | 2024 | 5212943 | 5213207 | 51 |
| 변리사(63회) | 2026 | 5255124 | 5263533 | 51 |
| 감정평가사(35회) | 2024 | 5213229 | 5213371 | 60 |
| 세무사(61회) | 2024 | 5213275 | 5213673 | 22 |

게시물 주소는 `https://www.q-net.or.kr/cst003.do?id=cst00302&gSite=L&gId=<gId>&artlSeq=<artlSeq>&boardId=Q004`다. 문항마다 `source_url`, `answer_url`에도 적혀 있다.

### 원본과 다른 점

- HWP, PDF에서 글을 뽑아 JSONL로 바꿨다. PDF 줄바꿈 자리의 낱말은 띄어 쓰인 채 남을 수 있다.
- 큐넷의 최종정답은 그림이어서 옮겨 적었다(`gold_source: official_answer_image_transcribed`).
- 변호사시험 8문항의 선지 5 끝에 붙어 있던 시험지 끝 표시("[보기] 이하부터는 여백입니다")를 뗐다.
- 일부 문항을 뺐다. 목록과 까닭은 [`data/kogl_bundle.meta.json`](data/kogl_bundle.meta.json)의 `excluded`에 있다.
- `split`, `polarity`, `statute_refs` 같은 칸은 이 프로젝트가 붙인 것이며 기관의 자료가 아니다.

## 시험지 파서로 만든 결과

`parse_exam.py`로 직접 내려받은 다른 시험을 바꾼 결과에는 위 조건이 적용되지 않는다. `license_class`가 `PARSER_ONLY_NO_REDIST`나 `UNVERIFIED_PARSER_ONLY`인 문항은 공개하지 않는다.
