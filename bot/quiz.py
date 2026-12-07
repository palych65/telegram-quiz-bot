"""In-progress quiz session state."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .content import Question

MODE_LABEL = {
    "test": "Practice Test",
    "quick": "Quick Test",
    "section": "Section Practice",
    "mistakes": "Mistake Drill",
    "daily": "Daily Challenge",
    "topic": "Topic Practice",
}


@dataclass
class Session:
    mode: str
    ref: str | None
    question_ids: list[str]
    timed: bool = False
    idx: int = 0
    correct: int = 0
    answered: bool = False           # current question has been graded
    selected: list[int] = field(default_factory=list)   # pending multi-select
    wrong_ids: list[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.monotonic)
    deadline: float | None = None
    chat_id: int | None = None
    message_id: int | None = None
    # Plain defaults (no default_factory) so sessions pickled before these fields existed
    # still load: a missing attribute falls back to the class-level default.
    label: str | None = None                 # card or section title for those runs
    last_chosen: list[int] | None = None     # to redraw feedback after a detour to a card

    @property
    def total(self) -> int:
        return len(self.question_ids)

    @property
    def current_id(self) -> str:
        return self.question_ids[self.idx]

    @property
    def finished(self) -> bool:
        return self.idx >= self.total

    @property
    def number(self) -> int:
        return self.idx + 1

    def elapsed(self) -> int:
        return int(time.monotonic() - self.started_at)

    def remaining(self) -> int | None:
        if self.deadline is None:
            return None
        return max(0, int(self.deadline - time.monotonic()))

    def expired(self) -> bool:
        return self.deadline is not None and time.monotonic() > self.deadline

    def toggle(self, i: int, limit: int) -> None:
        if i in self.selected:
            self.selected.remove(i)
        elif len(self.selected) < limit:
            self.selected.append(i)

    def grade(self, q: Question, chosen: list[int]) -> bool:
        ok = q.is_correct(chosen)
        if ok:
            self.correct += 1
        else:
            self.wrong_ids.append(q.id)
        self.answered = True
        return ok

    def advance(self) -> None:
        self.idx += 1
        self.answered = False
        self.selected = []

    def title(self) -> str:
        base = MODE_LABEL.get(self.mode, "Practice")
        if self.mode == "test":
            return f"📝 Practice Test {self.ref}"
        if self.mode == "section":
            return f"📚 {self.label or 'Section Practice'}"
        if self.mode == "daily":
            return "🎯 Daily Challenge"
        if self.mode == "mistakes":
            return "🔁 Mistake Drill"
        if self.mode == "topic":
            return f"📇 {self.label or 'Topic Practice'}"
        return base

    def pass_mark(self, threshold: float) -> int:
        from math import ceil
        return ceil(self.total * threshold)

    def passed(self, threshold: float) -> bool:
        return self.correct >= self.pass_mark(threshold)
