"""Pays one miner: the champion. A challenger takes its place only by being better, proved over the rounds that both played.

Paying many miners by score rewards whoever runs the most of them. Here an equal copy earns nothing, so running ten costs ten
registrations and brings no more than one. When several miners are equally good, the one that registered first stays."""
from __future__ import annotations

import math
from collections import deque
from statistics import NormalDist

WINDOW, LEAST = 300, 20  # rounds compared, and rounds needed before a challenge counts
FLOOR = 0.2  # a mean below this earns nothing
MARGIN = 0.03  # how much better a challenger must be
CHANCE = 1e-4  # chance of a wrong change in one check of all challengers together


class Champion:
  def __init__(self):
    self.scores: dict[str, deque] = {}  # each round's score and number of questions, in order of registration
    self.champion: str | None = None

  def update(self, scores: dict[str, float], questions: int = 1) -> None:
    """One round, which counts as much as it had questions. Every registered miner is in `scores`; one that did not reply has the lowest score."""
    for gone in set(self.scores) - set(scores):
      del self.scores[gone]
    for miner, s in scores.items():
      self.scores.setdefault(miner, deque(maxlen=WINDOW)).append((s, questions))
    if self.champion not in self.scores or not self._earns(self.champion):
      self.champion = next((m for m in self.scores if self._earns(m)), None)
    rivals = [m for m in self.scores if m != self.champion and self._earns(m)]
    if self.champion and rivals:
      ahead = {m: found for m in rivals if (found := self._ahead(m))}
      need = NormalDist().inv_cdf(1 - CHANCE / max(len(ahead), 1))  # more challengers, more proof; a miner that is behind is no challenger, so weak ones cannot raise the bar
      lead, best = max(((gap - need * error, m) for m, (gap, error) in ahead.items()), default=(0.0, None))
      if lead > MARGIN:
        self.champion = best

  def _earns(self, miner: str) -> bool:
    return len(self.scores[miner]) >= LEAST and self.mean(miner) >= FLOOR

  def mean(self, miner: str) -> float:
    s = self.scores[miner]
    return sum(x * n for x, n in s) / sum(n for _, n in s)

  def _ahead(self, miner: str) -> tuple[float, float] | None:
    """By how much the miner is better, and how uncertain that is, or None if it is not. Rounds are compared in pairs, since both met the same questions."""
    pairs = list(zip(reversed(self.scores[miner]), reversed(self.scores[self.champion])))
    if len(pairs) < LEAST:
      return None
    total = sum(n for (_, n), _ in pairs)
    gap = sum((a - b) * n for (a, n), (b, _) in pairs) / total
    error = math.sqrt(sum((n * (a - b - gap)) ** 2 for (a, n), (b, _) in pairs) * len(pairs) / (len(pairs) - 1)) / total
    return (gap, max(error, 0.02 / math.sqrt(len(pairs)))) if gap > 0 else None

  def weights(self) -> dict[str, float]:
    return {m: float(m == self.champion) for m in self.scores}
