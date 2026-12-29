"""Scores a miner's reply with code alone. No model judges anything."""
from __future__ import annotations

import re

from .tasks import Question, Task

RIGHT, WRONG = 1.0, -0.5
ROOM = 1.5  # quotes may be this much longer than the sentence that states the fact before they lose value
MOST_QUOTES = 3


def normal(value: str) -> str:
  return re.sub(r"\s+", " ", value).strip(" .").casefold()


def exact(document: str, quote) -> bool:
  """The quote is the document's own text at the place it names."""
  try:
    a, b, text = quote["start"], quote["end"], quote["text"]
  except (KeyError, TypeError):
    return False
  return type(a) is int and type(b) is int and 0 <= a < b <= len(document) and document[a:b] == text


def _whole(value: str, text: str) -> bool:
  """The value stands in the text by itself: 45 days is not found in 145 days."""
  return re.search(r"(?<![\w.,$])" + re.escape(normal(value)) + r"(?![\w%])", normal(text)) is not None


def supported(document: str, answer) -> bool:
  """What code can check without knowing the right answer: every quote is real, and one of them shows the value."""
  if not isinstance(answer, dict) or not isinstance(answer.get("value"), str) or not normal(answer["value"]) or not isinstance(answer.get("quotes"), list):
    return False
  quotes = answer["quotes"]
  return 1 <= len(quotes) <= MOST_QUOTES and all(exact(document, x) for x in quotes) and any(_whole(answer["value"], x["text"]) for x in quotes)


def question(document: str, q: Question, answer, declined: float) -> tuple[float, str]:
  """The points for one question and the reason."""
  if answer is None or (isinstance(answer, dict) and answer.get("declined") is True):
    return (RIGHT, "declined, rightly") if q.value is None else (declined, "declined, but the document says")
  if not isinstance(answer, dict) or not isinstance(answer.get("value"), str) or not isinstance(answer.get("quotes"), list):
    return WRONG, "malformed"
  quotes = answer["quotes"]
  if not 1 <= len(quotes) <= MOST_QUOTES or not all(exact(document, x) for x in quotes):
    return WRONG, "a quote is not in the document"
  if q.value is None:
    return WRONG, "answered what the document does not say"
  if normal(answer["value"]) != normal(q.value):
    return WRONG, "wrong value"
  if not any(x["start"] < q.end and x["end"] > q.start and _whole(q.value, document[max(x["start"], q.start):min(x["end"], q.end)]) for x in quotes):
    return WRONG, "right value, but no quote shows it"
  return RIGHT * min(1.0, ROOM * (q.end - q.start) / sum(x["end"] - x["start"] for x in quotes)), "proved"


def reply(task: Task, answers) -> tuple[float, list[str]]:
  """The mean over the round's questions. Declining an answerable question costs just enough that declining everything earns nothing."""
  silent = sum(q.value is None for q in task.questions)
  declined = -RIGHT * silent / max(len(task.questions) - silent, 1)
  if not isinstance(answers, list) or len(answers) != len(task.questions):
    return WRONG, ["no usable reply"]
  marks = [question(task.document, q, a, declined) for q, a in zip(task.questions, answers)]
  return sum(m for m, _ in marks) / len(marks), [why for _, why in marks]
