"""SQLite storage: users, attempts, per-answer log, mistake bank, achievements."""
from __future__ import annotations

import json
import sqlite3
import datetime as dt
from typing import Any, Iterable

from .config import DB_PATH, TZ

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    username       TEXT,
    first_name     TEXT,
    created_at     TEXT NOT NULL,
    xp             INTEGER NOT NULL DEFAULT 0,
    streak_days    INTEGER NOT NULL DEFAULT 0,
    longest_streak INTEGER NOT NULL DEFAULT 0,
    last_active    TEXT,
    settings       TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    mode        TEXT NOT NULL,          -- test | quick | section | topic | mistakes | daily | group
    ref         TEXT,                   -- test number, section id, date, group chat id...
    score       INTEGER NOT NULL,
    total       INTEGER NOT NULL,
    passed      INTEGER NOT NULL,
    duration_s  INTEGER NOT NULL DEFAULT 0,
    finished_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts(user_id, mode, ref);

CREATE TABLE IF NOT EXISTS answers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    attempt_id  INTEGER,
    question_id TEXT NOT NULL,
    section     TEXT,
    topic       TEXT,
    correct     INTEGER NOT NULL,
    answered_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_answers_user ON answers(user_id, question_id);

CREATE TABLE IF NOT EXISTS mistakes (
    user_id       INTEGER NOT NULL,
    question_id   TEXT NOT NULL,
    wrong_count   INTEGER NOT NULL DEFAULT 1,
    right_streak  INTEGER NOT NULL DEFAULT 0,
    last_wrong_at TEXT NOT NULL,
    PRIMARY KEY (user_id, question_id)
);

CREATE TABLE IF NOT EXISTS achievements (
    user_id   INTEGER NOT NULL,
    code      TEXT NOT NULL,
    earned_at TEXT NOT NULL,
    PRIMARY KEY (user_id, code)
);

-- Running totals per player per group chat, for that chat's own leaderboard.
CREATE TABLE IF NOT EXISTS group_scores (
    chat_id   INTEGER NOT NULL,
    user_id   INTEGER NOT NULL,
    points    INTEGER NOT NULL DEFAULT 0,
    rounds    INTEGER NOT NULL DEFAULT 0,
    wins      INTEGER NOT NULL DEFAULT 0,
    correct   INTEGER NOT NULL DEFAULT 0,
    answered  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);
