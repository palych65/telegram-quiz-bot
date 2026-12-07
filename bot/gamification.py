"""XP, levels, streaks and achievements."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .config import (LEVELS, TIME_LIMIT_MIN, XP_CORRECT, XP_DAILY_CHALLENGE,
                     XP_FIRST_TIME_TEST, XP_PASS_BONUS, XP_PERFECT_BONUS, XP_STREAK_CAP,
                     XP_STREAK_STEP, XP_WRONG, Section)

SPEEDRUN_MIN = max(1, TIME_LIMIT_MIN // 4)     # a pass in a quarter of the time limit


@dataclass(frozen=True, slots=True)
class Achievement:
    code: str
    icon: str
    title: str
    desc: str


ACHIEVEMENTS: dict[str, Achievement] = {a.code: a for a in [
    Achievement("first_test",   "👣", "First Steps",      "Finish your first practice test"),
    Achievement("first_pass",   "✅", "Off the Mark",     "Pass a practice test for the first time"),
    Achievement("perfect",      "💯", "Full Marks",       "Get every question right in a practice test"),
    Achievement("comeback",     "🔁", "Comeback",         "Pass a test you had previously failed"),
    Achievement("speedrun",     "⚡", "Sharp Recall",
                f"Pass a practice test in under {SPEEDRUN_MIN} minute{'s' if SPEEDRUN_MIN != 1 else ''}"),
    Achievement("tests_5",      "🖐", "Getting Serious",  "Complete 5 different tests"),
    Achievement("tests_10",     "🔟", "Into the Rhythm",  "Complete 10 different tests"),
    Achievement("tests_20",     "🎯", "Halfway House",    "Complete 20 different tests"),
    Achievement("tests_40",     "🏁", "The Full Forty",   "Complete 40 different tests"),
    Achievement("tests_all",    "🗺", "Grand Tour",       "Complete every practice test"),
    Achievement("passed_20",    "🥈", "Solid Ground",     "Pass 20 different tests"),
    Achievement("passed_40",    "🥇", "Top of the Class", "Pass 40 different tests"),
    Achievement("passed_all",   "👑", "Flawless Record",  "Pass every practice test"),
    Achievement("streak_3",     "🔥", "Three in a Row",   "Practise 3 days running"),
    Achievement("streak_7",     "🔥", "Week Strong",      "Practise 7 days running"),
    Achievement("streak_30",    "🔥", "Month of Method",  "Practise 30 days running"),
    Achievement("q_100",        "📖", "Century",          "Answer 100 questions"),
    Achievement("q_500",        "📚", "Well Read",        "Answer 500 questions"),
    Achievement("q_1000",       "🧠", "Encyclopaedic",    "Answer 1,000 questions"),
    Achievement("clean_slate",  "🧹", "Clean Slate",      "Clear a mistake bank of 10 or more"),
    Achievement("daily_5",      "📅", "Daily Habit",      "Complete 5 daily challenges"),
    Achievement("daily_20",     "🗓", "Unbreakable",       "Complete 20 daily challenges"),
    Achievement("topics_10",    "📇", "Well Rounded",      "Practise 10 different fact-card topics"),
    Achievement("group_play",   "👥", "Study Buddy",       "Play a group quiz"),
    Achievement("group_win",    "🏆", "Champion",          "Win a group quiz against at least one other player"),
    Achievement("group_win_10", "👑", "Reigning Champion", "Win 10 group quizzes"),
]}


def add_section_achievements(sections: Iterable[Section]) -> None:
    """One mastery badge per section of the bank, e.g. "Science Expert"."""
    for s in sections:
        code = f"master_{s.id}"
        ACHIEVEMENTS.setdefault(code, Achievement(
            code, s.icon, f"{s.name} Expert", f"90%+ in {s.name} over 30+ questions"))


def level_for(xp: int) -> tuple[str, int, int | None]:
    """Return (title, xp_into_level, xp_needed_for_next) for an XP total."""
    title = LEVELS[0][1]
    floor_ = 0
    nxt = None
    for i, (threshold, name) in enumerate(LEVELS):
        if xp >= threshold:
            title, floor_ = name, threshold
            nxt = LEVELS[i + 1][0] if i + 1 < len(LEVELS) else None
        else:
            break
    return title, xp - floor_, (nxt - xp) if nxt else None


def progress_bar(done: int, total: int, width: int = 12) -> str:
    if total <= 0:
        return "─" * width
    filled = max(0, min(width, round(width * done / total)))
    return "█" * filled + "░" * (width - filled)


def xp_for_attempt(*, correct: int, total: int, passed: bool, mode: str,
                   first_time: bool, streak_days: int) -> tuple[int, list[str]]:
    """Return (xp, human-readable breakdown lines)."""
    lines: list[str] = []
    xp = correct * XP_CORRECT + (total - correct) * XP_WRONG
    lines.append(f"{correct}×{XP_CORRECT} correct + {total - correct}×{XP_WRONG} attempted = {xp} XP")
    if passed and mode == "test":
        xp += XP_PASS_BONUS
        lines.append(f"Pass bonus +{XP_PASS_BONUS} XP")
    if correct == total and total >= 10:
        xp += XP_PERFECT_BONUS
        lines.append(f"Perfect score +{XP_PERFECT_BONUS} XP")
    if first_time and mode == "test":
        xp += XP_FIRST_TIME_TEST
        lines.append(f"New test +{XP_FIRST_TIME_TEST} XP")
    if mode == "daily":
        xp += XP_DAILY_CHALLENGE
        lines.append(f"Daily challenge +{XP_DAILY_CHALLENGE} XP")
    streak_bonus = min(streak_days * XP_STREAK_STEP, XP_STREAK_CAP)
    if streak_bonus:
        xp += streak_bonus
        lines.append(f"{streak_days}-day streak +{streak_bonus} XP")
    return xp, lines


def check_achievements(store, user_id: int, *, mode: str, ref: str | None,
                       correct: int, total: int, passed: bool, duration_s: int,
                       had_failed_before: bool, mistakes_before: int,
                       n_tests: int) -> list[Achievement]:
    """Award anything newly earned; return the freshly earned achievements."""
    new: list[str] = []
    stats = store.overall_stats(user_id)
    user = store.get_user(user_id)

    if stats["attempts"] >= 1 and mode == "test":
        new.append("first_test")
    if passed and mode == "test":
        new.append("first_pass")
    if correct == total and (mode == "test" or total >= 20):
        new.append("perfect")
    if passed and had_failed_before:
        new.append("comeback")
    if passed and mode == "test" and 0 < duration_s < SPEEDRUN_MIN * 60:
        new.append("speedrun")

    for n, code in ((5, "tests_5"), (10, "tests_10"), (20, "tests_20"), (40, "tests_40"),
                    (n_tests, "tests_all")):
        if stats["tests_done"] >= n:
            new.append(code)
    for n, code in ((20, "passed_20"), (40, "passed_40"), (n_tests, "passed_all")):
        if stats["tests_passed"] >= n:
            new.append(code)
    for n, code in ((3, "streak_3"), (7, "streak_7"), (30, "streak_30")):
        if user and user["streak_days"] >= n:
            new.append(code)
    for n, code in ((100, "q_100"), (500, "q_500"), (1000, "q_1000")):
        if stats["questions_answered"] >= n:
            new.append(code)

    if mistakes_before >= 10 and store.mistake_count(user_id) == 0:
        new.append("clean_slate")

    for row in store.section_accuracy(user_id):
        if row["n"] >= 30 and row["c"] / row["n"] >= 0.90:
            new.append(f"master_{row['section']}")

    dailies = store.conn.execute(
        "SELECT COUNT(*) c FROM attempts WHERE user_id=? AND mode='daily'", (user_id,)
    ).fetchone()["c"]
    for n, code in ((5, "daily_5"), (20, "daily_20")):
        if dailies >= n:
            new.append(code)

    topics = store.conn.execute(
        "SELECT COUNT(DISTINCT ref) c FROM attempts WHERE user_id=? AND mode='topic'", (user_id,)
    ).fetchone()["c"]
    if topics >= 10:
        new.append("topics_10")

    earned_now = [ACHIEVEMENTS[c] for c in dict.fromkeys(new)
                  if c in ACHIEVEMENTS and store.award(user_id, c)]
    return earned_now
