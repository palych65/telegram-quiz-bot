#!/usr/bin/env python3
"""Validate the question bank. Run before starting the bot after any data change.

    python tools/validate.py
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.config import NUM_TESTS, SECTIONS
from bot.content import Bank


def check_topics(bank: Bank) -> list[str]:
    """Every card renders as Telegram HTML, every tagged id exists, and few questions are
    left without a card."""
    import html.parser
    import json
    import re
    from bot.config import TOPIC_MAP_FILE

    class Tags(html.parser.HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.stack, self.bad = [], []

        def handle_starttag(self, tag, attrs):
            if tag not in ("b", "i", "u"):
                self.bad.append(f"<{tag}>")
            self.stack.append(tag)

        def handle_endtag(self, tag):
            if self.stack and self.stack[-1] == tag:
                self.stack.pop()
            else:
                self.bad.append(f"</{tag}>")

    problems: list[str] = []
    for t in bank.topics.values():
        if not t.pages:
            problems.append(f"card {t.id}: no pages")
        if not t.question_ids:
            problems.append(f"card {t.id}: no questions")
        for n, page in enumerate(t.pages, 1):
            if len(page) > 3000:
                problems.append(f"card {t.id} page {n}: {len(page)} chars")
            p = Tags()
            p.feed(page)
            if p.bad or p.stack:
                problems.append(f"card {t.id} page {n}: bad markup {p.bad or p.stack}")
            if re.search(r"&(?!amp;|lt;|gt;|quot;|#\d+;)", page):
                problems.append(f"card {t.id} page {n}: unescaped &")
    mapping = json.loads(TOPIC_MAP_FILE.read_text(encoding="utf-8"))
    gone = [q for q in mapping if q not in bank.questions]
    if gone:
        problems.append(f"{len(gone)} tagged questions are no longer in the bank, e.g. {gone[:3]}")
    untagged = [q for q in bank.questions if not bank.topics_of.get(q)]
    sizes = sorted(len(t.question_ids) for t in bank.topics.values())
    print(f"\nFact cards: {len(bank.topics)} in {len(bank.categories)} categories, "
          f"{sum(len(t.pages) for t in bank.topics.values())} pages; "
          f"questions per card {sizes[0]}-{sizes[-1]}")
    print(f"Questions with no card: {len(untagged)}")
    if len(untagged) > len(bank.questions) // 20:
        problems.append(f"{len(untagged)} questions have no fact card (over 5%)")
    return problems


def main() -> int:
    try:
        bank = Bank()
    except Exception as e:
        print(f"❌ Bank failed to load: {e}")
        return 1

    problems: list[str] = []
    warnings: list[str] = []
    seen_text: dict[str, str] = {}
    no_explanation = 0
    for q in bank.questions.values():
        if len(q.options) < 2:
            problems.append(f"{q.id}: fewer than 2 options")
        if len(set(q.options)) != len(q.options):
            problems.append(f"{q.id}: duplicate option text")
        if not q.explanation.strip():
            no_explanation += 1
        if len(q.question) > 400:
            problems.append(f"{q.id}: question is very long ({len(q.question)} chars)")
        for o in q.options:
            if len(o) > 160:
                problems.append(f"{q.id}: option longer than 160 chars")
        # A shared stem is fine (every "pair" question uses the same one); a
        # shared stem AND the same options means a genuine duplicate.
        key = q.question.strip().lower() + "|" + "|".join(sorted(o.lower() for o in q.options))
        if key in seen_text:
            problems.append(f"{q.id}: duplicate of {seen_text[key]}")
        seen_text[key] = q.id
        if q.type == "truefalse" and len(q.options) != 2:
            problems.append(f"{q.id}: truefalse must have exactly 2 options")
        if q.type == "pair" and len(q.options) != 2:
            problems.append(f"{q.id}: pair must have exactly 2 statements")

    if no_explanation:
        warnings.append(f"{no_explanation} question(s) have no explanation; one sentence on "
                        "why the answer is right makes the bot far more useful")

    st = bank.stats()
    print(f"Questions: {st['total']}   Sections: {len(bank.sections)}   Topics: {st['topics']}")
    print(f"Each test: {bank.test_size} questions. Per section "
          f"(have / wanted for {NUM_TESTS} non-repeating tests):")
    for sid, sec in bank.sections.items():
        have = st["per_section"].get(sid, 0)
        quota = bank.mix.get(sid, 0)
        want = quota * NUM_TESTS
        flag = "✅" if have >= want else ("⚠️ " if have else "❌")
        print(f"  {flag} {sec.icon} {sec.name[:32]:<32} {quota:>2} per test  {have:>4} / {want}")
        if sid in SECTIONS and not have:
            warnings.append(f"section '{sid}' is declared in quiz.json but has no questions")
        if sid not in SECTIONS:
            warnings.append(f"section '{sid}' is not declared in quiz.json, so it is shown as "
                            f"'{sec.name}' with the default icon")

    # how much a single test repeats
    reps = [len(v) - len(set(v)) for v in bank.tests.values()]
    dup_across = collections.Counter(q for v in bank.tests.values() for q in v)
    print(f"\nTests built: {len(bank.tests)} × {bank.test_size} questions")
    print(f"Repeats within a single test: {max(reps) if reps else 0} (should be 0)")
    print(f"Most-reused question appears in {max(dup_across.values())} tests")
    uncovered = set(bank.questions) - set(dup_across)
    print(f"Questions in no test: {len(uncovered)} (should be 0)")
    if uncovered:
        problems.append(f"{len(uncovered)} questions are in no test - "
                        f"delete data/tests.json and run this again to redeal")
    for n, ids in bank.tests.items():
        if len(ids) != bank.test_size:
            problems.append(f"Test {n} has {len(ids)} questions")

    # ---- fact cards (data/topics.json + data/topic_map.json)
    if bank.topics:
        problems += check_topics(bank)

    if warnings:
        print(f"\n⚠️  {len(warnings)} warning(s):")
        for w in warnings:
            print("  -", w)
    if problems:
        print(f"\n❌ {len(problems)} problem(s):")
        for p in problems[:40]:
            print("  -", p)
        if len(problems) > 40:
            print(f"  ... and {len(problems) - 40} more")
        return 1
    print("\n✅ Bank is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
