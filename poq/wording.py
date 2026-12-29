"""Wording for the documents. A pack is used for one round, then published and never used again.

`poq/writer.py` has a language model write a pack, and `problems` rejects a bad one by code. The model only words the sentences: the
facts, the right answers and the scores never depend on it. The hash of the pack goes out before the round with the seed's."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

MEANS = {  # what each fact is, for the writer; facts in pairs share the same kind of value, so its look does not give the answer away
  "notice": "days of notice needed to end the agreement", "payment": "days allowed to pay a bill",
  "fee": "price per year in dollars", "deposit": "refundable deposit in dollars",
  "owner": "person who runs the site now", "reviewer": "person who approved the security review",
  "audit": "date of the latest inspection", "expiry": "date the lease ends",
  "uptime": "share of time the service worked, as a percentage", "discount": "volume discount, as a percentage",
  "capacity": "the most racks that fit", "installed": "racks standing there now"}
ALIKE = 0.6  # share of words that a sentence may have in common with a published one


def load(path: str | Path) -> dict:
  return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(pack: dict) -> str:
  return hashlib.sha256(json.dumps(pack, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _words(text: str) -> set[str]:
  return set(re.findall(r"[a-z]+", re.sub(r"\{[sv]\}", " ", text).lower()))


def fault(kind: str, text) -> str | None:
  """What is wrong with the form of one sentence or question."""
  if not isinstance(text, str) or text.count("{s}") != 1 or text.count("{v}") != (kind != "asks") or re.search(r"[{}]", re.sub(r"\{[sv]\}", "", text)):
    return "wrong places for site and value"
  if not re.fullmatch(r"[^\n]{10,200}[?]" if kind == "asks" else r"[^\n]{15,200}[.]", text) or re.search(r"[.?!]\s", text):
    return "not one full sentence" if kind != "asks" else "not one question"
  if re.search(r"\d", text):
    return "holds a number of its own"
  if re.search(r"\$\{v\}|\{v\}\s?(?:%|percent|days?\b|dollars|racks?\b|s\b)", text, re.I):
    return "repeats the unit"
  return None


def like(text: str, others) -> str | None:
  """A sentence among the others that has nearly the same words."""
  w = _words(text)
  return next((y for y in others if len(w & _words(y)) / max(len(w | _words(y)), 1) > ALIKE), None)


def sentences(packs) -> list[str]:
  return [x for p in packs for f in p.values() for kind in ("says", "nots", "asks") for x in f[kind]]


def problems(pack: dict, published: list[dict] = ()) -> list[str]:
  """Why a pack cannot be used; empty when it can. Meaning is not checked here: code cannot do that."""
  out, seen = [], sentences(published)
  for fact in MEANS:
    entry = pack.get(fact)
    if not isinstance(entry, dict) or any(not isinstance(entry.get(k), list) or not entry[k] for k in ("says", "asks", "nots")):
      out.append(f"{fact}: incomplete")
      continue
    for kind in ("says", "nots", "asks"):
      for x in entry[kind]:
        wrong = fault(kind, x) or ("too close to a published sentence" if like(x, seen) else None)
        if wrong:
          out.append(f"{fact}: {wrong}: {x}")
  return out
