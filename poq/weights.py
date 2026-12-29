"""Turns round scores into weights."""
from __future__ import annotations

ALPHA = 0.1  # share of the newest round in the moving average
FLOOR = 0.2  # average below this earns nothing
POWER = 3  # better miners earn more than their share


class Average:
  def __init__(self):
    self.value: dict[str, float] = {}

  def update(self, scores: dict[str, float]) -> None:
    """Newcomers start from zero, so one lucky round pays little."""
    for miner, s in scores.items():
      self.value[miner] = (1 - ALPHA) * self.value.get(miner, 0.0) + ALPHA * s

  def weights(self) -> dict[str, float]:
    raw = {m: max(0.0, v - FLOOR) ** POWER for m, v in self.value.items()}
    total = sum(raw.values())
    return {m: x / total if total else 0.0 for m, x in raw.items()}
