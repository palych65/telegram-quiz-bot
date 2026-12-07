"""Group quizzes: the bot posts questions in a group chat and members race to answer.

One round per chat at a time. Each question stays open for GROUP_SECONDS (or until
everyone already playing has answered), then the message is edited to reveal the
answer, the explanation and who got it right, and the next question follows.

Every answer is also recorded against the player's own profile, exactly like a solo
answer: XP, streak, per-section accuracy and the personal mistake bank.

Rounds live in memory only. If the bot restarts mid-round, the round is gone and a tap
on one of its old buttons just says so.
"""
from __future__ import annotations

import logging
import random
import secrets
import time
from dataclasses import dataclass, field

from telegram import Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.ext import ContextTypes

from . import handlers, ui
from .config import (GROUP_IDLE_STOP, GROUP_MAX_QUESTIONS, GROUP_PAUSE_SECONDS, GROUP_POINTS,
                     GROUP_QUESTIONS, GROUP_SECONDS, GROUP_SPEED_BONUS, XP_CORRECT,
                     XP_GROUP_WIN, XP_WRONG)
from .gamification import ACHIEVEMENTS, check_achievements

log = logging.getLogger(__name__)


@dataclass
class Round:
    id: str
    chat_id: int
    starter_id: int
    question_ids: list[str]
    section: str | None                       # section id, or None for all
    seconds: int = GROUP_SECONDS
    idx: int = 0                              # current question
    message_id: int | None = None             # the current question's message
    opened_at: float = 0.0
    open: bool = False                        # current question accepting answers
    finished: bool = False
    idle: int = 0                             # unanswered questions in a row
    started_at: float = field(default_factory=time.monotonic)
    answers: dict[int, tuple[int, float]] = field(default_factory=dict)  # uid -> (option, secs)
    names: dict[int, str] = field(default_factory=dict)
    points: dict[int, int] = field(default_factory=dict)
    correct: dict[int, int] = field(default_factory=dict)
    answered: dict[int, int] = field(default_factory=dict)
    speed: dict[int, float] = field(default_factory=dict)    # total seconds taken; breaks ties
    job: object | None = None                 # the pending close / next-question job

    @property
    def total(self) -> int:
        return len(self.question_ids)

    @property
    def players(self) -> set[int]:
        return set(self.answered)


ROUNDS: dict[int, Round] = {}                 # chat id -> the round running there


# ------------------------------------------------------------------ helpers
def _bank():
    return handlers.BANK


def _store():
    return handlers.STORE


def _register(user) -> str:
    _store().ensure_user(user.id, user.username, user.first_name)
    return ui.player_name(user.first_name, user.username, user.id)


def _eligible(section: str | None) -> list[str]:
    """Group rounds use one-answer questions only: a shared message cannot hold a
    pick-two selection per player."""
    bank = _bank()
    pool = bank.by_section.get(section, []) if section else bank.questions.values()
    return [q.id for q in pool if len(q.answer) == 1]


def _section_label(q) -> str:
    sec = _bank().sections.get(q.section)
    return f"{sec.icon} {sec.name}" if sec else q.section


def _parse_args(args: list[str]) -> tuple[int, str | None, str | None]:
    """'/quiz 15 science' -> (15, 'science', None); an unknown section -> error text."""
    n, section, words = GROUP_QUESTIONS, None, []
    for a in args:
        if a.isdigit():
            n = max(1, min(GROUP_MAX_QUESTIONS, int(a)))
        else:
            words.append(a)
    if words:
        want = " ".join(words).lower()
        secs = _bank().sections.values()
        match = ([s for s in secs if s.id.lower() == want]
                 or [s for s in secs if s.name.lower() == want]
                 or [s for s in secs if s.name.lower().startswith(want) or s.id.startswith(want)])
        if not match:
            names = ", ".join(s.id for s in secs if _bank().by_section.get(s.id))
            return n, None, f"I don't know the section “{' '.join(words)}”. Try one of: {names}"
        section = match[0].id
    return n, section, None


async def _send(context, chat_id: int, text: str, kb=None):
    return await context.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML,
                                          reply_markup=kb, disable_web_page_preview=True)


def _cancel_job(rnd: Round) -> None:
    if rnd.job is not None:
        try:
            rnd.job.schedule_removal()
        except Exception:      # already ran or removed
            pass
        rnd.job = None


def _schedule(context, rnd: Round, delay: float, callback) -> None:
    _cancel_job(rnd)
    rnd.job = context.job_queue.run_once(callback, delay, chat_id=rnd.chat_id, data=rnd.id,
                                         name=f"group-{rnd.chat_id}")


def _round_for_job(context) -> Round | None:
    rnd = ROUNDS.get(context.job.chat_id)
    return rnd if rnd and rnd.id == context.job.data and not rnd.finished else None


