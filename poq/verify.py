"""Checks a proof downloaded from the demo page, on your own computer: python -m poq.verify proof-of-quote.json"""
import json
import sys
from pathlib import Path

from .api import verify

if __name__ == "__main__":
  result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
  wrong = verify(result)
  print(*wrong, f"{len(result['answers'])} answers from {len(result['proof']['replies'])} miners, {len(wrong)} faults", sep="\n")
  sys.exit(bool(wrong))
