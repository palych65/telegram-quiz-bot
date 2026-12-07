"""Message and keyboard rendering. No business logic lives here."""
from __future__ import annotations

import datetime as dt
import html

from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K

from .config import (GROUP_POINTS, GROUP_SPEED_BONUS, PASS_MARK, QUESTIONS_PER_TEST, QUIZ_NAME,
                     QUIZ_TAGLINE, SECTION_RUN_SIZE, SNOOZE_OPTIONS, TIME_LIMIT_MIN,
                     TOPIC_RUN_SIZE, XP_GROUP_WIN, Section)
from .content import Category, Question, Topic
from .gamification import ACHIEVEMENTS, level_for, progress_bar
from .quiz import Session

LETTERS = "ABCDEFGH"
NUMBER_WORD = {2: "TWO", 3: "THREE", 4: "FOUR", 5: "FIVE", 6: "SIX"}
TESTS_PER_PAGE = 20


def esc(s: str) -> str:
    return html.escape(str(s), quote=False)


def fmt_time(seconds: int) -> str:
    m, s = divmod(max(0, seconds), 60)
    return f"{m}:{s:02d}"


def fmt_day(d: dt.date) -> str:
    return f"{d:%a} {d.day} {d:%b}"            # Sun 19 Oct


def snooze_label(days: int) -> str:
    return {1: "1 day", 7: "1 week"}.get(days, f"{days} days")


# --------------------------------------------------------------------- menus
def _format_line(test_size: int) -> str:
    return (f"{test_size} questions · {TIME_LIMIT_MIN} minutes · {int(PASS_MARK * 100)}% to pass "
            f"({_need(test_size)}/{test_size})")


def _need(test_size: int) -> int:
    from math import ceil
    return ceil(test_size * PASS_MARK)


def main_menu(name: str, xp: int, streak: int, mistakes: int, tests_passed: int,
              daily_done: bool, n_tests: int, test_size: int = QUESTIONS_PER_TEST,
              has_cards: bool = False, group_button: bool = True) -> tuple[str, K]:
    title, into, to_next = level_for(xp)
    nxt = f"  ·  {to_next:,} XP to next rank" if to_next else "  ·  max rank"
    streak_line = f"🔥 {streak}-day streak" if streak else "🔥 No streak yet — start one today"
    text = (
        f"👋 <b>Welcome, {esc(name)}</b>\n"
        f"<b>{esc(QUIZ_NAME)}</b> — {esc(QUIZ_TAGLINE)}\n\n"
        f"{title}  ·  <b>{xp:,} XP</b>{nxt}\n"
        f"{streak_line}\n"
        f"✅ Tests passed: <b>{tests_passed}/{n_tests}</b>\n"
        f"{'🔁 Mistakes to review: <b>%d</b>' % mistakes if mistakes else '🔁 Mistake bank is empty'}\n\n"
        f"<i>Practice tests: {_format_line(test_size)}.</i>"
    )
    rows = [[B(f"📝 Practice Tests 1–{n_tests}", callback_data="tests:0")]]
    if has_cards:
        rows.append([B("📇 Fact cards by topic", callback_data="cards")])
    kb = K(rows + [
        [B("⚡ Quick Test (10)", callback_data="quick"),
         B("📚 By Section", callback_data="sec")],
        [B(("✅ Daily Challenge done" if daily_done else "🎯 Daily Challenge"),
           callback_data="daily"),
         B(f"🔁 Mistakes ({mistakes})", callback_data="mist")],
        [B("📊 My Progress", callback_data="prog"),
         B("🏅 Achievements", callback_data="ach")],
        [B("🏆 Leaderboard", callback_data="lead"),
         B("⚙️ Settings", callback_data="set")],
    ] + ([[B("👥 Quiz with a group", callback_data="grp"),
           B("❓ How it works", callback_data="help")]] if group_button
         else [[B("❓ How it works", callback_data="help")]]))
    return text, kb


