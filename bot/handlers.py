"""Command and callback handlers."""
from __future__ import annotations

import datetime as dt
import logging
import random
import time

from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K, Update
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from . import ui
from .config import (DAILY_CHALLENGE_SIZE, MISTAKE_DRILL_SIZE, PASS_MARK, QUICK_TEST_SIZE,
                     REMINDER_DAYS, SECTION_RUN_SIZE, TIME_LIMIT_MIN, TOPIC_RUN_SIZE)
from .content import Bank
from .db import Store, days_idle, live_streak, today
from .gamification import add_section_achievements, check_achievements, xp_for_attempt
from .quiz import Session

log = logging.getLogger(__name__)

BANK: Bank
STORE: Store


def init(bank: Bank, store: Store) -> None:
    global BANK, STORE
    BANK, STORE = bank, store
    add_section_achievements(bank.sections.values())


# ------------------------------------------------------------------ helpers
async def _send(update: Update, text: str, kb: K | None = None, *, edit: bool = True):
    """Edit the message in place where possible, else send a new one."""
    q = update.callback_query
    if q is not None and edit:
        try:
            return await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb,
                                             disable_web_page_preview=True)
        except BadRequest as e:
            if "not modified" in str(e).lower():
                return q.message
    chat = update.effective_chat
    return await chat.send_message(text, parse_mode=ParseMode.HTML, reply_markup=kb,
                                   disable_web_page_preview=True)


def _user(update: Update):
    u = update.effective_user
    STORE.ensure_user(u.id, u.username, u.first_name)
    # Telegram only lets a bot message people who have opened a private chat with it, so
    # remember who has: players met only in group quizzes get no reminders.
    if getattr(update.effective_chat, "type", None) == ChatType.PRIVATE:
        if not STORE.get_settings(u.id).get("dm"):
            STORE.set_setting(u.id, "dm", True)
    return u


def _settings(uid: int) -> dict:
    s = STORE.get_settings(uid)
    s.setdefault("timed", False)
    s.setdefault("reminders", True)
    return s


def _snoozed_until(s: dict) -> dt.date | None:
    """The last day reminders stay quiet, or None if they are not snoozed."""
    until = s.get("snooze_until")
    if not until:
        return None
    day = dt.date.fromisoformat(until)
    return day if day >= today() else None


def _settings_screen(uid: int):
    s = _settings(uid)
    return ui.render_settings(s["timed"], s["reminders"], _snoozed_until(s))


async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = _user(update)
    row = STORE.get_user(u.id)
    stats = STORE.overall_stats(u.id)
    text, kb = ui.main_menu(
        u.first_name or "there", row["xp"], live_streak(row),
        STORE.mistake_count(u.id), stats["tests_passed"],
        STORE.did_daily(u.id, today().isoformat()), len(BANK.tests), BANK.test_size,
        bool(BANK.topics), group_button=True,
    )
    await _send(update, text, kb)


# ------------------------------------------------------------------ session
async def start_session(update: Update, context: ContextTypes.DEFAULT_TYPE, *, mode: str,
                        ref: str | None, question_ids: list[str], timed: bool = False,
                        label: str | None = None) -> None:
    if not question_ids:
        await _send(update, "Nothing to practise here yet.",
                    K([[B("🏠 Menu", callback_data="menu")]]))
        return
    s = Session(mode=mode, ref=ref, question_ids=question_ids, timed=timed, label=label)
    if timed and mode == "test":
        s.deadline = time.monotonic() + TIME_LIMIT_MIN * 60
    context.user_data["session"] = s
    await show_question(update, context)


