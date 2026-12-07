"""Loads the question bank and assembles the fixed practice tests."""
from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import (DEFAULT_SECTION, NUM_TESTS, QUESTIONS_DIR, QUESTIONS_PER_TEST, SECTIONS,
                     TESTS_FILE, TOPIC_MAP_FILE, TOPICS_FILE, Section)

BUILD_SEED = 20260101  # fixed, so "Test 12" is the same test for everyone, forever
SECTION_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")   # goes into callback data


@dataclass(slots=True)
class Question:
    id: str
    section: str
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
        self.sections: dict[str, Section] = dict(SECTIONS)
        self.by_section: dict[str, list[Question]] = {s: [] for s in self.sections}
        self.by_topic: dict[str, list[Question]] = {}
        self.tests: dict[int, list[str]] = {}
        self.test_size = QUESTIONS_PER_TEST
        self.mix: dict[str, int] = {}               # section -> questions per test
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
        for sid in self.sections:
            if not SECTION_ID.match(sid):
                raise ValueError(f"quiz.json: section id {sid!r} must be 1-40 letters, "
                                 "digits, '-' or '_'")
        for path in files:
            raw = json.loads(path.read_text(encoding="utf-8"))
            items = raw["questions"] if isinstance(raw, dict) else raw
            for item in items:
                q = self._parse(item, path)
                if q.id in self.questions:
                    raise ValueError(f"Duplicate question id {q.id} in {path.name}")
                if q.section not in self.sections:
                    # Not declared in quiz.json: still usable, named after its id.
                    self.sections[q.section] = Section(q.section, q.section.replace("_", " ")
                                                       .replace("-", " ").capitalize())
                    self.by_section[q.section] = []
                self.questions[q.id] = q
                self.by_section[q.section].append(q)
                self.by_topic.setdefault(q.topic, []).append(q)
        if not self.questions:
            raise SystemExit("The question bank is empty.")

    @staticmethod
    def _parse(item: dict, path: Path) -> Question:
        qid = item.get("id")
        if not qid:
            raise ValueError(f"{path.name}: a question has no id")
        qtype = item.get("type", "single")
        answer = item["answer"]
        answer = [answer] if isinstance(answer, int) else list(answer)
        options = list(item["options"])
        for i in answer:
            if not 0 <= i < len(options):
                raise ValueError(f"{qid} in {path.name}: answer index {i} out of range")
        if qtype == "multi2" and len(answer) != 2:
            raise ValueError(f"{qid} in {path.name}: multi2 needs exactly 2 answers")
        if qtype == "multi" and not 2 <= len(answer) < len(options):
            raise ValueError(f"{qid} in {path.name}: multi needs 2..n-1 answers")
        if qtype in ("single", "truefalse", "pair") and len(answer) != 1:
            raise ValueError(f"{qid} in {path.name}: {qtype} needs exactly 1 answer")
        # "chapter" is accepted as an older name for "section".
        section = str(item.get("section", item.get("chapter", DEFAULT_SECTION)))
        if not SECTION_ID.match(section):
            raise ValueError(f"{qid} in {path.name}: section {section!r} must be 1-40 "
                             "letters, digits, '-' or '_'")
        return Question(
            id=qid, section=section, topic=item.get("topic") or section, type=qtype,
            question=item["question"], options=options, answer=answer,
            explanation=item.get("explanation", ""),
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
    def _section_mix(self) -> dict[str, int]:
        """How many questions each practice test draws from each section.

        By each section's share of the bank, or, once any section in quiz.json has a
        `weight`, by those weights (a section without one counts as 1). Every non-empty
        section gets at least one slot while there are enough to go round.
        """
        sizes = {s: len(qs) for s, qs in self.by_section.items() if qs}
        n = self.test_size
        if any(self.sections[s].weight for s in sizes):
            weights = {s: float(self.sections[s].weight or 1) for s in sizes}
        else:
            weights = {s: float(sizes[s]) for s in sizes}
        total_w = sum(weights.values())
        base = {s: 1 if len(sizes) <= n else 0 for s in sizes}
        left = n - sum(base.values())
        raw = {s: left * w / total_w for s, w in weights.items()}
        mix = {s: base[s] + int(raw[s]) for s in sizes}
        by_remainder = sorted(sizes, key=lambda s: (-(raw[s] - int(raw[s])), s))
        for s in by_remainder[: n - sum(mix.values())]:
            mix[s] += 1
        return {s: q for s, q in mix.items() if q}

    def _build_tests(self) -> None:
        """Load the fixed tests from tests.json, or deal them from a seed.

        Deterministic: same bank + same seed always produces the same tests, so a
        user's "Test 7" never silently changes underneath their score history.
        At least NUM_TESTS tests are dealt, and more when the bank is big enough that
        some questions would otherwise sit in no test. If a section pool is smaller
        than tests * its quota, it is dealt round-robin so questions repeat across
        tests but never inside one.
        """
        # A bank smaller than one test gives shorter tests rather than repeats.
        self.test_size = min(QUESTIONS_PER_TEST, len(self.questions))
        self.mix = self._section_mix()

        if TESTS_FILE.exists():
            saved = json.loads(TESTS_FILE.read_text(encoding="utf-8"))
            tests = {int(k): v for k, v in saved.get("tests", {}).items()}
            if (saved.get("question_count") == len(self.questions) and tests
                    and all(q in self.questions for ids in tests.values() for q in ids)):
                self.tests = tests
                return

        rng = random.Random(BUILD_SEED)
        mix = self.mix
        n_tests = max(NUM_TESTS, *(math.ceil(len(self.by_section[s]) / q)
                                   for s, q in mix.items()))

        pools: dict[str, list[str]] = {}
        for sec, quota in mix.items():
            ids = sorted(q.id for q in self.by_section[sec])
            rng.shuffle(ids)
            need = n_tests * quota
            deck: list[str] = []
            while len(deck) < need:
                chunk = ids[:]
                rng.shuffle(chunk)
                deck.extend(chunk)
            pools[sec] = deck[:need]

        tests: dict[int, list[str]] = {}
        for t in range(1, n_tests + 1):
            picked: list[str] = []
            spare = sorted(self.questions)
            rng.shuffle(spare)
            for sec, quota in mix.items():
                start = (t - 1) * quota
                for qid in pools[sec][start:start + quota]:
                    if qid in picked:
                        qid = (next((x for x in pools[sec] if x not in picked), None)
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

    def sample(self, n: int, section: str | None = None, rng: random.Random | None = None
               ) -> list[Question]:
        rng = rng or random.Random()
        pool = self.by_section.get(section, []) if section else list(self.questions.values())
        return rng.sample(pool, min(n, len(pool)))

    def by_ids(self, ids: list[str]) -> list[Question]:
        return [self.questions[i] for i in ids if i in self.questions]

    def section_name(self, sid: str | None) -> str:
        s = self.sections.get(sid or "")
        return s.name if s else str(sid)

    def stats(self) -> dict:
        return {
            "total": len(self.questions),
            "per_section": {s: len(v) for s, v in self.by_section.items()},
            "topics": len(self.by_topic),
        }
