"""A miner with a model behind it. Code finds the sentences that fit the question, the model picks the value, code finds the quote."""
from __future__ import annotations

import re
from collections import Counter

from .strategies import quote, sentences

MOST = 24  # sentences shown to the model for one question


def names(question: str, document: str) -> list[str]:
  """Capitalised words of the question that the document has too, leaving out the question's first word unless it is all there is."""
  words = [w for w in re.findall(r"\b[A-Z][a-z]+\b", question) if re.search(rf"\b{w}\b", document)]
  first = re.match(r"\W*(\w+)", question)
  return [w for w in words if not first or w != first[1]] or words


def fitting(question: str, document: str) -> list[tuple[int, int]]:
  """The sentences that name what the question names, or all if hardly any do. Of too many, those that share its rarest words."""
  spans, named = sentences(document), names(question, document)
  near = [(a, b) for a, b in spans if any(re.search(rf"\b{n}\b", document[a:b]) for n in named)]
  if len(near) < 4:  # an ordinary document may give its subject's name once and never again
    near = spans
  if len(near) > MOST:
    bags = {s: {w[:5] for w in re.findall(r"\w+", document[slice(*s)].lower())} for s in near}
    asked, often = {w[:5] for w in re.findall(r"\w+", question.lower())}, Counter(w for bag in bags.values() for w in bag)
    near = sorted(sorted(near, key=lambda s: -sum(1 / often[w] for w in bags[s] & asked))[:MOST])
  return near


def message(question: str, found: list[str]) -> str:
  return ("\n".join(found) + f"\n\nQuestion: {question}\n"
          "Use only the sentences above. A value that was refused, planned, corrected, or true only in the past is not an answer, and a value for something else is not either. "
          "Reply with the value alone, copied exactly as written with its unit and without the words around it. If no sentence gives it, reply: not stated.")


def answers(task: dict, ask) -> list[dict]:
  """One answer for each question of a public task. `ask` takes a message and a temperature, like `writer.server`."""
  document, out = task["document"], []
  for question in task["questions"]:
    spans = fitting(question, document)
    value = ask(message(question, [document[a:b] for a, b in spans]), 0.0).strip().strip('."“”').strip() if spans else ""
    shows = [(a, b) for a, b in spans if value and re.search(rf"(?<!\w){re.escape(value)}(?!\w)", document[a:b])]
    span = shows[0] if shows else None
    if len(shows) > 1:  # the same value for two facts, such as one person in two roles
      picked = re.search(r"\d+", ask("\n".join(f"{n}. {document[a:b]}" for n, (a, b) in enumerate(shows, 1)) + f"\n\nQuestion: {question}\nWhich line answers it? Reply with its number only.", 0.0))
      span = shows[int(picked[0]) - 1] if picked and 1 <= int(picked[0]) <= len(shows) else span
    out.append(proved(document, span, value) if span and value.lower() != "not stated" else {"declined": True})
  return out


HEAD = re.compile(r"(\$[\d,.]*\d|[\d.]+%|\d{1,2}:\d\d|\d+ (?!out\b)[a-z]+)(?=['’]|\s(?:per|in|of|for|each|every|a|an|at|from|across|on|to|prior|before|after|with|during)\b)")


def bare(value: str) -> str:
  """The value without the words that follow it: 4 films, not 4 films per person. Only the value itself scores."""
  head = HEAD.match(value)
  return head[1] if head else value


def proved(document: str, span: tuple[int, int], value: str) -> dict:
  if re.fullmatch(r"[\d,]+", value):  # the model left the unit out; take it from the sentence
    value = re.search(rf"(?<!\w)\$?{re.escape(value)}(?: days\b|%)?", document[slice(*span)])[0]
  return {"value": bare(value), "quotes": [quote(document, *span)]}


RULE = "A value that was refused, planned, dropped, corrected, or true only in the past does not count, and neither does a value for something else."


def careful(task: dict, ask, tries: int = 2) -> list[dict]:
  """Like `answers`, for a stronger model: it reads the whole document as numbered lines, names a line and a value, and is then asked to check itself. An answer it does not confirm is not sent."""
  document, out = task["document"], []
  spans = sentences(document)
  lines = "\n".join(f"[{n}] {document[a:b]}" for n, (a, b) in enumerate(spans, 1))
  for question in task["questions"]:
    answer, rejected = {"declined": True}, []
    for _ in range(tries):
      but = f" Lines {', '.join(map(str, rejected))} do not answer it." if rejected else ""
      picked = re.search(r"\[?(\d+)\]?\s*\|\s*([^\n]+)", ask(
        f"{lines}\n\n---\nQuestion: {question}\nWhich line above answers it with a value that holds now? {RULE}{but} "
        "Reply with the line number and the value alone, copied exactly with its unit and without the words around it, like: 7 | 45 days. If no line gives it, reply: 0", 0.0))
      if not picked or not 1 <= int(picked[1]) <= len(spans):
        break
      line, value = int(picked[1]), picked[2].strip().strip('*."“”`').strip()
      if not value or not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", document[slice(*spans[line - 1])]):
        rejected.append(line)
        continue
      found = proved(document, spans[line - 1], value)
      if ask(f"{lines}\n\n---\nQuestion: {question}\nProposed answer: {found['value']}, from line {line}. Is this exactly what the question asks for, and does it hold now? {RULE} Reply yes or no.", 0.0).strip().lower().startswith("yes"):
        answer = found
        break
      rejected.append(line)
    out.append(answer)
  return out