def tests_grid(page: int, best: dict, timed: bool, n_tests: int,
               test_size: int = QUESTIONS_PER_TEST) -> tuple[str, K]:
    pages = -(-n_tests // TESTS_PER_PAGE)
    page = max(0, min(page, pages - 1))
    start = page * TESTS_PER_PAGE + 1
    end = min(n_tests, start + TESTS_PER_PAGE - 1)
    rows, row = [], []
    for n in range(start, end + 1):
        info = best.get(str(n))
        if info is None:
            label = f"{n}"
        elif info["passed"]:
            label = f"✅{n}"
        else:
            label = f"❌{n}"
        row.append(B(label, callback_data=f"t:{n}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    if pages > 1:
        nav = []
        for p in range(pages):
            a, b = p * TESTS_PER_PAGE + 1, min(n_tests, (p + 1) * TESTS_PER_PAGE)
            label = f"{a}–{b}" if a != b else f"{a}"
            nav.append(B(f"· {label} ·" if p == page else label, callback_data=f"tests:{p}"))
        # Telegram caps a keyboard row at 8 buttons, and range labels are wide: 4 a row.
        rows.extend(nav[i:i + 4] for i in range(0, len(nav), 4))
    rows.append([B(f"⏱ Timer: {'ON' if timed else 'OFF'}", callback_data="settgl:timed"),
                 B("🎲 Random test", callback_data="t:rand")])
    rows.append([B("🏠 Menu", callback_data="menu")])

    done = len(best)
    passed = sum(1 for v in best.values() if v["passed"])
    text = (
        f"📝 <b>Practice Tests {start}–{end}</b>\n\n"
        f"Each test is {test_size} questions drawn from every section of the bank. "
        f"Pass mark {_need(test_size)}/{test_size}. Together the {n_tests} tests cover "
        f"every question.\n\n"
        f"Attempted <b>{done}/{n_tests}</b>  ·  Passed <b>{passed}/{n_tests}</b>\n"
        f"{progress_bar(passed, n_tests, 20)}\n\n"
        f"✅ passed   ❌ attempted, not passed yet"
    )
    return text, kb_or(rows)


def sections_menu(sections: list[Section], acc: dict[str, tuple[int, int]],
                  counts: dict[str, int]) -> tuple[str, K]:
    lines = ["📚 <b>Practise by section</b>\n",
             f"Target the material you are weakest on. {SECTION_RUN_SIZE} questions per run.\n"]
    rows = []
    for s in sections:
        if not counts.get(s.id):
            continue
        n, correct = acc.get(s.id, (0, 0))
        pct = f"{round(100 * correct / n)}%" if n else "—"
        n_q = counts[s.id]
        lines.append(f"{s.icon} <b>{esc(s.name)}</b>  ·  {n_q} question{'s' if n_q != 1 else ''}"
                     f"  ·  your accuracy: {pct}")
        rows.append([B(f"{s.icon} {trim(s.name, 40)}", callback_data=f"sec:{s.id}")])
    rows.append([B("🏠 Menu", callback_data="menu")])
    return "\n".join(lines), kb_or(rows)


def kb_or(rows) -> K:
    return K(rows)


# --------------------------------------------------------------- fact cards
# mastery: topic id -> (right, answered, total), where "right" counts questions whose
# most recent answer was correct and "answered" those tried at least once.
Mastery = dict[str, tuple[int, int, int]]


def _known(m: tuple[int, int, int]) -> str:
    right, answered, total = m
    return f"{right}/{total}" + (" ✅" if total and right == total else "")


def cards_home(categories: list[Category], mastery: Mastery, weak: list[Topic]) -> tuple[str, K]:
    lines = [
        "📇 <b>Fact cards</b>\n",
        "Each card gathers related facts in one place and comes with practice questions "
        "on just that topic.\n",
        "<i>Numbers show how many of a topic's questions you last answered right.</i>",
    ]
    rows = []
    if weak:
        lines.append("\n🎯 <b>Your weakest topics</b>")
        for t in weak:
            right, answered, _ = mastery[t.id]
            lines.append(f"{t.icon} {esc(t.title)} — {right}/{answered} right")
            rows.append([B(f"{t.icon} {trim(t.title, 40)}", callback_data=f"card:{t.id}:0")])
    for c in categories:
        rows.append([B(f"{c.icon} {c.title} · {len(c.topic_ids)} cards", callback_data=f"cat:{c.id}")])
    rows.append([B("🏠 Menu", callback_data="menu")])
    return "\n".join(lines), K(rows)


def category_menu(cat: Category, topics: list[Topic], mastery: Mastery) -> tuple[str, K]:
    lines = [f"{cat.icon} <b>{esc(cat.title)}</b>\n"]
    rows = []
    for t in topics:
        lines.append(f"{t.icon} {esc(t.title)}  ·  <b>{_known(mastery[t.id])}</b>")
        rows.append([B(f"{t.icon} {trim(t.title, 44)}", callback_data=f"card:{t.id}:0")])
    rows.append([B("⬅️ All cards", callback_data="cards"), B("🏠 Menu", callback_data="menu")])
    return "\n".join(lines), K(rows)


def render_card(topic: Topic, page: int, mastery: tuple[int, int, int], cat: Category,
                from_quiz: bool) -> tuple[str, K]:
    """One page of a fact card. from_quiz: opened from a question's feedback, so the way
    out leads back to that question instead of into another practice run."""
    n = len(topic.pages)
    page = max(0, min(page, n - 1))
    right, answered, total = mastery
    head = f"{topic.icon} <b>{esc(topic.title)}</b>" + (f"  ·  {page + 1}/{n}" if n > 1 else "")
    foot = (f"<i>📝 {total} questions on this card · you know {right}"
            + (f" · {total - answered} not tried yet" if total - answered else "") + "</i>")
    text = f"{head}\n\n{topic.pages[page]}\n\n{foot}"

    suffix = ":q" if from_quiz else ""
    rows = []
    if n > 1:
        nav = []
        if page > 0:
            nav.append(B("◀️", callback_data=f"card:{topic.id}:{page - 1}{suffix}"))
        nav.append(B(f"{page + 1}/{n}", callback_data=f"card:{topic.id}:{page}{suffix}"))
        if page + 1 < n:
            nav.append(B("▶️", callback_data=f"card:{topic.id}:{page + 1}{suffix}"))
        rows.append(nav)
    if from_quiz:
        rows.append([B("↩️ Back to the question", callback_data="fb")])
    else:
        if total:
            rows.append([B(f"🎯 Practise {min(total, TOPIC_RUN_SIZE)} questions on this",
                           callback_data=f"tq:{topic.id}")])
        rows.append([B(f"⬅️ {trim(cat.title, 30)}", callback_data=f"cat:{cat.id}"),
                     B("🏠 Menu", callback_data="menu")])
    return text, K(rows)


# ----------------------------------------------------------------- question
def render_question(s: Session, q: Question, threshold: float) -> tuple[str, K]:
    head = f"{s.title()}  ·  <b>Q{s.number}/{s.total}</b>"
    bar = progress_bar(s.idx, s.total, 14)
    rem = s.remaining()
    timer = f"\n⏳ <b>{fmt_time(rem)}</b> remaining" if rem is not None else ""

    if q.multi:
        hint = f"\n<i>Select {NUMBER_WORD.get(q.n_required, q.n_required)} answers, " \
               f"then press Submit.</i>"
    elif q.type == "truefalse":
        hint = f"\n<i>{esc(q.options[0])} or {esc(q.options[1])}?</i>"
    elif q.type == "pair":
        hint = "\n<i>Which of these two statements is correct?</i>"
    else:
        hint = ""

    body = [f"{head}\n{bar}{timer}\n", f"<b>{esc(q.question)}</b>{hint}\n"]
    for i, opt in enumerate(q.options):
        mark = "🔘" if (q.multi and i in s.selected) else "▫️"
        body.append(f"{mark} <b>{LETTERS[i]}</b>  {esc(opt)}")

    rows = []
    if q.multi:
        for i in range(0, len(q.options), 4):
            rows.append([B(("✅ " if j in s.selected else "") + LETTERS[j],
                           callback_data=f"tog:{j}")
                         for j in range(i, min(i + 4, len(q.options)))])
        n = q.n_required
        rows.append([B(f"Submit ({len(s.selected)}/{n})" if len(s.selected) < n
                       else "✔️ Submit answer", callback_data="sub")])
    elif q.type == "truefalse":
        rows.append([B(f"{opt}", callback_data=f"a:{i}") for i, opt in enumerate(q.options)])
    elif len(q.options) == 2:
        rows.extend([[B(f"{LETTERS[i]}  {trim(opt, 45)}", callback_data=f"a:{i}")]
                     for i, opt in enumerate(q.options)])
    elif len(q.options) <= 4:
        rows.append([B(LETTERS[i], callback_data=f"a:{i}") for i in range(len(q.options))])
    else:
        for i in range(0, len(q.options), 4):
            rows.append([B(LETTERS[j], callback_data=f"a:{j}")
                         for j in range(i, min(i + 4, len(q.options)))])
    rows.append([B("🚪 Quit test", callback_data="quit")])
    return "\n".join(body), K(rows)


def trim(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def render_feedback(s: Session, q: Question, chosen: list[int], ok: bool,
                    card: Topic | None = None) -> tuple[str, K]:
    head = f"{s.title()}  ·  <b>Q{s.number}/{s.total}</b>"
    body = [f"{head}\n", f"<b>{esc(q.question)}</b>\n"]
    for i, opt in enumerate(q.options):
        if i in q.answer and i in chosen:
            mark = "✅"
        elif i in q.answer:
            mark = "✔️"
        elif i in chosen:
            mark = "❌"
        else:
            mark = "▫️"
        body.append(f"{mark} <b>{LETTERS[i]}</b>  {esc(opt)}")
    verdict = "✅ <b>Correct!</b>" if ok else (
        f"❌ <b>Not quite.</b> The answer is <b>{esc(q.answer_text())}</b>.")
    body.append(f"\n{verdict}")
    if q.explanation:
        body.append(f"💡 <i>{esc(q.explanation)}</i>")
    body.append(f"\n📊 Score so far: <b>{s.correct}/{s.number}</b>  ·  {esc(q.topic)}")

    last = s.number == s.total
    rows = [[B("🏁 See results" if last else "Next question ▶️", callback_data="nx")]]
    if card:
        rows.append([B(f"📇 Card: {trim(card.title, 34)}", callback_data=f"card:{card.id}:0:q")])
    if not last:
        rows.append([B("🚪 Quit test", callback_data="quit")])
    return "\n".join(body), K(rows)


# ------------------------------------------------------------------ results
def render_result(s: Session, threshold: float, xp_gain: int, xp_lines: list[str],
                  xp_total: int, streak: int, new_achievements: list, next_test: int | None,
                  timed_out: bool) -> tuple[str, K]:
    pct = round(100 * s.correct / s.total) if s.total else 0
    need = s.pass_mark(threshold)
    passed = s.correct >= need
    title, _, to_next = level_for(xp_total)

    banner = "🎉 <b>PASSED</b>" if passed else "📕 <b>NOT PASSED</b>"
    if timed_out:
        banner = "⏰ <b>TIME UP</b> — " + ("passed anyway 🎉" if passed else "not passed")

    lines = [
        f"🏁 <b>{s.title()} — Results</b>\n",
        f"Score: <b>{s.correct}/{s.total}</b>  ({pct}%)",
        f"{progress_bar(s.correct, s.total, 16)}",
        f"Pass mark: {need}/{s.total}",
        f"\n{banner}\n",
        f"⏱ Time taken: <b>{fmt_time(s.elapsed())}</b>",
        f"✨ <b>+{xp_gain} XP</b>  →  {xp_total:,} XP total",
    ]
    if xp_lines:
        lines.append("<blockquote expandable>" + "\n".join(esc(l) for l in xp_lines) + "</blockquote>")
    lines.append(f"{title}" + (f"  ·  {to_next:,} XP to next rank" if to_next else ""))
    if streak:
        lines.append(f"🔥 {streak}-day streak")
    if new_achievements:
        lines.append("\n🏅 <b>New achievement" + ("s" if len(new_achievements) > 1 else "") + "!</b>")
        for a in new_achievements:
            lines.append(f"{a.icon} <b>{esc(a.title)}</b> — {esc(a.desc)}")
    if not passed:
        short = need - s.correct
        lines.append(f"\n<i>{short} more correct answer{'s' if short != 1 else ''} and you would have passed. "
                     f"Review your mistakes, then try again.</i>")

    rows = []
    if s.wrong_ids:
        rows.append([B(f"🔍 Review my {len(s.wrong_ids)} mistake"
                       f"{'s' if len(s.wrong_ids) != 1 else ''}", callback_data="rev:0")])
    again = []
    if s.mode == "test":
        again.append(B("↩️ Retry this test", callback_data=f"t:{s.ref}"))
        if next_test:
            again.append(B(f"Test {next_test} ▶️", callback_data=f"t:{next_test}"))
    elif s.mode == "topic":
        again.append(B("↩️ Go again", callback_data=f"tq:{s.ref}"))
        again.append(B("📇 Back to the card", callback_data=f"card:{s.ref}:0"))
    else:
        again.append(B("↩️ Go again", callback_data={"quick": "quick", "mistakes": "mist",
                                                    "daily": "daily"}.get(s.mode, "menu")
                       if s.mode != "section" else f"sec:{s.ref}"))
    rows.append(again)
    rows.append([B("📊 My Progress", callback_data="prog"), B("🏠 Menu", callback_data="menu")])
    return "\n".join(lines), K(rows)


def render_review(wrong: list[Question], i: int) -> tuple[str, K]:
    q = wrong[i]
    lines = [f"🔍 <b>Review</b>  ·  {i + 1} of {len(wrong)}",
             f"<i>{esc(q.topic)}</i>\n",
             f"<b>{esc(q.question)}</b>\n"]
    for j, opt in enumerate(q.options):
        lines.append(f"{'✅' if j in q.answer else '▫️'} <b>{LETTERS[j]}</b>  {esc(opt)}")
    if q.explanation:
        lines.append(f"\n💡 <i>{esc(q.explanation)}</i>")
    nav = []
    if i > 0:
        nav.append(B("◀️", callback_data=f"rev:{i - 1}"))
    if i + 1 < len(wrong):
        nav.append(B("▶️", callback_data=f"rev:{i + 1}"))
    rows = [nav] if nav else []
    rows.append([B("🏠 Menu", callback_data="menu")])
    return "\n".join(lines), K(rows)


# ----------------------------------------------------------------- progress
def render_progress(stats: dict, user, best: dict, sec_rows, weak, recent, rank: int,
                    mistakes: int, bank_total: int, n_tests: int, streak: int,
                    topic_titles: dict[str, str] | None = None,
                    section_names: dict[str, str] | None = None) -> tuple[str, K]:
    names = section_names or {}
    acc = (100 * stats["questions_correct"] / stats["questions_answered"]
           if stats["questions_answered"] else 0)
    title, _, to_next = level_for(user["xp"])
    lines = [
        "📊 <b>Your progress</b>\n",
        f"{title}  ·  <b>{user['xp']:,} XP</b>" + (f"  ·  {to_next:,} to next" if to_next else ""),
        f"🏆 Leaderboard rank: <b>#{rank}</b>",
        f"🔥 Streak: <b>{streak}</b> day(s)  ·  best {user['longest_streak']}\n",
        f"📝 Tests attempted: <b>{stats['tests_done']}/{n_tests}</b>",
        f"✅ Tests passed: <b>{stats['tests_passed']}/{n_tests}</b>",
        f"{progress_bar(stats['tests_passed'], n_tests, 20)}\n",
        f"❓ Questions answered: <b>{stats['questions_answered']:,}</b> of {bank_total:,} in the bank",
        f"🎯 Overall accuracy: <b>{acc:.0f}%</b>",
        f"🔁 Mistake bank: <b>{mistakes}</b>",
    ]
    if sec_rows:
        lines.append("\n<b>By section</b>")
        order = {sid: i for i, sid in enumerate(names)}
        for r in sorted(sec_rows, key=lambda r: (order.get(r["section"], len(order)), r["section"])):
            p = round(100 * r["c"] / r["n"])
            lines.append(f"{progress_bar(r['c'], r['n'], 8)} {p:>3}%  "
                         f"<b>{esc(trim(names.get(r['section'], r['section']), 28))}</b> ({r['n']}q)")
    if weak:
        lines.append("\n<b>Weakest topics</b>  <i>(last answer right)</i>")
        for r in weak:
            lines.append(f"• {esc(r['topic'])} — {r['c']}/{r['n']}  ({round(100 * r['c'] / r['n'])}%)")
    if recent:
        lines.append("\n<b>Recent attempts</b>")
        for r in recent:
            tag = {"test": f"Test {r['ref']}", "quick": "Quick", "group": "👥 Group quiz",
                   "section": "📚 " + names.get(r["ref"], str(r["ref"])),
                   "mistakes": "Mistakes", "daily": "Daily",
                   "topic": "📇 " + (topic_titles or {}).get(r["ref"], "Topic"),
                   }.get(r["mode"], r["mode"])
            lines.append(f"{'✅' if r['passed'] else '▫️'} {esc(tag)} — {r['score']}/{r['total']}"
                         f"  ({fmt_time(r['duration_s'])})")

    rows = [[B("🔁 Drill my mistakes", callback_data="mist"),
             B("📚 By section", callback_data="sec")],
            ([B("📇 Fact cards", callback_data="cards")] if topic_titles else [])
            + [B("🏅 Achievements", callback_data="ach")],
            [B("🏠 Menu", callback_data="menu")]]
    return "\n".join(lines), K(rows)


def render_achievements(earned: set[str]) -> tuple[str, K]:
    lines = [f"🏅 <b>Achievements</b>  —  {len(earned)}/{len(ACHIEVEMENTS)} unlocked",
             f"{progress_bar(len(earned), len(ACHIEVEMENTS), 18)}\n"]
    for a in ACHIEVEMENTS.values():
        if a.code in earned:
            lines.append(f"{a.icon} <b>{esc(a.title)}</b> — {esc(a.desc)}")
        else:
            lines.append(f"🔒 <s>{esc(a.title)}</s> — <i>{esc(a.desc)}</i>")
    return "\n".join(lines), K([[B("🏠 Menu", callback_data="menu")]])


def render_leaderboard(rows, me: int, my_rank: int) -> tuple[str, K]:
    lines = ["🏆 <b>Leaderboard</b>  —  top learners by XP\n"]
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    if not rows:
        lines.append("<i>Nobody has scored yet. Be the first.</i>")
    for i, r in enumerate(rows, 1):
        name = r["first_name"] or r["username"] or f"Learner {r['user_id'] % 10000}"
        you = " ← you" if r["user_id"] == me else ""
        streak = f"  🔥{r['streak_days']}" if r["streak_days"] else ""
        lines.append(f"{medals.get(i, f'{i}.')} <b>{esc(name)}</b> — {r['xp']:,} XP{streak}{you}")
    lines.append(f"\nYour rank: <b>#{my_rank}</b>")
    return "\n".join(lines), K([[B("🏠 Menu", callback_data="menu")]])


def _snooze_buttons(suffix: str = "") -> list:
    return [B(f"😴 {snooze_label(d)}", callback_data=f"snz:{d}{suffix}") for d in SNOOZE_OPTIONS]


def render_settings(timed: bool, reminders: bool, snoozed_until: dt.date | None) -> tuple[str, K]:
    if not reminders:
        state = "OFF"
    elif snoozed_until:
        state = f"paused — next one {fmt_day(snoozed_until + dt.timedelta(days=1))}"
    else:
        state = "ON"
    text = (
        "⚙️ <b>Settings</b>\n\n"
        f"⏱ <b>Test timer</b>: {'ON' if timed else 'OFF'}\n"
        f"<i>With the timer on, a practice test runs against a "
        f"{TIME_LIMIT_MIN}-minute limit.</i>\n\n"
        f"🔔 <b>Daily reminder</b>: {state}\n"
        f"<i>An evening nudge if you have not practised that day — keeps your streak alive. "
        f"Snooze it for a few days when you need a break.</i>"
    )
    rows = [
        [B(f"⏱ Timer: {'ON ✅' if timed else 'OFF'}", callback_data="settgl:timed")],
        [B(f"🔔 Reminder: {'ON ✅' if reminders else 'OFF'}", callback_data="settgl:reminders")],
    ]
    if reminders and snoozed_until:
        rows.append([B("🔔 Resume reminders now", callback_data="snz:0")])
    elif reminders:
        rows.append(_snooze_buttons())
    rows += [
        [B("🗑 Reset all my progress", callback_data="reset")],
        [B("🏠 Menu", callback_data="menu")],
    ]
    return text, K(rows)


def render_reminder(streak: int, last_streak: int, idle_days: int,
                    practised_before: bool) -> tuple[str, K]:
    """The evening nudge. streak is the live streak; last_streak the stored one, which
    still holds the length of a streak that has just lapsed."""
    if streak:
        text = (f"🔥 <b>Your {streak}-day streak ends at midnight.</b>\n"
                "One quick round today keeps it going.")
    elif idle_days == 2 and last_streak >= 2:
        text = (f"💔 <b>Your {last_streak}-day streak ended yesterday.</b>\n"
                "Start a new one tonight — ten questions is plenty.")
    elif not practised_before:
        text = ("📘 <b>Ready for your first round?</b>\n"
                "Ten questions takes about two minutes — a good way to see where you stand.")
    else:
        text = ("📘 <b>A few questions today?</b>\n"
                "A little practice every day adds up.")
    text += "\n\n<i>Need a break? Snooze these reminders below.</i>"
    kb = K([
        [B("🎯 Daily Challenge", callback_data="daily"), B("🏠 Menu", callback_data="menu")],
        _snooze_buttons(":r"),
    ])
    return text, kb


def render_snoozed(until: dt.date | None) -> tuple[str, K]:
    if until:
        text = (f"😴 <b>Reminders paused.</b> The next one comes on "
                f"{fmt_day(until + dt.timedelta(days=1))}.\n"
                f"Resume them any time in ⚙️ Settings.")
    else:
        text = "🔔 <b>Reminders are back on.</b>"
    return text, K([[B("⚙️ Settings", callback_data="set"), B("🏠 Menu", callback_data="menu")]])


def help_text(n_tests: int, test_size: int = QUESTIONS_PER_TEST, has_cards: bool = False) -> str:
    cards = ("📇 <b>Fact cards</b> — related facts gathered in one place, each with practice "
             "questions on just that topic. After an answer, the 📇 button opens its card.\n"
             if has_cards else "")
    return (
        f"❓ <b>How {esc(QUIZ_NAME)} works</b>\n\n"
        f"<b>Practice tests.</b> {_format_line(test_size)}.\n\n"
        "<b>Modes</b>\n"
        f"📝 <b>Practice Tests 1–{n_tests}</b> — fixed tests: Test 7 is always the same Test 7, "
        "so scores are comparable over time and across the group. Together they cover every "
        "question in the bank.\n"
        "⚡ <b>Quick Test</b> — 10 random questions when you have five minutes.\n"
        "📚 <b>By Section</b> — drill one section of the bank at a time.\n"
        f"{cards}"
        "🎯 <b>Daily Challenge</b> — 10 questions, the same set for everyone each day. "
        "Compare scores with your group.\n"
        "🔁 <b>Mistakes</b> — every question you got wrong goes into your mistake bank. Answer it "
        "correctly twice and it retires. This is the single fastest way to improve.\n"
        "👥 <b>Group quiz</b> — add me to a group chat and send /quiz there: I post the "
        "questions, everyone races to answer, and the chat gets its own leaderboard.\n\n"
        "<b>Compete</b>\n"
        "Every answer earns XP, in private or in a group. Keep a daily streak, unlock "
        "achievements and climb the 🏆 leaderboard against everyone using this bot.\n\n"
        "<b>Question types</b>\n"
        "• Pick one answer\n• Pick <b>two</b> answers (press Submit)\n• True or false\n"
        "• Which of two statements is correct\n\n"
        "<b>Commands</b>\n"
        "/start — main menu\n/test 7 — jump straight to a test\n/quick — 10 random questions\n"
        + ("/cards — fact cards by topic\n" if has_cards else "")
        + "/daily — today's challenge\n/mistakes — drill your mistake bank\n/progress — your stats\n"
        "/quiz — play with a group\n"
        "/leaderboard — top learners\n/achievements — badges\n"
        "/settings — timer, reminders &amp; snooze\n"
        "/help — this screen"
    )


# --------------------------------------------------------------- group play
GROUP_LIST_MAX = 15          # names listed under a reveal or in the results


def player_name(first_name: str | None, username: str | None, user_id: int) -> str:
    return first_name or (f"@{username}" if username else f"Player {user_id % 10000}")


def _answer_rows(q: Question, cb) -> list:
    """Answer buttons for a single-answer question; cb(i) gives each one's callback data."""
    if q.type == "truefalse":
        return [[B(opt, callback_data=cb(i)) for i, opt in enumerate(q.options)]]
    if len(q.options) == 2:
        return [[B(f"{LETTERS[i]}  {trim(opt, 45)}", callback_data=cb(i))]
                for i, opt in enumerate(q.options)]
    return [[B(LETTERS[j], callback_data=cb(j)) for j in range(i, min(i + 4, len(q.options)))]
            for i in range(0, len(q.options), 4)]


def option_label(q: Question, i: int) -> str:
    """How an answer is named back to a player: the letter, or True/False itself."""
    return q.options[i] if q.type == "truefalse" else LETTERS[i]


def _group_head(number: int, total: int, section: str) -> str:
    return f"👥 <b>Question {number}/{total}</b>  ·  {esc(section)}"


def group_intro(n: int, seconds: int, section: str | None, starter: str) -> str:
    scope = f"from <b>{esc(section)}</b>" if section else "from every section"
    return (f"👥 <b>Group quiz</b> — started by {esc(starter)}\n\n"
            f"{n} questions {scope}, {seconds} seconds each. Everyone in the chat can play: "
            f"tap an answer to lock it in. A correct answer scores {GROUP_POINTS}–{GROUP_POINTS + GROUP_SPEED_BONUS} points, "
            f"more the faster you are.\n\n"
            f"<i>Every answer also counts towards your own XP, streak and mistake bank.</i>\n\n"
            f"First question coming up…")


def group_question(q: Question, number: int, total: int, section: str, seconds: int,
                   round_id: str, idx: int) -> tuple[str, K]:
    hint = ("\n<i>Which of these two statements is correct?</i>" if q.type == "pair" else "")
    body = [_group_head(number, total, section) + "\n", f"<b>{esc(q.question)}</b>{hint}\n"]
    if q.type != "truefalse":
        for i, opt in enumerate(q.options):
            body.append(f"▫️ <b>{LETTERS[i]}</b>  {esc(opt)}")
    body.append(f"\n⏳ {seconds} seconds — first answer counts, faster scores more")
    return "\n".join(body), K(_answer_rows(q, lambda i: f"ga:{round_id}:{idx}:{i}"))


def group_reveal(q: Question, number: int, total: int, section: str,
                 results: list[tuple[str, int, bool, int]]) -> str:
    """results: (name, chosen option, correct, points), best first."""
    body = [_group_head(number, total, section) + "\n", f"<b>{esc(q.question)}</b>\n"]
    for i, opt in enumerate(q.options):
        body.append(f"{'✅' if i in q.answer else '▫️'} <b>{LETTERS[i]}</b>  {esc(opt)}")
    if q.explanation:
        body.append(f"\n💡 <i>{esc(q.explanation)}</i>")
    right = [r for r in results if r[2]]
    wrong = [r for r in results if not r[2]]
    if not results:
        body.append("\n<i>Nobody answered.</i>")
    else:
        body.append("")
        if right:
            shown = ", ".join(f"{esc(n)} +{p}" for n, _, _, p in right[:GROUP_LIST_MAX])
            more = f" and {len(right) - GROUP_LIST_MAX} more" if len(right) > GROUP_LIST_MAX else ""
            body.append(f"✅ {shown}{more}")
        if wrong:
            shown = ", ".join(f"{esc(n)} ({esc(option_label(q, c))})"
                              for n, c, _, _ in wrong[:GROUP_LIST_MAX])
            more = f" and {len(wrong) - GROUP_LIST_MAX} more" if len(wrong) > GROUP_LIST_MAX else ""
            body.append(f"❌ {shown}{more}")
    return "\n".join(body)


def group_results(standings: list[tuple[str, int, int, int]], asked: int, reason: str,
                  winner: str | None, unlocked: list[str], again: str,
                  bot_username: str | None) -> tuple[str, K]:
    """standings: (name, points, correct, answered), best first."""
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    head = {"done": "🏁 <b>Quiz over!</b>",
            "stopped": "🛑 <b>Quiz stopped.</b>",
            "idle": "💤 <b>Quiz paused</b> — nobody answered the last few questions."}[reason]
    lines = [f"{head}  {asked} question{'s' if asked != 1 else ''} played.\n"]
    if not standings:
        lines.append("<i>No answers this time.</i>")
    for i, (name, pts, correct, answered) in enumerate(standings[:GROUP_LIST_MAX], 1):
        lines.append(f"{medals.get(i, f'{i}.')} <b>{esc(name)}</b> — {pts:,} pts  "
                     f"({correct}/{answered} right)")
    if len(standings) > GROUP_LIST_MAX:
        lines.append(f"<i>…and {len(standings) - GROUP_LIST_MAX} more</i>")
    if winner:
        lines.append(f"\n🏆 <b>{esc(winner)} wins!</b>  +{XP_GROUP_WIN} XP")
    if unlocked:
        lines.append("\n🏅 " + "\n🏅 ".join(unlocked[:10]))
    if standings:
        review = (f'<a href="https://t.me/{bot_username}">@{esc(bot_username)}</a>'
                  if bot_username else "the bot")
        lines.append(f"\n<i>Wrong answers are waiting in each player's 🔁 mistake bank — "
                     f"open {review} privately to review them.</i>")
    kb = K([[B("▶️ Play again", callback_data=again),
             B("🏆 Chat leaderboard", callback_data="gq:top")]])
    return "\n".join(lines), kb


def group_leaderboard(rows) -> tuple[str, K]:
    lines = ["🏆 <b>This chat's leaderboard</b>  —  all group quizzes\n"]
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    if not rows:
        lines.append("<i>No group quizzes played here yet. Send /quiz to start one.</i>")
    for i, r in enumerate(rows, 1):
        name = player_name(r["first_name"], r["username"], r["user_id"])
        acc = round(100 * r["correct"] / r["answered"]) if r["answered"] else 0
        wins = f"  ·  🏆{r['wins']}" if r["wins"] else ""
        lines.append(f"{medals.get(i, f'{i}.')} <b>{esc(name)}</b> — {r['points']:,} pts  "
                     f"·  {acc}% right  ·  {r['rounds']} quiz{'zes' if r['rounds'] != 1 else ''}"
                     f"{wins}")
    return "\n".join(lines), K([[B("▶️ New quiz", callback_data="gq:new::")]])


def group_help(test_size: int, bot_username: str | None) -> str:
    solo = (f'<a href="https://t.me/{bot_username}">open @{esc(bot_username)}</a>'
            if bot_username else "message the bot directly")
    return (
        f"👥 <b>{esc(QUIZ_NAME)} — group quiz</b>\n\n"
        "Revise together: I post questions here, everyone taps an answer, and after each one "
        "I show the right answer, why it is right, and who got it. Faster correct answers "
        "score more points.\n\n"
        "<b>Commands</b>\n"
        "/quiz — start a quiz (10 questions)\n"
        "/quiz 20 — choose how many questions\n"
        "/quiz science — questions from one section\n"
        "/stop — end the quiz (whoever started it, or an admin)\n"
        "/top — this chat's leaderboard\n\n"
        f"<i>Every answer also counts towards your own XP, streak and mistake bank. For full "
        f"{test_size}-question practice tests, mistake drills and your progress, {solo}.</i>"
    )


def private_group_invite(bot_username: str | None) -> tuple[str, K]:
    text = ("👥 <b>Quiz with a group</b>\n\n"
            "Add me to a group chat (a class, study group or team), then send /quiz there. "
            "I post the questions, everyone answers, and the chat gets its own leaderboard. "
            "Answers still count towards your own XP, streak and mistake bank.")
    rows = []
    if bot_username:
        rows.append([B("➕ Add to a group", url=f"https://t.me/{bot_username}?startgroup=quiz")])
    rows.append([B("🏠 Menu", callback_data="menu")])
    return text, K(rows)