"""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def live_streak(row) -> int:
    """The streak as it stands today.

    streak_days is only rewritten when the user next practises, so after a missed day
    the stored number is stale: it still says 7 a month later. A streak is alive only
    if the last practice was today or yesterday.
    """
    last = row["last_active"]
    if not last or dt.date.fromisoformat(last) < today() - dt.timedelta(days=1):
        return 0
    return row["streak_days"]


def days_idle(row) -> int:
    """Whole days since the user last practised (or joined, if they never have)."""
    last = row["last_active"]
    since = (dt.date.fromisoformat(last) if last
             else dt.datetime.fromisoformat(row["created_at"]).astimezone(TZ).date())
    return (today() - since).days


class Store:
    def __init__(self, path=DB_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------------------------------------------------------------- users
    def ensure_user(self, user_id: int, username: str | None, first_name: str | None) -> sqlite3.Row:
        cur = self.conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        row = cur.fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO users (user_id, username, first_name, created_at, last_active) "
                "VALUES (?,?,?,?,?)",
                (user_id, username, first_name, _now(), None),
            )
            self.conn.commit()
            row = self.conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        elif row["username"] != username or row["first_name"] != first_name:
            self.conn.execute(
                "UPDATE users SET username=?, first_name=? WHERE user_id=?",
                (username, first_name, user_id),
            )
            self.conn.commit()
        return row

    def get_user(self, user_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

    def add_xp(self, user_id: int, amount: int) -> int:
        self.conn.execute("UPDATE users SET xp = xp + ? WHERE user_id=?", (amount, user_id))
        self.conn.commit()
        return self.conn.execute("SELECT xp FROM users WHERE user_id=?", (user_id,)).fetchone()["xp"]

    def touch_streak(self, user_id: int) -> tuple[int, bool]:
        """Update the daily streak. Returns (streak_days, advanced_today)."""
        row = self.get_user(user_id)
        last = row["last_active"]
        d_today = today()
        last_date = dt.date.fromisoformat(last) if last else None
        if last_date == d_today:
            return row["streak_days"], False
        if last_date == d_today - dt.timedelta(days=1):
            streak = row["streak_days"] + 1
        else:
            streak = 1
        longest = max(streak, row["longest_streak"])
        self.conn.execute(
            "UPDATE users SET streak_days=?, longest_streak=?, last_active=? WHERE user_id=?",
            (streak, longest, d_today.isoformat(), user_id),
        )
        self.conn.commit()
        return streak, True

    def get_settings(self, user_id: int) -> dict:
        row = self.get_user(user_id)
        try:
            return json.loads(row["settings"]) if row else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    def set_setting(self, user_id: int, key: str, value: Any) -> dict:
        s = self.get_settings(user_id)
        s[key] = value
        self.conn.execute("UPDATE users SET settings=? WHERE user_id=?", (json.dumps(s), user_id))
        self.conn.commit()
        return s

    # ------------------------------------------------------------- attempts
    def record_answer(self, user_id: int, attempt_id: int | None, question_id: str,
                      section: str | None, topic: str | None, correct: bool) -> None:
        self.conn.execute(
            "INSERT INTO answers (user_id, attempt_id, question_id, section, topic, correct, answered_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (user_id, attempt_id, question_id, section, topic, int(correct), _now()),
        )
        if correct:
            self.conn.execute(
                "UPDATE mistakes SET right_streak = right_streak + 1 "
                "WHERE user_id=? AND question_id=?",
                (user_id, question_id),
            )
            # Two clean answers in a row retires it from the mistake bank.
            self.conn.execute(
                "DELETE FROM mistakes WHERE user_id=? AND question_id=? AND right_streak >= 2",
                (user_id, question_id),
            )
        else:
            self.conn.execute(
                "INSERT INTO mistakes (user_id, question_id, wrong_count, right_streak, last_wrong_at) "
                "VALUES (?,?,1,0,?) "
                "ON CONFLICT(user_id, question_id) DO UPDATE SET "
                "wrong_count = wrong_count + 1, right_streak = 0, last_wrong_at = excluded.last_wrong_at",
                (user_id, question_id, _now()),
            )
        self.conn.commit()

    def finish_attempt(self, user_id: int, mode: str, ref: str | None, score: int,
                       total: int, passed: bool, duration_s: int) -> int:
        cur = self.conn.execute(
            "INSERT INTO attempts (user_id, mode, ref, score, total, passed, duration_s, finished_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (user_id, mode, ref, score, total, int(passed), duration_s, _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def link_answers(self, user_id: int, attempt_id: int, n: int) -> None:
        """Attach the last n unassigned answers to the attempt just finished."""
        self.conn.execute(
            "UPDATE answers SET attempt_id=? WHERE id IN ("
            "  SELECT id FROM answers WHERE user_id=? AND attempt_id IS NULL "
            "  ORDER BY id DESC LIMIT ?)",
            (attempt_id, user_id, n),
        )
        self.conn.commit()

    def mistake_ids(self, user_id: int, limit: int = 100) -> list[str]:
        rows = self.conn.execute(
            "SELECT question_id FROM mistakes WHERE user_id=? "
            "ORDER BY wrong_count DESC, last_wrong_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [r["question_id"] for r in rows]

    def latest_results(self, user_id: int) -> dict[str, bool]:
        """Question id -> whether the user's most recent answer to it was right."""
        rows = self.conn.execute(
            "SELECT a.question_id, a.correct FROM answers a JOIN ("
            "  SELECT question_id, MAX(id) last FROM answers WHERE user_id=? GROUP BY question_id"
            ") m ON a.id = m.last",
            (user_id,),
        ).fetchall()
        return {r["question_id"]: bool(r["correct"]) for r in rows}

    def mistake_count(self, user_id: int) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) c FROM mistakes WHERE user_id=?", (user_id,)
        ).fetchone()["c"]

    def best_per_test(self, user_id: int) -> dict[str, dict]:
        rows = self.conn.execute(
            "SELECT ref, MAX(score) best, MAX(passed) ever_passed, COUNT(*) tries "
            "FROM attempts WHERE user_id=? AND mode='test' GROUP BY ref",
            (user_id,),
        ).fetchall()
        return {r["ref"]: {"best": r["best"], "passed": bool(r["ever_passed"]), "tries": r["tries"]}
                for r in rows}

    def overall_stats(self, user_id: int) -> dict:
        a = self.conn.execute(
            "SELECT COUNT(*) attempts, COALESCE(SUM(passed),0) passed, "
            "COALESCE(SUM(score),0) score, COALESCE(SUM(total),0) total "
            "FROM attempts WHERE user_id=?", (user_id,)
        ).fetchone()
        t = self.conn.execute(
            "SELECT COUNT(DISTINCT ref) done, COUNT(DISTINCT CASE WHEN passed=1 THEN ref END) passed "
            "FROM attempts WHERE user_id=? AND mode='test'", (user_id,)
        ).fetchone()
        q = self.conn.execute(
            "SELECT COUNT(*) answered, COALESCE(SUM(correct),0) correct FROM answers WHERE user_id=?",
            (user_id,)
        ).fetchone()
        return {
            "attempts": a["attempts"], "attempts_passed": a["passed"],
            "tests_done": t["done"], "tests_passed": t["passed"],
            "questions_answered": q["answered"], "questions_correct": q["correct"],
        }

    def section_accuracy(self, user_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT section, COUNT(*) n, COALESCE(SUM(correct),0) c FROM answers "
            "WHERE user_id=? AND section IS NOT NULL GROUP BY section ORDER BY section",
            (user_id,)
        ).fetchall()

    def weak_topics(self, user_id: int, limit: int = 5) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT topic, COUNT(*) n, COALESCE(SUM(correct),0) c FROM answers "
            "WHERE user_id=? AND topic IS NOT NULL GROUP BY topic HAVING n >= 3 "
            "ORDER BY (CAST(c AS REAL)/n) ASC, n DESC LIMIT ?",
            (user_id, limit)
        ).fetchall()

    def recent_attempts(self, user_id: int, limit: int = 5) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM attempts WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit)
        ).fetchall()

    def did_daily(self, user_id: int, day: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM attempts WHERE user_id=? AND mode='daily' AND ref=? LIMIT 1",
            (user_id, day),
        ).fetchone() is not None

    # --------------------------------------------------------- achievements
    def award(self, user_id: int, code: str) -> bool:
        try:
            self.conn.execute(
                "INSERT INTO achievements (user_id, code, earned_at) VALUES (?,?,?)",
                (user_id, code, _now()),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def earned(self, user_id: int) -> set[str]:
        rows = self.conn.execute(
            "SELECT code FROM achievements WHERE user_id=?", (user_id,)
        ).fetchall()
        return {r["code"] for r in rows}

    # ---------------------------------------------------------- leaderboard
    def leaderboard(self, limit: int = 10) -> list[sqlite3.Row]:
        # streak_days is stale for anyone who skipped a day; see live_streak()
        yesterday = (today() - dt.timedelta(days=1)).isoformat()
        return self.conn.execute(
            "SELECT user_id, username, first_name, xp, "
            "CASE WHEN last_active >= ? THEN streak_days ELSE 0 END AS streak_days "
            "FROM users WHERE xp > 0 ORDER BY xp DESC LIMIT ?", (yesterday, limit)
        ).fetchall()

    def rank_of(self, user_id: int) -> int:
        row = self.get_user(user_id)
        if not row:
            return 0
        return self.conn.execute(
            "SELECT COUNT(*) + 1 r FROM users WHERE xp > ?", (row["xp"],)
        ).fetchone()["r"]

    # ---------------------------------------------------------- group play
    def add_group_result(self, chat_id: int, user_id: int, points: int, correct: int,
                         answered: int, won: bool) -> None:
        self.conn.execute(
            "INSERT INTO group_scores (chat_id, user_id, points, rounds, wins, correct, answered) "
            "VALUES (?,?,?,1,?,?,?) ON CONFLICT(chat_id, user_id) DO UPDATE SET "
            "points = points + excluded.points, rounds = rounds + 1, wins = wins + excluded.wins, "
            "correct = correct + excluded.correct, answered = answered + excluded.answered",
            (chat_id, user_id, points, int(won), correct, answered),
        )
        self.conn.commit()

    def group_leaderboard(self, chat_id: int, limit: int = 10) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT g.*, u.username, u.first_name FROM group_scores g "
            "LEFT JOIN users u ON u.user_id = g.user_id "
            "WHERE g.chat_id=? AND g.rounds > 0 ORDER BY g.points DESC, g.wins DESC LIMIT ?",
            (chat_id, limit),
        ).fetchall()

    def group_wins(self, user_id: int) -> int:
        return self.conn.execute(
            "SELECT COALESCE(SUM(wins),0) w FROM group_scores WHERE user_id=?", (user_id,)
        ).fetchone()["w"]

    def all_user_ids(self) -> list[int]:
        return [r["user_id"] for r in self.conn.execute("SELECT user_id FROM users").fetchall()]

    def reset_user(self, user_id: int) -> None:
        for tbl in ("attempts", "answers", "mistakes", "achievements", "group_scores"):
            self.conn.execute(f"DELETE FROM {tbl} WHERE user_id=?", (user_id,))
        self.conn.execute(
            "UPDATE users SET xp=0, streak_days=0, longest_streak=0, last_active=NULL WHERE user_id=?",
            (user_id,),
        )
        self.conn.commit()
