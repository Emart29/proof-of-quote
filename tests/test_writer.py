"""The wording step with a scripted model: no server is needed."""
import json
import random
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from poq import writer
from poq.wording import MEANS, fault, load, problems

GOOD = load("wording/used_2.json")


def author(extra=()):
  """Gives the sentences of a good pack, with some bad ones first."""
  fact_of = {v: k for k, v in MEANS.items()}

  def ask(message, temperature):
    fact = min((message.index(v), k) for v, k in fact_of.items() if v in message)[1]
    kind = "asks" if "that ask for" in message else "nots" if "does not hold now" in message else "says"
    return "\n".join([*extra, *(f"{n}. {x}".replace("{s}", writer.PLACE).replace("{v}", writer.VALUES[fact][0]) for n, x in enumerate(GOOD[fact][kind], 1))])
  return ask


def reader(clear=lambda text: True):
  """Knows which value the sentences of the good pack and the plain one give, unless the wording is unclear."""
  known = [(re.compile(re.escape(x).replace(r"\{s\}", "Norley").replace(r"\{v\}", "(.+?)")), fact, x) for p in (GOOD, writer.PLAIN) for fact in p for x in p[fact]["says"]]
  asks = {x.replace("{s}", "Norley"): fact for p in (GOOD, writer.PLAIN) for fact in p for x in p[fact]["asks"]}

  def read(message, temperature):
    text, question, _ = re.fullmatch(r"(.*)\n\n(.*)\n(.*)", message, re.S).groups()
    for pattern, fact, x in known:
      found = next((m for m in map(pattern.fullmatch, text.split("\n")) if m), None)
      if fact == asks.get(question) and found and clear(x) and clear(question):
        return found[1]
    return "not stated"
  return read


def test_writes_a_pack_that_passes_and_drops_bad_lines():
  bad = ["{s} costs 5 {v}.", "No places here.", "Two sentences for {s}. And {v}.", "Sure! Here they are:"]
  pack = writer.write(author(bad), reader(), [load("wording/used_1.json")], seed=4)
  assert problems(pack, [load("wording/used_1.json")]) == []
  assert all(len(pack[f][k]) == n for f in MEANS for k, n in writer.NEED.items())


def test_goes_on_from_an_unfinished_pack():
  kept = []
  begun = {f: GOOD[f] for f in list(MEANS)[:10]}
  assert set(writer.write(author(), reader(), [], seed=4, begun=begun, keep=lambda p: kept.append(len(p)))) == set(MEANS)
  assert kept == [11, 12]


def test_writes_only_the_fact_again_that_is_unclear_beside_the_others():
  kept = []
  begun = GOOD | {"uptime": writer.PLAIN["uptime"] | {"asks": ["Is {s} any good these days?", "How well did {s} do lately?"]}}
  pack = writer.write(author(), reader(), [], seed=4, begun=begun, keep=lambda p: kept.append(len(p)))
  assert set(pack) == set(MEANS) and kept[0] == 11 and pack["uptime"]["asks"] != begun["uptime"]["asks"]
  assert all(pack[f] == GOOD[f] for f in MEANS if f != "uptime")


def test_published_or_unclear_wording_is_not_used():
  with pytest.raises(RuntimeError, match="notice"):
    writer.write(author(), reader(), [GOOD], seed=4, tries=2)
  worst = GOOD["payment"]["says"][0]
  with pytest.raises(RuntimeError, match="payment"):
    writer.write(author(), reader(lambda text: text != worst), [], seed=4, tries=2)


@pytest.mark.parametrize("kind, text", [("says", "{s} pays ${v} a year in total."), ("says", "It takes {v} days to leave {s}."), ("says", "{s} fell from 9 to {v} last week."),
                                        ("says", "{s} and {s} share {v}."), ("says", "Leaving {s} once took {v} s of waiting."), ("asks", "Is it {v} at {s}?"), ("asks", "Tell me about {s}."), ("says", None)])
def test_form_faults(kind, text):
  assert fault(kind, text)


def test_reader_must_not_name_a_wrong_value_as_well():
  entry, other = ({k: v[0] for k, v in writer.PLAIN[f].items()} for f in ("fee", "deposit"))
  every = " or ".join(writer.VALUES["fee"])
  assert not writer.understood(lambda m, t: every, entry, other, "fee", random.Random(1))
  right = lambda cut: lambda m, t: cut(re.search(r"Using Norley costs (\S+) a year", m)[1])
  assert writer.understood(right(str), entry, other, "fee", random.Random(1)) and writer.understood(right(lambda v: v.strip("$").replace(",", "")), entry, other, "fee", random.Random(1))
  assert not writer.understood(right(lambda v: v + "0"), entry, other, "fee", random.Random(1))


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
