[English](README.en.md)

# oyer-bench

한국 법률 문항 4,749개로 모델의 정답률을 측정하고 두 모델의 결과를 비교하세요.

> **법전과 판례에 월세를 금한다.**<br>
> 법은 읽을 수 있을 때 비로소 법이다. [선언문 전문 →](MANIFESTO.md)

- 국가시험 6종의 기출 2,469문항과 조문·판례 O/X 2,280문항을 제공합니다.
- `openrail` 출처에서 가져온 문항은 0개입니다.
- 하나의 채점기로 선택형과 O/X 답안을 채점합니다. 직접 받은 시험지도 파서로 변환할 수 있습니다.

## 빠른 시작

`oyer-bench`는 연구와 모델 평가용 데이터셋입니다. 법률 자문을 제공하지 않습니다.

저장소를 내려받아 압축을 푼 뒤 해당 폴더에서 터미널을 여세요. 예시에서는 모델을 호출하지 않고 변호사시험 한 문항에만 답을 제출합니다.

| 단계 | macOS | Windows 10/11 |
|---|---|---|
| 1. Python 준비 | [Python 3.11 이상](https://www.python.org/downloads/)을 설치하고 `python3 --version`으로 확인하세요. | [Python 3.11 이상](https://www.python.org/downloads/)을 설치할 때 **Add python.exe to PATH**를 선택하고 `python --version`으로 확인하세요. |
| 2. 답안 작성 | 아래 한 줄을 `pred.jsonl`에 UTF-8로 저장하세요. | 아래 한 줄을 `pred.jsonl`에 UTF-8로 저장하세요. |
| 3. 채점 | `python3 scorer.py --items data/bar_kogl_train_dev.jsonl --pred pred.jsonl` | `python scorer.py --items data/bar_kogl_train_dev.jsonl --pred pred.jsonl` |

```json
{"id":"bar1:공법:1","pred":3}
```

첫 문항의 정답은 3번입니다. 나머지 1,636문항은 미응답으로 처리해 오답에 포함합니다. 실제 평가에서는 각 문항의 `id`와 예측한 `pred`를 한 줄씩 저장하세요. O/X 문항은 `"O"` 또는 `"X"`로 답하세요.

## 트랙별 구성

| 트랙 | 내용 | 파일 | 문항 | 이용 조건 |
|---|---|---|---:|---|
| 1 | 변호사시험 선택형 1~10회와 15회 | `data/bar_kogl_train_dev.jsonl` | 1,637 | 공공누리 제1유형 |
| 1 | 변호사시험 선택형 14회 | `data/bar_kogl_blind_test.jsonl` | 150 | 공공누리 제1유형 |
| 1 | 큐넷 1차 법 과목 | `data/qnet_kogl_exams_v1.jsonl` | 682 | 공공누리 제1유형 |
| 2 | 직접 받은 4지선다 시험지용 파서 | `parse_exam.py`, `parsers/` | 0 | MIT |
| 3 | 조문·판례 O/X v2 | `data/oyer_ox_v2.jsonl` | 2,280 | CC BY 4.0 |
| | **v1.0 합계** | | **4,749** | |

호환성을 위해 이전 버전인 `data/oyer_ox_flip_v1.jsonl`(조문 O/X 414문항, CC BY 4.0)도 제공합니다. 합계에서는 제외합니다.

### 트랙 1. 국가시험 기출 2,469문항

| 시험 | 연도 또는 회차 | 문항 |
|---|---|---:|
| 변호사시험 | 1~10회, 14회, 15회 | 1,787 |
| 공인노무사 | 2024 | 159 |
| 세무사 | 2024 | 157 |
| 변리사 | 2023, 2024, 2026 | 237 |
| 감정평가사 | 2024 | 80 |
| 행정사 | 2022 | 49 |

모두 5지선다이며 `gold`는 1부터 5까지의 정수입니다. 한 줄에 한 문항을 담습니다.

| 구분 | 필드 |
|---|---|
| 문항 | `id`, `exam_name`, `exam_round`, `year`, `subject`, `q_num`, `question`, `choices`, `gold` |
| 분류 | `split`, `polarity`(단일 선택 또는 조합), `statements`, `statute_refs` |
| 출처 | `agency`, `source_url`, `answer_url`, `gold_source`, `license_class`, `verified_on`, `law_as_of` |

큐넷의 최종정답 이미지에서 답 690개를 옮겨 적었습니다. 같은 글자 모양에 다른 답이 붙은 사례는 없었습니다. 복수 정답이나 전항 정답인 6문항과 두 단의 선지가 섞인 세무사 세법학개론 65번, 67번을 제외해 682문항을 수록했습니다. [기출 메타데이터](data/kogl_bundle.meta.json)에서 제외 사유, 파일 해시와 과목별 문항 수를 확인하세요.

### 트랙 2. 직접 받은 시험지

이 트랙은 파서만 제공합니다. 2026년 7급 행정법과 민법, 법원행시 1차 헌법 PDF에서 과목마다 4지선다 25문항과 정답 25개가 순서대로 맞는지 확인했습니다.

### 트랙 3. 조문·판례 O/X 2,280문항

법률 22개의 조문에서 1,280문항, 대법원 판결에서 881문항, 헌법재판소 결정에서 119문항을 만들었습니다. O와 X는 각각 1,140문항입니다. 바꾼 어구별로 가장 흔한 답을 고르면 공백을 제거하기 전후 모두 정답률이 50.0%입니다. [O/X 생성 보고서](REPORT_OX_V2.md)에서 검증 방법을 확인하세요.

**원문 없이 푸는 문항(closed-book)입니다.** 문항에 조문 번호나 사건번호가 적혀 있습니다. 원문 DB를 열 수 있으면 언어 모델 없이도 제시문이 그 조문이나 판결 요지에 들어 있는지만 비교해 2,280/2,280을 맞힙니다(공백과 가운뎃점 무시).

- 모델이 조문과 판시를 기억하는지 재려면 검색과 원문 없이 `question`만 주세요.
- 검색 능력을 재려면 무엇을 어떻게 보여 주었는지 함께 적고, 정답이 되는 원문 문장을 그대로 넣어 주지 마세요.
- 원문을 본 점수를 법률 추론 능력으로 읽거나 원문 없이 잰 점수와 한 순위표에 섞지 마세요.
- 50.0%는 바꾼 어구만 본 기준선입니다. 문맥에 남은 단서까지 통제하지는 않았습니다.

## 사용법

아래 명령에서 macOS는 `python` 대신 `python3`를 사용하세요. 채점에는 Python 표준 라이브러리만 필요합니다.

### 답안 두 개 비교

```sh
python scorer.py --items data/bar_kogl_blind_test.jsonl --pred pred_a.jsonl --pred-b pred_b.jsonl --json score.json
```

정답률과 Wilson 95% 신뢰구간을 표시하고 두 답안을 McNemar 검정으로 비교합니다. 답안에 `citations` 목록이 있으면 `--db legal_archive.db`로 인용한 조문이나 판례가 존재하는지 확인하세요. 인용이 답을 뒷받침하는지는 별도로 검토하세요.

### 시험지 변환

시험지와 정답표를 먼저 내려받으세요. PDF를 직접 읽으려면 `pypdf` 또는 `pdftotext`가 필요합니다.

```sh
python parse_exam.py --portal gosi --grade 7 --subject 행정법 --year 2026 --paper paper.pdf --answers final.pdf --expect 25 --out items.jsonl
python parse_exam.py --portal qnet --exam 행정사 --year 2022 --ranges 민법총칙:1-25,행정법:26-50,행정학개론:51-75 --paper paper.pdf --answers key.csv --layout --expect 75 --out items.jsonl
```

- 정답표는 과목별 한 줄, 문번과 정답의 짝, 가로 표 또는 CSV 형식으로 준비하세요.
- 이미지 정답표는 `q_num,gold` CSV로 옮기세요. 과목마다 번호가 1부터 시작하면 `subject,q_num,gold`를 사용하세요. 복수 정답은 `"1,4"`처럼, 무효 문항은 `정답 없음`으로 적으세요.
- `--layout`은 단어 사이 공백이 사라지는 한 단짜리 PDF에만 사용하세요. 문항 번호가 끊기거나 선지 또는 정답이 부족하면 변환을 중단합니다. 변환한 문항을 원본과 대조하세요.

### oyer-harness로 풀기

```sh
python run_ood.py --harness-src ../oyer-harness/src --items items.jsonl --work out --law-as-of 2025-04-05 -- --arm A --base-url http://127.0.0.1:8080/v1
```

`--` 뒤의 인자는 `run_ab`에 전달합니다. 하네스가 선지 다섯 개를 요구하므로 4지선다에는 5번, O/X에는 3~5번을 빈 선지로 추가합니다. 빈 선지를 고르면 오답으로 처리합니다. 정답이 없거나 여러 개인 문항은 제외하고 `score.json`의 `dropped_by_adapter`에 기록합니다.

### O/X v1 필드와 학습 카드

| 구분 | 필드 |
|---|---|
| 문항 | `id`, `exam_id`, `format`, `question`, `statement`, `gold` |
| 조문 | `law_name`, `article`, `paragraph`, `article_title`, `law_as_of`, `effective_from` |
| 수정 내역 | `category`, `category_ko`, `rule`, `original_span`, `flipped_span`, `original_sentence`, `shown_phrase`, `difficulty` |
| 출처와 해시 | `source_key`, `source`, `body_sha256`, `raw_sha256`, `license`, `source_text_status`, `generator`, `sha256` |

모델에는 `question`만 보여 주세요. 다른 필드에는 정답 단서가 있습니다. `difficulty`는 분류와 문장 길이로 정하며 실제 정답률을 반영하지 않습니다.

`export_civil_study_bank.py`로 민법 문항을 [조문별 학습 카드](STUDY_CARD_SCHEMA.md)로 바꿀 수 있습니다. v2 생성기에서 개인 복습 카드를 만들려면 `--cards-out`으로 저장소 밖의 폴더를 지정하세요.

## 재현과 테스트

일반 채점에는 DB가 필요 없습니다. O/X 문항을 원문과 대조하려면 [oyer-lex-db](https://huggingface.co/datasets/midopa-dept/oyer-lex-db)에서 아래 파일을 받아 저장소 루트 기준 경로에 복사하거나 링크하세요.

| 다운로드 파일 | 테스트가 찾는 경로 | 용도 |
|---|---|---|
| `legal_archive.public-clean.db` | `../archive/legal_archive.db` | v1·v2 원본, 채점기 인용 확인(`--db`) |
| `legal_search_20270101-c.db` | `../index/legal_search_20270101-c.db` | v2 판례 색인(`--index`) |

```sh
python -IB -X utf8 -W default -m unittest discover -s tests -v
```

테스트는 배포한 O/X 문항을 `oyer-lex-db` v1.0.0의 원문과 모두 대조합니다. v1 테스트에 다른 원본을 쓰려면 `OYER_BENCH_DB`로 위치를 지정하세요.

**대조 범위** — v1.0.0 원본은 법령 2,066개를 담고 있으며, 문항을 만들 때 없던 특허법도 들어 있습니다. 조문 XML을 새로 받아 일부 띄어쓰기와 해시가 달라졌습니다. 공백을 빼고 비교하면 v1 414문항과 v2 조문 1,280문항의 원문이 모두 해당 조문에 있습니다. 띄어쓰기까지 같은 문항은 각각 380개와 1,242개입니다. 색인도 다시 만들어 판례 1,000문항 중 719개의 `issue_id`가 달라졌지만, 법원·사건번호·선고일·요지 SHA-256으로는 모두 유일하게 일치합니다.

**바이트 단위 재현** — `build_ox_flip.py --check`와 `src/oyer_bench/build_ox_v2.py --check`가 통과하려면 생성 당시의 원본을 `--db`로, v2는 당시의 색인도 `--index`로 지정해야 합니다. 이 스냅샷은 `oyer-lex-db` v1.0.0의 파일과 다릅니다. v1.0.0으로 다시 생성하면 결과가 배포 파일과 달라집니다. v1은 414문항 중 341개만 배포본과 ID가 같습니다. v2는 법령 23개에서 2,296문항이 나오고 그중 1,611개가 배포본과 ID가 같습니다.

하네스 연동 테스트는 `OYER_HARNESS_SRC`를 `oyer-harness`의 `src` 폴더로 지정하세요. 필요한 파일이 없으면 해당 테스트만 건너뜁니다. 기출 묶음을 다시 만들 때는 `src/oyer_bench/build_kogl_bundle.py`에 `--harness-data`와 `--qnet-dir`을 지정하세요.

## 라이선스

선언문은 프로젝트의 철학을 설명합니다. 코드의 이용 조건은 [LICENSE](LICENSE), 데이터의 이용 조건은 [DATA_LICENSE.md](DATA_LICENSE.md)를 따릅니다.

| 대상 | 조건 |
|---|---|
| Python 코드 | [MIT](LICENSE) |
| O/X v1과 v2 | CC BY 4.0 |
| 판례 592문항에 사용한 `legalize-kr/precedent-kr` 메타데이터 | MIT |
| 국가시험 기출 | 공공누리 제1유형(KOGL Type 1), 출처 표시 |

[선언문](MANIFESTO.md) 제4조의 AGPL은 `oyer-lex`와 `oyer-harness` 코드에 적용합니다. 기출 문항의 권리는 각 기관에 있습니다. 직접 변환한 시험지에는 원출처의 조건이 적용됩니다. [시험별 조사](LICENSING_AUDIT.md)를 확인하고 재배포가 제한되거나 조건을 확인하지 못한 문항은 공개하지 마세요.

## 관련 저장소

| 저장소 | 용도 |
|---|---|
| [oyer-lex](https://github.com/midopa-dept/oyer-lex) | 한국 법령과 판례를 검색하고 읽습니다. |
| [oyer-harness](https://github.com/midopa-dept/oyer-harness) | 로컬 웹 앱이나 CLI에서 법률 질문을 하고 인용을 확인합니다. |
| [oyer-bench](https://github.com/midopa-dept/oyer-bench) | 국가시험 기출과 O/X 문항으로 모델의 답을 채점합니다. |
| [Hugging Face · oyer-lex-db & Models](https://huggingface.co/midopa-dept) | [oyer-lex-db](https://huggingface.co/datasets/midopa-dept/oyer-lex-db)에서 판결문 원본 `legal_archive.public-clean.db`, 검색 색인 `law_search.sqlite`, 미리 만든 `oyer-harness` 색인 `legal_search_20270101-c.db`를 받으세요. |

## 참고 및 한계

- `train_dev`로 지시문과 설정을 조정하고 확정한 뒤에만 14회 `blind_test`를 사용하세요. 공개 기출은 모델이 학습 중에 접했을 수 있습니다.
- `oyer-harness` 개발에는 두 회차를 이미 썼습니다. `train_dev`에 든 5회 60문항은 어댑터 학습에서만 뺐고, 개발판을 견주는 데 일곱 번 썼습니다. 14회에서 블라인드였던 것은 v0.3의 첫 실행뿐입니다. v0.4는 그 점수를 본 뒤에 만들어 다시 쟀습니다. `blind_test`는 파일 이름이며 `oyer-harness` 점수가 모두 블라인드라는 뜻은 아닙니다.
- 변호사시험 11~13회는 첨부 파일을 받을 때 쿠키가 필요해 제외했습니다. 6회 공법 5번, 8번, 12번, 31번은 조문 항 번호와 선지 번호가 섞여 제외했습니다.
- 큐넷 정답 검사는 글자 모양의 일관성만 확인했습니다. 별도의 검토자가 다시 읽어 대조하지 않았습니다. PDF 줄바꿈 때문에 단어가 나뉜 곳도 있습니다.
- `law_as_of`는 시험일을 확인한 변호사시험 회차에만 있습니다. 정답은 시험 당시 법을 기준으로 합니다.
- O/X는 조문 문구와 판시를 정확히 아는지 평가합니다. 사례 해결력은 별도로 평가하세요. X 문장은 원문을 고쳤으므로 인용하지 마세요.
