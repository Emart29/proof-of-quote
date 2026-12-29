"""Two attacks on the first design, and what they earn now: python -m experiments.attacks"""
import hashlib
import random
import statistics as st

from poq import strategies as s
from poq.score import reply
from poq.tasks import make
from poq.weights import Champion
from poq.wording import load

PACKS = [load(f"wording/used_{n}.json") for n in (1, 2)]
SECRET = hashlib.sha256(b"attacks").digest()


def studied(rounds=200):
  """A miner without a model that knows some packs, met with wording it knows and wording it does not."""
  for a in (0, 1):
    play = s.learned([PACKS[a]])
    for b in (0, 1):
      marks = [reply(task, play(task, None, {}))[0] for n in range(rounds) for task in [make(SECRET, n, "m", PACKS[b])]]
      print(f"studied pack {a + 1}, met pack {b + 1}: mean score {st.mean(marks):.2f}")


def by_score(scores, average, power=3, floor=0.2):
  """The first design: a moving average, paid by its third power."""
  for m, x in scores.items():
    average[m] = 0.9 * average.get(m, 0.0) + 0.1 * x
  raw = {m: max(0.0, v - floor) ** power for m, v in average.items()}
  return {m: x / (sum(raw.values()) or 1) for m, x in raw.items()}


def crowd(copies, seed, rounds=300, rivals=4, skill=0.85, better=None):
  """An operator with some miners against single rivals of the same skill; each owner registers at a random moment, copies together."""
  rng = random.Random(seed)
  owners = [[f"rival {n}"] for n in range(rivals)] + [[f"operator {n}" for n in range(copies)]]
  rng.shuffle(owners)
  names, board, average, paid = [m for x in owners for m in x], Champion(), {}, [0.0, 0.0]
  if better:
    names.append("better")
  changes, last, won = 0, None, None
  play = {m: s.simulated(better if m == "better" else skill) for m in names}
  for n in range(rounds):
    scores = {m: reply(task, play[m](task, rng, {}))[0] for m in names for task in [make(SECRET + bytes([seed]), n, m, PACKS[1])]}
    old = by_score(scores, average)
    board.update(scores)
    new = board.weights()
    for k, w in enumerate((old, new)):
      paid[k] += sum(x for m, x in w.items() if m.startswith("operator")) / rounds
    changes += last is not None and board.champion != last
    last = board.champion
    if last == "better" and won is None:
      won = n + 1
  return *paid, changes, won


if __name__ == "__main__":
  from concurrent.futures import ProcessPoolExecutor
  studied()
  seeds = range(40)
  with ProcessPoolExecutor() as pool:
    for copies in (1, 2, 5, 10):
      r = list(pool.map(crowd, [copies] * len(seeds), seeds))
      print(f"operator with {copies:2} of {copies + 4} equal miners: first design {st.mean(x[0] for x in r):.0%}, champion {st.mean(x[1] for x in r):.0%} of the reward; "
            f"{sum(x[2] for x in r)} changes of champion in {len(seeds) * 300} rounds")
    for skill in (0.88, 0.90, 0.95):
      r = [x[3] for x in pool.map(crowd, [1] * 20, seeds[:20], [300] * 20, [4] * 20, [0.85] * 20, [skill] * 20)]
      hit = [x for x in r if x]
      print(f"a better miner ({skill:.0%} right against 85%), registered last: champion in {len(hit)} of 20 runs" + (f", after {st.median(hit):.0f} rounds (median)" if hit else ""))
