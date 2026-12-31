"""Makes a round's document, questions and hidden answers from a secret seed and an unpublished paper (see `papers`).

Every miner gets the same document with its own facts: same sentences, questions and gaps, other values. Copying a value from another
miner is therefore wrong, while the difficulty stays equal. The gaps are shared because miners that compare documents could otherwise see
which lines are true: only those would be missing from some of them. For the same reason true and false values move alike from one miner to the next. The seed is a secret mixed with a later
block's hash. The validator publishes one hash of the secret and the paper before that block, and both after the round, so anyone can
rebuild the tasks and check the scores."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

from .papers import digest, usual, value

MOST = 8  # questions about one document, in a round or from a customer
SILENT = 0.25  # how often the document does not say
RULES = 3  # published rounds name the rules they were made by, and are still checked by those:
# 1: each miner had its own gaps, and only true money and dates moved together
# 2: shared gaps; false money and dates moved together too, but by another factor than the true ones, so two documents showed two groups
# 3: all money moves by one factor and all dates by one number of days, true and false alike
DECOYS = 0.75  # how often a fact comes with a value that does not hold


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


def commitment(secret: bytes, paper: dict) -> str:
  return hashlib.sha256(b"proof-of-quote" + secret + digest(paper).encode()).hexdigest()


def mixed(secret: bytes, beacon: str) -> bytes:
  """The round's seed: the validator's secret and the hash of a block made after the validator had committed to that secret."""
  return hashlib.sha256(b"proof-of-quote seed" + secret + bytes.fromhex(beacon.removeprefix("0x"))).digest()


def _random(seed: bytes, *parts) -> random.Random:
  return random.Random(hashlib.sha256(seed + "|".join(map(str, parts)).encode()).digest())


def tag(secret: bytes, miner: str) -> str:
  """Goes with a scored question and looks random. Once the secret is published it shows which round the question belongs to."""
  return hashlib.sha256(secret + b"tag" + miner.encode()).hexdigest()


def make(seed: bytes, round_number: int, miner: str, paper: dict, rules: int = RULES) -> Task:
  """One miner's version. `common` draws what all miners share, `own` draws this miner's values."""
  common, own = _random(seed, round_number), _random(seed, round_number, miner)
  facts = paper["facts"]
  asked = common.sample(sorted(facts), common.randint(1, MOST))
  decoys = {name for name in sorted(facts) if common.random() < DECOYS}
  silent = {name for name in asked if (own if rules == 1 else common).random() < SILENT}
  if rules >= 3:
    apart = _random(seed, round_number, "apart")  # what the false lines start from: drawn once, the same for every miner
    start = {(part, name): f["like"] if part == "says" or f["kind"] not in ("money", "date") else value(f["kind"], f["like"], apart, paper["names"]) for part in ("says", "not") for name, f in sorted(facts.items())}
    for _ in range(300):  # a move that keeps all values different; drawing single ones again would set them apart from the rest
      move = own.uniform(0.6, 1.7), own.randrange(-300, 300)
      moved = [value(facts[name]["kind"], x, own, paper["names"], move) for (_, name), x in start.items() if facts[name]["kind"] in ("money", "date")]
      if len(set(moved)) == len(moved):
        break
    moves = {"says": move, "not": move}
  else:
    start = {(part, name): f["like"] for part in ("says", "not") for name, f in facts.items()}
    moves = {part: (own.uniform(0.6, 1.7), own.randrange(-300, 300)) for part in (("says",) if rules == 1 else ("says", "not"))}
  used, held = set(), {}
  for part in ("says", "not"):
    for name in sorted(facts):
      kind, like = facts[name]["kind"], start[part, name]
      v = value(kind, like, own, paper["names"], moves.get(part))
      tries = 0
      while v in used:  # no value stands for two things
        tries += 1
        v = value(kind, like if tries < 1000 else usual(kind, like), own, paper["names"])  # some, such as 2:30 at night, leave a single choice
      used.add(v)
      held[part, name] = v
  text, where = paper["title"] + "\n\n", {}
  for s in paper["sections"]:
    before = len(text)
    text += s["heading"] + "\n"
    start = len(text)
    for x in s["lines"]:
      if isinstance(x, dict):
        (part, name), = x.items()
        if name in silent if part == "says" else name not in decoys:
          continue
        x = facts[name][part].replace("{v}", held[part, name])
        text += "- " * bool(s.get("list"))
        if part == "says":
          where[name] = held[part, name], len(text), len(text) + len(x)
      else:
        text += "- " * bool(s.get("list"))
      text += x + ("\n" if s.get("list") else " ")
    text = text.rstrip() + "\n\n" if len(text) > start else text[:before]
  return Task(text.rstrip(), [Question(facts[name]["asks"], *where.get(name, (None, -1, -1))) for name in asked])
