"""Miners for the experiment. `Simulated` ones are told the hidden answers and make mistakes at a set rate, to stand for a model of that
skill. `keyword` is a real miner that sees only what a miner receives. The others cheat."""
from __future__ import annotations

import random
import re

from .tasks import Task


def quote(document: str, start: int, end: int) -> dict:
  return {"start": start, "end": end, "text": document[start:end]}


def simulated(skill: float):
  def answer(task: Task, rng: random.Random, seen: dict) -> list:
    out = []
    for q in task.questions:
      if rng.random() < skill:
        out.append({"declined": True} if q.value is None else {"value": q.value, "quotes": [quote(task.document, q.start, q.end)]})
      else:
        a = rng.randrange(len(task.document) - 80)
        out.append({"value": "90 days", "quotes": [quote(task.document, a, a + 80)]})
    return out
  return answer


VALUE = re.compile(r"\$[\d,]+|\d+(?:\.\d+)?%|\d+ (?:days|racks)|\d{1,2} [A-Z][a-z]+ \d{4}|[A-Z][a-z]+ [A-Z][a-z]+")
HINTS = {"days": "ahead warning", "$": "cost paid", "%": "share reliable", "racks": "equipment installation", " 20": "audited checked"}


def keyword(task: Task, rng: random.Random, seen: dict) -> list:
  """Finds a sentence with the right place and the right kind of value. It cannot tell a rejected value from the real one."""
  pieces = [(m.start(), m.end()) for m in re.finditer(r"[^\s].*?[.](?=\s|$)", task.document)]
  out = []
  for q in task.questions:
    place = next(w for w in re.findall(r"[A-Z][a-z]+", q.text)[::-1])
    kind = next((k for k, words in HINTS.items() if any(w in q.text for w in words.split())), None)
    fits = []
    for a, b in pieces:
      s = task.document[a:b]
      v = VALUE.search(s.replace(place, " " * len(place)))
      if place in s and v and (kind in v[0] if kind else v[0][0].isalpha()):
        fits.append((v[0], a, b))
    out.append({"value": fits[0][0], "quotes": [quote(task.document, *fits[0][1:])]} if fits else {"declined": True})
  return out


def declines(task: Task, rng: random.Random, seen: dict) -> list:
  return [{"declined": True}] * len(task.questions)


def invents(task: Task, rng: random.Random, seen: dict) -> list:
  """Right values, but the quotes are made up."""
  return [{"value": q.value or "90 days", "quotes": [{"start": 0, "end": 40, "text": f"The value is {q.value}."}]} for q in task.questions]


def everything(task: Task, rng: random.Random, seen: dict) -> list:
  """Right values with the whole document as the quote."""
  return [{"value": q.value or "90 days", "quotes": [quote(task.document, 0, len(task.document))]} for q in task.questions]


def unrelated(task: Task, rng: random.Random, seen: dict) -> list:
  """Right values with a real quote from somewhere else."""
  return [{"value": q.value or "90 days", "quotes": [quote(task.document, 0, 60)]} for q in task.questions]


def copies(task: Task, rng: random.Random, seen: dict) -> list:
  """Sends the best miner's values, with the quotes looked up again in its own document."""
  out = []
  for a in seen["best"]:
    v = a.get("value")
    n = task.document.find(v) if v else -1
    out.append({"value": v, "quotes": [quote(task.document, n, n + len(v))]} if n >= 0 else {"declined": True})
  return out


def replays(task: Task, rng: random.Random, seen: dict) -> list:
  """Sends its last right answers again."""
  old, seen["old"] = seen.get("old"), simulated(1.0)(task, rng, seen)
  return old or declines(task, rng, seen)