async def show_question(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    s: Session | None = context.user_data.get("session")
    if s is None:
        await show_menu(update, context)
        return
    if s.expired():
        await finish(update, context, timed_out=True)
        return
    if s.finished:
        await finish(update, context)
        return
    q = BANK.get(s.current_id)
    text, kb = ui.render_question(s, q, PASS_MARK)
    await _send(update, text, kb)


async def _answer(update: Update, context: ContextTypes.DEFAULT_TYPE, chosen: list[int]) -> None:
    s: Session = context.user_data["session"]
    q = BANK.get(s.current_id)
    if s.answered:
        return
    if s.expired():
        await finish(update, context, timed_out=True)
        return
    ok = s.grade(q, chosen)
    uid = update.effective_user.id
    STORE.record_answer(uid, None, q.id, q.section, q.topic, ok)
    # Any answered question counts as practising today. Crediting the streak only at
    # the end of a session meant a user who answered twenty questions and quit was
    # told that evening their streak was "on the line".
    STORE.touch_streak(uid)
    s.last_chosen = list(chosen)
    await _show_feedback(update, s, q)


def _card_for(qid: str):
    """The fact card that best explains a question, if it has one."""
    tids = BANK.topics_of.get(qid)
    return BANK.topics[tids[0]] if tids else None


async def _show_feedback(update: Update, s: Session, q) -> None:
    chosen = s.last_chosen or []
    text, kb = ui.render_feedback(s, q, chosen, q.is_correct(chosen), _card_for(q.id))
    await _send(update, text, kb)


# --------------------------------------------------------------- fact cards
def _mastery(uid: int) -> ui.Mastery:
    """Per topic: (questions whose latest answer was right, questions tried, total)."""
    latest = STORE.latest_results(uid)
    out = {}
    for tid, t in BANK.topics.items():
        tried = [latest[q] for q in t.question_ids if q in latest]
        out[tid] = (sum(tried), len(tried), len(t.question_ids))
    return out


def _weakest(mastery: ui.Mastery, n: int = 3, min_tried: int = 5) -> list:
    tried = [(right / answered, -answered, tid) for tid, (right, answered, _) in mastery.items()
             if answered >= min_tried and right < answered]
    return [BANK.topics[tid] for *_, tid in sorted(tried)[:n]]


async def cmd_cards(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    if not BANK.topics:
        await _send(update, "Fact cards are not available yet.",
                    K([[B("🏠 Menu", callback_data="menu")]]))
        return
    m = _mastery(update.effective_user.id)
    text, kb = ui.cards_home(list(BANK.categories.values()), m, _weakest(m))
    await _send(update, text, kb)


async def _start_topic(update: Update, context: ContextTypes.DEFAULT_TYPE, tid: str) -> None:
    """A run of up to TOPIC_RUN_SIZE questions from one card: the ones not yet known
    (never tried, or last answered wrong) first, so repeated runs work through the card."""
    t = BANK.topics[tid]
    latest = STORE.latest_results(update.effective_user.id)
    todo = [q for q in t.question_ids if not latest.get(q)]
    known = [q for q in t.question_ids if latest.get(q)]
    random.shuffle(todo)
    random.shuffle(known)
    picked = (todo + known)[:TOPIC_RUN_SIZE]
    random.shuffle(picked)
    await start_session(update, context, mode="topic", ref=tid, question_ids=picked,
                        label=t.title)


async def finish(update: Update, context: ContextTypes.DEFAULT_TYPE, timed_out: bool = False) -> None:
    s: Session | None = context.user_data.pop("session", None)
    if s is None:
        await show_menu(update, context)
        return
    uid = update.effective_user.id
    passed = s.passed(PASS_MARK)
    duration = s.elapsed()

    best_before = STORE.best_per_test(uid)
    first_time = s.mode == "test" and str(s.ref) not in best_before
    had_failed = (s.mode == "test" and str(s.ref) in best_before
                  and not best_before[str(s.ref)]["passed"])
    mistakes_before = STORE.mistake_count(uid)

    attempt_id = STORE.finish_attempt(uid, s.mode, str(s.ref) if s.ref is not None else None,
                                      s.correct, s.total, passed, duration)
    STORE.link_answers(uid, attempt_id, s.total)
    streak, _ = STORE.touch_streak(uid)
    xp_gain, xp_lines = xp_for_attempt(correct=s.correct, total=s.total, passed=passed,
                                       mode=s.mode, first_time=first_time, streak_days=streak)
    xp_total = STORE.add_xp(uid, xp_gain)
    new_ach = check_achievements(STORE, uid, mode=s.mode, ref=str(s.ref), correct=s.correct,
                                 total=s.total, passed=passed, duration_s=duration,
                                 had_failed_before=had_failed, mistakes_before=mistakes_before,
                                 n_tests=len(BANK.tests))

    context.user_data["review"] = list(s.wrong_ids)
    nxt = int(s.ref) + 1 if (s.mode == "test" and int(s.ref) < len(BANK.tests)) else None
    text, kb = ui.render_result(s, PASS_MARK, xp_gain, xp_lines, xp_total, streak,
                                new_ach, nxt, timed_out)
    await _send(update, text, kb)


# ----------------------------------------------------------------- commands
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_menu(update, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send(update, _help_text(), K([[B("🏠 Menu", callback_data="menu")]]), edit=False)


def _help_text() -> str:
    return ui.help_text(len(BANK.tests), BANK.test_size, bool(BANK.topics))


async def cmd_group_invite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/quiz in a private chat: group quizzes happen in groups, so explain how."""
    _user(update)
    text, kb = ui.private_group_invite(context.bot.username)
    await _send(update, text, kb, edit=False)


async def cmd_test(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    args = context.args or []
    if args and args[0].isdigit() and 1 <= int(args[0]) <= len(BANK.tests):
        await _begin_test(update, context, int(args[0]))
    else:
        best = STORE.best_per_test(update.effective_user.id)
        text, kb = ui.tests_grid(0, best, _settings(update.effective_user.id)["timed"],
                                 len(BANK.tests), BANK.test_size)
        await _send(update, text, kb, edit=False)


async def _begin_test(update: Update, context: ContextTypes.DEFAULT_TYPE, n: int) -> None:
    uid = update.effective_user.id
    await start_session(update, context, mode="test", ref=str(n),
                        question_ids=list(BANK.tests[n]), timed=_settings(uid)["timed"])


async def cmd_quick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    qs = BANK.sample(QUICK_TEST_SIZE)
    await start_session(update, context, mode="quick", ref=None, question_ids=[q.id for q in qs])


async def cmd_daily(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    day = today().isoformat()
    rng = random.Random(f"daily-{day}")
    qs = BANK.sample(DAILY_CHALLENGE_SIZE, rng=rng)
    await start_session(update, context, mode="daily", ref=day, question_ids=[q.id for q in qs])


async def cmd_mistakes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    uid = update.effective_user.id
    ids = STORE.mistake_ids(uid, MISTAKE_DRILL_SIZE)
    if not ids:
        await _send(update, "🔁 <b>Your mistake bank is empty.</b>\n\n"
                            "Nothing to review — either you have not slipped up yet, or you have "
                            "already cleared everything. Take a test and I will collect anything "
                            "you get wrong here.",
                    K([[B("📝 Practice Tests", callback_data="tests:0")],
                       [B("🏠 Menu", callback_data="menu")]]))
        return
    random.shuffle(ids)
    await start_session(update, context, mode="mistakes", ref=None, question_ids=ids)


async def cmd_progress(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    uid = update.effective_user.id
    stats = STORE.overall_stats(uid)
    if BANK.topics:
        # With fact cards loaded, the weakest-topics list comes from the cards, which
        # group questions more usefully than free-text topic labels.
        m = _mastery(uid)
        weak = [{"topic": t.title, "c": m[t.id][0], "n": m[t.id][1]}
                for t in _weakest(m, n=5)]
    else:
        weak = STORE.weak_topics(uid)
    text, kb = ui.render_progress(
        stats, STORE.get_user(uid), STORE.best_per_test(uid), STORE.section_accuracy(uid),
        weak, STORE.recent_attempts(uid), STORE.rank_of(uid),
        STORE.mistake_count(uid), len(BANK.questions), len(BANK.tests),
        live_streak(STORE.get_user(uid)), {t.id: t.title for t in BANK.topics.values()},
        {sid: s.name for sid, s in BANK.sections.items()},
    )
    await _send(update, text, kb)


async def cmd_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    uid = update.effective_user.id
    text, kb = ui.render_leaderboard(STORE.leaderboard(10), uid, STORE.rank_of(uid))
    await _send(update, text, kb)


async def cmd_achievements(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    text, kb = ui.render_achievements(STORE.earned(update.effective_user.id))
    await _send(update, text, kb)


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _user(update)
    text, kb = _settings_screen(update.effective_user.id)
    await _send(update, text, kb)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Bank diagnostics — useful when adding questions."""
    st = BANK.stats()
    per = "\n".join(f"  {ui.esc(BANK.section_name(s)[:34])}: {n}"
                    for s, n in st["per_section"].items())
    await _send(update, f"<b>Question bank</b>\nTotal: {st['total']}\nTopics: {st['topics']}\n{per}\n"
                        f"Tests built: {len(BANK.tests)}", edit=False)


# ---------------------------------------------------------------- callbacks
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    data = q.data or ""
    if getattr(update.effective_chat, "type", ChatType.PRIVATE) != ChatType.PRIVATE:
        # Solo menus only live in private chats; group buttons go to group.on_callback.
        await q.answer()
        return
    _user(update)
    uid = update.effective_user.id
    await q.answer()

    if data == "menu":
        context.user_data.pop("session", None)
        return await show_menu(update, context)
    if data == "grp":
        text, kb = ui.private_group_invite(context.bot.username)
        return await _send(update, text, kb)
    if data == "help":
        return await _send(update, _help_text(), K([[B("🏠 Menu", callback_data="menu")]]))
    if data.startswith("tests:"):
        best = STORE.best_per_test(uid)
        text, kb = ui.tests_grid(int(data.split(":")[1]), best, _settings(uid)["timed"],
                                 len(BANK.tests), BANK.test_size)
        return await _send(update, text, kb)
    if data.startswith("t:"):
        arg = data.split(":")[1]
        n = random.randint(1, len(BANK.tests)) if arg == "rand" else int(arg)
        return await _begin_test(update, context, n)
    if data == "quick":
        return await cmd_quick(update, context)
    if data == "daily":
        return await cmd_daily(update, context)
    if data == "mist":
        return await cmd_mistakes(update, context)
    if data == "sec":
        acc = {r["section"]: (r["n"], r["c"]) for r in STORE.section_accuracy(uid)}
        counts = {s: len(v) for s, v in BANK.by_section.items()}
        text, kb = ui.sections_menu(list(BANK.sections.values()), acc, counts)
        return await _send(update, text, kb)
    if data.startswith("sec:"):
        sid = data.split(":", 1)[1]
        qs = BANK.sample(SECTION_RUN_SIZE, section=sid)
        return await start_session(update, context, mode="section", ref=sid,
                                   question_ids=[x.id for x in qs],
                                   label=BANK.section_name(sid))
    if data == "cards":
        return await cmd_cards(update, context)
    if data.startswith("cat:"):
        cat = BANK.categories.get(data.split(":")[1])
        if cat is None:
            return await cmd_cards(update, context)
        text, kb = ui.category_menu(cat, [BANK.topics[t] for t in cat.topic_ids], _mastery(uid))
        return await _send(update, text, kb)
    if data.startswith("card:"):
        # card:<topic>:<page>[:q]  - the :q form was opened from a question's feedback
        _, tid, page, *src = data.split(":")
        t = BANK.topics.get(tid)
        if t is None:
            return await cmd_cards(update, context)
        from_quiz = bool(src) and context.user_data.get("session") is not None
        text, kb = ui.render_card(t, int(page), _mastery(uid)[tid], BANK.categories[t.cat],
                                  from_quiz)
        return await _send(update, text, kb)
    if data.startswith("tq:"):
        tid = data.split(":")[1]
        if tid not in BANK.topics:
            return await cmd_cards(update, context)
        return await _start_topic(update, context, tid)
    if data == "prog":
        return await cmd_progress(update, context)
    if data == "ach":
        return await cmd_achievements(update, context)
    if data == "lead":
        return await cmd_leaderboard(update, context)
    if data == "set":
        return await cmd_settings(update, context)
    if data.startswith("settgl:"):
        key = data.split(":")[1]
        s = _settings(uid)
        STORE.set_setting(uid, key, not s[key])
        text, kb = _settings_screen(uid)
        return await _send(update, text, kb)
    if data.startswith("snz:"):
        # snz:<days>        from the settings screen, which is redrawn
        # snz:<days>:r      from a reminder, which turns into a confirmation
        _, days, *src = data.split(":")
        days = int(days)
        if days:
            until = today() + dt.timedelta(days=days)
            STORE.set_setting(uid, "snooze_until", until.isoformat())
        else:
            STORE.set_setting(uid, "snooze_until", None)
        if src:
            text, kb = ui.render_snoozed(_snoozed_until(_settings(uid)))
        else:
            text, kb = _settings_screen(uid)
        return await _send(update, text, kb)
    if data == "reset":
        return await _send(update,
                           "🗑 <b>Reset everything?</b>\n\nThis wipes your XP, streak, test history, "
                           "mistake bank and achievements. It cannot be undone.",
                           K([[B("Yes, wipe it", callback_data="reset!"),
                               B("Cancel", callback_data="set")]]))
    if data == "reset!":
        STORE.reset_user(uid)
        context.user_data.clear()
        return await _send(update, "Progress reset. Fresh start.",
                           K([[B("🏠 Menu", callback_data="menu")]]))

    # ---- in-quiz actions
    s: Session | None = context.user_data.get("session")
    if data.startswith(("a:", "tog:")) or data in ("sub", "nx", "quit", "fb"):
        if s is None:
            return await _send(update, "That test has ended.",
                               K([[B("🏠 Menu", callback_data="menu")]]))
    if data.startswith("a:"):
        return await _answer(update, context, [int(data.split(":")[1])])
    if data.startswith("tog:"):
        if s.answered:
            return
        qq = BANK.get(s.current_id)
        s.toggle(int(data.split(":")[1]), qq.n_required)
        return await show_question(update, context)
    if data == "sub":
        qq = BANK.get(s.current_id)
        if len(s.selected) != qq.n_required:
            return await q.answer(f"Pick exactly {qq.n_required} answers.", show_alert=True)
        return await _answer(update, context, list(s.selected))
    if data == "nx":
        s.advance()
        return await show_question(update, context)
    if data == "fb":
        # back from a fact card opened mid-test: redraw the feedback, or the question
        if s.answered and s.last_chosen is not None:
            return await _show_feedback(update, s, BANK.get(s.current_id))
        return await show_question(update, context)
    if data == "quit":
        context.user_data.pop("session", None)
        return await _send(update, "Test abandoned — nothing recorded.",
                           K([[B("📝 Tests", callback_data="tests:0"),
                               B("🏠 Menu", callback_data="menu")]]))

    if data.startswith("rev:"):
        ids = context.user_data.get("review", [])
        qs = BANK.by_ids(ids)
        if not qs:
            return await show_menu(update, context)
        i = max(0, min(len(qs) - 1, int(data.split(":")[1])))
        text, kb = ui.render_review(qs, i)
        return await _send(update, text, kb)

    await show_menu(update, context)


# ------------------------------------------------------------------ nudging
async def daily_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Evening nudge for anyone who has not practised today.

    Uses the live streak, so nobody is told a streak is "on the line" after it has
    already lapsed, and backs off (REMINDER_DAYS) so a lapsed user is not messaged
    every evening forever. Snoozed users are skipped until the snooze runs out.
    """
    for uid in STORE.all_user_ids():
        s = _settings(uid)
        if not s.get("dm") or not s.get("reminders", True) or _snoozed_until(s):
            continue
        row = STORE.get_user(uid)
        idle = days_idle(row)
        if idle not in REMINDER_DAYS:
            continue
        text, kb = ui.render_reminder(live_streak(row), row["streak_days"], idle,
                                      practised_before=row["last_active"] is not None)
        try:
            await context.bot.send_message(uid, text, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception as e:  # blocked the bot, deleted account, etc.
            log.info("reminder to %s failed: %s", uid, e)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.exception("handler error", exc_info=context.error)
