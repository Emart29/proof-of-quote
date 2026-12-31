"""Papers: the documents that miners are asked about, with their facts still open. A paper is used for one round, then published.

A paper reads like something an organisation would write: a lease, a leave policy, an event plan. It has a title, sections, plain
sentences and facts. Each fact is one sentence with a gap for its value, a question that asks for it, and a sentence with a value that
looks right and does not hold. `poq/writer.py` has a language model write papers and `problems` rejects a bad one by code. The values,
the right answers and the scores never come from the model."""
from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import date, timedelta
from pathlib import Path

MONTHS = "January February March April May June July August September October November December".split()
PATTERNS = {"days": r"\d{1,3} days", "money": r"\$\d{1,3}(?:,\d{3})*", "person": r"[A-Z][a-z]+ [A-Z][a-z]+", "date": rf"\d{{1,2}} (?:{'|'.join(MONTHS)}) \d{{4}}",
            "percent": r"\d{1,2}(?:\.\d+)?%", "time": r"\d{1,2}:\d\d", "count": r"\d{1,4} (?!days)[a-z]+"}
LEAST = 8  # facts in a paper
ALIKE = 0.6  # share of words that a sentence may have in common with a published one


def load(path: str | Path) -> dict:
  return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(paper: dict) -> str:
  return hashlib.sha256(json.dumps(paper, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _tidy(n: float, like: str) -> int:
  """A number near n with as many leading digits as the writer's had, so that prices stay round and head counts do not."""
  digits = re.sub(r"\D", "", like)
  step = 10 ** max(len(digits) - max(len(digits.rstrip("0")), 2), 0)
  return max(2, round(n / step) * step)


def value(kind: str, like: str, r: random.Random, names: dict, move: tuple[float, int] | None = None) -> str:
  """A new value of the same kind and about the same size as the one the writer thought of. `move` is a factor for money and a number of
  days for dates that all of a document's facts share, so that they still make sense together."""
  if kind == "person":
    return f"{r.choice(names['first'])} {r.choice(names['last'])}"
  factor, days = move or (r.uniform(0.6, 1.7), r.choice((-1, 1)) * r.randrange(5, 200))
  if kind == "date":
    d, m, y = like.split()
    new = date(int(y), MONTHS.index(m) + 1, min(int(d), 28)) + timedelta(days)
    return f"{new.day} {MONTHS[new.month - 1]} {new.year}"
  if kind == "time":
    h, m = map(int, like.split(":"))
    t = min(max(h * 60 + m + 15 * r.randrange(-6, 7), 300), 1425)
    return f"{t // 60}:{t % 60:02}"
  if kind == "percent":
    x = float(like[:-1]) * r.uniform(0.6, 1.5)
    return f"{min(max(x, 1), 99):.{len(like.partition('.')[2]) - 1 if '.' in like else 0}f}%"
  n = _tidy(int(re.sub(r"\D", "", like)) * (factor if kind == "money" else r.uniform(0.5, 1.9)) + (kind != "money") * r.randrange(3), like)
  return f"${n:,}" if kind == "money" else f"{n} {like.split()[1]}"


def usual(kind: str, like: str) -> str:
  """A value of this kind that has many others near it, for a fact whose own has too few."""
  return {"time": "12:00", "percent": "50%", "money": "$5,400"}.get(kind) or (f"60 {like.split()[1]}" if kind in ("days", "count") else like)


def fault(part: str, text, kind: str = "") -> str | None:
  """What is wrong with the form of a sentence ("says", "not"), a question ("asks") or a sentence without a fact ("plain")."""
  if not isinstance(text, str) or text.count("{v}") != (part in ("says", "not")) or re.search(r"[{}]", text.replace("{v}", "")):
    return "wrong place for the value"
  if not re.fullmatch(r"(?:[A-Z\"']|\{v\})[^\n]{9,218}" + (r"\?" if part == "asks" else r"\."), text) or re.search(r"[.?!]\s", text):
    return "not one full sentence"
  if re.search(r"\d", text):
    return "holds a number of its own"
  if re.search(r"\$\{v\}|\{v\}(?:%|\s?(?:percent|days?|dollars)\b|\w)|\w\{v\}", text):
    return "repeats the unit"
  if kind == "count" and re.search(r"\{v\} [a-z]+s\b", text):
    return "the value stands before another plural"
  if kind == "date" and re.search(r"day,? (?:the )?\{v\}|\{v\}, ?\d", text) or kind == "time" and re.search(r"\{v\} ?[ap]\.?m\b", text, re.I):
    return "the value does not fit in"
  return None


def words(text: str) -> set[str]:
  return set(re.findall(r"[a-z]+", text.replace("{v}", " ").lower()))


def close(text: str, others) -> str | None:
  """A sentence among the others that has nearly the same words."""
  w = words(text)
  return next((y for y in others if len(w & words(y)) / max(len(w | words(y)), 1) > ALIKE), None)


def sentences(papers) -> list[str]:
  return [x for p in papers for x in [f[k] for f in p["facts"].values() for k in ("says", "not", "asks")] + [y for s in p["sections"] for y in s["lines"] if isinstance(y, str)]]


def problems(paper: dict, published: list[dict] = ()) -> list[str]:
  """Why a paper cannot be used; empty when it can. Meaning is not checked here: code cannot do that."""
  try:
    facts, out, seen = paper["facts"], [], sentences(published)
    if not re.fullmatch(r"[^\n\d{}]{5,90}", paper["title"]):
      out.append(f"title: {paper['title']}")
    if any(len({x for x in paper["names"][k] if re.fullmatch(r"[A-Z][a-z]+", x)}) < 12 for k in ("first", "last")):
      out.append("too few names")
    if len({f["like"] for f in facts.values()}) < len(facts):
      out.append("two facts with the same value")
    if len(facts) < LEAST:
      out.append(f"only {len(facts)} facts")
    for name, f in facts.items():
      if not re.fullmatch(PATTERNS[f["kind"]], f["like"]):
        out.append(f"{name}: not a value of its kind: {f['like']}")
      for part in ("says", "not", "asks"):
        if wrong := fault(part, f[part], f["kind"]) or ("too close to a published sentence" if close(f[part], seen) else None):
          out.append(f"{name}: {wrong}: {f[part]}")
    placed = []
    for s in paper["sections"]:
      if not re.fullmatch(r"[^\n\d{}]{3,60}", s["heading"]):
        out.append(f"heading: {s['heading']}")
      for x in s["lines"]:
        if isinstance(x, dict):
          placed += [(k, v) for k, v in x.items()]
        elif wrong := fault("plain", x):
          out.append(f"{wrong}: {x}")
    if sorted(placed) != sorted((k, name) for name in facts for k in ("says", "not")):
      out.append("the facts are not each in the text once")
    return out
  except (KeyError, TypeError, AttributeError) as e:
    return [f"incomplete: {type(e).__name__} {e}"]
