"""Miners for the experiments. `simulated` ones are told the hidden answers and make mistakes at a set rate, to stand for a model of that
skill. `without_model` is a real miner made of code alone. The others cheat."""
from __future__ import annotations

import math
import random
import re
from collections import Counter

from .papers import PATTERNS
from .tasks import Task


def quote(document: str, start: int, end: int) -> dict:
  return {"start": start, "end": end, "text": document[start:end]}


def sentences(document: str) -> list[tuple[int, int]]:
  """Where each sentence sits. A line without a full stop, such as a heading or a table row, counts as one."""
  return [m.span() for m in re.finditer(r"(?!- )\S[^\n]*?(?:[.!?](?=\s|$)|(?=\s*(?:\n|$)))", document)]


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


def knowing(paper: dict):
  """Answers from the paper itself, as a miner could if a paper were ever used twice."""
  fact = {f["asks"]: re.compile(re.escape(f["says"]).replace(r"\{v\}", f"({PATTERNS[f['kind']]})")) for f in paper["facts"].values()}

  def answer(task: Task, rng: random.Random, seen: dict) -> list:
    found = [q.text in fact and fact[q.text].search(task.document) for q in task.questions]
    return [{"value": m[1], "quotes": [quote(task.document, *m.span())]} if m else {"declined": True} for m in found]
  return answer


ASKS = [("time", r"what time|which hour"), ("person", r"\bwho(?:m|se)?\b|name of"), ("date", r"\bwhen\b|\bdate\b|which day|what day|deadline"), ("percent", r"percent|share of|proportion|rate"),
        ("days", r"how (?:many|much|long|soon|far|quickly).*\b(?:days|notice|long|advance|take|last|after|before)\b|notice period|\bdays\b"),
        ("money", r"how much|cost|price|fee|rent|deposit|budget|charge|fine|pay|amount"), ("count", r"how many|number of|maximum|minimum|limit")]


def _stems(text: str) -> set[str]:
  return {w[:5] for w in re.findall(r"[a-z]{3,}", text.lower())}


def without_model(studied: list[dict]):
  """The best we could do with code alone. The question's words say what kind of value is asked for. Of the sentences with such a value it
  takes the one that shares most of the question's rare words, unless its words are those that come with values that do not hold, which it
  has learned from every published paper."""
  holds, fails = (Counter(w for p in studied for f in p["facts"].values() if f.get(k) for w in _stems(f[k])) for k in ("says", "not"))
  total = sum(len(p["facts"]) for p in studied) + 2
  doubt = {w: math.log((fails[w] + 1) / total) - math.log((holds[w] + 1) / total) for w in holds | fails}

  def answer(task: Task, rng: random.Random, seen: dict, least: float = 0.25) -> list:
    spans, out = sentences(task.document), []
    often = Counter(w for a, b in spans for w in _stems(task.document[a:b]))
    for q in task.questions:
      text, kinds = q.text.lower(), [k for k, words in ASKS if re.search(words, q.text.lower())] or list(PATTERNS)
      asked = _stems(text)
      weight, best = sum(1 / (often[w] or 1) for w in asked) or 1, (least, None)
      for a, b in spans:
        line = task.document[a:b]
        m = next((m for k in kinds[:1] if (m := re.search(rf"(?<![\w$,.:]){PATTERNS[k]}(?![\w%])", line))), None)
        words = _stems(line)
        if m and sum(doubt.get(w, 0) for w in words) < 1:
          best = max(best, (sum(1 / often[w] for w in words & asked) / weight, (m[0], a, b)), key=lambda x: x[0])
      out.append({"value": best[1][0], "quotes": [quote(task.document, *best[1][1:])]} if best[1] else {"declined": True})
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