# ------------------------------------------------------------------ flow
async def start_round(context, chat_id: int, user, n: int, section: str | None,
                      reply) -> None:
    """reply(text, kb=None) answers whoever asked (a command or a button)."""
    if context.job_queue is None:
        await reply("Group quizzes need the job queue: install requirements.txt in full.")
        return
    current = ROUNDS.get(chat_id)
    if current and not current.finished:
        await reply("A quiz is already running here. Send /stop to end it.")
        return
    pool = _eligible(section)
    if not pool:
        await reply("There are no questions to play here yet.")
        return
    ids = random.sample(pool, min(n, len(pool)))
    starter = _register(user)
    rnd = Round(id=secrets.token_hex(3), chat_id=chat_id, starter_id=user.id,
                question_ids=ids, section=section)
    ROUNDS[chat_id] = rnd
    label = _bank().section_name(section) if section else None
    await reply(ui.group_intro(len(ids), rnd.seconds, label, starter))
    _schedule(context, rnd, GROUP_PAUSE_SECONDS, _job_ask)


async def _job_ask(context: ContextTypes.DEFAULT_TYPE) -> None:
    rnd = _round_for_job(context)
    if rnd:
        await ask(context, rnd)


async def ask(context, rnd: Round) -> None:
    q = _bank().get(rnd.question_ids[rnd.idx])
    text, kb = ui.group_question(q, rnd.idx + 1, rnd.total, _section_label(q), rnd.seconds,
                                 rnd.id, rnd.idx)
    try:
        msg = await _send(context, rnd.chat_id, text, kb)
    except Exception as e:                    # removed from the chat, muted...
        log.info("group %s: cannot post, ending round: %s", rnd.chat_id, e)
        rnd.finished = True
        ROUNDS.pop(rnd.chat_id, None)
        return
    rnd.message_id, rnd.answers, rnd.open = msg.message_id, {}, True
    rnd.opened_at = time.monotonic()
    _schedule(context, rnd, rnd.seconds, _job_close)


async def _job_close(context: ContextTypes.DEFAULT_TYPE) -> None:
    rnd = _round_for_job(context)
    if rnd:
        await close(context, rnd)


def _score(rnd: Round, q) -> list[tuple[str, int, bool, int]]:
    """Grade the current question for everyone who answered; record it on their profile."""
    store = _store()
    results = []
    for uid, (opt, secs) in sorted(rnd.answers.items(), key=lambda kv: kv[1][1]):
        ok = opt in q.answer
        pts = (GROUP_POINTS + round(GROUP_SPEED_BONUS * max(0.0, 1 - secs / rnd.seconds))
               if ok else 0)
        rnd.points[uid] = rnd.points.get(uid, 0) + pts
        rnd.correct[uid] = rnd.correct.get(uid, 0) + int(ok)
        rnd.answered[uid] = rnd.answered.get(uid, 0) + 1
        rnd.speed[uid] = rnd.speed.get(uid, 0.0) + secs
        store.record_answer(uid, None, q.id, q.section, q.topic, ok)
        store.touch_streak(uid)
        store.add_xp(uid, XP_CORRECT if ok else XP_WRONG)
        results.append((rnd.names[uid], opt, ok, pts))
    results.sort(key=lambda r: -r[3])
    return results


async def close(context, rnd: Round, *, then_continue: bool = True) -> None:
    """Close the open question: reveal it, score it, then move on."""
    if not rnd.open:
        return
    rnd.open = False
    _cancel_job(rnd)
    q = _bank().get(rnd.question_ids[rnd.idx])
    results = _score(rnd, q)
    rnd.idle = 0 if results else rnd.idle + 1
    try:
        await context.bot.edit_message_text(
            ui.group_reveal(q, rnd.idx + 1, rnd.total, _section_label(q), results),
            chat_id=rnd.chat_id, message_id=rnd.message_id, parse_mode=ParseMode.HTML,
            disable_web_page_preview=True)
    except Exception as e:
        log.info("group %s: reveal failed: %s", rnd.chat_id, e)
    rnd.idx += 1
    if not then_continue:
        return
    if rnd.idle >= GROUP_IDLE_STOP:
        await finish(context, rnd, "idle")
    elif rnd.idx >= rnd.total:
        await finish(context, rnd, "done")
    else:
        _schedule(context, rnd, GROUP_PAUSE_SECONDS, _job_ask)


