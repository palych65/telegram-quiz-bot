"""Configuration for the quiz bot.

Everything about *what* is being learned lives in data/quiz.json: the bot's name, the
sections of the question bank, the practice-test format, ranks and timezone. Everything
here is either read from that file or is a tuning value for the game itself.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
QUIZ_FILE = DATA_DIR / "quiz.json"             # name, sections, test format, ranks
QUESTIONS_DIR = DATA_DIR / "questions"
TESTS_FILE = DATA_DIR / "tests.json"
TOPICS_FILE = DATA_DIR / "topics.json"         # fact cards: categories, topics, card pages
TOPIC_MAP_FILE = DATA_DIR / "topic_map.json"   # question id -> topic ids, best card first
DB_PATH = Path(os.getenv("QUIZBOT_DB", ROOT / "quizbot.sqlite3"))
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


# ------------------------------------------------------------------ quiz.json
@dataclass(frozen=True, slots=True)
class Section:
    """One part of the question bank: a subject, a chapter, a module, a level..."""
    id: str
    name: str
    icon: str = "📚"
    weight: float | None = None    # share of each test; unset everywhere = by bank size


def _load_quiz() -> dict:
    if not QUIZ_FILE.exists():
        return {}
    return json.loads(QUIZ_FILE.read_text(encoding="utf-8"))


QUIZ = _load_quiz()
_TEST = QUIZ.get("test", {})

QUIZ_NAME: str = QUIZ.get("name", "Quiz Bot")
QUIZ_TAGLINE: str = QUIZ.get("tagline", "Learn, practise and climb the leaderboard.")
# Sections declared in quiz.json, in display order. A question naming a section that is
# not declared still loads: the bank adds it with its id as the name.
SECTIONS: dict[str, Section] = {
    s["id"]: Section(s["id"], s.get("name", s["id"]), s.get("icon", "📚"), s.get("weight"))
    for s in QUIZ.get("sections", [])
}
DEFAULT_SECTION = "general"            # for questions that name no section

# Practice-test format
QUESTIONS_PER_TEST: int = int(_TEST.get("questions", 20))
PASS_MARK: float = float(_TEST.get("pass_mark", 0.75))
TIME_LIMIT_MIN: int = int(_TEST.get("time_limit_min", 20))
# Minimum number of fixed practice tests dealt from the bank. A big bank gets more, so
# every question lands in at least one test. The live count is len(bank.tests).
NUM_TESTS: int = int(_TEST.get("min_tests", 20))

# Group quizzes: the bot posts questions in a group chat and members race to answer.
_GROUP = QUIZ.get("group", {})
GROUP_QUESTIONS: int = int(_GROUP.get("questions", 10))    # default round length
GROUP_SECONDS: int = int(_GROUP.get("seconds", 20))        # time to answer each question
GROUP_MAX_QUESTIONS = 30                  # cap for /quiz N
GROUP_PAUSE_SECONDS = 4                   # between the reveal and the next question
GROUP_IDLE_STOP = 2                       # unanswered questions in a row that end a round
GROUP_POINTS = 100                        # for a correct answer...
GROUP_SPEED_BONUS = 50                    # ...plus up to this much for answering fast
XP_GROUP_WIN = 50                         # winning a round against at least one other player

QUICK_TEST_SIZE = 10
DAILY_CHALLENGE_SIZE = 10
MISTAKE_DRILL_SIZE = 15
SECTION_RUN_SIZE = 15                 # questions per "by section" run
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

# Days, streaks and the reminder all run on the group's local time, so an evening
# session is not split in two at midnight UTC.
TZ = ZoneInfo(QUIZ.get("timezone", "UTC"))
REMINDER_HOUR: int = int(QUIZ.get("reminder_hour", 19))     # local time
# Days since last practice on which a lapsed user still gets a nudge. Day 1 is the
# "streak ends tonight" warning; after the last entry the bot stops writing.
REMINDER_DAYS = (1, 2, 3, 7, 14, 30)
SNOOZE_OPTIONS = (1, 3, 7)            # days, offered on the reminder and in settings

_DEFAULT_RANKS = [
    (0,     "🌱 Newcomer"),
    (500,   "🧭 Explorer"),
    (1500,  "📘 Learner"),
    (3500,  "🎯 Achiever"),
    (6500,  "🎓 Scholar"),
    (11000, "🏅 Expert"),
    (18000, "👑 Master"),
]
LEVELS: list[tuple[int, str]] = (
    sorted((int(r["xp"]), r["title"]) for r in QUIZ["ranks"]) if QUIZ.get("ranks")
    else _DEFAULT_RANKS
)
