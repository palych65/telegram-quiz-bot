"""Entry point: python -m bot.main (needs BOT_TOKEN in the environment)."""
from __future__ import annotations

import datetime as dt
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from telegram import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats
from telegram.ext import (Application, ApplicationBuilder, CallbackQueryHandler,
                          CommandHandler, PicklePersistence, filters)

from . import group, handlers
from .config import BOT_TOKEN, PERSISTENCE_PATH, REMINDER_HOUR, ROOT, TZ
from .content import Bank
from .db import Store

def _setup_logging() -> None:
    """Console plus a rotating file, so a long-running bot cannot fill the disk."""
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)

    log_dir = ROOT / "logs"
    try:
        log_dir.mkdir(exist_ok=True)
        rotating = RotatingFileHandler(log_dir / "bot.log", maxBytes=5_000_000,
                                       backupCount=3, encoding="utf-8")
        rotating.setFormatter(fmt)
        root.addHandler(rotating)
    except OSError as e:
        root.warning("file logging disabled: %s", e)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext.Application").setLevel(logging.INFO)


_setup_logging()
log = logging.getLogger("quizbot")

def commands(n_tests: int) -> list[BotCommand]:
    return [
        BotCommand("start", "Main menu"),
        BotCommand("test", f"Practice test 1–{n_tests} (e.g. /test 7)"),
        BotCommand("quick", "10 random questions"),
        BotCommand("cards", "Fact cards by topic"),
        BotCommand("daily", "Today's challenge"),
        BotCommand("mistakes", "Drill your mistake bank"),
        BotCommand("progress", "Your stats"),
        BotCommand("leaderboard", "Top learners"),
        BotCommand("achievements", "Your badges"),
        BotCommand("settings", "Timer, reminders, snooze"),
        BotCommand("quiz", "Play with a group"),
        BotCommand("help", "How this bot works"),
    ]


GROUP_COMMANDS = [
    BotCommand("quiz", "Start a group quiz (e.g. /quiz 15 science)"),
    BotCommand("stop", "End the running quiz"),
    BotCommand("top", "This chat's leaderboard"),
    BotCommand("help", "How group quizzes work"),
]


async def _post_init(app: Application) -> None:
    await app.bot.set_my_commands(commands(len(handlers.BANK.tests)),
                                  scope=BotCommandScopeAllPrivateChats())
    await app.bot.set_my_commands(GROUP_COMMANDS, scope=BotCommandScopeAllGroupChats())
    me = await app.bot.get_me()
    log.info("running as @%s", me.username)


def build() -> Application:
    token = BOT_TOKEN or os.getenv("BOT_TOKEN", "")
    if not token:
        sys.exit("BOT_TOKEN is not set. Get one from @BotFather, then:\n"
                 "  export BOT_TOKEN='123456:ABC...'")

    bank = Bank()
    store = Store()
    handlers.init(bank, store)
    s = bank.stats()
    log.info("question bank: %d questions across %d topics; %d tests built; %d fact cards",
             s["total"], s["topics"], len(bank.tests), len(bank.topics))

    app = (ApplicationBuilder()
           .token(token)
           .persistence(PicklePersistence(filepath=PERSISTENCE_PATH))
           .post_init(_post_init)
           .build())

    # Solo practice lives in private chats...
    private = filters.ChatType.PRIVATE
    for name, fn in (("start", handlers.cmd_start), ("help", handlers.cmd_help),
                     ("test", handlers.cmd_test), ("tests", handlers.cmd_test),
                     ("quick", handlers.cmd_quick), ("cards", handlers.cmd_cards),
                     ("daily", handlers.cmd_daily), ("mistakes", handlers.cmd_mistakes),
                     ("progress", handlers.cmd_progress),
                     ("leaderboard", handlers.cmd_leaderboard),
                     ("achievements", handlers.cmd_achievements),
                     ("settings", handlers.cmd_settings), ("bankstats", handlers.cmd_stats),
                     ("quiz", handlers.cmd_group_invite)):
        app.add_handler(CommandHandler(name, fn, filters=private))
    # ...group quizzes in group chats.
    groups = filters.ChatType.GROUPS
    app.add_handler(CommandHandler("quiz", group.cmd_quiz, filters=groups))
    app.add_handler(CommandHandler("stop", group.cmd_stop, filters=groups))
    app.add_handler(CommandHandler(["top", "leaderboard"], group.cmd_top, filters=groups))
    app.add_handler(CommandHandler(["start", "help"], group.cmd_help, filters=groups))
    app.add_handler(CallbackQueryHandler(group.on_callback, pattern=r"^g[aq]:"))
    app.add_handler(CallbackQueryHandler(handlers.on_callback))
    app.add_error_handler(handlers.on_error)

    if app.job_queue:
        app.job_queue.run_daily(handlers.daily_reminder,
                                time=dt.time(hour=REMINDER_HOUR, minute=0, tzinfo=TZ),
                                name="daily_reminder",
                                # APScheduler skips a job it reaches late, and its
                                # default grace is 1s - the nudge was being dropped
                                # for arriving ~3s late (laptop asleep at reminder time,
                                # busy event loop). An hour late still beats silence;
                                # coalesce keeps a long sleep from firing a backlog.
                                job_kwargs={"misfire_grace_time": 3600,
                                            "coalesce": True})
    return app


def main() -> None:
    build().run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
