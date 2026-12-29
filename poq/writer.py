"""Has a language model write the wording for a round: python -m poq.writer OUT.json [PUBLISHED.json ...]

Works with any server that speaks the OpenAI chat format. POQ_MODEL_URL (ending in /v1), POQ_MODEL and, if needed, POQ_MODEL_KEY say which.
Code checks the form of every sentence. Then a reader, a model that sees only sentences and a question, must pick the right value out of
four that look alike. Wording that it cannot answer from is thrown away, so an unclear sentence never costs an honest miner points."""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable

from .wording import MEANS, fault, like, load, problems, sentences

Ask = Callable[[str, float], str]  # message and temperature in, reply out
NEED = {"says": 2, "nots": 1, "asks": 2}
PAIRS = dict(zip(list(MEANS)[::2], list(MEANS)[1::2]))
PAIRS |= {b: a for a, b in PAIRS.items()}
STYLES = ["a caretaker's handover note", "a newsletter for staff", "minutes of a meeting", "an engineer's logbook", "a friendly letter to a colleague",
          "a briefing for a new manager", "a blunt internal memo", "a phone call written down", "answers to frequent questions", "a guide for visitors"]
MISSED = ["was asked for and refused", "was true earlier and is not any more", "was planned and never happened", "was a mistake that has been corrected"]
VALUES = {"notice": ["45 days", "62 days", "31 days", "88 days"], "fee": ["$12,400", "$9,150", "$33,700", "$20,050"],
          "owner": ["Ada Obi", "Lars Holm", "Dana Roth", "Femi Cole"], "audit": ["3 May 2025", "19 March 2026", "8 October 2027", "21 June 2024"],
          "uptime": ["97.12%", "41.80%", "88.35%", "12.06%"], "capacity": ["310 racks", "145 racks", "520 racks", "78 racks"]}
VALUES |= {b: VALUES[a] for a, b in PAIRS.items() if a in VALUES}


def server(url: str, model: str, key: str = "", wait: float = 180) -> Ask:
  def ask(message: str, temperature: float) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": message}], "temperature": temperature, "max_tokens": 400}
    head = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {key}"} if key else {})
    for n in range(3):
      try:
        with urllib.request.urlopen(urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), head), timeout=wait) as r:
          return json.load(r)["choices"][0]["message"]["content"] or ""
      except OSError:
        if n == 2:
          raise
        time.sleep(2 ** n)
  return ask


def request(fact: str, kind: str, count: int, rng: random.Random) -> str:
  """The message that asks for sentences of one kind about one fact."""
  example = VALUES[fact][0]
  if kind == "asks":
    what = f"questions that ask for this fact: {MEANS[fact]}. A question must not be mistaken for one about this other fact: {MEANS[PAIRS[fact]]}. Write {{s}} where the name of the site goes, a place such as Norley, once in each question. Do not give the value"
  else:
    what = (f"sentences that state this fact about a site: {MEANS[fact]}" if kind == "says" else
            f"sentences about this fact: {MEANS[fact]}. Each must give a value that {rng.choice(MISSED)}, and must make plain that it is not the value that holds now")
    what += f". Write {{s}} where the name of the site goes, a place such as Norley, and {{v}} where the value goes, each once in each sentence. The value already carries its unit, for example \"{example}\", so do not add one, and do not add an s after {{v}}. Use no other numbers"
  return f"Write {count} different {what}. Write in the style of {rng.choice(STYLES)}, in clear everyday words that say exactly this and nothing vague, each built differently from the others. Do not invent anything else about the site, such as memberships, rentals or guests. One full sentence per line and nothing else: no numbering, no quotation marks."


def lines(reply: str) -> list[str]:
  out = []
  for x in reply.splitlines():
    x = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", x).strip().strip('"“”').strip()
    if x:
      out.append(x)
  return out


