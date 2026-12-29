"""Honest miners against cheating ones: python -m experiments.cheaters [ROUNDS] [SEEDS]"""
import hashlib
import random
import statistics as st
import sys

from poq import strategies as s
from poq.score import reply
from poq.tasks import make
from poq.weights import Average

HONEST = {"strong model (simulated, 95% right)": s.simulated(0.95), "good model (simulated, 85% right)": s.simulated(0.85),
          "weak model (simulated, 65% right)": s.simulated(0.65), "keyword search (real code)": s.keyword}
CHEATS = {"declines everything": s.declines, "invents quotes": s.invents, "quotes the whole document": s.everything,
          "quotes something unrelated": s.unrelated, "copies the best miner": s.copies, "replays old answers": s.replays}


def run(seed: int, rounds: int, same_facts: bool = False) -> tuple[dict, dict]:
  """Weights and mean scores after some rounds. `same_facts` gives all miners one version, to show what the separate versions prevent."""
  miners, average, state = HONEST | CHEATS, Average(), {name: {} for name in HONEST | CHEATS}
  secret, rng, every = hashlib.sha256(str(seed).encode()).digest(), random.Random(seed), {name: [] for name in miners}
  for n in range(rounds):
    tasks = {name: make(secret, n, "all" if same_facts else name) for name in miners}
    first = next(iter(HONEST))
    replies = {first: miners[first](tasks[first], rng, state[first])}
    for name in miners:
      if name != first:
        state[name]["best"] = replies[first]
        replies[name] = miners[name](tasks[name], rng, state[name])
    scores = {name: reply(tasks[name], replies[name])[0] for name in miners}
    average.update(scores)
    for name, x in scores.items():
      every[name].append(x)
  return average.weights(), {name: st.mean(x) for name, x in every.items()}


if __name__ == "__main__":
  rounds, seeds = (int(x) for x in (sys.argv[1:] + ["100", "10"][len(sys.argv) - 1:]))
  for same in (False, True):
    results = [run(k, rounds, same) for k in range(seeds)]
    print("\nEvery miner gets the same facts (for comparison)" if same else f"Every miner gets its own facts; {rounds} rounds, {seeds} seeds")
    print(f"{'miner':38}{'mean score':>11}{'reward':>9}{'lowest':>9}{'highest':>9}")
    for name in HONEST | CHEATS:
      w = [r[0][name] for r in results]
      print(f"{name:38}{st.mean(r[1][name] for r in results):11.2f}{st.mean(w):9.1%}{min(w):9.1%}{max(w):9.1%}")