async def finish(context, rnd: Round, reason: str) -> None:
    if rnd.finished:
        return
    rnd.finished = True
    _cancel_job(rnd)
    ROUNDS.pop(rnd.chat_id, None)
    store = _store()
    standings = sorted(rnd.answered, key=lambda u: (-rnd.points.get(u, 0),
                                                    -rnd.correct.get(u, 0), rnd.speed[u]))
    # A win needs a rival and at least one point.
    winner = (standings[0] if len(standings) >= 2 and rnd.points.get(standings[0], 0) > 0
              else None)
    duration = int(time.monotonic() - rnd.started_at)
    unlocked: list[str] = []
    for uid in standings:
        won = uid == winner
        correct, answered = rnd.correct.get(uid, 0), rnd.answered[uid]
        aid = store.finish_attempt(uid, "group", str(rnd.chat_id), correct, answered, won,
                                   duration)
        store.link_answers(uid, aid, answered)
        store.add_group_result(rnd.chat_id, uid, rnd.points.get(uid, 0), correct, answered, won)
        if won:
            store.add_xp(uid, XP_GROUP_WIN)
        codes = ["group_play"]
        if won:
            codes.append("group_win")
            if store.group_wins(uid) >= 10:
                codes.append("group_win_10")
        new = [ACHIEVEMENTS[c] for c in codes if store.award(uid, c)]
        new += check_achievements(store, uid, mode="group", ref=str(rnd.chat_id),
                                  correct=correct, total=answered, passed=won,
                                  duration_s=duration, had_failed_before=False,
                                  mistakes_before=0, n_tests=len(_bank().tests))
        unlocked += [f"{ui.esc(rnd.names[uid])} unlocked <b>{ui.esc(a.title)}</b>" for a in new]
    rows = [(rnd.names[u], rnd.points.get(u, 0), rnd.correct.get(u, 0), rnd.answered[u])
            for u in standings]
    again = f"gq:new:{rnd.total}:{rnd.section or ''}"
    text, kb = ui.group_results(rows, rnd.idx, reason, rnd.names[winner] if winner else None,
                                unlocked, again, context.bot.username)
    try:
        await _send(context, rnd.chat_id, text, kb)
    except Exception as e:
        log.info("group %s: results failed: %s", rnd.chat_id, e)


# ------------------------------------------------------------------ handlers
async def cmd_quiz(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    n, section, error = _parse_args(context.args or [])
    msg = update.effective_message
    if error:
        await msg.reply_text(error)
        return

    async def reply(text, kb=None):
        await msg.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb,
                             disable_web_page_preview=True)

    await start_round(context, update.effective_chat.id, update.effective_user, n, section, reply)


async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id, user = update.effective_chat.id, update.effective_user
    rnd = ROUNDS.get(chat_id)
    if not rnd or rnd.finished:
        await update.effective_message.reply_text("No quiz is running. Send /quiz to start one.")
        return
    if user.id != rnd.starter_id and not await _is_admin(context, chat_id, user.id):
        await update.effective_message.reply_text(
            f"Only {rnd.names.get(rnd.starter_id) or 'whoever started the quiz'} "
            "or a group admin can stop it.")
        return
    await close(context, rnd, then_continue=False)
    await finish(context, rnd, "stopped")


async def _is_admin(context, chat_id: int, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
    except Exception:
        return False
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text, kb = ui.group_leaderboard(_store().group_leaderboard(update.effective_chat.id))
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        ui.group_help(_bank().test_size, context.bot.username), parse_mode=ParseMode.HTML,
        disable_web_page_preview=True)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """ga:<round>:<question>:<option> answers; gq:new:<n>:<section> and gq:top buttons."""
    query = update.callback_query
    user, chat_id = update.effective_user, update.effective_chat.id
    parts = (query.data or "").split(":")

    if parts[0] == "gq":
        if parts[1] == "top":
            await query.answer()
            text, kb = ui.group_leaderboard(_store().group_leaderboard(chat_id))
            await _send(context, chat_id, text, kb)
            return
        if parts[1] == "new":
            await query.answer()
            n = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else GROUP_QUESTIONS
            section = parts[3] if len(parts) > 3 and parts[3] in _bank().sections else None

            async def reply(text, kb=None):
                await _send(context, chat_id, text, kb)

            await start_round(context, chat_id, user, n, section, reply)
            return

    if parts[0] != "ga" or len(parts) != 4:
        await query.answer()
        return
    rid, idx, opt = parts[1], int(parts[2]), int(parts[3])
    rnd = ROUNDS.get(chat_id)
    if not rnd or rnd.id != rid or rnd.idx != idx or not rnd.open:
        await query.answer("This question has closed.")
        return
    q = _bank().get(rnd.question_ids[rnd.idx])
    if not 0 <= opt < len(q.options):
        await query.answer()
        return
    if user.id in rnd.answers:
        await query.answer(f"You already answered {ui.option_label(q, rnd.answers[user.id][0])}.")
        return
    rnd.names[user.id] = _register(user)
    rnd.answers[user.id] = (opt, time.monotonic() - rnd.opened_at)
    await query.answer(f"🔒 {ui.option_label(q, opt)} locked in")
    # Everyone who has played so far has answered: no need to wait out the clock.
    if rnd.idx > 0 and rnd.players and rnd.players <= set(rnd.answers):
        await close(context, rnd)
