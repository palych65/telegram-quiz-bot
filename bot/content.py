"""Loads the question bank and assembles the fixed practice tests."""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

from .config import (CHAPTERS, QUESTIONS_DIR, QUESTIONS_PER_TEST, NUM_TESTS, TESTS_FILE,
                     TOPIC_MAP_FILE, TOPICS_FILE)

# How many questions each fixed test draws from each handbook chapter.
# Weighted by how much of the handbook each chapter occupies: history dominates,
# then modern society and government. Chapters 1 and 2 are short.
CHAPTER_MIX = {1: 1, 2: 1, 3: 9, 4: 7, 5: 6}
assert sum(CHAPTER_MIX.values()) == QUESTIONS_PER_TEST

BUILD_SEED = 20260101  # fixed, so "Test 12" is the same test for everyone, forever


@dataclass(slots=True)
class Question:
    id: str
    chapter: int
    topic: str
    type: str            # single | multi2 | multi | truefalse | pair
    question: str
    options: list[str]
    answer: list[int]    # indices of correct option(s)
    explanation: str

    @property
    def multi(self) -> bool:
        return self.type in ("multi2", "multi")

    @property
    def n_required(self) -> int:
        return len(self.answer)

    def is_correct(self, chosen: list[int]) -> bool:
        return sorted(chosen) == sorted(self.answer)

    def answer_text(self) -> str:
        return " + ".join(self.options[i] for i in self.answer)


@dataclass(slots=True)
class Topic:
    """A fact card: one group of facts of the same kind, plus the questions on them."""
    id: str
    cat: str
    icon: str
    title: str
    pages: list[str]                  # Telegram HTML, one message each
    question_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Category:
    id: str
    icon: str
    title: str
    topic_ids: list[str] = field(default_factory=list)


