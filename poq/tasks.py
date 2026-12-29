"""Makes a round's document, questions and hidden answers from a secret seed.

Every miner gets the same document with its own facts: same sentences and questions, other values and other gaps. Copying an answer
from another miner therefore gives a wrong value, while the difficulty stays equal. The validator publishes the seed's hash before the
round and the seed after it, so anyone can rebuild the tasks and check the scores."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

SITES = "Arden Bexley Corvane Dunmore Elstow Farrow Garston Hexham Ivel Jarrow Kelby Lowick Marden Norley Orrell Penrith".split()
PEOPLE = "Ada Obi,Ben Hale,Chidi Eze,Dana Roth,Efe Bello,Femi Cole,Grace Lum,Hana Sato,Ife Ade,Jonas Weir,Kemi Dada,Lars Holm".split(",")
MONTHS = "January February March April May June July August September October November December".split()

# name, how a value is made, sentences that state it, questions that ask for it in other words
FACTS = [
  ("notice", lambda r: f"{r.randrange(14, 120)} days",
   ["Either party may end the {s} agreement by giving {v} of written notice.", "The {s} agreement can be terminated on {v} written notice."],
   ["How far ahead must someone say they are leaving the {s} contract?", "What warning period applies before the {s} contract can be cancelled?"]),
  ("fee", lambda r: f"${r.randrange(1200, 98000, 50):,}",
   ["The annual charge for {s} was set at {v}.", "{s} is billed {v} per year."],
   ["What does {s} cost over twelve months?", "How much is paid for {s} every year?"]),
  ("owner", lambda r: r.choice(PEOPLE),
   ["{v} is accountable for operations at {s}.", "Day-to-day responsibility for {s} rests with {v}."],
   ["Who runs {s}?", "Which person is in charge of {s}?"]),
  ("audit", lambda r: f"{r.randrange(1, 28)} {r.choice(MONTHS)} {r.randrange(2023, 2027)}",
   ["Inspectors last visited {s} on {v}.", "The most recent inspection of {s} took place on {v}."],
   ["When was {s} last audited?", "On what date was {s} most recently checked?"]),
  ("uptime", lambda r: f"{r.randrange(9500, 9999) / 100:.2f}%",
   ["Availability at {s} averaged {v} over the period.", "{s} recorded availability of {v}."],
   ["What share of the time was {s} up?", "How reliable was service at {s}, as a percentage?"]),
  ("capacity", lambda r: f"{r.randrange(40, 900)} racks",
   ["The {s} hall holds {v}.", "Floor space at {s} is sufficient for {v}."],
   ["How much equipment fits at {s}?", "What is the maximum installation size at {s}?"])]
OLD = {"notice": "An earlier draft for {s} proposed {v}, which was not adopted.", "fee": "The offer for {s} that the board rejected was {v}.",
       "owner": "{v} looked after {s} until the reorganisation and has since left.", "audit": "A visit to {s} planned for {v} was cancelled.",
       "uptime": "The target for {s}, which was missed, was {v}.", "capacity": "A proposal to enlarge {s} to {v} was dropped."}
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


def commitment(seed: bytes) -> str:
  return hashlib.sha256(b"proof-of-quote" + seed).hexdigest()


def _random(seed: bytes, *parts) -> random.Random:
  return random.Random(hashlib.sha256(seed + "|".join(map(str, parts)).encode()).digest())


def make(seed: bytes, round_number: int, miner: str, sites: int = 6, asked: int = 8, unanswerable: float = 0.25) -> Task:
  """One miner's version. `shared` draws what all miners have in common, `own` draws this miner's facts."""
  shared, own = _random(seed, round_number), _random(seed, round_number, miner)
  places = shared.sample(SITES, sites)
  picked = shared.sample([(s, k) for s in places for k in range(len(FACTS))], asked)
  silent = set(own.sample(picked, round(asked * unanswerable)))
  rows = []
  for s in places:
    for k, (name, value, says, _) in enumerate(FACTS):
      v, sentence, old = value(own), shared.choice(says), value(own)
      while old == v:
        old = value(own)
      if (s, k) not in silent:
        rows.append(((s, k, v), sentence.format(s=s, v=v)))
      if (s, k) in picked:
        rows.append((None, OLD[name].format(s=s, v=old)))  # a value that looks right and is not
  rows += [(None, shared.choice(FILLER)) for _ in range(sites)]
  own.shuffle(rows)
  text, where = "", {}
  for n, (fact, sentence) in enumerate(rows):
    if fact:
      where[fact[:2]] = (fact[2], len(text), len(text) + len(sentence))
    text += sentence + ("\n\n" if n % 5 == 4 else " ")
  asks = {p: shared.choice(FACTS[p[1]][3]).format(s=p[0]) for p in picked}
  return Task(text.rstrip(), [Question(asks[p], *where.get(p, (None, -1, -1))) for p in picked])
