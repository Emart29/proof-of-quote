"""One round from start to published record, and the check that anyone can run on such a record: python -m poq.rounds FOLDER [URL]

With the address of a validator's page, the rounds that FOLDER does not have yet are downloaded first."""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

from bittensor.http_auth import AuthError

from .net import Peer, Reply, ask_all, check, question
from .score import reply as score
from .tasks import RULES, commitment, make, mixed, tag
from .weights import Champion


async def play(wallet, validator: str, number: int, peers: list[Peer | str], paper: dict, secret: bytes, block: int, beacon: str, wait: float = 60, local: bool = False) -> dict:
  """Asks and scores every registered miner. `block` holds the promise and `beacon` is the hash that came after it (see `anchor`). `peers` is in order of registration; a miner without an address is its hotkey alone."""
  seed, promise = mixed(secret, beacon), commitment(secret, paper)
  hotkeys = [p.hotkey if isinstance(p, Peer) else p for p in peers]
  tasks = {h: make(seed, number, h, paper) for h in hotkeys}
  replies = await ask_all(wallet, {p: question(tasks[p.hotkey].public(), tag(secret, p.hotkey)) for p in peers if isinstance(p, Peer)}, wait, local)
  miners, count = {}, max((len(t.questions) for t in tasks.values()), default=1)
  for h in hotkeys:
    r = replies.get(h) or Reply(error="no address published")
    miners[h] = {"score": score(tasks[h], r.answers())[0]} | ({"error": r.error} if r.error else {"reply": r.body, "signed": r.signed})
  return {"round": number, "rules": RULES, "validator": validator, "commitment": promise, "block": block, "beacon": beacon, "secret": secret.hex(), "paper": paper, "questions": count, "miners": miners}


def save(record: dict, folder: str | Path) -> Path:
  path = Path(folder) / f"{record['round']:08d}.json"
  path.parent.mkdir(parents=True, exist_ok=True)
  part = path.with_suffix(".part")
  part.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
  part.replace(path)
  return path


def load(folder: str | Path) -> list[dict]:
  return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(folder).glob("*.json"))]


def download(url: str, folder: str | Path) -> int:
  """Gets the published rounds that `folder` does not have yet, and returns how many those were."""
  def get(path: str) -> bytes:
    with urllib.request.urlopen(url.rstrip("/") + path, timeout=60) as r:
      return r.read()
  names = [n for n in json.loads(get("/rounds"))["rounds"] if re.fullmatch(r"\d{8}\.json", n) and not (Path(folder) / n).exists()]
  for n in names:
    save(json.loads(get(f"/rounds/{int(n[:8])}.json")), folder)
  return len(names)


def board(records: list[dict]) -> Champion:
  """The standing after these rounds. The records are the validator's only memory, so it survives a restart and anyone can recompute it."""
  champion = Champion()
  for r in records:
    champion.update({h: m["score"] for h, m in r["miners"].items()}, r["questions"])
  return champion


def faults(record: dict) -> list[str]:
  """What is wrong with a published round, without asking the chain (`anchor` does that). Rebuilds every task from the seed, checks every signature and scores every reply again."""
  secret, paper, out = bytes.fromhex(record["secret"]), record["paper"], []
  seed, promise = mixed(secret, record["beacon"]), commitment(secret, paper)
  if promise != record["commitment"]:
    out.append("the secret and the paper do not match the commitment")
  for h, m in record["miners"].items():
    task, reply = make(seed, record["round"], h, paper, record.get("rules", 1)), Reply(m.get("reply", ""), m.get("signed"), m.get("error", ""))
    if not reply.error:
      try:
        check(reply, question(task.public(), tag(secret, h)), h, record["validator"])
      except AuthError as e:
        out.append(f"{h}: {e}")
    if len(task.questions) != record["questions"]:
      out.append(f"{h}: the number of questions is not the paper's")
    if abs(score(task, reply.answers())[0] - m["score"]) > 1e-9:
      out.append(f"{h}: the score does not follow from the reply")
  return out


if __name__ == "__main__":
  if len(sys.argv) > 2:
    print("downloaded", download(sys.argv[2], sys.argv[1]), "rounds")
  records = load(sys.argv[1])
  wrong = {r["round"]: f for r in records if (f := faults(r))}
  for n, f in wrong.items():
    print("round", n, *f, sep="\n  ")
  print(f"{len(records)} rounds, {len(wrong)} with faults; champion: {board(records).champion}")
  sys.exit(bool(wrong))
