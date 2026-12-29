"""One round from start to published record, and the check that anyone can run on such a record: python -m poq.rounds FOLDER"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from bittensor.http_auth import AuthError

from .net import Peer, Reply, ask_all, check, question
from .score import reply as score
from .tasks import commitment, make
from .weights import Champion


async def play(wallet, validator: str, number: int, peers: list[Peer | str], pack: dict, wait: float = 60, local: bool = False, seed: bytes | None = None) -> dict:
  """Asks and scores every registered miner. `peers` is in order of registration; a miner without an address is its hotkey alone."""
  seed = seed or os.urandom(32)
  promise = commitment(seed, pack)
  hotkeys = [p.hotkey if isinstance(p, Peer) else p for p in peers]
  tasks = {h: make(seed, number, h, pack) for h in hotkeys}
  replies = await ask_all(wallet, {p: question(tasks[p.hotkey].public(), number, promise) for p in peers if isinstance(p, Peer)}, wait, local)
  miners = {}
  for h in hotkeys:
    r = replies.get(h) or Reply(error="no address published")
    miners[h] = {"score": score(tasks[h], r.answers())[0]} | ({"error": r.error} if r.error else {"reply": r.body, "signed": r.signed})
  return {"round": number, "validator": validator, "commitment": promise, "seed": seed.hex(), "pack": pack, "miners": miners}


def save(record: dict, folder: str | Path) -> Path:
  path = Path(folder) / f"{record['round']:08d}.json"
  path.parent.mkdir(parents=True, exist_ok=True)
  part = path.with_suffix(".part")
  part.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
  part.replace(path)
  return path


def load(folder: str | Path) -> list[dict]:
  return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(folder).glob("*.json"))]


def board(records: list[dict]) -> Champion:
  """The standing after these rounds. The records are the validator's only memory, so it survives a restart and anyone can recompute it."""
  champion = Champion()
  for r in records:
    champion.update({h: m["score"] for h, m in r["miners"].items()})
  return champion


def faults(record: dict) -> list[str]:
  """What is wrong with a published round. Rebuilds every task from the seed, checks every signature and scores every reply again."""
  seed, pack, out = bytes.fromhex(record["seed"]), record["pack"], []
  promise = commitment(seed, pack)
  if promise != record["commitment"]:
    out.append("the seed and the wording do not match the commitment")
  for h, m in record["miners"].items():
    task, reply = make(seed, record["round"], h, pack), Reply(m.get("reply", ""), m.get("signed"), m.get("error", ""))
    if not reply.error:
      try:
        check(reply, question(task.public(), record["round"], promise), h, record["validator"])
      except AuthError as e:
        out.append(f"{h}: {e}")
    if abs(score(task, reply.answers())[0] - m["score"]) > 1e-9:
      out.append(f"{h}: the score does not follow from the reply")
  return out


if __name__ == "__main__":
  records = load(sys.argv[1])
  wrong = {r["round"]: f for r in records if (f := faults(r))}
  for n, f in wrong.items():
    print("round", n, *f, sep="\n  ")
  print(f"{len(records)} rounds, {len(wrong)} with faults; champion: {board(records).champion}")
  sys.exit(bool(wrong))
