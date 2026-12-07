#!/usr/bin/env python3
"""Offline end-to-end check: no bot token, no network.

Drives a full test run through the real Session, Store, gamification and UI
rendering code, then renders every screen the bot can show and checks the HTML
and the callback data are well formed.

    python tools/smoke_test.py
"""
from __future__ import annotations

import datetime as dt
import html.parser
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telegram import InlineKeyboardMarkup

from bot import ui
from bot.config import NUM_TESTS, PASS_MARK
from bot.content import Bank
from bot.db import Store
from bot.gamification import (ACHIEVEMENTS, add_section_achievements, check_achievements,
                              xp_for_attempt)
from bot.quiz import Session

ALLOWED_TAGS = {"b", "i", "u", "s", "a", "code", "pre", "blockquote", "tg-spoiler", "em", "strong"}
FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


class TagChecker(html.parser.HTMLParser):
    """Telegram rejects unknown tags and unbalanced markup — catch both here."""
    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.bad: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.bad.append(f"unsupported tag <{tag}>")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.bad.append(f"unbalanced </{tag}>")
        else:
            self.stack.pop()


def verify_screen(name: str, text: str, kb) -> None:
    check(bool(text.strip()), f"{name}: empty text")
    check(len(text) <= 4096, f"{name}: text is {len(text)} chars, Telegram's limit is 4096")
    p = TagChecker()
    p.feed(text)
    for b in p.bad:
        FAILS.append(f"{name}: {b}")
    if p.stack:
        FAILS.append(f"{name}: unclosed {p.stack}")
    if kb is None:
        return
    check(isinstance(kb, InlineKeyboardMarkup), f"{name}: keyboard has the wrong type")
    for row in kb.inline_keyboard:
        check(len(row) <= 8, f"{name}: {len(row)} buttons in one row")
        for btn in row:
            check(bool(btn.text), f"{name}: button with no label")
            cd = btn.callback_data
            check(cd is not None, f"{name}: button '{btn.text}' has no callback data")
            check(len(str(cd).encode()) <= 64,
                  f"{name}: callback data '{cd}' exceeds Telegram's 64-byte limit")


