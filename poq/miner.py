"""A miner with a model behind it. Code finds the sentences that name the site, the model picks the value, code finds the quote."""
from __future__ import annotations

import re

from .strategies import quote


def sentences(document: str) -> list[tuple[int, int]]:
  return [m.span() for m in re.finditer(r"\S.*?[.](?=\s|$)", document)]


def names(question: str, document: str) -> list[str]:
  """Capitalised words of the question that the document has too, leaving out the question's first word unless it is all there is."""
  words = [w for w in re.findall(r"\b[A-Z][a-z]+\b", question) if re.search(rf"\b{w}\b", document)]
  first = re.match(r"\W*(\w+)", question)
  return [w for w in words if not first or w != first[1]] or words


def message(question: str, found: list[str]) -> str:
  return ("\n".join(found) + f"\n\nQuestion: {question}\n"
          "Use only the sentences above. A value that was refused, planned, corrected, or true only in the past is not an answer, and a value for something else is not either. "
          "Reply with the value alone, copied exactly as written with its unit. If no sentence gives it, reply: not stated.")


def answers(task: dict, ask) -> list[dict]:
  """One answer for each question of a public task. `ask` takes a message and a temperature, like `writer.server`."""
  document, out = task["document"], []
  for question in task["questions"]:
    named = names(question, document)
    spans = [(a, b) for a, b in sentences(document) if any(re.search(rf"\b{n}\b", document[a:b]) for n in named)]
    value = ask(message(question, [document[a:b] for a, b in spans]), 0.0).strip().strip('."“”').strip() if spans else ""
    shows = [(a, b) for a, b in spans if value and re.search(rf"(?<!\w){re.escape(value)}(?!\w)", document[a:b])]
    span = shows[0] if shows else None
    if len(shows) > 1:  # the same value for two facts, such as one person in two roles
      picked = re.search(r"\d+", ask("\n".join(f"{n}. {document[a:b]}" for n, (a, b) in enumerate(shows, 1)) + f"\n\nQuestion: {question}\nWhich line answers it? Reply with its number only.", 0.0))
      span = shows[int(picked[0]) - 1] if picked and 1 <= int(picked[0]) <= len(shows) else span
    if span and re.fullmatch(r"[\d,]+", value):  # the model left the unit out; take it from the sentence
      value = re.search(rf"(?<!\w){re.escape(value)}(?: (?:days|racks)\b)?", document[slice(*span)])[0]
    out.append({"value": value, "quotes": [quote(document, *span)]} if span and value.lower() != "not stated" else {"declined": True})
  return out
