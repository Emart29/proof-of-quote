"""Attacks the present design does not stop, measured: python -m experiments.open_problems"""
import hashlib
import random
import re

from poq import strategies as s
from poq.score import reply
from poq.tasks import FACTS, make
from poq.weights import Average


def templates(task, rng, seen):
  """Has read our public sentence patterns, so it needs no language model at all."""
  out = []
  for q in task.questions:
    place = kind = None
    for k, (_, _, _, asks) in enumerate(FACTS):
      for a in asks:
        m = re.fullmatch(re.escape(a).replace(r"\{s\}", "(.+)"), q.text)
        if m:
          place, kind = m[1], k
    found = None
    for say in FACTS[kind][2]:
      found = found or re.search(re.escape(say.format(s=place, v="VALUE")).replace("VALUE", r"([\w $,%.]+?)"), task.document)
    out.append({"value": found[1], "quotes": [s.quote(task.document, *found.span())]} if found else {"declined": True})
  return out


def shares(miners, rounds=100):
  secret, rng, average = hashlib.sha256(b"open").digest(), random.Random(5), Average()
  for n in range(rounds):
    average.update({name: reply(task, play(task, rng, {}))[0] for name, play in miners.items() for task in [make(secret, n, name)]})
  return average.weights(), average.value


if __name__ == "__main__":
  others = {f"rival {n}": s.simulated(0.85) for n in range(4)}
  for copies in (1, 2, 5, 10):
    w, _ = shares(others | {f"operator {n}": s.simulated(0.85) for n in range(copies)})
    print(f"one operator with {copies:2} equal miners against 4 equal rivals: {sum(x for m, x in w.items() if m.startswith('operator')):.0%} of the reward")
  print(f"a miner that knows our sentence patterns, without any model: mean score {shares({'templates': templates})[1]['templates']:.2f}")
