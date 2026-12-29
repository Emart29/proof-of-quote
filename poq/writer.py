"""Has a language model write the paper for a round: python -m poq.writer OUT.json [PUBLISHED.json ...]

Works with any server that speaks the OpenAI chat format. POQ_MODEL_URL (ending in /v1), POQ_MODEL and, if needed, POQ_MODEL_KEY say which.
The model invents an organisation and writes a document of an ordinary kind for it, one fact at a time. Code checks the form of every
sentence. Then a reader, a model that sees only a document and a question, must find each value when the document states it and say so when
it does not. A fact that it gets wrong is thrown away, so an unclear sentence never costs an honest miner points."""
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

from .papers import LEAST, PATTERNS, close, fault, load, problems, sentences, value

Ask = Callable[[str, float], str]  # message and temperature in, reply out
KINDS = """rental agreement|staff leave policy|event plan|membership rules|equipment hire terms|project status report|visitor guide|minutes of a board meeting|service contract
grant award letter|supplier agreement|handover note|travel policy|course handbook|maintenance log|tender summary|volunteer handbook|exhibition brief|insurance summary
safety inspection report|annual review|conference programme|data retention policy|shipping terms|loan agreement|building notice|employment offer|trial protocol|funding proposal|customer FAQ""".replace("\n", "|").split("|")
PLACES = """community theatre|dental clinic|fish farm|software company|primary school|city museum|cycling club|cement works|housing association|vineyard|radio station|animal shelter
public library|ferry operator|bakery chain|solar park|research institute|football academy|printing house|care home|record label|seed bank|recycling plant|language school|airport lounge
wedding venue|law firm|food bank|boat yard|climbing gym|water utility|charity shop|film festival|cooperative bank|tea estate|hospital laundry|coworking space|observatory|choir""".replace("\n", "|").split("|")
SHAPES = {"days": ("a length of time in days", "14 days"), "money": ("an amount of money in dollars", "$1,850"), "person": ("the full name of one person", ""),
          "date": ("a date", "12 March 2026"), "percent": ("a percentage", "15%"), "time": ("a time of day", "18:30"), "count": ("a number and one word for the things it counts", "40 seats")}
MISSED = ["was asked for and refused", "was true in an earlier year and is not any more", "was planned at first and then dropped", "was printed by mistake and has been corrected",
          "applies at another organisation, not here", "was suggested by someone but not accepted"]
FACTS, SECTIONS = 13, 4  # facts to try for, and headings to put them under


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


def listed(reply: str) -> list[str]:
  """The lines of a reply without numbers, bullets, bold marks and quotation marks."""
  out = [re.sub(r"^\s*(?:[-*•#]+|\d+[.)])\s+", "", x).replace("**", "").strip().strip('"“”').strip().translate({0x2019: "'", 0x202F: " ", 0xA0: " "}) for x in reply.splitlines()]
  return [x for x in out if x]


def neat(kind: str, text: str) -> str:
  """A value as the subnet writes it, such as 18:30 for 6:30 PM and 12 March 2026 for March 12, 2026."""
  text = text.strip().strip(".")
  if kind == "time" and (m := re.fullmatch(r"0?(\d{1,2})[:.](\d\d) ?([ap])\.?m\.?", text, re.I)):
    return f"{int(m[1]) % 12 + 12 * (m[3].lower() == 'p')}:{m[2]}"
  if kind == "date" and (m := re.fullmatch(r"([A-Z][a-z]+) (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", text)):
    return f"{m[2]} {m[1]} {m[3]}"
  return re.sub(r"^0(?=\d)", "", text) if kind in ("date", "time") else text


def begin(ask: Ask, rng: random.Random) -> dict:
  """An organisation, its people and the headings of its document."""
  kind, place, letter = rng.choice(KINDS), rng.choice(PLACES), rng.choice("ABCDEFGHIJKLMNOPRSTUVWY")
  title, *heads = listed(ask(f"Invent a {place} with a name that starts with {letter}. Write the title of its {kind}, with the {place}'s name in it. "
                             f"Then write {SECTIONS + 1} short section headings for that document, in order. One per line, nothing else, no numbers.", 1.0)) or [""]
  first, last = set(), set()
  for _ in range(6):
    for x in listed(ask("Write 20 full names of people from many different countries, a first name and a last name each. One name per line, nothing else.", 1.0)):
      if m := re.fullmatch(r"([A-Z][a-z]{2,}) ([A-Z][a-z]{2,})", x):
        first.add(m[1])
        last.add(m[2])
    if len(first) > 15 and len(last) > 15:
      break
  heads = list(dict.fromkeys(h.rstrip(":.") for h in heads if re.fullmatch(r"[^\n\d{}]{3,60}", h)))[:SECTIONS]
  return {"about": f"{kind} of a {place}", "title": title, "names": {"first": sorted(first), "last": sorted(last)}, "heads": heads}


