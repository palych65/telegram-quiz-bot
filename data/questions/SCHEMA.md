# Question bank format

Every `.json` file in `data/questions/` is loaded at start-up and merged into one bank.
Split them however you like — by section, by topic, by author. The practice tests are
then dealt from the merged bank automatically.

The repository ships with `sample.json` (40 general-knowledge questions) so the bot runs
straight after cloning. Delete it once your own questions are in.

A file is either a bare list of questions, or an object with a `questions` key:

```json
{
  "title": "Biology, unit 3",
  "questions": [ ... ]
}
```

## One question

```json
{
  "id": "bio-014",
  "section": "biology",
  "topic": "Cells",
  "type": "single",
  "question": "Which part of a cell contains its genetic material?",
  "options": ["Cell membrane", "Nucleus", "Cytoplasm", "Ribosome"],
  "answer": 1,
  "explanation": "The nucleus holds the cell's DNA and controls its activity."
}
```

| Field | Required | Notes |
|---|---|---|
| `id` | yes | Unique across the whole bank. Loading fails loudly on a duplicate. |
| `section` | no | Which section of `data/quiz.json` it belongs to, by id. Defaults to `general`. Letters, digits, `-` and `_`, up to 40 characters. (`chapter` is accepted as an older name.) |
| `topic` | no | Free text, finer than a section. Drives the "weakest topics" list on 📊 Progress. Defaults to the section. |
| `type` | no | `single` (default), `multi2`, `multi`, `truefalse`, `pair`. |
| `question` | yes | The question. Keep under ~300 characters. |
| `options` | yes | 2–8 strings. Keep each under ~120 characters so buttons stay readable. |
| `answer` | yes | **Zero-based** index, or a list of indices for `multi2` / `multi`. |
| `explanation` | no, but do | Shown after answering. One or two sentences on *why* the answer is right is what turns a quiz into learning. `validate.py` warns when it is missing. |

Vary where the correct answer sits. If it is always the first option, players learn to
press A.

Group quizzes (`/quiz` in a group chat) use only questions with one correct answer
(`single`, `truefalse`, `pair`), because a shared message cannot hold each player's
pick-two selection. Everything else uses every question.

## Types

- **`single`** — pick one. The default and the most common.
- **`multi2`** — pick exactly two. `answer` must be a list of two indices.
  The bot shows toggle buttons and a Submit button.
- **`multi`** — pick several: `answer` lists 2 to n−1 indices.
- **`truefalse`** — two options, normally `["True", "False"]`.
- **`pair`** — "Which of these two statements is correct?" `options` holds the two
  statements; `answer` is the index of the correct one.

## Sections

Sections are declared in `data/quiz.json`, which sets their display name, icon and order:

```json
"sections": [
  {"id": "biology",   "name": "Biology",   "icon": "🧬"},
  {"id": "chemistry", "name": "Chemistry", "icon": "⚗️", "weight": 2}
]
```

A question whose `section` is not declared still loads; it is shown with its id as the
name and a default icon, and `validate.py` warns so you can add it.

## The tests

Each practice test draws from every section. By default a section's share of a test
follows its share of the bank. To fix the shares instead, set `weight` on sections: once
any section has one, sections without it count as 1, so weights 2, 1 and 1 split a
20-question test 10 / 5 / 5.

The bot deals at least `min_tests` tests (set in `quiz.json`, default 20). A bigger bank
gets more, so every question lands in at least one test. A smaller bank reuses questions
across tests, never within one. `python tools/validate.py` shows how far each section is
from having no repeats.

The first time the bot loads a bank it deals the tests from a fixed seed and saves them to
`data/tests.json`, so "Test 7" stays the same Test 7 and scores stay comparable across the
group. **Changing the bank redeals the tests**: the file is only honoured while its
`question_count` matches the bank and every id in it still exists.

You can also write `data/tests.json` by hand to fix your own test composition:

```json
{
  "question_count": 40,
  "tests": {
    "1": ["sci-01", "geo-03", "..."],
    "2": ["..."]
  }
}
```

Each test should hold exactly the test length set in `quiz.json`, with no repeats inside a
test.