def main() -> int:
    bank = Bank()
    add_section_achievements(bank.sections.values())
    print(f"Bank: {len(bank.questions)} questions in {len(bank.sections)} sections, "
          f"{len(bank.tests)} tests of {bank.test_size}")

    # ---- every test is the right length and free of internal repeats
    for n, ids in bank.tests.items():
        check(len(ids) == bank.test_size,
              f"Test {n} has {len(ids)} questions, expected {bank.test_size}")
        check(len(set(ids)) == len(ids), f"Test {n} repeats a question")
        check(all(i in bank.questions for i in ids), f"Test {n} references a missing question")
    check(sorted(bank.tests) == list(range(1, len(bank.tests) + 1)), "Test numbers have gaps")
    check(len(bank.tests) >= NUM_TESTS, f"Fewer than {NUM_TESTS} tests")
    in_tests = {q for ids in bank.tests.values() for q in ids}
    check(in_tests == set(bank.questions),
          f"{len(set(bank.questions) - in_tests)} questions are in no test")
    n_tests = len(bank.tests)

    # ---- tests are stable across rebuilds
    from bot.config import TESTS_FILE
    before = dict(bank.tests)
    # data/tests.json may hold a hand-made test composition, so it must
    # survive a reload rather than be redealt. Keep a copy: the seeded-fallback
    # check below deletes the file.
    saved_tests = TESTS_FILE.read_text(encoding="utf-8") if TESTS_FILE.exists() else None
    try:
        check(Bank().tests == before, "Reloading the bank produced different tests")

        # With no tests.json the bot falls back to dealing its own; that must
        # still be deterministic.
        TESTS_FILE.unlink(missing_ok=True)
        dealt = Bank().tests
        TESTS_FILE.unlink(missing_ok=True)
        check(Bank().tests == dealt, "Redealing without tests.json is not deterministic")
    finally:
        if saved_tests is not None:
            TESTS_FILE.write_text(saved_tests, encoding="utf-8")

    # ---- render every question in the bank
    for q in bank.questions.values():
        s = Session(mode="test", ref="1", question_ids=[q.id])
        verify_screen(f"question {q.id}", *ui.render_question(s, q, PASS_MARK))
        wrong = next((i for i in range(len(q.options)) if i not in q.answer), 0)
        s.grade(q, [wrong])
        verify_screen(f"feedback {q.id}", *ui.render_feedback(s, q, [wrong], False))
        check(q.is_correct(q.answer), f"{q.id}: its own answer does not grade as correct")
        check(not q.is_correct([wrong]), f"{q.id}: a wrong answer graded as correct")

    # ---- a full simulated run against a throwaway database
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "t.sqlite3")
        uid = 4242
        store.ensure_user(uid, "tester", "Tester")
        rng = random.Random(7)

        for test_no in (1, 2, 3):
            s = Session(mode="test", ref=str(test_no), question_ids=list(bank.tests[test_no]))
            while not s.finished:
                q = bank.get(s.current_id)
                # get most right, some wrong, so both paths are exercised
                chosen = q.answer if rng.random() < 0.8 else [
                    next((i for i in range(len(q.options)) if i not in q.answer), 0)]
                if q.type == "multi2" and chosen != q.answer:
                    chosen = [q.answer[0], next(i for i in range(len(q.options))
                                                if i not in q.answer)]
                ok = s.grade(q, list(chosen))
                store.record_answer(uid, None, q.id, q.section, q.topic, ok)
                s.advance()

            passed = s.passed(PASS_MARK)
            aid = store.finish_attempt(uid, "test", str(test_no), s.correct, s.total, passed, 600)
            store.link_answers(uid, aid, s.total)
            streak, _ = store.touch_streak(uid)
            xp, lines = xp_for_attempt(correct=s.correct, total=s.total, passed=passed,
                                       mode="test", first_time=True, streak_days=streak)
            total_xp = store.add_xp(uid, xp)
            ach = check_achievements(store, uid, mode="test", ref=str(test_no), correct=s.correct,
                                     total=s.total, passed=passed, duration_s=600,
                                     had_failed_before=False, mistakes_before=0,
                                     n_tests=n_tests)
            verify_screen(f"result test {test_no}",
                          *ui.render_result(s, PASS_MARK, xp, lines, total_xp, streak,
                                            ach, test_no + 1, False))
            print(f"  Test {test_no}: {s.correct}/{s.total} "
                  f"{'PASS' if passed else 'fail'}  +{xp} XP  "
                  f"{'🏅 ' + ', '.join(a.title for a in ach) if ach else ''}")

        # timed-out result path
        s.deadline = 0.0
        verify_screen("result timed out",
                      *ui.render_result(s, PASS_MARK, 10, ["x"], 100, 1, [], None, True))

        # ---- mistake bank behaves: two clean answers retire a question
        mids = store.mistake_ids(uid)
        check(bool(mids), "no mistakes recorded despite deliberate wrong answers")
        if mids:
            target = mids[0]
            q = bank.get(target)
            before_n = store.mistake_count(uid)
            store.record_answer(uid, None, target, q.section, q.topic, True)
            check(store.mistake_count(uid) == before_n,
                  "one correct answer retired a mistake; it should take two")
            store.record_answer(uid, None, target, q.section, q.topic, True)
            check(store.mistake_count(uid) == before_n - 1,
                  "two correct answers did not retire the mistake")

        # ---- remaining screens
        stats = store.overall_stats(uid)
        verify_screen("menu", *ui.main_menu("Tester", 1234, 3, 5, stats["tests_passed"], False,
                                            n_tests, bank.test_size, False))
        verify_screen("menu with cards", *ui.main_menu("Tester", 0, 0, 0, 0, True, n_tests,
                                                       bank.test_size, True))
        for page in range(-(-n_tests // ui.TESTS_PER_PAGE)):
            text, kb = ui.tests_grid(page, store.best_per_test(uid), page % 2 == 0, n_tests)
            verify_screen(f"tests page {page}", text, kb)
            shown = [int(b.callback_data[2:]) for row in kb.inline_keyboard for b in row
                     if b.callback_data.startswith("t:") and b.callback_data[2:].isdigit()]
            check(shown == list(range(page * ui.TESTS_PER_PAGE + 1,
                                      min(n_tests, (page + 1) * ui.TESTS_PER_PAGE) + 1)),
                  f"tests page {page} shows the wrong test buttons")
        verify_screen("sections", *ui.sections_menu(
            list(bank.sections.values()),
            {r["section"]: (r["n"], r["c"]) for r in store.section_accuracy(uid)},
            {s: len(v) for s, v in bank.by_section.items()}))
        names = {sid: s.name for sid, s in bank.sections.items()}
        store.finish_attempt(uid, "section", next(iter(names)), 8, 10, True, 60)
        verify_screen("progress", *ui.render_progress(
            stats, store.get_user(uid), store.best_per_test(uid), store.section_accuracy(uid),
            store.weak_topics(uid), store.recent_attempts(uid), store.rank_of(uid),
            store.mistake_count(uid), len(bank.questions), n_tests, 3, None, names))
        verify_screen("achievements all locked", *ui.render_achievements(set()))
        verify_screen("achievements all earned", *ui.render_achievements(set(ACHIEVEMENTS)))
        verify_screen("leaderboard", *ui.render_leaderboard(store.leaderboard(), uid,
                                                            store.rank_of(uid)))
        verify_screen("leaderboard empty", *ui.render_leaderboard([], uid, 0))
        verify_screen("settings", *ui.render_settings(True, False, None))
        verify_screen("settings on", *ui.render_settings(False, True, None))
        verify_screen("settings snoozed", *ui.render_settings(False, True, dt.date(2026, 10, 19)))
        verify_screen("snoozed", *ui.render_snoozed(dt.date(2026, 10, 19)))
        verify_screen("unsnoozed", *ui.render_snoozed(None))
        for args in ((7, 7, 1, True), (0, 7, 2, True), (0, 1, 2, True), (0, 7, 14, True),
                     (0, 0, 1, False)):
            verify_screen(f"reminder {args}", *ui.render_reminder(*args[:3], practised_before=args[3]))
        verify_screen("help", ui.help_text(n_tests, bank.test_size), None)
        verify_screen("help with cards", ui.help_text(n_tests, bank.test_size, True), None)
        wrongs = bank.by_ids(list(bank.questions)[:3])
        for i in range(len(wrongs)):
            verify_screen(f"review {i}", *ui.render_review(wrongs, i))

        # ---- streaks: a lapsed streak reads as 0, not its stale stored value
        from bot.db import days_idle, live_streak, today
        day = today()

        def set_user(user_id, streak, last, settings="{}"):
            store.ensure_user(user_id, f"u{user_id}", f"U{user_id}")
            store.conn.execute(
                "UPDATE users SET streak_days=?, last_active=?, settings=?, xp=10 WHERE user_id=?",
                (streak, (day - dt.timedelta(days=last)).isoformat() if last is not None else None,
                 settings, user_id))
            store.conn.commit()

        set_user(uid, 7, 32)
        row = store.get_user(uid)
        check(live_streak(row) == 0, "a streak last extended a month ago still reads as alive")
        check(days_idle(row) == 32, "days_idle miscounted")
        check(all(r["streak_days"] == 0 for r in store.leaderboard() if r["user_id"] == uid),
              "leaderboard shows a lapsed streak")
        set_user(uid, 7, 1)
        check(live_streak(store.get_user(uid)) == 7, "yesterday's streak should still be alive")
        check(store.touch_streak(uid) == (8, True), "practising today did not extend the streak")
        check(store.touch_streak(uid) == (8, False), "a second session today extended it again")

        # ---- the evening reminder picks the right people and the right words
        import asyncio
        import json as _json
        from bot import handlers
        handlers.init(bank, store)
        tomorrow = (day + dt.timedelta(days=1)).isoformat()
        expired = (day - dt.timedelta(days=1)).isoformat()
        cases = {                                      # uid: (streak, idle, settings, expect)
            901: (3, 0, {}, None),                     # practised today
            902: (5, 1, {}, "5-day streak ends"),
            903: (7, 2, {}, "7-day streak ended"),
            904: (7, 32, {}, None),                    # long lapsed: stopped writing
            905: (4, 1, {"snooze_until": tomorrow}, None),
            906: (4, 1, {"reminders": False}, None),
            907: (1, 3, {"snooze_until": expired}, "A few questions"),
            908: (2, 5, {}, None),                     # off the back-off schedule
        }
        for user_id, (streak, idle, settings, _) in cases.items():
            set_user(user_id, streak, idle, _json.dumps(settings))
        sent: dict[int, str] = {}

        class FakeBot:
            async def send_message(self, chat_id, text, **kwargs):
                sent[chat_id] = text
                verify_screen(f"reminder to {chat_id}", text, kwargs.get("reply_markup"))

        class FakeContext:
            bot = FakeBot()

        asyncio.run(handlers.daily_reminder(FakeContext()))
        for user_id, (*_, expect) in cases.items():
            if expect is None:
                check(user_id not in sent, f"reminder sent to user {user_id}, who should be skipped")
            else:
                check(expect in sent.get(user_id, ""),
                      f"user {user_id} should get '{expect}', got {sent.get(user_id)!r}")
        check(uid not in sent, "reminder sent to a user who practised today")

        # ---- fact cards: every page renders, and a topic run flows through the handlers
        if bank.topics:
            m = {tid: (0, 0, len(t.question_ids)) for tid, t in bank.topics.items()}
            verify_screen("cards home", *ui.cards_home(list(bank.categories.values()), m,
                                                        list(bank.topics.values())[:3]))
            for cat in bank.categories.values():
                verify_screen(f"category {cat.id}", *ui.category_menu(
                    cat, [bank.topics[t] for t in cat.topic_ids], m))
            for t in bank.topics.values():
                for page in range(len(t.pages)):
                    for from_quiz in (False, True):
                        verify_screen(f"card {t.id} p{page + 1}{' quiz' if from_quiz else ''}",
                                      *ui.render_card(t, page, m[t.id], bank.categories[t.cat],
                                                      from_quiz))

            screens: list = []

            class Query:
                def __init__(self, data):
                    self.data, self.message = data, None

                async def answer(self, *a, **k):
                    pass

                async def edit_message_text(self, text, **k):
                    screens.append((text, k.get("reply_markup")))

            class Chat:
                async def send_message(self, text, **k):
                    screens.append((text, k.get("reply_markup")))

            class Who:
                id, username, first_name = 777, "cards", "Cards"

            class Upd:
                def __init__(self, data=None):
                    self.callback_query = Query(data) if data else None
                    self.effective_user, self.effective_chat = Who(), Chat()

            class Ctx:
                user_data: dict = {}
                args: list = []

            ctx = Ctx()

            def press(data):
                asyncio.run(handlers.on_callback(Upd(data), ctx))
                text, kb = screens[-1]
                verify_screen(f"after {data}", text, kb)
                return text, [b.callback_data for row in kb.inline_keyboard for b in row]

            topic = max(bank.topics.values(), key=lambda t: len(t.question_ids))
            text, cbs = press("cards")
            check(f"cat:{topic.cat}" in cbs, "cards home has no button for each category")
            text, cbs = press(f"cat:{topic.cat}")
            check(f"card:{topic.id}:0" in cbs, "category screen misses one of its cards")
            text, cbs = press(f"card:{topic.id}:0")
            check(f"tq:{topic.id}" in cbs, "card has no practise button")
            text, cbs = press(f"tq:{topic.id}")
            sess = ctx.user_data["session"]
            check(sess.mode == "topic" and len(sess.question_ids) == min(20, len(topic.question_ids)),
                  "topic run has the wrong size")
            check(set(sess.question_ids) <= set(topic.question_ids), "topic run strays off topic")
            q = bank.get(sess.current_id)
            text, cbs = press(f"a:{q.answer[0]}" if not q.multi else "quit")
            if not q.multi:
                card_cb = next((c for c in cbs if c.startswith("card:") and c.endswith(":q")), None)
                check(card_cb is not None, "feedback has no button to the question's card")
                if card_cb:
                    text, cbs = press(card_cb)
                    check("fb" in cbs and not any(c.startswith("tq:") for c in cbs),
                          "card opened mid-test should only lead back to the question")
                    text, cbs = press("fb")
                    check("nx" in cbs and "Correct" in text, "back from the card lost the feedback")
                while ctx.user_data.get("session"):
                    s2 = ctx.user_data["session"]
                    if s2.answered:
                        text, cbs = press("nx")
                        continue
                    q = bank.get(s2.current_id)
                    if q.multi:
                        for i in q.answer:
                            press(f"tog:{i}")
                        text, cbs = press("sub")
                    else:
                        text, cbs = press(f"a:{q.answer[0]}")
                check("Results" in text and f"tq:{topic.id}" in cbs,
                      "topic run did not finish with a go-again button")
                right, tried, total = handlers._mastery(777)[topic.id]
                check(right == tried == min(20, total), "mastery did not count the topic run")
                text, cbs = press(f"tq:{topic.id}")
                again = ctx.user_data["session"].question_ids
                known = set(sess.question_ids)
                if total >= 40:
                    check(not known & set(again), "second run repeated questions already known")
                press("quit")

        # reset wipes everything
        store.reset_user(uid)
        check(store.overall_stats(uid)["attempts"] == 0, "reset left attempts behind")
        check(store.get_user(uid)["xp"] == 0, "reset left XP behind")
        check(store.mistake_count(uid) == 0, "reset left mistakes behind")

    if FAILS:
        print(f"\n❌ {len(FAILS)} failure(s):")
        for f in FAILS[:40]:
            print("  -", f)
        if len(FAILS) > 40:
            print(f"  ... and {len(FAILS) - 40} more")
        return 1
    print("\n✅ Smoke test passed — every screen renders and the flow holds together.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
