"""The writer with a scripted model: no server is needed."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from poq import writer
from poq.papers import PATTERNS, load, problems
from poq.strategies import knowing
from poq.tasks import Question, Task

GOOD = load("papers/used_1.json")


def author(change=lambda part, fact, text: text):
  """Gives the facts of a good paper back, one by one."""
  left = {}

  def ask(message, temperature):
    if message.startswith("Invent a"):
      return "\n".join([f"**{GOOD['title']}**", *(f"{n}. {x['heading']}:" for n, x in enumerate(GOOD["sections"], 1))])
    if "full names" in message:
      return "\n".join(f"- {a} {b}" for a, b in zip(GOOD["names"]["first"], GOOD["names"]["last"]))
    if "opening sentence" in message:
      return "It opens on 5 May."  # not usable, so the section starts with a fact
    if "Think of" in message:
      out = []
      for shape in re.findall(r"^\d+\. (.*), written in the form", message, re.M):
        kind = next(k for k in writer.SHAPES if writer.SHAPES[k][0] == shape)
        queue = left.setdefault(kind, [n for n, f in GOOD["facts"].items() if f["kind"] == kind])
        out.append(f"the matter of {queue[0]} | {GOOD['facts'][queue.pop(0)]['like']}" if queue else "nothing more")
      return "\n".join(out)
    name = re.search(r"the matter of (\w+)", message)[1]
    fact = GOOD["facts"][name]
    no = re.search(rf"mentions ({PATTERNS[fact['kind']]}), a value", message)[1]
    return "\n\n".join(["1. HOLDS: " + change("says", name, fact["says"]).replace("{v}", fact["like"]), "2. ASKS: " + fact["asks"], "3. FAILS: " + fact["not"].replace("{v}", no)])
  return ask


def reader(message, temperature):
  text, question = re.fullmatch(r"(.*)\nQuestion: (.*?)\n.*", message, re.S).groups()
  got = knowing(GOOD)(Task(text, [Question(question)]), None, {})[0]
  return f"{got['value']}." if "value" in got else "Not stated."


def test_writes_a_paper_that_passes():
  paper = writer.write(author(), reader, [], seed=4)
  assert problems(paper) == [] and {f["says"] for f in paper["facts"].values()} == {f["says"] for f in GOOD["facts"].values()}
  assert [s["heading"] for s in paper["sections"]] == [s["heading"] for s in GOOD["sections"]]


def test_unusable_and_unclear_facts_are_left_out():
  change = lambda part, fact, text: "It has 9 of them, {v}." if fact == "rent" and part == "says" else text
  blind = lambda m, t: "$1" if "bond" in m.split("Question: ")[1] else reader(m, t)
  facts = {f["asks"] for f in writer.write(author(change), blind, [], seed=4)["facts"].values()}
  assert facts == {f["asks"] for n, f in GOOD["facts"].items() if n not in ("rent", "bond")}


def test_published_or_unreadable_papers_are_not_written():
  with pytest.raises(RuntimeError, match="facts"):
    writer.write(author(), reader, [GOOD], seed=4)
  with pytest.raises(RuntimeError, match="facts"):
    writer.write(author(), lambda m, t: "not stated", [], seed=4)
  with pytest.raises(RuntimeError, match="no usable title"):
    writer.write(lambda m, t: "Sorry, I cannot do that.", reader, [], seed=4)


def test_a_reader_must_give_the_value_and_nothing_else():
  says = lambda reply, right: writer.reads(lambda m, t: reply, "", "", right)
  assert says("$1,850", "$1,850") and says("1850", "$1,850") and says("45", "45 days") and says("Not stated.", None) and says("20:30", "20:30")
  assert not (says("$11,850", "$1,850") or says("145 days", "45 days") or says("Not stated", "45 days") or says("45 days", None) or says("It is 45 days, or else it could be 90 days, as was asked for", "45 days"))


@pytest.mark.parametrize("kind, given, want", [("time", "6:30 PM", "18:30"), ("time", "12:15 a.m.", "0:15"), ("time", "08:00", "8:00"), ("date", "March 5th, 2026", "5 March 2026"), ("money", " $1,850. ", "$1,850")])
def test_values_are_written_one_way(kind, given, want):
  assert writer.neat(kind, given) == want


def test_talks_to_a_server_in_the_chat_format():
  got = {}

  class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
      got.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))), path=self.path, key=self.headers["Authorization"])
      body = json.dumps({"choices": [{"message": {"content": "hello"}}]}).encode()
      self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
      pass
  web = HTTPServer(("127.0.0.1", 0), Handler)
  threading.Thread(target=web.serve_forever, daemon=True).start()
  assert writer.server(f"http://127.0.0.1:{web.server_port}/v1/", "m", "k")("hi", 0.5) == "hello"
  web.shutdown()
  assert (got["path"], got["key"], got["model"], got["messages"][0]["content"]) == ("/v1/chat/completions", "Bearer k", "m", "hi")
