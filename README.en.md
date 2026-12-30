[한국어](README.md)

# oyer-bench

Measure accuracy and compare two models on 4,749 Korean legal questions.

> **Rent on Public Law Is Prohibited.**<br>
> Law is law only when it can be read. [Read the manifesto →](MANIFESTO.en.md)

- Score 2,469 questions from six national exams and 2,280 true/false (O/X) statements drawn from statutes and court decisions.
- The benchmark contains zero items from `openrail` sources.
- Use one scorer for both formats and parse exam papers you supply yourself.

## Quickstart

`oyer-bench` is a dataset for research and model evaluation. It does not provide legal advice.

Download and extract the repository, then open a terminal in its folder. This example submits one answer to the Korean Bar Exam without calling a model.

| Step | macOS | Windows 10/11 |
|---|---|---|
| 1. Install Python | Install [Python 3.11 or later](https://www.python.org/downloads/) and run `python3 --version`. | Install [Python 3.11 or later](https://www.python.org/downloads/), select **Add python.exe to PATH** and run `python --version`. |
| 2. Create a prediction | Save the line below as `pred.jsonl` in UTF-8. | Save the line below as `pred.jsonl` in UTF-8. |
| 3. Score it | `python3 scorer.py --items data/bar_kogl_train_dev.jsonl --pred pred.jsonl` | `python scorer.py --items data/bar_kogl_train_dev.jsonl --pred pred.jsonl` |

```json
{"id":"bar1:공법:1","pred":3}
```

Choice 3 is correct for the first question. The scorer counts the remaining 1,636 unanswered questions as incorrect. For a full evaluation, write one line per item with its `id` and your prediction in `pred`. Use `"O"` for true and `"X"` for false.

## Tracks

| Track | Contents | File | Items | Terms |
|---|---|---|---:|---|
| 1 | Bar Exam, rounds 1 to 10 and 15 | `data/bar_kogl_train_dev.jsonl` | 1,637 | KOGL Type 1 |
| 1 | Bar Exam, round 14 | `data/bar_kogl_blind_test.jsonl` | 150 | KOGL Type 1 |
| 1 | Q-Net first-stage law papers | `data/qnet_kogl_exams_v1.jsonl` | 682 | KOGL Type 1 |
| 2 | Parsers for four-choice papers you supply | `parse_exam.py`, `parsers/` | 0 | MIT |
| 3 | Statute and precedent O/X v2 | `data/oyer_ox_v2.jsonl` | 2,280 | CC BY 4.0 |
| | **v1.0 total** | | **4,749** | |

The legacy file `data/oyer_ox_flip_v1.jsonl` contains 414 statute questions under CC BY 4.0. We keep it for compatibility and exclude it from the total.

### Track 1. National exams (2,469 questions)

| Exam | Year or round | Items |
|---|---|---:|
| Korean Bar Exam | Rounds 1 to 10, 14 and 15 | 1,787 |
| Certified Labor Attorney | 2024 | 159 |
| Certified Tax Accountant | 2024 | 157 |
| Patent Attorney | 2023, 2024, 2026 | 237 |
| Certified Appraiser | 2024 | 80 |
| Administrative Agent | 2022 | 49 |

Each line holds one five-choice question with an integer `gold` from 1 to 5.

| Group | Fields |
|---|---|
| Question | `id`, `exam_name`, `exam_round`, `year`, `subject`, `q_num`, `question`, `choices`, `gold` |
| Classification | `split`, `polarity` (single or combination), `statements`, `statute_refs` |
| Source | `agency`, `source_url`, `answer_url`, `gold_source`, `license_class`, `verified_on`, `law_as_of` |

Q-Net publishes its final keys as images. We transcribed 690 answers and checked that identical glyphs received consistent labels. We excluded six questions with multiple or all choices correct and two with scrambled columns (2024 Tax Accountant, questions 65 and 67), leaving 682. See the [exam metadata](data/kogl_bundle.meta.json) for exclusions, file hashes and counts by subject.

### Track 2. Bring your own papers

This track ships parsers only. We checked three 2026 papers covering Grade 7 administrative law and civil law, and constitutional law for the court administration exam. All 25 four-choice questions in each paper matched their answer keys in order.

### Track 3. Statutes and court holdings (2,280 O/X items)

The set covers 1,280 questions from 22 statutes, 881 from Supreme Court decisions and 119 from Constitutional Court decisions. There are 1,140 questions for each answer. Choosing the most frequent answer for each edited phrase scores 50.0% both before and after removing whitespace. See the [O/X report](REPORT_OX_V2.md) for details.

**This is a closed-book set.** Each question names an article or case number. With access to the source database, a program without a language model scores 2,280/2,280 by checking whether the statement appears in that article or holding, ignoring spaces and middle dots.

- To test what a model remembers, give it only `question`, without search or source text.
- To test retrieval, report what the model was shown and how, and do not hand it the exact source sentence.
- Do not read a score obtained with the source text as legal reasoning, or put it on the same leaderboard as closed-book scores.
- The 50.0% baseline looks only at the edited phrase. Clues left in the surrounding text are not controlled.

## Usage

On macOS, use `python3` in place of `python` below. Scoring uses only the Python standard library.

### Compare predictions

```sh
python scorer.py --items data/bar_kogl_blind_test.jsonl --pred pred_a.jsonl --pred-b pred_b.jsonl --json score.json
```

The scorer reports accuracy with Wilson 95% confidence intervals and compares paired results with McNemar's test. If predictions include a `citations` list, add `--db legal_archive.db` to check whether cited articles and cases exist. Review whether they support the answer separately.

### Convert an exam

Download the paper and answer key yourself. Reading PDFs directly requires `pypdf` or `pdftotext`.

```sh
python parse_exam.py --portal gosi --grade 7 --subject 행정법 --year 2026 --paper paper.pdf --answers final.pdf --expect 25 --out items.jsonl
python parse_exam.py --portal qnet --exam 행정사 --year 2022 --ranges 민법총칙:1-25,행정법:26-50,행정학개론:51-75 --paper paper.pdf --answers key.csv --layout --expect 75 --out items.jsonl
```

- Supply one answer row per subject, question and answer pairs, a horizontal table or a CSV.
- For image keys, transcribe a `q_num,gold` CSV. Use `subject,q_num,gold` if numbering restarts in each subject. Enter multiple answers as `"1,4"` and void items as `정답 없음`.
- Use `--layout` only for single-column PDFs with missing spaces. The parser stops on gaps in numbering, missing choices or incomplete keys. Check a sample against the original.

### Run with oyer-harness

```sh
python run_ood.py --harness-src ../oyer-harness/src --items items.jsonl --work out --law-as-of 2025-04-05 -- --arm A --base-url http://127.0.0.1:8080/v1
```

Arguments after `--` go to `run_ab`. The harness requires five choices. The adapter leaves choice 5 blank on four-choice questions and choices 3 to 5 blank on O/X items. Picking a blank counts as incorrect. The adapter excludes items with no correct answer or multiple correct answers and lists them under `dropped_by_adapter` in `score.json`.

### Legacy O/X fields and study cards

| Group | Fields |
|---|---|
| Question | `id`, `exam_id`, `format`, `question`, `statement`, `gold` |
| Statute | `law_name`, `article`, `paragraph`, `article_title`, `law_as_of`, `effective_from` |
| Edit | `category`, `category_ko`, `rule`, `original_span`, `flipped_span`, `original_sentence`, `shown_phrase`, `difficulty` |
| Provenance | `source_key`, `source`, `body_sha256`, `raw_sha256`, `license`, `source_text_status`, `generator`, `sha256` |

Show the model only `question`. Other fields can reveal the answer. The `difficulty` field reflects category and sentence length, independent of measured accuracy.

Use `export_civil_study_bank.py` to turn civil law items into [study cards by article](STUDY_CARD_SCHEMA.md). To export a private deck with the v2 generator, point `--cards-out` to a folder outside the repository.

## Reproduction and tests

Basic scoring needs no database. To verify the O/X items against their sources, download these files from [oyer-lex-db](https://huggingface.co/datasets/midopa-dept/oyer-lex-db) and copy or link them to the paths below, relative to the repository root.

| Download | Test path | Used for |
|---|---|---|
| `legal_archive.public-clean.db` | `../archive/legal_archive.db` | v1 and v2 source texts, scorer citation checks (`--db`) |
| `legal_search_20270101-c.db` | `../index/legal_search_20270101-c.db` | v2 case law index (`--index`) |

```sh
python -IB -X utf8 -W default -m unittest discover -s tests -v
```

The tests check every shipped O/X item against the source texts in `oyer-lex-db` v1.0.0. To use another archive for the v1 tests, set `OYER_BENCH_DB`.

**What the tests verify** — The v1.0.0 archive holds 2,066 laws, including the Patent Act (특허법), which was missing when the items were generated. Its statute XML was downloaded again, so some spacing and hashes differ. Ignoring whitespace, the source sentences of all 414 v1 items and all 1,280 v2 statute items appear in their articles. Spacing also matches for 380 and 1,242 of them. The index was rebuilt too, which changed the `issue_id` for 719 of the 1,000 case law items. All 1,000 still match exactly one holding by court, case number, decision date and holding SHA-256.

**Byte-for-byte rebuilds** — `build_ox_flip.py --check` and `src/oyer_bench/build_ox_v2.py --check` pass only with the original generation snapshots: the archive via `--db` and, for v2, the index via `--index`. Those snapshots differ from the `oyer-lex-db` v1.0.0 files. Rebuilding from v1.0.0 gives different output. For v1, 341 of the 414 items keep their shipped IDs. For v2, the build yields 2,296 items from 23 laws, and 1,611 of them share IDs with the release.

For integration tests, set `OYER_HARNESS_SRC` to the `src` directory of `oyer-harness`. Tests skip automatically when their inputs are missing. To rebuild the exam bundle, supply `--harness-data` and `--qnet-dir` to `src/oyer_bench/build_kogl_bundle.py`.

## Licensing

The manifesto describes the project's philosophy. [LICENSE](LICENSE) governs use of the code and [DATA_LICENSE.md](DATA_LICENSE.md) governs use of the data.

| Material | Terms |
|---|---|
| Python code | [MIT](LICENSE) |
| O/X v1 and v2 | CC BY 4.0 |
| Metadata from `legalize-kr/precedent-kr` used in 592 case law items | MIT |
| National exam questions | Korea Open Government License (KOGL) Type 1, attribution required |

Article 4 of the [manifesto](MANIFESTO.en.md) refers to the AGPL code in `oyer-lex` and `oyer-harness`. The issuing agencies retain rights to the exam questions. Papers you convert retain their own terms. Check the [licensing audit](LICENSING_AUDIT.md) and keep restricted or unverified items private.

## Related Repositories

| Repository | Use |
|---|---|
| [oyer-lex](https://github.com/midopa-dept/oyer-lex) | Search Korean statutes and read linked court decisions offline. |
| [oyer-harness](https://github.com/midopa-dept/oyer-harness) | Ask legal questions and verify citations in a local web app or CLI. |
| [oyer-bench](https://github.com/midopa-dept/oyer-bench) | Score model answers on national exams and O/X questions. |
| [Hugging Face · oyer-lex-db & Models](https://huggingface.co/midopa-dept) | [oyer-lex-db](https://huggingface.co/datasets/midopa-dept/oyer-lex-db) hosts the full-text archive `legal_archive.public-clean.db`, the search index `law_search.sqlite` and the prebuilt `oyer-harness` index `legal_search_20270101-c.db`. |

## Notes and Limitations

- Tune prompts and settings on `train_dev`. Reserve round 14 (`blind_test`) for evaluation once settings are fixed. Models may already have seen public exam questions.
- Development of `oyer-harness` has already used both rounds. The 60 round 5 questions in `train_dev` were held out only from adapter training, and seven development runs used them to compare builds. On round 14, only the first v0.3 run was blind. We built v0.4 after seeing that score and measured again. `blind_test` is a file name. It does not mean that every `oyer-harness` score was blind.
- Bar Exam rounds 11 to 13 required cookies for downloads and are absent. Round 6 public law questions 5, 8, 12 and 31 were excluded because extraction confused paragraph numbers with answer choices.
- The Q-Net glyph check measured consistency only. A second reader did not independently transcribe the keys. Line breaks in PDFs can split words.
- Only Bar Exam rounds with verified exam dates have `law_as_of`. Answers reflect the law at exam time.
- O/X questions test recall of statutory wording and holdings. Assess case analysis separately. False statements contain deliberate edits and should never be quoted as law.
