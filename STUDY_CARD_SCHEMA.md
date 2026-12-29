# 민법 학습 카드 형식

`export_civil_study_bank.py 입력.jsonl … --out 폴더`가 네 파일을 쓴다. `study-cards`라는 폴더 아래는 `--out`으로 받지 않는다. 지킬 개인 학습 폴더의 이름이 다르면 환경 변수 `OYER_BENCH_PROTECTED_DIR`에 적는다.

| 파일 | 내용 |
|---|---|
| `cards.jsonl` | 조문과 문항의 짝마다 카드 한 장. 한 문항이 조문 셋을 말하면 카드도 셋이다 |
| `index.json` | `{"제103조": ["카드 id", …]}` |
| `unindexed.json` | 민법 과목인데 글에 조문 번호가 없는 문항. 사람이 조문을 붙여야 한다 |
| `civil_code_cards.md` | 편과 조문 순서의 읽기용 글 |

카드의 칸:

| 칸 | 꼴 |
|---|---|
| `card_id` | `문항 id@제103조` |
| `article`, `article_sort` | `제839조의2`, `83902` (조 번호 × 100 + 가지 번호) |
| `book` | `제1편 총칙`부터 `제5편 상속` |
| `kind` | `ox`, `mcq4`, `mcq5` |
| `front`, `choices`, `answer`, `back` | 앞면, 선지, 정답, 뒷면 |
| `tags`, `all_articles` | 분류와 회차, 그 문항이 말하는 민법 조문 전부 |
| `source` | `id`, `portal`, `q_num`, `law_as_of` |
| `license_class`, `private_only` | 재배포가 확인되지 않은 문항이면 `private_only`가 true |

보기:

```json
{
 "card_id": "oxf1-f561fc58b86a46eb@제10조",
 "article": "제10조",
 "article_sort": 1000,
 "book": "제1편 총칙",
 "kind": "ox",
 "front": "피성년후견인의 법률행위는 무효로 한다.",
 "choices": {},
 "answer": "X",
 "back": "X. 바뀐 어구: 무효로 한다 → 조문의 어구: 취소할 수 있다\n조문: 피성년후견인의 법률행위는 취소할 수 있다.",
 "tags": [
  "effect_direction",
  "oyer-ox-flip-v1",
  "2026",
  "민법"
 ],
 "all_articles": [
  "제10조"
 ],
 "source": {
  "id": "oxf1-f561fc58b86a46eb",
  "portal": "oyer-bench",
  "q_num": 103,
  "law_as_of": "2026-12-29"
 },
 "license_class": "CC-BY-4.0",
 "private_only": false
}
```
