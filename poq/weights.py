"""Pays one miner: the champion. A challenger takes its place only by being better, proved over the rounds that both played.

Paying many miners by score rewards whoever runs the most of them. Here an equal copy earns nothing, so running ten costs ten
registrations and brings no more than one. When several miners are equally good, the one that registered first stays."""
from __future__ import annotations

import math
from collections import deque
from statistics import NormalDist, fmean, stdev

WINDOW, LEAST = 300, 20  # rounds compared, and rounds needed before a challenge counts
FLOOR = 0.2  # a mean below this earns nothing
MARGIN = 0.03  # how much better a challenger must be
CHANCE = 1e-4  # chance of a wrong change in one check of all challengers together


class Champion:
  def __init__(self):
    self.scores: dict[str, deque] = {}  # in order of registration
    self.champion: str | None = None

  def update(self, scores: dict[str, float]) -> None:
    """One round. Every registered miner is in `scores`; one that did not reply has the lowest score."""
    for gone in set(self.scores) - set(scores):
      del self.scores[gone]
    for miner, s in scores.items():
      self.scores.setdefault(miner, deque(maxlen=WINDOW)).append(s)
    if self.champion not in self.scores or not self._earns(self.champion):
      self.champion = next((m for m in self.scores if self._earns(m)), None)
    rivals = [m for m in self.scores if m != self.champion and self._earns(m)]
    if self.champion and rivals:
      need = NormalDist().inv_cdf(1 - CHANCE / len(rivals))  # more challengers, more proof
      lead, best = max((self._lead(m, need), m) for m in rivals)
      if lead > MARGIN:
        self.champion = best

  def _earns(self, miner: str) -> bool:
    s = self.scores[miner]
    return len(s) >= LEAST and fmean(s) >= FLOOR

  def _lead(self, miner: str, need: float) -> float:
    """The least by which the miner is better, given the spread. Rounds are compared in pairs, since both met the same questions."""
    pairs = list(zip(reversed(self.scores[miner]), reversed(self.scores[self.champion])))
    gaps = [a - b for a, b in pairs]
    return fmean(gaps) - need * max(stdev(gaps), 0.02) / math.sqrt(len(gaps)) if len(gaps) >= LEAST else -1.0

  def weights(self) -> dict[str, float]:
    return {m: float(m == self.champion) for m in self.scores}
