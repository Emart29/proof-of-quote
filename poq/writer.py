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
PLACE = "Norley"
PLAIN = json.loads((Path(__file__).parent / "plain.json").read_text(encoding="utf-8"))  # simple wording, for examples and for the reader's check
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
  """The message that asks for sentences of one kind about one fact. The model writes about a real-looking place and value, which is
  what it does well; `lines` then puts the marks in their place."""
  value, example = VALUES[fact][0], PLAIN[fact][kind][0].replace("{s}", PLACE).replace("{v}", VALUES[fact][0])
  if kind == "asks":
    what = f"questions about {PLACE} that ask for the {MEANS[fact]}. None may be mistaken for a question about the {MEANS[PAIRS[fact]]}. Name {PLACE} once in each. Do not give the answer"
  elif kind == "says":
    what = f"sentences which say that for {PLACE} the {MEANS[fact]}: {value}. Write {PLACE} and {value} exactly so, once in each, and use no other number"
  else:
    what = (f"sentences which say that for {PLACE} the value {value} {rng.choice(MISSED)}, as the {MEANS[fact]}. A reader must see that {value} does not hold now. "
            f"Do not say what does hold. Write {PLACE} and {value} exactly so, once in each, and use no other number or name")
  return (f"Write {count} different {what}. Write in the style of {rng.choice(STYLES)}, in clear everyday words, each built differently from the others. "
          "Do not invent anything else about the site, such as memberships, rentals or guests. One full sentence per line and nothing else: no numbering, no quotation marks.\n"
          f"This is the kind of line that is meant; use other words and another shape: {example}")


def lines(reply: str, fact: str) -> list[str]:
  out = []
  for x in reply.splitlines():
    x = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", x).strip().strip('"“”').strip()
    if x:
      out.append(x.replace(PLACE, "{s}").replace(VALUES[fact][0], "{v}"))
  return out


def understood(read: Ask, entry: dict[str, str], other: dict[str, str], fact: str, rng: random.Random) -> bool:
  """The reader finds the value that holds, among the rejected one and both values of the other fact of the pair."""
  values = rng.sample(VALUES[fact], 4)
  text = [entry["says"].replace("{v}", values[0]), entry["nots"].replace("{v}", values[1]),
          other["says"].replace("{v}", values[2]), other["nots"].replace("{v}", values[3])]
  rng.shuffle(text)
  reply = read(("\n".join(text) + "\n\n" + entry["asks"] + "\nAnswer with the value only.").replace("{s}", PLACE), 0.0)
  bare = [re.sub(r"^\$|,|%$| (?:days|racks)$", "", v) for v in values]  # a reader may leave out the unit and the comma
  found = [re.search(rf"(?<![\d.]){re.escape(v)}(?!\d|[.]\d)", re.sub(r"(?<=\d),(?=\d)", "", reply)) is not None for v in bare]
  return found == [True, False, False, False]


def write(ask: Ask, read: Ask, published: list[dict], seed: int, tries: int = 12, log=lambda *a: None, begun: dict | None = None, keep=lambda pack: None) -> dict:
  """A pack that passes every check. Raises when the model cannot supply one. `begun` is an unfinished pack to go on from, `keep` saves it."""
  rng, seen = random.Random(seed), sentences([*published, PLAIN])
  pack, count = dict(begun or {}), {"form": 0, "too close": 0, "unclear": 0, "kept": 0}
  seen += sentences([pack])
  passed = set()
  for _ in range(6):
    for fact in [f for f in MEANS if f not in pack]:
      good = {k: [] for k in NEED}
      for turn in range(tries):
        short = [k for k in NEED if len(good[k]) < NEED[k]]
        if not short:
          break
        fresh = {k: [] for k in NEED}
        for kind in short:
          for x in lines(ask(request(fact, kind, NEED[kind] + 2, rng), 0.9), fact):
            if fault(kind, x):
              count["form"] += 1
              log("form", fact, kind, fault(kind, x), "|", x)
            elif like(x, seen):
              count["too close"] += 1
            else:
              fresh[kind].append(x)
        other = PLAIN[PAIRS[fact]]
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
    # the finished sentences together, as a miner meets them; a fact that is unclear there is written again, with other words
    for fact in [f for f in MEANS if f not in passed]:
      unclear = next(((says, x) for x in pack[fact]["asks"] for says in pack[fact]["says"] if not understood(
        read, {"says": says, "nots": pack[fact]["nots"][0], "asks": x}, {k: pack[PAIRS[fact]][k][-1] for k in NEED}, fact, rng)), None) if PAIRS[fact] in pack else ("", "")
      if unclear:
        log("unclear together", fact, *unclear)
        passed.discard(PAIRS[fact])
        if unclear != ("", ""):
          del pack[fact]
          keep(pack)
      else:
        passed.add(fact)
    if len(passed) == len(MEANS):
      break
  else:
    raise RuntimeError(f"still unclear together: {[f for f in MEANS if f not in passed]}")
  wrong = problems(pack, published)
  if wrong:
    raise RuntimeError("; ".join(wrong))
  log("sentences", count)
  return pack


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
