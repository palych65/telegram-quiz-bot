# Telegram Quiz Bot for Exam Preparation

A self-hosted, open-source **Telegram bot for exam and test preparation**. Load your own
question bank and learners revise with **practice tests and mock exams**, get an
**explanation after every answer**, drill their weak spots from a personal **mistake
bank**, and quiz each other in **study-group chats**. XP, streaks, achievements and
leaderboards keep everyone practising until exam day.

Built for **students revising for school, college and university exams**, **teachers and
tutors** running a class, **study groups**, and **teams preparing for certifications,
licences or compliance tests**. It works for any multiple-choice exam: professional and
IT certifications, driving theory, citizenship and residency tests, language exams,
medical, legal and finance exams, or your own course.

Written in Python with [python-telegram-bot](https://python-telegram-bot.org/) and SQLite.
No web server or database server: it runs on a laptop, a Raspberry Pi or a small VPS. The
repository ships with 40 sample questions so it runs straight after cloning; swap in your
exam's questions as JSON, or import them from CSV, TSV or JSONL.

---

## Features

**Prepare on your own** (private chat with the bot)

| | |
|---|---|
| 📝 **Practice tests** | Fixed mock exams in your exam's format: number of questions, time limit and pass mark are all configurable. Test 7 is always the same Test 7, so progress is measurable and scores are comparable across the group. |
| 💡 **Explanations** | After each answer: ✅/❌, the correct option and why it is right. |
| 🔁 **Mistake bank** | Every wrong answer is saved for a drill. Answer it right **twice** and it retires: the fastest way to fix weak spots. |
| 📚 **By section** | Revise one subject, chapter or module at a time, with your accuracy per section. |
| ⚡ **Quick test** | 10 random questions for a five-minute session. |
| 🎯 **Daily challenge** | 10 questions, the same set for everyone that day. |
| 📊 **Progress** | Tests passed, accuracy overall and per section, weakest topics, recent attempts. |
| 📇 **Fact cards** *(optional)* | Revision notes, each with its own practice run. |

**Prepare together** (group chats)

Add the bot to a class or study-group chat and send `/quiz`. It posts one question at a
time; everyone taps an answer, and after each question it reveals the right answer, the
explanation and who got it. Correct answers score 100–150 points (faster scores more), the
round ends with a scoreboard, and every chat keeps its own all-time leaderboard (`/top`).
Every answer also counts towards each player's own XP, streak and mistake bank, so what
someone gets wrong in the group is waiting for them in their private drill.

**Stay motivated**

- **XP** for every answer, with bonuses for passing, perfect scores, new tests, the daily
  challenge, streaks and group wins.
- **🏆 Leaderboards**: one for everyone using the bot, and one per group chat.
- **Ranks** (🌱 Newcomer → 👑 Master, renameable) and **achievements**, including an
  "expert" badge for each section of your bank.
- **🔥 Daily streaks** with an evening reminder and 😴 snooze buttons.

Question types: pick one, pick two (or several), true/false, and "which of two statements
is correct".

**Private commands**: `/start` `/test 7` `/quick` `/daily` `/mistakes` `/progress`
`/leaderboard` `/achievements` `/settings` `/quiz` `/help`
**Group commands**: `/quiz` `/quiz 15 biology` `/stop` `/top` `/help`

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

Open your bot in Telegram and send `/start`. For group quizzes, add it to a group (the
main menu has a 👥 button for this) and send `/quiz` there. Privacy mode, BotFather's
default, can stay on: the bot only needs its own commands and button taps. If it ignores
`/quiz` in a group that has other bots too, address it directly: `/quiz@YourBotName`.

---

## Set it up for your exam

### 1. The exam format: `data/quiz.json`

```json
{
  "name": "Biology Exam Prep",
  "tagline": "a few questions a day until the exam.",
  "sections": [
    {"id": "cells",     "name": "Cells",     "icon": "🧫"},
    {"id": "genetics",  "name": "Genetics",  "icon": "🧬", "weight": 2},
    {"id": "ecology",   "name": "Ecology",   "icon": "🌿"}
  ],
  "test": {"questions": 40, "pass_mark": 0.7, "time_limit_min": 60, "min_tests": 20},
  "group": {"questions": 10, "seconds": 20},
  "timezone": "Europe/London",
  "reminder_hour": 19,
  "ranks": [{"xp": 0, "title": "🌱 Seedling"}, {"xp": 1000, "title": "🌳 Oak"}]
}
```

| Key | What it does |
|---|---|
| `name`, `tagline` | Shown on the main menu and help screens. |
| `sections` | The parts of the syllabus, in menu order: `id` (used in questions), display `name`, `icon`, and an optional `weight` for each one's share of a practice test, to match how the real exam is weighted. |
| `test` | Mirror the real exam: questions per test, pass mark (0–1), time limit in minutes, and the minimum number of practice tests to deal. |
| `group` | Default questions per group quiz, and seconds to answer each one. |
| `timezone`, `reminder_hour` | When days and streaks roll over, and when the evening reminder goes out ([tz names](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones)). |
| `ranks` | Optional XP thresholds and titles; leave out for the defaults. |

Every key is optional. Restart the bot after editing.

### 2. The questions: `data/questions/*.json`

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
`"answer": [0, 2]`. Write an explanation for every question: it is what turns practice into
learning. The full format, including true/false and two-statement questions, is in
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

Any number works. Each practice test draws from every section in proportion to its size
(or its `weight`). With a small bank, questions repeat across tests but never within one;
with a big one, the bot deals extra tests so every question is in at least one. Tests are
saved to `data/tests.json` and redealt automatically when the bank changes. Group quizzes
use the questions with a single correct answer.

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

Logs go to `logs/bot.log` (rotating at 5 MB). Progress lives in `quizbot.sqlite3` (set
`QUIZBOT_DB` to move it) and in-flight solo sessions in `.bot_state.pickle`. A group quiz
in progress is held in memory, so a restart ends it. **Back up the SQLite file**;
everything else regenerates.

Reminders only go to people who have opened a private chat with the bot: Telegram does not
let bots message anyone else, so players met only in group quizzes are never messaged.

---

## Checking your work

```bash
.venv/bin/python tools/validate.py    # bank integrity, sections, test coverage, fact cards
.venv/bin/python tools/smoke_test.py  # full offline run-through, no token needed
```

`smoke_test.py` plays three practice tests against a throwaway database, renders every
screen the bot can produce, and simulates group quizzes with several players against a
fake Telegram: scoring, reveals, `/stop`, idle rounds and leaderboards. Every message is
checked against Telegram's HTML rules, the 4,096-character limit and the 64-byte
callback-data limit.

---

## Project layout

```
bot/
  main.py          entry point, handler registration, daily reminder job
  handlers.py      private-chat commands and buttons
  group.py         group quizzes: rounds, scoring, reveals, chat leaderboards
  ui.py            message and keyboard rendering (no logic)
  quiz.py          in-progress solo session state
  content.py       bank loading, sections and the fixed tests
  gamification.py  XP, ranks, achievements
  db.py            SQLite: users, attempts, answers, mistakes, achievements, group scores
  config.py        reads data/quiz.json; XP values and other tuning
data/quiz.json     name, sections, test format, group quiz, timezone, ranks
data/questions/    your question bank: one or more JSON files
tools/             import_questions.py, validate.py, smoke_test.py
deploy/            macOS launchd install, status and uninstall scripts
```

XP values, run sizes, group scoring and the reminder back-off schedule are in
[`bot/config.py`](bot/config.py).

## License

[MIT](LICENSE)
