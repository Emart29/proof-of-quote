"""Makes a round's document, questions and hidden answers from a secret seed and an unpublished wording pack.

Every miner gets the same document with its own facts: same sentences and questions, other values and other gaps. Copying an answer
from another miner therefore gives a wrong value, while the difficulty stays equal. The seed is a secret mixed with a later
block's hash. The validator publishes one hash of the secret and the pack before that block, and both after the round, so anyone can
rebuild the tasks and check the scores."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

from .wording import MEANS, digest

SITES = "Arden Bexley Corvane Dunmore Elstow Farrow Garston Hexham Ivel Jarrow Kelby Lowick Marden Norley Orrell Penrith".split()
PEOPLE = "Ada Obi,Ben Hale,Chidi Eze,Dana Roth,Efe Bello,Femi Cole,Grace Lum,Hana Sato,Ife Ade,Jonas Weir,Kemi Dada,Lars Holm".split(",")
MONTHS = "January February March April May June July August September October November December".split()
days = lambda r: f"{r.randrange(14, 120)} days"
dollars = lambda r: f"${r.randrange(1200, 98000, 50):,}"
person = lambda r: r.choice(PEOPLE)
date = lambda r: f"{r.randrange(1, 28)} {r.choice(MONTHS)} {r.randrange(2023, 2030)}"
share = lambda r: f"{r.randrange(100, 9999) / 100:.2f}%"
racks = lambda r: f"{r.randrange(40, 900)} racks"
VALUES = {"notice": days, "payment": days, "fee": dollars, "deposit": dollars, "owner": person, "reviewer": person, "audit": date,
          "expiry": date, "uptime": share, "discount": share, "capacity": racks, "installed": racks}
assert list(VALUES) == list(MEANS)
FILLER = ["The working group met twice and recorded no objections.", "Figures are rounded and were agreed with the finance team.",
          "Terms not defined here have the meaning given in the framework agreement.", "No further action was required at the time of writing."]


@dataclass
class Question:
  text: str
  value: str | None = None  # None: the document does not say
  start: int = -1  # where the sentence that states the value sits
  end: int = -1


@dataclass
class Task:
  document: str
  questions: list[Question] = field(default_factory=list)

  def public(self) -> dict:
    """What a miner receives."""
    return {"document": self.document, "questions": [q.text for q in self.questions]}


def commitment(secret: bytes, pack: dict) -> str:
  return hashlib.sha256(b"proof-of-quote" + secret + digest(pack).encode()).hexdigest()


def mixed(secret: bytes, beacon: str) -> bytes:
  """The round's seed: the validator's secret and the hash of a block made after the validator had committed to that secret."""
  return hashlib.sha256(b"proof-of-quote seed" + secret + bytes.fromhex(beacon.removeprefix("0x"))).digest()


def _random(seed: bytes, *parts) -> random.Random:
  return random.Random(hashlib.sha256(seed + "|".join(map(str, parts)).encode()).digest())


def make(seed: bytes, round_number: int, miner: str, pack: dict, sites: int = 4, asked: int = 8, unanswerable: float = 0.25) -> Task:
  """One miner's version. `common` draws what all miners share, `own` draws this miner's facts."""
  common, own = _random(seed, round_number), _random(seed, round_number, miner)
  places = common.sample(SITES, sites)
  picked = common.sample([(s, k) for s in places for k in VALUES], asked)
  silent, rows = set(own.sample(picked, round(asked * unanswerable))), []
  for s in places:
    for k, value in VALUES.items():
      v, sentence, old, other = value(own), common.choice(pack[k]["says"]), value(own), common.choice(pack[k]["nots"])
      while old == v:
        old = value(own)
      if (s, k) not in silent:
        rows.append(((s, k, v), _fill(sentence, s, v)))
      if (s, k) in picked:
        rows.append((None, _fill(other, s, old)))  # a value that looks right and is not
  rows += [(None, common.choice(FILLER)) for _ in range(sites)]
  own.shuffle(rows)
  text, where = "", {}
  for n, (fact, sentence) in enumerate(rows):
    if fact:
      where[fact[:2]] = (fact[2], len(text), len(text) + len(sentence))
    text += sentence + ("\n\n" if n % 5 == 4 else " ")
  asks = {p: _fill(common.choice(pack[p[1]]["asks"]), p[0]) for p in picked}
  return Task(text.rstrip(), [Question(asks[p], *where.get(p, (None, -1, -1))) for p in picked])


def _fill(sentence: str, site: str, value: str = "") -> str:
  return sentence.replace("{s}", site).replace("{v}", value)