def understood(read: Ask, entry: dict[str, str], other: dict[str, str], fact: str, rng: random.Random) -> bool:
  """The reader finds the value that holds, among the rejected one and both values of the other fact of the pair."""
  values = rng.sample(VALUES[fact], 4)
  text = [entry["says"].replace("{v}", values[0]), entry["nots"].replace("{v}", values[1]),
          other["says"].replace("{v}", values[2]), other["nots"].replace("{v}", values[3])]
  rng.shuffle(text)
  reply = read(("\n".join(text) + "\n\n" + entry["asks"] + "\nAnswer with the value only.").replace("{s}", "Norley"), 0.0)
  bare = [re.sub(r"^\$|,|%$| (?:days|racks)$", "", v) for v in values]  # a reader may leave out the unit and the comma
  found = [re.search(rf"(?<![\d.]){re.escape(v)}(?!\d|[.]\d)", re.sub(r"(?<=\d),(?=\d)", "", reply)) is not None for v in bare]
  return found == [True, False, False, False]


def write(ask: Ask, read: Ask, published: list[dict], seed: int, tries: int = 12, log=lambda *a: None, begun: dict | None = None, keep=lambda pack: None) -> dict:
  """A pack that passes every check. Raises when the model cannot supply one. `begun` is an unfinished pack to go on from, `keep` saves it."""
  rng, seen = random.Random(seed), sentences(published)
  helper = published[-1] if published else None
  pack, count = dict(begun or {}), {"form": 0, "too close": 0, "unclear": 0, "kept": 0}
  seen += sentences([pack])
  for fact in [f for f in MEANS if f not in pack]:
    good = {k: [] for k in NEED}
    for turn in range(tries):
      short = [k for k in NEED if len(good[k]) < NEED[k]]
      if not short:
        break
      fresh = {k: [] for k in NEED}
      for kind in short:
        for x in lines(ask(request(fact, kind, NEED[kind] + 2, rng), 0.9)):
          if fault(kind, x) or "Norley" in x:
            count["form"] += 1
          elif like(x, seen):
            count["too close"] += 1
          else:
            fresh[kind].append(x)
      other = pack.get(PAIRS[fact]) or (helper or {}).get(PAIRS[fact]) or PLAIN[PAIRS[fact]]
      base = {k: (good[k] or [None])[0] or PLAIN[fact][k][0] for k in NEED}
      for kind in short:
        for x in fresh[kind]:
          if len(good[kind]) == NEED[kind]:
            break
          # every new sentence is read next to plain ones, so that a failure is its own
          if all(understood(read, base | {kind: x}, {k: other[k][0] for k in NEED}, fact, rng) for _ in range(2)):
            good[kind].append(x)
            seen.append(x)
            count["kept"] += 1
          else:
            count["unclear"] += 1
            log("unclear", fact, kind, x)
    if any(len(good[k]) < NEED[k] for k in NEED):
      raise RuntimeError(f"no usable wording for {fact} after {tries} tries: {good}")
    pack[fact] = good
    keep(pack)
    log("done", fact, good)
  # last, the finished sentences together, as a miner meets them
  for fact in MEANS:
    for n, x in enumerate(pack[fact]["asks"]):
      for says in pack[fact]["says"]:
        if not understood(read, {"says": says, "nots": pack[fact]["nots"][0], "asks": x}, {k: pack[PAIRS[fact]][k][-1] for k in NEED}, fact, rng):
          raise RuntimeError(f"unclear together: {says} | {x}")
  wrong = problems(pack, published)
  if wrong:
    raise RuntimeError("; ".join(wrong))
  log("sentences", count)
  return pack


PLAIN = json.loads((Path(__file__).parent / "plain.json").read_text(encoding="utf-8"))  # simple wording, for the reader's check only

if __name__ == "__main__":
  if len(sys.argv) < 2 or not os.environ.get("POQ_MODEL_URL"):
    sys.exit(__doc__)
  ask = server(os.environ["POQ_MODEL_URL"], os.environ.get("POQ_MODEL", "default"), os.environ.get("POQ_MODEL_KEY", ""))
  start, out, part = time.time(), Path(sys.argv[1]), Path(sys.argv[1] + ".part")
  save = lambda path, pack: path.write_text(json.dumps(pack, indent=1, ensure_ascii=False), encoding="utf-8")
  pack = write(ask, ask, [load(p) for p in sys.argv[2:]], seed=random.SystemRandom().randrange(2 ** 32), log=lambda *a: print(*a, flush=True),
               begun=load(part) if part.exists() else None, keep=lambda pack: save(part, pack))
  save(out, pack)
  part.unlink()
  print("saved", out, "in", round(time.time() - start), "s")
