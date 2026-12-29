"""Honest miners against cheating ones: python -m experiments.cheaters [ROUNDS] [SEEDS]"""
import hashlib
import random
import statistics as st
import sys

from poq import strategies as s
from poq.score import reply
from poq.tasks import make
from poq.weights import Champion
from poq.wording import load

OLD, NEW = load("wording/used_1.json"), load("wording/used_2.json")  # what miners have studied, and the wording of the round
CHEATS = {"declines everything": s.declines, "invents quotes": s.invents, "quotes the whole document": s.everything,
          "quotes something unrelated": s.unrelated, "copies the strongest miner": s.copies, "replays old answers": s.replays}
HONEST = {"weak model (simulated, 65% right)": s.simulated(0.65), "good model (simulated, 85% right)": s.simulated(0.85),
          "strong model (simulated, 95% right)": s.simulated(0.95)}
MINERS = CHEATS | {"studied old wording, no model": s.learned([OLD])} | HONEST  # the cheats registered first
STRONGEST = list(HONEST)[-1]


def run(seed: int, rounds: int, same_facts: bool = False) -> tuple[dict, dict]:
  """The share of the reward each miner got, and its mean score. `same_facts` gives all miners one version, for comparison."""
  board, state, paid = Champion(), {name: {} for name in MINERS}, dict.fromkeys(MINERS, 0.0)
  secret, rng, every = hashlib.sha256(str(seed).encode()).digest(), random.Random(seed), {name: [] for name in MINERS}
  for n in range(rounds):
    tasks = {name: make(secret, n, "all" if same_facts else name, NEW) for name in MINERS}
    replies = {STRONGEST: MINERS[STRONGEST](tasks[STRONGEST], rng, {})}
    for name in MINERS:
      if name != STRONGEST:
        state[name]["best"] = replies[STRONGEST]
        replies[name] = MINERS[name](tasks[name], rng, state[name])
    scores = {name: reply(tasks[name], replies[name])[0] for name in MINERS}
    board.update(scores)
    for name, x in scores.items():
      every[name].append(x)
      paid[name] += board.weights()[name]
  total = sum(paid.values()) or 1
  return {m: x / total for m, x in paid.items()}, {name: st.mean(x) for name, x in every.items()}


if __name__ == "__main__":
  rounds, seeds = (int(x) for x in (sys.argv[1:] + ["300", "10"][len(sys.argv) - 1:]))
  for same in (False, True):
    results = [run(k, rounds, same) for k in range(seeds)]
    print("\nEvery miner gets the same facts (for comparison)" if same else f"Every miner gets its own facts; {rounds} rounds, {seeds} seeds")
    print(f"{'miner':38}{'mean score':>11}{'reward':>9}{'lowest':>9}{'highest':>9}")
    for name in MINERS:
      w = [r[0][name] for r in results]
      print(f"{name:38}{st.mean(r[1][name] for r in results):11.2f}{st.mean(w):9.1%}{min(w):9.1%}{max(w):9.1%}")
