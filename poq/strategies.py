"""Miners for the experiment. `Simulated` ones are told the hidden answers and make mistakes at a set rate, to stand for a model of that
skill. `learned` is a real miner without a model that sees only what a miner receives and the published packs. The others cheat."""
from __future__ import annotations

import math
import random
import re
from collections import Counter

from .tasks import PEOPLE, SITES, Task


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


VALUE = re.compile(r"\$[\d,]+|\d+(?:\.\d+)?%|\d+ (?:days|racks)|\d{1,2} [A-Z][a-z]+ \d{4}|(?:" + "|".join(PEOPLE) + ")")
KIND = {"notice": "days", "payment": "days", "fee": "$", "deposit": "$", "owner": "", "reviewer": "", "audit": " 20", "expiry": " 20",
        "uptime": "%", "discount": "%", "capacity": "racks", "installed": "racks"}


def _bag(text: str) -> Counter:
  return Counter(re.findall(r"[a-z]+", re.sub(r"\{[sv]\}", " ", text).lower()))


def _like(a: Counter, b: Counter) -> float:
  return sum((a & b).values()) / math.sqrt(sum(a.values()) * sum(b.values()) or 1)


def learned(packs: list[dict]):
  """Real code that has studied published packs. It takes each question for the fact whose known questions it resembles, and each
  sentence for the statement or rejected value it resembles. On wording it has seen this is close to perfect, without any model."""
  asks = [(_bag(x), k) for p in packs for k in p for x in p[k]["asks"]]
  says = {k: [_bag(x) for p in packs for x in p[k]["says"]] for k in KIND}
  nots = {k: [_bag(x) for p in packs for x in p[k]["nots"]] for k in KIND}
  best = lambda bag, known: max(_like(bag, x) for x in known)

  def answer(task: Task, rng: random.Random, seen: dict) -> list:
    pieces, out = [(m.start(), m.end()) for m in re.finditer(r"[^\s].*?[.](?=\s|$)", task.document)], []
    for q in task.questions:
      place = next(x for x in SITES if x in q.text)
      bag = _bag(q.text.replace(place, " "))
      fact, fits = max(asks, key=lambda x: _like(bag, x[0]))[1], []
      for a, b in pieces:
        text = task.document[a:b]
        v = VALUE.search(text)
        if place in text and v and (KIND[fact] in v[0] if KIND[fact] else v[0] in PEOPLE):
          words = _bag(text.replace(place, " ").replace(v[0], " "))
          of = {(kind, k): best(words, known[k]) for kind, known in (("says", says), ("nots", nots)) for k in KIND if KIND[k] == KIND[fact]}
          if max(of, key=of.get) == ("says", fact):
            fits.append((of["says", fact], v[0], a, b))
      out.append({"value": max(fits)[1], "quotes": [quote(task.document, *max(fits)[2:])]} if fits else {"declined": True})
    return out
  return answer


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
