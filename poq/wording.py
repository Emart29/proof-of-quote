"""Wording for the documents. A pack is used for one round, then published and never used again.

The validator has any language model write a pack with `request`, and `problems` rejects a bad one by code. The model only words the
sentences: the facts, the right answers and the scores never depend on it. The hash of the pack goes out before the round with the seed's."""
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


def request(says: int = 2, asks: int = 2, nots: int = 1) -> str:
  """The message for the model that writes a pack."""
  return (f"Write JSON with one entry for each fact below: {{fact: {{\"says\": [{says} sentences that state it], \"asks\": [{asks} questions that "
          f"ask for it in other words], \"nots\": [{nots} sentence with a value of the same kind that is NOT the answer, because it was "
          "refused, replaced or planned only]}}. Use {s} for the site and {v} for the value, each exactly once in says and nots, and only {s} in "
          "asks. Vary the style. Do not reuse common contract phrases.\n" + "\n".join(f"{k}: {v}" for k, v in MEANS.items()))


def _words(text: str) -> set[str]:
  return set(re.findall(r"[a-z]+", re.sub(r"\{[sv]\}", " ", text).lower()))


def problems(pack: dict, published: list[dict] = ()) -> list[str]:
  """Why a pack cannot be used; empty when it can. Meaning is not checked here: code cannot do that."""
  out, seen = [], [(_words(x), x) for p in published for f in p.values() for kind in ("says", "nots", "asks") for x in f[kind]]
  for fact in MEANS:
    entry = pack.get(fact)
    if not isinstance(entry, dict) or any(not isinstance(entry.get(k), list) or not entry[k] for k in ("says", "asks", "nots")):
      out.append(f"{fact}: incomplete")
      continue
    for kind in ("says", "nots", "asks"):
      for x in entry[kind]:
        if not isinstance(x, str) or x.count("{s}") != 1 or x.count("{v}") != (kind != "asks") or re.search(r"[{}]", re.sub(r"\{[sv]\}", "", x)):
          out.append(f"{fact}: wrong places for site and value: {x}")
          continue
        w = _words(x)
        like = next((y for v, y in seen if len(w & v) / max(len(w | v), 1) > ALIKE), None)
        if like:
          out.append(f"{fact}: too close to a published sentence: {x}")
  return out