class Bank:
    """The question bank plus the deterministic test assembly."""

    def __init__(self, questions_dir: Path = QUESTIONS_DIR):
        self.questions: dict[str, Question] = {}
        self.by_chapter: dict[int, list[Question]] = {c: [] for c in CHAPTERS}
        self.by_topic: dict[str, list[Question]] = {}
        self.tests: dict[int, list[str]] = {}
        self.categories: dict[str, Category] = {}
        self.topics: dict[str, Topic] = {}
        self.topics_of: dict[str, list[str]] = {}   # question id -> topic ids, best card first
        self._load(questions_dir)
        self._build_tests()
        self._load_topics()

    # ------------------------------------------------------------------ load
    def _load(self, questions_dir: Path) -> None:
        files = sorted(questions_dir.glob("*.json"))
        if not files:
            raise SystemExit(f"No question files found in {questions_dir}")
        for path in files:
            raw = json.loads(path.read_text(encoding="utf-8"))
            items = raw["questions"] if isinstance(raw, dict) else raw
            for item in items:
                q = self._parse(item, path)
                if q.id in self.questions:
                    raise ValueError(f"Duplicate question id {q.id} in {path.name}")
                self.questions[q.id] = q
                self.by_chapter[q.chapter].append(q)
                self.by_topic.setdefault(q.topic, []).append(q)

    @staticmethod
    def _parse(item: dict, path: Path) -> Question:
        qtype = item.get("type", "single")
        answer = item["answer"]
        answer = [answer] if isinstance(answer, int) else list(answer)
        options = list(item["options"])
        for i in answer:
            if not 0 <= i < len(options):
                raise ValueError(f"{item.get('id')} in {path.name}: answer index {i} out of range")
        if qtype == "multi2" and len(answer) != 2:
            raise ValueError(f"{item.get('id')} in {path.name}: multi2 needs exactly 2 answers")
        if qtype == "multi" and not 2 <= len(answer) < len(options):
            raise ValueError(f"{item.get('id')} in {path.name}: multi needs 2..n-1 answers")
        if qtype in ("single", "truefalse", "pair") and len(answer) != 1:
            raise ValueError(f"{item.get('id')} in {path.name}: {qtype} needs exactly 1 answer")
        chapter = int(item["chapter"])
        if chapter not in CHAPTERS:
            raise ValueError(f"{item.get('id')} in {path.name}: unknown chapter {chapter}")
        return Question(
            id=item["id"], chapter=chapter, topic=item["topic"], type=qtype,
            question=item["question"], options=options, answer=answer,
            explanation=item["explanation"],
        )

    def _load_topics(self) -> None:
        """Fact cards are optional: without data/topics.json the feature just stays hidden."""
        if not TOPICS_FILE.exists():
            return
        raw = json.loads(TOPICS_FILE.read_text(encoding="utf-8"))
        for c in raw["categories"]:
            self.categories[c["id"]] = Category(c["id"], c["icon"], c["title"])
        for t in raw["topics"]:
            if t["cat"] not in self.categories:
                raise ValueError(f"topic {t['id']}: unknown category {t['cat']}")
            self.topics[t["id"]] = Topic(t["id"], t["cat"], t["icon"], t["title"], list(t["pages"]))
            self.categories[t["cat"]].topic_ids.append(t["id"])
        mapping = (json.loads(TOPIC_MAP_FILE.read_text(encoding="utf-8"))
                   if TOPIC_MAP_FILE.exists() else {})
        for qid, tids in mapping.items():
            if qid not in self.questions:
                continue        # dropped from the bank since tagging; validate.py reports it
            for tid in tids:
                if tid not in self.topics:
                    raise ValueError(f"{TOPIC_MAP_FILE.name}: {qid} names unknown topic {tid}")
                self.topics[tid].question_ids.append(qid)
            self.topics_of[qid] = list(tids)

    # ----------------------------------------------------------- test build
    def _build_tests(self) -> None:
        """Load the fixed tests from tests.json, or deal them from a seed.

        Deterministic: same bank + same seed always produces the same tests, so a
        user's "Test 7" never silently changes underneath their score history.
        At least NUM_TESTS tests are dealt, and more when the bank is big enough that
        some questions would otherwise sit in no test. If a chapter pool is smaller
        than tests * its quota, it is dealt round-robin so questions repeat across
        tests but never inside one.
        """
        if TESTS_FILE.exists():
            saved = json.loads(TESTS_FILE.read_text(encoding="utf-8"))
            if saved.get("question_count") == len(self.questions):
                self.tests = {int(k): v for k, v in saved["tests"].items()}
                return

        rng = random.Random(BUILD_SEED)

        # Chapters with no questions yet give their quota back to the chapters
        # that do have them, so a partial bank still produces full-length tests.
        mix = {c: q for c, q in CHAPTER_MIX.items() if self.by_chapter[c]}
        if not mix:
            raise SystemExit("The question bank is empty.")
        shortfall = QUESTIONS_PER_TEST - sum(mix.values())
        if shortfall:
            order = sorted(mix, key=lambda c: -len(self.by_chapter[c]))
            for i in range(shortfall):
                mix[order[i % len(order)]] += 1

        n_tests = max(NUM_TESTS, *(math.ceil(len(self.by_chapter[c]) / q)
                                   for c, q in mix.items()))

        pools: dict[int, list[str]] = {}
        for ch, quota in mix.items():
            ids = sorted(q.id for q in self.by_chapter[ch])
            rng.shuffle(ids)
            need = n_tests * quota
            deck: list[str] = []
            while len(deck) < need:
                chunk = ids[:]
                rng.shuffle(chunk)
                deck.extend(chunk)
            pools[ch] = deck[:need]

        tests: dict[int, list[str]] = {}
        for t in range(1, n_tests + 1):
            picked: list[str] = []
            spare = [q.id for q in self.questions.values()]
            rng.shuffle(spare)
            for ch, quota in mix.items():
                start = (t - 1) * quota
                for qid in pools[ch][start:start + quota]:
                    if qid in picked:
                        qid = (next((x for x in pools[ch] if x not in picked), None)
                               or next((x for x in spare if x not in picked), qid))
                    picked.append(qid)
            rng.shuffle(picked)
            tests[t] = picked
        self.tests = tests
        TESTS_FILE.write_text(json.dumps(
            {"question_count": len(self.questions), "seed": BUILD_SEED,
             "tests": {str(k): v for k, v in tests.items()}},
            indent=1), encoding="utf-8")

    # ---------------------------------------------------------------- access
    def get(self, qid: str) -> Question | None:
        return self.questions.get(qid)

    def test(self, number: int) -> list[Question]:
        return [self.questions[q] for q in self.tests[number]]

    def sample(self, n: int, chapter: int | None = None, rng: random.Random | None = None
               ) -> list[Question]:
        rng = rng or random.Random()
        pool = self.by_chapter[chapter] if chapter else list(self.questions.values())
        return rng.sample(pool, min(n, len(pool)))

    def by_ids(self, ids: list[str]) -> list[Question]:
        return [self.questions[i] for i in ids if i in self.questions]

    def stats(self) -> dict:
        return {
            "total": len(self.questions),
            "per_chapter": {c: len(v) for c, v in self.by_chapter.items()},
            "topics": len(self.by_topic),
        }
