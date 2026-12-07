# Life in the UK Test Practice Bot for Telegram

An open-source **Telegram quiz bot for Life in the UK Test practice**. Learners take
full-length **mock exams** in the real format (**24 questions, 45 minutes, 18/24 to pass**)
and get instant feedback with an explanation after every answer. A personal mistake bank,
daily streaks, XP, achievements and a leaderboard keep them practising until they are ready
for the **British citizenship** or **ILR (Indefinite Leave to Remain / settlement)** test.

**Bring your own question bank.** The repository ships with 31 sample questions so the bot
runs straight after cloning. Drop your own questions in as JSON, or import them from CSV,
TSV or JSONL with the included importer. Written in Python with
[python-telegram-bot](https://python-telegram-bot.org/) and SQLite. No server or web
hosting needed: it runs on any machine that can reach Telegram.

---

## Features

**Study modes**

| | |
|---|---|
| 📝 **Practice tests** | Fixed full-length mock exams of 24 questions, dealt from your bank and weighted by handbook chapter. Test 7 is always the same Test 7, so scores are comparable over time. The grid shows ✅ passed / ❌ attempted. |
| ⚡ **Quick test** | 10 random questions. |
| 📚 **By chapter** | Drill one of the five handbook chapters, 15 questions a run. |
| 🎯 **Daily challenge** | 10 questions, the same set for everyone that day. |
| 🔁 **Mistakes** | Every wrong answer lands in a personal mistake bank. Answer it right **twice** and it retires. |
| 📇 **Fact cards** *(optional)* | Revision cards grouped by theme, each with its own practice run. Hidden until you add `data/topics.json` (format below). |

**During a test**: progress bar, question counter, an optional 45-minute exam timer, and
after each answer ✅/❌, the correct option and an explanation of why it is right.

**At the end**: score, percentage, PASS/NOT PASSED against the 75% pass mark, time taken,
XP earned, new achievements, then buttons to review mistakes, retry or go to the next test.

**Gamification**

- **XP** for every answer, with bonuses for passing, a perfect score, first attempts,
  the daily challenge and your streak.
- **7 ranks** from 🌱 Newcomer to 👑 Ambassador.
- **🔥 Daily streak** with an evening reminder (19:00 UK time) and 😴 snooze buttons.
- **25 achievements**, a **🏆 leaderboard** by XP, and a **📊 progress** screen with
  per-chapter accuracy and weakest topics.

**Commands**: `/start` `/test 7` `/quick` `/daily` `/mistakes` `/progress` `/leaderboard`
`/achievements` `/settings` `/help`

---

## Quick start

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and copy its token.
2. Clone and install (Python 3.10+):

   ```bash
   git clone https://github.com/palych65/life-in-the-uk-test-telegram-bot.git
   cd life-in-the-uk-test-telegram-bot
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   cp .env.example .env      # then paste your token into BOT_TOKEN
   ```

3. Check everything works offline, then start the bot:

   ```bash
   .venv/bin/python tools/smoke_test.py
   .venv/bin/python -m bot.main
   ```

Open your bot in Telegram and send `/start`.

---

## Add your own questions

Every `.json` file in [`data/questions/`](data/questions/) is loaded at start-up and merged
into one bank. Each question looks like this:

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

Types are `single` (pick one), `multi2` (pick two), `truefalse` and `pair` (which of two
statements is correct). `chapter` is 1–5, matching the five chapters of the official
handbook. The full format is in [`data/questions/SCHEMA.md`](data/questions/SCHEMA.md).

When your questions are in, delete `data/questions/sample.json` and run:

```bash
.venv/bin/python tools/validate.py
```

### Importing from CSV, TSV, JSONL or another JSON shape

The importer normalises most exports without editing:

```bash
.venv/bin/python tools/import_questions.py yourfile.csv --dry-run
.venv/bin/python tools/import_questions.py yourfile.csv --split-by-chapter
.venv/bin/python tools/validate.py
```

It matches field names loosely (`question`/`q`/`text`, `options`/`choices`/`option_a…d`,
`answer`/`correct`/`key`, `explanation`/`why`/`rationale`, plus `chapter` and `topic`).
Answers can be a letter, an index or the answer text itself, and the question type is
inferred. `--dry-run` prints the first few questions with the correct answer marked:
**check those before importing for real.**

If a file gives answers as bare numbers and nothing shows whether they count from 0 or
from 1, the importer stops and asks for `--index-base` rather than guessing, since a wrong
guess would silently teach wrong answers.

Other flags: `--chapter N` and `--topic "..."` fill in rows that lack them, `--out NAME.json`
names the output file, `--prefix` sets the id prefix.

### How many questions?

Any number works. With fewer than ~960 questions, questions repeat across tests (never
within one); with more, the bot deals extra tests so every question appears in at least
one. Tests are saved to `data/tests.json` and redealt automatically when the bank changes.

---

## Fact cards (optional)

Add `data/topics.json` to switch on the 📇 Fact cards menu:

```json
{
  "categories": [{"id": "uk", "icon": "🇬🇧", "title": "The UK and its nations"}],
  "topics": [{
    "id": "saints", "cat": "uk", "icon": "✝️", "title": "Patron saints",
    "pages": ["<b>England</b>: St George, 23 April\n<b>Scotland</b>: St Andrew, 30 November"]
  }]
}
```

Pages are Telegram HTML (`<b>`, `<i>`, `<u>` only; write `&amp;` for `&`), one message per
page, under about 1,500 characters. Pair it with `data/topic_map.json`, which maps
question ids to card ids, best card first. That drives each card's practice run and the 📇
button shown after an answer:

```json
{ "c3-014": ["saints"] }
```

`tools/validate.py` checks the markup and the ids, and expects every card to have at least
one question and at least 95% of questions to sit on a card.

---

## Checking your work

```bash
.venv/bin/python tools/validate.py    # bank integrity, test coverage, fact cards
.venv/bin/python tools/smoke_test.py  # full offline run-through, no token needed
```

`smoke_test.py` plays three complete tests against a throwaway database and renders every
screen the bot can produce, checking Telegram's HTML rules, the 4096-character message
limit and the 64-byte callback-data limit.

---

## Running it 24/7 on a Mac

`deploy/install.sh` installs the bot as a launchd user agent (`com.lituk.bot`) that starts
at login and restarts within 30 seconds if it crashes.

| | |
|---|---|
| Install / reinstall | `deploy/install.sh` |
| Check it | `deploy/status.sh` |
| Stop | `launchctl unload ~/Library/LaunchAgents/com.lituk.bot.plist` |
| Start | `launchctl load -w ~/Library/LaunchAgents/com.lituk.bot.plist` |
| Remove | `deploy/uninstall.sh` (leaves the database) |

To survive a power cut unattended, also turn on `pmset autorestart 1` and automatic login,
and set `sleep` to `0` so the Mac keeps polling. Keep the project out of `~/Desktop`,
`~/Documents` and `~/Downloads`: macOS blocks background agents there, and
`install.sh` moves a project it finds in one.

On Linux, run `.venv/bin/python -m bot.main` under systemd, Docker or any process manager.

Logs go to `logs/bot.log` (rotating at 5 MB). Per-user progress lives in `lituk.sqlite3`
(set `LITUK_DB` to move it) and in-flight sessions in `.bot_state.pickle`. **Back up the
SQLite file**; everything else regenerates.

---

## Project layout

```
bot/
  main.py          entry point, handler registration, daily reminder job
  handlers.py      commands and callbacks
  ui.py            message and keyboard rendering (no logic)
  quiz.py          in-progress session state
  content.py       bank loading and the fixed tests
  gamification.py  XP, ranks, achievements
  db.py            SQLite: users, attempts, answers, mistakes, achievements
  config.py        exam parameters, XP values, ranks
data/questions/    your question bank: one or more JSON files
tools/             import_questions.py, validate.py, smoke_test.py
deploy/            launchd install, status and uninstall scripts
```

Exam parameters (questions per test, pass mark, time limit), XP values, ranks and the
reminder time are all in [`bot/config.py`](bot/config.py), so the bot can be adapted to
other multiple-choice exams.

---

## About the Life in the UK Test

The Life in the UK Test is the computer-based test on British values, history, traditions
and everyday life that most people must pass to apply for British citizenship
(naturalisation) or Indefinite Leave to Remain. It has 24 multiple-choice questions, a
45-minute time limit and a pass mark of 75% (18 correct). The questions are based on the
official handbook, *Life in the United Kingdom: A Guide for New Residents* (3rd edition),
which is the only authoritative source for the exam.

This bot is an independent practice aid and is not affiliated with the Home Office or any
official test provider. The sample questions were written for this repository from the
handbook's syllabus.

## License

[MIT](LICENSE)
