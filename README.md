# Telegram Quiz Bot: learn any topic, compete on a leaderboard

A self-hosted, open-source **Telegram quiz bot** that turns any question bank into a
**gamified learning game** for a class, study group, team or club. Load your own
multiple-choice questions on any subject, and everyone who uses the bot gets practice
tests, instant explanations, a personal mistake bank and daily challenges, while **XP,
streaks, achievements and a shared leaderboard** keep the group competing.

Use it for **exam prep and revision**, **classroom quizzes**, **employee training and
onboarding**, **language vocabulary**, **certification practice**, **driving-theory or
citizenship-test practice**, or a **trivia league** among friends. Written in Python with
[python-telegram-bot](https://python-telegram-bot.org/) and SQLite: no web server, no
database server, runs on a laptop, a Raspberry Pi or a small VPS.

The repository ships with 40 sample general-knowledge questions so it runs straight after
cloning. Replace them with your own as JSON, or import CSV, TSV or JSONL.

---

## Features

**Learn**

| | |
|---|---|
| 📝 **Practice tests** | Fixed tests dealt from your bank across every section. Test 7 is always the same Test 7, so scores are comparable over time and across the group. Optional countdown timer. |
| ⚡ **Quick test** | 10 random questions. |
| 📚 **By section** | Drill one section (subject, chapter, module…) at a time. |
| 🎯 **Daily challenge** | 10 questions, the same set for everyone that day, so the group can compare. |
| 🔁 **Mistake bank** | Every wrong answer is saved. Answer it right **twice** and it retires. |
| 💡 **Explanations** | After each answer: ✅/❌, the correct option and why it is right. |
| 📇 **Fact cards** *(optional)* | Revision cards with a practice run each. Hidden until you add them. |

**Compete**

- **XP** for every answer, with bonuses for passing, perfect scores, new tests, the daily
  challenge and streaks.
- **🏆 Leaderboard** of everyone using the bot, by XP, with live streaks.
- **Ranks** (🌱 Newcomer → 👑 Master, renameable) and **achievements**, including one
  "expert" badge per section of your bank.
- **🔥 Daily streaks** with an evening reminder and 😴 snooze buttons.
- **📊 Progress**: tests passed, accuracy overall and per section, weakest topics, recent
  attempts.

Question types: pick one, pick two (or several), true/false, and "which of two statements
is correct". Every player uses the bot in a private chat; the leaderboard, daily challenge
and fixed tests are what the group shares.

**Commands**: `/start` `/test 7` `/quick` `/daily` `/mistakes` `/progress` `/leaderboard`
`/achievements` `/settings` `/help`

---

## Quick start

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and copy its token.
2. Clone and install (Python 3.10+):

   ```bash
   git clone https://github.com/palych65/telegram-quiz-bot.git
   cd telegram-quiz-bot
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp .env.example .env      # then paste your token into BOT_TOKEN
   ```

3. Check everything works offline, then start the bot:

   ```bash
   .venv/bin/python tools/smoke_test.py
   .venv/bin/python -m bot.main
   ```

Open your bot in Telegram, send `/start`, and share its link with your group.

---

## Make it yours

### 1. Name it and set the format: `data/quiz.json`

```json
{
  "name": "Biology Revision",
  "tagline": "a few questions a day until the exam.",
  "sections": [
    {"id": "cells",     "name": "Cells",     "icon": "🧫"},
    {"id": "genetics",  "name": "Genetics",  "icon": "🧬"},
    {"id": "ecology",   "name": "Ecology",   "icon": "🌿"}
  ],
  "test": {"questions": 20, "pass_mark": 0.75, "time_limit_min": 20, "min_tests": 20},
  "timezone": "Europe/London",
  "reminder_hour": 19,
  "ranks": [{"xp": 0, "title": "🌱 Seedling"}, {"xp": 1000, "title": "🌳 Oak"}]
}
```

| Key | What it does |
|---|---|
| `name`, `tagline` | Shown on the main menu and help screen. |
| `sections` | The parts of your bank, in menu order: `id` (used in questions), display `name`, `icon`, and an optional `weight` for each one's share of a test. |
| `test` | Questions per practice test, pass mark (0–1), time limit in minutes, minimum number of tests. |
| `timezone`, `reminder_hour` | When days and streaks roll over, and when the evening reminder goes out ([tz names](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones)). |
| `ranks` | Optional XP thresholds and titles; leave out for the defaults. |

Every key is optional. Restart the bot after editing.

### 2. Add your questions: `data/questions/*.json`

Every `.json` file in [`data/questions/`](data/questions/) is loaded and merged:

```json
{
  "id": "gen-014",
  "section": "genetics",
  "topic": "DNA",
  "question": "Which base pairs with adenine in DNA?",
  "options": ["Cytosine", "Guanine", "Thymine", "Uracil"],
  "answer": 2,
  "explanation": "In DNA, adenine pairs with thymine and cytosine with guanine. Uracil replaces thymine in RNA."
}
```

`answer` counts from 0. For pick-two questions use `"type": "multi2"` and a list,
`"answer": [0, 2]`. The full format, including true/false and two-statement questions, is in
[`data/questions/SCHEMA.md`](data/questions/SCHEMA.md).

When your questions are in, delete `data/questions/sample.json` and check the bank:

```bash
.venv/bin/python tools/validate.py
```

### Importing from CSV, TSV, JSONL or a spreadsheet export

```bash
.venv/bin/python tools/import_questions.py questions.csv --dry-run
.venv/bin/python tools/import_questions.py questions.csv
.venv/bin/python tools/validate.py
```

The importer matches column names loosely: `question`/`q`/`text`; options as
`options`/`choices` or one column each (`A`…`D`, `option_a`…); `answer`/`correct`/`key`;
`explanation`/`why`/`rationale`; `section`/`category`/`subject`; `topic`/`tag`. Answers can
be a letter, an index or the answer text, and the question type is inferred. A category
such as "Science & Nature" becomes the section id `science-nature`.

`--dry-run` prints the first few questions with the correct answer marked: **check those
before importing for real.** If answers are bare numbers and nothing shows whether they
count from 0 or 1, the importer stops and asks for `--index-base` rather than guessing.

Other flags: `--section ID` and `--topic "..."` fill in rows that lack them,
`--split-by-section` writes one file per section, `--out NAME.json` names the output,
`--prefix` sets the id prefix.

### How many questions?

Any number works. Each test draws from every section in proportion to its size (or its
`weight`). With a small bank, questions repeat across tests but never within one; with a
big one, the bot deals extra tests so every question is in at least one. Tests are saved
to `data/tests.json` and redealt automatically when the bank changes.

---

## Fact cards (optional)

Add `data/topics.json` to switch on a 📇 Fact cards menu of revision notes:

```json
{
  "categories": [{"id": "bio", "icon": "🧬", "title": "Biology"}],
  "topics": [{
    "id": "bases", "cat": "bio", "icon": "🔗", "title": "DNA base pairs",
    "pages": ["<b>A</b> pairs with <b>T</b>\n<b>C</b> pairs with <b>G</b>\n<i>In RNA, U replaces T.</i>"]
  }]
}
```

Pages are Telegram HTML (`<b>`, `<i>`, `<u>` only; write `&amp;` for `&`), one message per
page, under about 1,500 characters. Pair it with `data/topic_map.json`, mapping question
ids to card ids (best card first), to give each card a practice run and a 📇 button after
each answer:

```json
{ "gen-014": ["bases"] }
```

`tools/validate.py` checks the markup and ids, and expects every card to have at least one
question and at least 95% of questions to sit on a card.

---

## Running it 24/7

**Linux (systemd)**: save as `/etc/systemd/system/quizbot.service`, adjust the paths and
user, then `sudo systemctl enable --now quizbot`:

```ini
[Unit]
Description=Telegram quiz bot
After=network-online.target
Wants=network-online.target

[Service]
User=quizbot
WorkingDirectory=/opt/telegram-quiz-bot
ExecStart=/opt/telegram-quiz-bot/.venv/bin/python -m bot.main
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

**macOS (launchd)**: `deploy/install.sh` installs a user agent (`com.quizbot.telegram`) that
starts at login and restarts within 30 seconds after a crash. `deploy/status.sh` checks it,
`deploy/uninstall.sh` removes it (the database stays). For unattended restarts after a power
cut, turn on `pmset autorestart 1` and automatic login. Keep the project out of `~/Desktop`,
`~/Documents` and `~/Downloads`, which macOS blocks for background agents; `install.sh`
moves a project it finds there.

Logs go to `logs/bot.log` (rotating at 5 MB). Player progress lives in `quizbot.sqlite3`
(set `QUIZBOT_DB` to move it) and in-flight sessions in `.bot_state.pickle`. **Back up the
SQLite file**; everything else regenerates.

---

## Checking your work

```bash
.venv/bin/python tools/validate.py    # bank integrity, sections, test coverage, fact cards
.venv/bin/python tools/smoke_test.py  # full offline run-through, no token needed
```

`smoke_test.py` plays three complete tests against a throwaway database and renders every
screen the bot can produce, checking Telegram's HTML rules, the 4,096-character message
limit and the 64-byte callback-data limit.

---

## Project layout

```
bot/
  main.py          entry point, handler registration, daily reminder job
  handlers.py      commands and callbacks
  ui.py            message and keyboard rendering (no logic)
  quiz.py          in-progress session state
  content.py       bank loading, sections and the fixed tests
  gamification.py  XP, ranks, achievements
  db.py            SQLite: users, attempts, answers, mistakes, achievements
  config.py        reads data/quiz.json; XP values and other tuning
data/quiz.json     name, sections, test format, timezone, ranks
data/questions/    your question bank: one or more JSON files
tools/             import_questions.py, validate.py, smoke_test.py
deploy/            macOS launchd install, status and uninstall scripts
```

XP values, run sizes and the reminder back-off schedule are in
[`bot/config.py`](bot/config.py).

## License

[MIT](LICENSE)
