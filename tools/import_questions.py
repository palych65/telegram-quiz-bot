#!/usr/bin/env python3
"""Import a question set into the bot's bank, normalising whatever shape it arrives in.

    python tools/import_questions.py mybank.json --section history --topic "The Tudors"
    python tools/import_questions.py mybank.csv  --out history.json
    python tools/import_questions.py folder/ --split-by-section

Accepts JSON (a list, or {"questions": [...]}), CSV/TSV, or a directory of either.
Field names are matched loosely, so most exports work without editing:

  question   q, question, text, title, prompt, stem
  options    options, answers, choices, opts, or columns option_a/a/1...
  answer     answer, correct, correct_answer, correct_option, solution, key
             — given as an index (0- or 1-based), a letter (A/B/C/D), the answer
               text itself, or a list of any of those for pick-two questions
  explanation explanation, why, rationale, note, feedback, reason
  section    section, category, subject, chapter, ch, part, module, unit
  topic      topic, subtopic, tag, theme, area

Question type is inferred: two correct answers -> multi2, True/False options ->
truefalse, two long statements -> pair, otherwise single.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.config import DEFAULT_SECTION, QUESTIONS_DIR, SECTIONS

ALIASES = {
    "question": ("question", "q", "text", "title", "prompt", "stem", "questiontext"),
    "options": ("options", "answers", "choices", "opts", "alternatives"),
    "answer": ("answer", "correct", "correctanswer", "correctoption", "solution",
               "key", "right", "correctindex", "correct_answers"),
    "explanation": ("explanation", "why", "rationale", "note", "notes", "feedback",
                    "reason", "comment", "hint"),
    "section": ("section", "category", "subject", "chapter", "ch", "part", "module", "unit"),
    "topic": ("topic", "subtopic", "tag", "theme", "area"),
    "type": ("type", "kind", "questiontype"),
}
OPTION_COLS = re.compile(r"^(?:option|answer|choice|opt)?[_\s-]?([a-h]|[1-8])$", re.I)


def section_id(raw) -> str:
    """A section id safe for callback data: "Science & Nature" -> "science-nature"."""
    sid = re.sub(r"[^a-z0-9_-]+", "-", str(raw).strip().lower()).strip("-")[:40]
    return sid or DEFAULT_SECTION


def section_name(sid: str) -> str:
    s = SECTIONS.get(sid)
    return s.name if s else sid.replace("-", " ").replace("_", " ").capitalize()


def norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def pick(row: dict, field: str):
    keys = {norm_key(k): k for k in row}
    for alias in ALIASES[field]:
        if alias in keys:
            v = row[keys[alias]]
            if v not in (None, ""):
                return v
    return None


def collect_options(row: dict) -> list[str]:
    direct = pick(row, "options")
    if isinstance(direct, (list, tuple)):
        return [str(o).strip() for o in direct if str(o).strip()]
    if isinstance(direct, str) and direct.strip():
        # a delimited string: "a|b|c" or "a;b;c" or a JSON array
        t = direct.strip()
        if t.startswith("["):
            try:
                return [str(o).strip() for o in json.loads(t)]
            except json.JSONDecodeError:
                pass
        for sep in ("|", ";", "\n"):
            if sep in t:
                return [p.strip() for p in t.split(sep) if p.strip()]
    lettered: list[tuple[str, str]] = []
    for k, v in row.items():
        m = OPTION_COLS.match(str(k).strip())
        if m and str(v).strip():
            lettered.append((m.group(1).lower(), str(v).strip()))
    lettered.sort(key=lambda kv: kv[0])
    return [v for _, v in lettered]


def raw_answer_items(raw) -> list:
    """Split an answer cell into its individual items, without interpreting them."""
    if raw is None:
        raise ValueError("no answer given")
    if isinstance(raw, (list, tuple)):
        return list(raw)
    t = str(raw).strip()
    if t.startswith("["):
        try:
            return list(json.loads(t))
        except json.JSONDecodeError:
            pass
    return re.split(r"\s*[,&+|]\s*", t) if re.search(r"[,&+|]", t) else [t]


def numeric_answers(raw, n_options: int) -> list[int]:
    """The bare integers in an answer cell, for index-base detection."""
    out = []
    for it in raw_answer_items(raw):
        if isinstance(it, bool):
            continue
        if isinstance(it, int):
            out.append(it)
        elif isinstance(it, str) and it.strip().isdigit():
            out.append(int(it.strip()))
    return out


def resolve_answer(raw, options: list[str], base: int = 0) -> list[int]:
    """Turn whatever the source used into a list of option indices.

    `base` says whether bare integers in the source count from 0 or from 1;
    it is detected across the whole file rather than guessed per row.
    """
    if raw is None:
        raise ValueError("no answer given")
    items = raw_answer_items(raw)
    lower = [o.strip().lower() for o in options]
    out: list[int] = []
    for it in items:
        if isinstance(it, bool):
            raise ValueError(f"boolean answer {it!r} is ambiguous")
        if isinstance(it, int):
            out.append(it - base)
            continue
        t = str(it).strip()
        if not t:
            continue
        if re.fullmatch(r"[A-Ha-h]", t) and len(options) <= 8:
            out.append(ord(t.upper()) - 65)
        elif t.isdigit():
            out.append(int(t) - base)
        elif t.lower() in lower:
            out.append(lower.index(t.lower()))
        else:
            near = [i for i, o in enumerate(lower) if o.startswith(t.lower()[:25])]
            if len(near) == 1:
                out.append(near[0])
            else:
                raise ValueError(f"cannot match answer {t!r} to any option")
    out = sorted(dict.fromkeys(out))
    for i in out:
        if not 0 <= i < len(options):
            raise ValueError(f"answer index {i + base} out of range for {len(options)} options "
                             f"(reading indices as {base}-based)")
    if not out:
        raise ValueError("answer resolved to nothing")
    return out


def infer_type(options: list[str], answer: list[int], declared) -> str:
    if declared:
        d = str(declared).strip().lower().replace("-", "").replace("_", "").replace(" ", "")
        if d in ("multi2", "multiple", "pick2", "choose2", "multi"):
            return "multi2"
        if d in ("truefalse", "tf", "boolean", "bool"):
            return "truefalse"
        if d in ("pair", "twostatements", "statements"):
            return "pair"
        if d in ("single", "mcq", "multiplechoice", "choice"):
            return "single"
    if len(answer) == 2:
        return "multi2"
    lowered = [o.strip().lower() for o in options]
    if len(options) == 2 and set(lowered) == {"true", "false"}:
        return "truefalse"
    if len(options) == 2 and all(len(o) > 25 for o in options):
        return "pair"
    return "single"


def read_rows(path: Path) -> list[dict]:
    if path.suffix.lower() in (".json", ".jsonl"):
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".jsonl":
            return [json.loads(l) for l in text.splitlines() if l.strip()]
        data = json.loads(text)
        if isinstance(data, dict):
            for k in ("questions", "items", "data", "rows", "results"):
                if isinstance(data.get(k), list):
                    return data[k]
            raise SystemExit(f"{path.name}: JSON object has no question list")
        return data
    if path.suffix.lower() in (".csv", ".tsv", ".txt"):
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        with path.open(newline="", encoding="utf-8-sig") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except csv.Error:
                pass
            return list(csv.DictReader(fh, delimiter=delim))
    raise SystemExit(f"{path.name}: unsupported file type")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="JSON/JSONL/CSV/TSV file, or a directory of them")
    ap.add_argument("--section", help="section id to use when a row does not say "
                                      f"(default: {DEFAULT_SECTION})")
    ap.add_argument("--topic", default=None, help="topic to use when a row does not say")
    ap.add_argument("--out", help="output filename inside data/questions/")
    ap.add_argument("--split-by-section", action="store_true",
                    help="write one file per section instead of one combined file")
    ap.add_argument("--prefix", default=None, help="id prefix (default: the section id)")
    ap.add_argument("--index-base", type=int, choices=(0, 1), default=None,
                    help="whether numeric answers count from 0 or from 1 "
                         "(detected automatically when the data makes it clear)")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()

    src = Path(args.source)
    files = sorted(p for p in (src.iterdir() if src.is_dir() else [src])
                   if p.suffix.lower() in (".json", ".jsonl", ".csv", ".tsv", ".txt"))
    if not files:
        raise SystemExit(f"No importable files at {src}")

    existing: set[str] = set()
    existing_ids: set[str] = set()
    for p in QUESTIONS_DIR.glob("*.json"):
        raw = json.loads(p.read_text(encoding="utf-8"))
        for item in (raw["questions"] if isinstance(raw, dict) else raw):
            existing.add(item["question"].strip().lower())
            existing_ids.add(item["id"])

    # ---- pass 1: read every row, and work out how numeric answers are indexed
    staged: list[tuple[str, dict]] = []
    for path in files:
        for n, row in enumerate(read_rows(path), 1):
            staged.append((f"{path.name}:{n}", row))

    base = args.index_base
    if base is None:
        saw_zero = saw_len = 0
        for where, row in staged:
            opts = collect_options(row)
            if len(opts) < 2:
                continue
            try:
                nums = numeric_answers(pick(row, "answer"), len(opts))
            except ValueError:
                continue
            for v in nums:
                if v == 0:
                    saw_zero += 1
                elif v == len(opts):
                    saw_len += 1
        if saw_zero and saw_len:
            raise SystemExit(
                f"Numeric answers are inconsistent: {saw_zero} row(s) use index 0 (0-based) but "
                f"{saw_len} row(s) use an index equal to the option count (1-based). "
                "Split the files or pass --index-base explicitly.")
        if saw_zero:
            base = 0
            print("Numeric answers detected as 0-based (some rows use index 0).")
        elif saw_len:
            base = 1
            print("Numeric answers detected as 1-based (some rows index the last option).")
        else:
            any_numeric = any(
                numeric_answers(pick(r, "answer"), 4)
                for _, r in staged
                if pick(r, "answer") is not None and len(collect_options(r)) >= 2)
            if any_numeric:
                raise SystemExit(
                    "This file answers questions with bare numbers, but nothing in it shows "
                    "whether they count from 0 or from 1 — and guessing would silently record "
                    "wrong answers. Re-run with --index-base 0 or --index-base 1.\n"
                    "Tip: check one question you know the answer to.")
            base = 0

    good: list[dict] = []
    skipped: list[str] = []
    counters: dict[str, int] = {}

    if True:
        for where, row in staged:
            try:
                qtext = pick(row, "question")
                if not qtext:
                    raise ValueError("no question text")
                qtext = " ".join(str(qtext).split())
                options = collect_options(row)
                if len(options) < 2:
                    raise ValueError(f"only {len(options)} option(s) found")
                answer = resolve_answer(pick(row, "answer"), options, base)
                ch = section_id(pick(row, "section") or args.section or DEFAULT_SECTION)
                qtype = infer_type(options, answer, pick(row, "type"))
                if qtype == "multi2" and len(answer) != 2:
                    qtype = "single" if len(answer) == 1 else qtype
                if len(answer) > 1 and qtype != "multi2":
                    raise ValueError(f"{len(answer)} answers but type is {qtype}")
                if qtext.strip().lower() in existing:
                    skipped.append(f"{where}: already in the bank")
                    continue
                counters[ch] = counters.get(ch, 0) + 1
                prefix = args.prefix or ch[:12]
                qid = f"{prefix}-i{counters[ch]:04d}"
                while qid in existing_ids:
                    counters[ch] += 1
                    qid = f"{prefix}-i{counters[ch]:04d}"
                existing_ids.add(qid)
                existing.add(qtext.strip().lower())
                good.append({
                    "id": qid, "section": ch,
                    "topic": str(pick(row, "topic") or args.topic or section_name(ch)).strip(),
                    "type": qtype, "question": qtext, "options": options,
                    "answer": answer[0] if len(answer) == 1 else answer,
                    "explanation": " ".join(str(pick(row, "explanation") or "").split()),
                })
            except Exception as e:
                skipped.append(f"{where}: {e}")

    print(f"Parsed {len(good)} question(s); skipped {len(skipped)}.")
    by_ch: dict[str, list[dict]] = {}
    for q in good:
        by_ch.setdefault(q["section"], []).append(q)
    for c in sorted(by_ch):
        note = "" if c in SECTIONS else "   (not in quiz.json yet: add it to name it)"
        print(f"  {section_name(c)[:36]:<36} {len(by_ch[c]):>5}{note}")
    if skipped:
        print("\nSkipped rows:")
        for s in skipped[:25]:
            print("  -", s)
        if len(skipped) > 25:
            print(f"  ... and {len(skipped) - 25} more")

    if args.dry_run:
        print("\nSample — check these answers look right before importing for real:")
        for q in good[:6]:
            ans = q["answer"] if isinstance(q["answer"], list) else [q["answer"]]
            print(f"\n  [{q['type']}] {q['question'][:90]}")
            for i, o in enumerate(q["options"]):
                print(f"     {'✅' if i in ans else '  '} {chr(65 + i)}. {o[:80]}")
        print("\n(dry run — nothing written)")
        return 0
    if not good:
        return 1

    QUESTIONS_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    if args.split_by_section:
        for c, qs in sorted(by_ch.items()):
            out = QUESTIONS_DIR / f"{c}_imported.json"
            out.write_text(json.dumps({"section": c, "title": section_name(c), "questions": qs},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
            written.append(out)
    else:
        name = args.out or f"{src.stem}_imported.json"
        out = QUESTIONS_DIR / (name if name.endswith(".json") else name + ".json")
        out.write_text(json.dumps({"questions": good}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        written.append(out)

    for w in written:
        print(f"\n✅ wrote {w.relative_to(Path.cwd()) if w.is_relative_to(Path.cwd()) else w}")
    # A changed bank means the fixed tests must be redealt.
    from bot.config import TESTS_FILE
    TESTS_FILE.unlink(missing_ok=True)
    print("Tests will be rebuilt on next start. Run: python tools/validate.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