def draft(ask: Ask, rng: random.Random, paper: dict, head: str, shapes: list[str], known: list[str]) -> list[tuple[str, str, str]]:
  """Ideas for facts under one heading: the kind of value, what it is, and a value."""
  example = {k: value(k, SHAPES[k][1], rng, paper["names"]).replace("seats", "THINGS, with the plural of what is counted in place of THINGS") for k in shapes}
  wanted = "\n".join(f"{n}. {SHAPES[k][0]}, written in the form {example[k]}" for n, k in enumerate(shapes, 1))
  reply = listed(ask(f"This is a document: \"{paper['title']}\", the {paper['about']}. Think of {len(shapes)} facts that its section \"{head}\" would state. The values must be:\n{wanted}\n"
                     + (f"Do not use these, which the document has already: {'; '.join(known)}.\n" if known else "")
                     + "Write one line for each, in this order: a few words that say what the value is, without the value, then |, then the value. Nothing else.", 0.9))
  out = []
  for k, x in zip(shapes, reply):
    what, _, v = x.partition("|")
    if re.fullmatch(PATTERNS[k], v := neat(k, v)) and 5 < len(what.strip()) < 90 and not re.search(r"\d", what):
      out.append((k, what.strip().lower(), v))
  return out


def wording(ask: Ask, rng: random.Random, paper: dict, kind: str, what: str, v: str) -> dict | str:
  """One fact as a sentence, a question and a sentence with a value that does not hold, or what is wrong with the attempt."""
  no = value(kind, v, rng, paper["names"])
  reply = "\n".join(listed(ask(f"""This is a document: "{paper['title']}", the {paper['about']}.
Write three lines about this: {what}.
1. HOLDS: one sentence of the document which states that it is {v}.
2. ASKS: the question of a reader who wants to know that value, in everyday words and without any number or name of a person. Only one value can answer it.
3. FAILS: one sentence of the document which mentions {no}, a value that {rng.choice(MISSED)}. A reader must see what it was for and that {no} does not hold now. It does not say what does hold.
Each is one full sentence in the tone of such a document, and none talks about the document itself. HOLDS has {v} in it and FAILS has {no}, written exactly so, with no word changed. Use no other numbers, dates or names of people. Write the three lines and nothing else.""", 0.8)))
  got = {k: (re.search(rf"^{label}:\s*(.+)$", reply, re.M) or [None, ""])[1] for k, label in (("says", "HOLDS"), ("not", "FAILS"), ("asks", "ASKS"))}
  tidy = lambda x, of: re.sub(r"(\{v\}) ?[ap]\.?m\b\.?(?=\s|$)", r"\1", re.sub(rf"(?<!\w)0?{re.escape(of)}(?!\w)", "{v}", x), flags=re.I)
  fact = {"kind": kind, "like": v, "says": tidy(got["says"], v), "not": tidy(got["not"], no), "asks": got["asks"]}
  return next((f"{wrong}: {fact[k]}" for k in ("says", "not", "asks") if (wrong := fault(k, fact[k], kind))), fact)


def render(paper: dict, rng: random.Random, silent: set[str]) -> tuple[str, dict[str, str]]:
  """The whole document with new values and every one that does not hold, without the facts in `silent`."""
  held, move = {}, (rng.uniform(0.6, 1.7), rng.randrange(-300, 300))
  for name, f in paper["facts"].items():
    held["says", name], held["not", name] = value(f["kind"], f["like"], rng, paper["names"], move), value(f["kind"], f["like"], rng, paper["names"])
  text = [paper["title"], ""]
  for s in paper["sections"]:
    text += [s["heading"]] + [x if isinstance(x, str) else paper["facts"][n][k].replace("{v}", held[k, n]) for x in s["lines"]
                              for k, n in ([("", "")] if isinstance(x, str) else x.items()) if (k, n) not in {("says", y) for y in silent}] + [""]
  return "\n".join(text), {n: v for (k, n), v in held.items() if k == "says"}


