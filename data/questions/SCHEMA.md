# Question bank format

Every `.json` file in `data/questions/` is loaded at start-up and merged into one bank.
Split them however you like — by chapter, by topic, by source. The practice tests are
then dealt from the merged bank automatically.

The repository ships with `sample.json` (31 starter questions) so the bot runs straight
after cloning. Delete it once your own questions are in.

A file is either a bare list of questions, or an object with a `questions` key:

```json
{
  "chapter": 3,
  "title": "A long and illustrious history",
  "questions": [ ... ]
}
```

## One question

```json
{
  "id": "c3-014",
  "chapter": 3,
  "topic": "The Norman Conquest",
  "type": "single",
  "question": "In which year did the Battle of Hastings take place?",
  "options": ["1066", "1215", "1415", "1666"],
  "answer": 0,
  "explanation": "William of Normandy defeated Harold at Hastings in 1066."
}
```

| Field | Required | Notes |
|---|---|---|
| `id` | yes | Unique across the whole bank. Loading fails loudly on a duplicate. |
| `chapter` | yes | `1`–`5`, matching the handbook chapters. |
| `topic` | yes | Free text. Drives the "weakest topics" breakdown, so keep it consistent. |
| `type` | no | `single` (default), `multi2`, `truefalse`, `pair`. |
| `question` | yes | The stem. Keep under ~300 characters. |
| `options` | yes | 2–8 strings. Keep each under ~120 characters so buttons stay readable. |
| `answer` | yes | **Zero-based** index, or a list of two indices for `multi2`. |
| `explanation` | yes | Shown after answering. One or two sentences. |

## Types

- **`single`** — pick one of four. The default and the most common.
- **`multi2`** — pick exactly two of four. `answer` must be a list of two indices.
  The bot shows toggle buttons and a Submit button.
- **`truefalse`** — `options` must be exactly `["True", "False"]`.
- **`pair`** — "Which of these two statements is correct?" `options` holds the two
  statements; `answer` is the index of the correct one.

## Chapters

| # | Chapter |
|---|---|
| 1 | The values and principles of the UK |
| 2 | What is the UK? |
| 3 | A long and illustrious history |
| 4 | A modern, thriving society |
| 5 | The UK government, the law and your role |

## How many questions do I need?

The bot deals at least 40 tests of 24 questions. For 40 tests with no question ever
repeating across tests, the bank needs 960, split by chapter weight:

| Chapter | Per test | For 40 tests |
|---|---|---|
| 1 | 1 | 40 |
| 2 | 1 | 40 |
| 3 | 9 | 360 |
| 4 | 7 | 280 |
| 5 | 6 | 240 |

A smaller bank still works — questions are reused across tests, never within one. A
chapter with no questions gives its share to the others. A bigger bank gets more tests,
so every question lands in at least one. `python tools/validate.py` reports how far the
bank is from full coverage and how many tests the most-reused question appears in.

## The tests

The first time the bot loads a bank it deals the tests from a fixed seed and saves them
to `data/tests.json`, so "Test 7" stays the same Test 7 and scores stay comparable.

The file is only honoured while its `question_count` equals the number of questions
loaded from this directory. **Changing the bank therefore redeals the tests** — the
mismatch makes the bot deal again from the seed and overwrite the file. Run
`python tools/validate.py` after any change.

You can also write `data/tests.json` by hand to fix your own test composition:

```json
{
  "question_count": 31,
  "tests": {
    "1": ["sample-c3-01", "sample-c5-02", "..."],
    "2": ["..."]
  }
}
```

Every test must hold exactly 24 question ids, with no repeats inside a test.
