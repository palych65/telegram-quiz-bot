"""Configuration for the Life in the UK practice bot."""
from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
QUESTIONS_DIR = DATA_DIR / "questions"
TESTS_FILE = DATA_DIR / "tests.json"
TOPICS_FILE = DATA_DIR / "topics.json"         # fact cards: categories, topics, card pages
TOPIC_MAP_FILE = DATA_DIR / "topic_map.json"   # question id -> topic ids, best card first
DB_PATH = Path(os.getenv("LITUK_DB", ROOT / "lituk.sqlite3"))
PERSISTENCE_PATH = ROOT / ".bot_state.pickle"

def _load_dotenv() -> None:
    """Read a .env file next to the project, without needing an extra dependency."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Real exam parameters (Life in the UK Test, 3rd edition handbook).
QUESTIONS_PER_TEST = 24
PASS_MARK = 0.75                      # 18 out of 24
TIME_LIMIT_MIN = 45
# Minimum number of fixed practice tests dealt from the bank. A big bank gets more, so
# every question lands in at least one test. The live count is len(bank.tests).
NUM_TESTS = 40

QUICK_TEST_SIZE = 10
DAILY_CHALLENGE_SIZE = 10
MISTAKE_DRILL_SIZE = 15
TOPIC_RUN_SIZE = 20                   # questions per fact-card practice run

# Gamification
XP_CORRECT = 10
XP_WRONG = 2                          # you still learn something
XP_PASS_BONUS = 100
XP_PERFECT_BONUS = 150
XP_FIRST_TIME_TEST = 50
XP_DAILY_CHALLENGE = 60
XP_STREAK_STEP = 5                    # xp per day of streak, capped
XP_STREAK_CAP = 50

# Days, streaks and the reminder all run on UK time: the audience is sitting a UK exam,
# and a UTC day split a London evening session at 00:00/01:00 in summer.
TZ = ZoneInfo("Europe/London")
REMINDER_HOUR = 19                    # local time
# Days since last practice on which a lapsed user still gets a nudge. Day 1 is the
# "streak ends tonight" warning; after the last entry the bot stops writing.
REMINDER_DAYS = (1, 2, 3, 7, 14, 30)
SNOOZE_OPTIONS = (1, 3, 7)            # days, offered on the reminder and in settings

LEVELS = [
    (0,     "🌱 Newcomer"),
    (500,   "🧭 Visitor"),
    (1500,  "🏠 Settler"),
    (3500,  "📘 Resident"),
    (6500,  "🎓 Scholar of Britain"),
    (11000, "🇬🇧 Citizen"),
    (18000, "👑 Ambassador"),
]

CHAPTERS = {
    1: "The values and principles of the UK",
    2: "What is the UK?",
    3: "A long and illustrious history",
    4: "A modern, thriving society",
    5: "The UK government, the law and your role",
}