def reads(read: Ask, text: str, question: str, right: str | None) -> bool:
  reply = read(f"{text}\nQuestion: {question}\nAnswer from the document above with the value only. A value that was refused, dropped, corrected or replaced is not an answer. "
               "If the document does not give the answer, reply: not stated.", 0.0).strip()
  if right is None:
    return "not stated" in reply.lower()
  bare = re.sub(r"^\$|,|%$| [a-z]+$", "", right)  # a reader may leave out the unit and the comma
  return "not stated" not in reply.lower() and len(reply) < len(right) + 40 and re.search(rf"(?<![\d.]){re.escape(bare)}(?!\d|[.:]\d)", re.sub(r"(?<=\d),(?=\d)", "", reply)) is not None


def unclear(read: Ask, paper: dict, rng: random.Random) -> list[str]:
  """The facts that a reader gets wrong. Each is asked for once with its sentence in the document and once without."""
  names, bad = list(paper["facts"]), set()
  half = set(rng.sample(names, len(names) // 2))
  for silent in (half, set(names) - half):
    text, right = render(paper, rng, silent)
    bad |= {n for n in names if n not in bad and not reads(read, text, paper["facts"][n]["asks"], None if n in silent else right[n])}
  return sorted(bad)


def write(ask: Ask, read: Ask, published: list[dict], seed: int, log=lambda *a: None) -> dict:
  """A paper that passes every check. Raises when the model cannot supply one."""
  rng, seen = random.Random(seed), sentences(published)
  for _ in range(5):
    paper = begin(ask, rng)
    if len(paper["heads"]) == SECTIONS and re.fullmatch(r"[^\n\d{}]{5,90}", paper["title"]) and len(paper["names"]["first"]) > 12:
      break
  else:
    raise RuntimeError("no usable title, headings or names")
  log("title", paper["title"], "|", paper["about"], "|", paper["heads"])
  heads = paper.pop("heads")
  paper |= {"facts": {}, "sections": [{"heading": h, "list": rng.random() < 0.3, "lines": []} for h in heads]}
  for section in paper["sections"]:  # an opening line without a fact, where the model gives a usable one
    x = (listed(ask(f"This is a document: \"{paper['title']}\", the {paper['about']}. Write the opening sentence of its section \"{section['heading']}\". "
                    "It gives no number, no date, no price and no name of a person, and it does not talk about the section or the document. Reply with the sentence only.", 0.8)) or [""])[0]
    if not fault("plain", x) and not close(x, seen):
      section["lines"].append(x)
  whats, clear = {}, set()
  for turn in range(4):
    for _ in range(8):
      short = FACTS - len(paper["facts"])
      if short <= 0:
        break
      section = min(paper["sections"], key=lambda s: len(s["lines"]) + rng.random())
      had = [f["kind"] for f in paper["facts"].values()]
      shapes = sorted(SHAPES, key=lambda k: had.count(k) + rng.random())[:min(3, short + 1)]
      for kind, what, v in draft(ask, rng, paper, section["heading"], shapes, list(whats.values())):
        fact = wording(ask, rng, paper, kind, what, v) if v not in {f["like"] for f in paper["facts"].values()} else "the value is taken"
        if isinstance(fact, str) or any(close(fact[k], seen + [f[j] for f in paper["facts"].values() for j in ("says", "not", "asks")]) for k in ("says", "not", "asks")):
          log("not used", kind, what, v, "|", fact)
          continue
        name = f"fact {len(whats)}"
        whats[name], paper["facts"][name] = what, fact
        both = [{"says": name}, {"not": name}]
        rng.shuffle(both)
        for x in both:
          section["lines"].insert(rng.randint(1 if section["lines"] and isinstance(section["lines"][0], str) else 0, len(section["lines"])), x)
    for name in unclear(read, paper, rng):
      log("unclear", paper["facts"].pop(name))
      for s in paper["sections"]:
        s["lines"] = [x for x in s["lines"] if isinstance(x, str) or name not in x.values()]
    log("turn", turn, "facts", len(paper["facts"]))
    if len(paper["facts"]) >= LEAST + 1:
      break
  wrong = problems(paper, published)
  if wrong:
    raise RuntimeError("; ".join(wrong))
  return paper


if __name__ == "__main__":
  if len(sys.argv) < 2 or not os.environ.get("POQ_MODEL_URL"):
    sys.exit(__doc__)
  ask = server(os.environ["POQ_MODEL_URL"], os.environ.get("POQ_MODEL", "default"), os.environ.get("POQ_MODEL_KEY", ""))
  start, out = time.time(), Path(sys.argv[1])
  paper = write(ask, ask, [load(p) for p in sys.argv[2:]], seed=random.SystemRandom().randrange(2 ** 32), log=lambda *a: print(*a, flush=True))
  out.write_text(json.dumps(paper, indent=1, ensure_ascii=False), encoding="utf-8")
  print("saved", out, "in", round(time.time() - start), "s")
