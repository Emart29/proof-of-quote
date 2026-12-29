"""Tests one wording pack: python -m experiments.pack PACK.json ROUNDS [STUDIED.json ...]

Code without a model studies the other packs and must fail on this one. If POQ_MODEL_URL is set, a miner with that model must do well."""
import collections
import os
import statistics
import sys

from poq import miner, writer
from poq.score import reply
from poq.strategies import learned
from poq.tasks import make
from poq.wording import load, problems

pack, rounds, studied = load(sys.argv[1]), int(sys.argv[2]), [load(p) for p in sys.argv[3:]]
print("problems", problems(pack, studied))
if studied:
  play = learned(studied)
  tasks = [make(b"pack", n, "miner", pack) for n in range(400)]
  print("no model, studied the others: %.2f" % statistics.mean(reply(t, play(t, None, {}))[0] for t in tasks))
if os.environ.get("POQ_MODEL_URL"):
  ask = writer.server(os.environ["POQ_MODEL_URL"], os.environ.get("POQ_MODEL", "default"), os.environ.get("POQ_MODEL_KEY", ""))
  marks, reasons = [], collections.Counter()
  for n in range(rounds):
    task = make(b"model", n, "miner", pack)
    given = miner.answers(task.public(), ask)
    mark, why = reply(task, given)
    marks.append(mark)
    reasons.update(why)
    print("round", n, "%.2f" % mark, flush=True)
    for q, a, y in zip(task.questions, given, why):
      if y not in ("proved", "declined, rightly"):
        print("  ", y, "|", q.text, "|", q.value, "|", a.get("value", "declined"), "|", a.get("quotes", [{}])[0].get("text", ""), "| right:", task.document[q.start:q.end] if q.value else "", flush=True)
  print("model miner: mean %.2f" % statistics.mean(marks), dict(reasons))
