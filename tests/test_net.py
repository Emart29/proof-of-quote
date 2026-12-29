"""A validator and several miners on real sockets, with real keys."""
import asyncio
import contextlib
import copy
import json
import random
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

bt = pytest.importorskip("bittensor")
import uvicorn
from bittensor.sp_core import Keypair

from poq import net, rounds
from poq.strategies import knowing
from poq.papers import load

PAPER = load("papers/used_1.json")
KEY = {n: Keypair.create_from_uri(f"//{n}") for n in ("Validator", "Good", "Stranger", "Slow", "Broken", "Forger")}
VALIDATOR, GOOD = KEY["Validator"], KEY["Good"]


def right(task: dict) -> list[dict]:
  """A miner that knows the paper, so it needs no model here."""
  from poq.tasks import Question, Task
  return knowing(PAPER)(Task(task["document"], [Question(q) for q in task["questions"]]), random.Random(0), {})


@contextlib.contextmanager
def serve(site):
  """Runs a miner's web app and gives its port."""
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(site, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [s]}, daemon=True)
    thread.start()
    while not server.started:
      time.sleep(0.01)
    try:
      yield s.getsockname()[1]
    finally:
      server.should_exit = True
      thread.join(5)


@contextlib.contextmanager
def raw(act):
  """A miner that does whatever `act(connection)` does."""
  with socket.create_server(("127.0.0.1", 0)) as s:
    def run():
      with contextlib.suppress(OSError):
        while True:
          c = s.accept()[0]
          with c, contextlib.suppress(OSError):
            c.recv(100_000)
            act(c)
    threading.Thread(target=run, daemon=True).start()
    yield s.getsockname()[1]


def peer(name: str, port: int) -> net.Peer:
  return net.Peer(KEY[name].ss58_address, "127.0.0.1", port)


def miner(name="Good", answers=right, allowed=(VALIDATOR.ss58_address,)):
  return net.app(KEY[name], answers, lambda: allowed)


def play(peers, number=1, wait=5.0, seed=b"s" * 32):
  return asyncio.run(rounds.play(VALIDATOR, VALIDATOR.ss58_address, number, peers, PAPER, seed, 5, "0x" + "ab" * 32, wait, True))


def post(port: int, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
  try:
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{net.PATH}", body, headers), timeout=5) as r:
      return r.status, dict(r.headers), r.read()
  except urllib.error.HTTPError as e:
    return e.code, {}, e.read()


def signed(body: bytes, key=VALIDATOR, to=GOOD) -> dict:
  return bt.http_auth.sign(key, method="POST", path=net.PATH, body=body, receiver_ss58=to.ss58_address)


def test_a_round_over_the_network_can_be_checked_by_anyone(tmp_path):
  with serve(miner()) as port:
    for n in range(3):
      rounds.save(play([peer("Good", port), KEY["Stranger"].ss58_address], n, seed=bytes([n]) * 32), tmp_path)
  records = rounds.load(tmp_path)
  assert [r["round"] for r in records] == [0, 1, 2]
  assert all(r["miners"][GOOD.ss58_address]["score"] > 0.9 for r in records)
  assert all(r["miners"][KEY["Stranger"].ss58_address]["score"] == -0.5 for r in records)
  assert [rounds.faults(r) for r in records] == [[], [], []]


def test_a_changed_record_is_found():
  with serve(miner()) as port:
    record = play([peer("Good", port)])
  good = GOOD.ss58_address

  def changed(act):
    r = copy.deepcopy(record)
    act(r)
    return " ".join(rounds.faults(r))
  assert "score does not follow" in changed(lambda r: r["miners"][good].update(score=0.1))
  assert "signature does not verify" in changed(lambda r: r["miners"][good].update(reply=r["miners"][good]["reply"] + " "))
  assert "do not match the commitment" in changed(lambda r: r.update(secret="00" * 32))
  assert "number of questions" in changed(lambda r: r.update(questions=9))
  assert "signature does not verify" in changed(lambda r: r.update(beacon="0x" + "cd" * 32))
  assert record["commitment"] not in json.dumps(record["miners"])

  def other_secret(r):  # a validator that swaps the secret and the commitment together
    r.update(secret="00" * 32, commitment=rounds.commitment(bytes(32), PAPER))
  assert "signature does not verify" in changed(other_secret)


def test_a_miner_sees_nothing_that_marks_a_scored_question():
  from poq import api
  seen = []

  def spy(self, *a, **k):
    seen.append(json.loads(k["body"]))
    return sign(self, *a, **k)
  sign = net.http_auth.sign
  with pytest.MonkeyPatch.context() as m:
    m.setattr(net.http_auth, "sign", spy)
    record = play([peer("Good", 1)])
    asyncio.run(api.ask(VALIDATOR, [peer("Good", 1)], "A document.", ["A question?"], 1, True))
  scored, customer = seen
  assert scored.keys() == customer.keys() == {"document", "questions", "tag"} and len(scored["tag"]) == len(customer["tag"]) == 64
  assert not any(x in json.dumps(scored) for x in (record["commitment"], record["secret"], record["beacon"][2:]))


def test_one_bad_miner_never_stops_the_round():
  def drip(c):
    for _ in range(100):
      c.sendall(b"H")
      time.sleep(0.05)
  fail = lambda task: 1 / 0
  with serve(miner()) as good, raw(drip) as slow, serve(miner("Broken", fail)) as broken:
    began = time.monotonic()
    out = play([peer("Good", good), peer("Slow", slow), peer("Broken", broken), net.Peer(KEY["Forger"].ss58_address, "127.0.0.1", 1)], wait=1.0)["miners"]
    assert time.monotonic() - began < 2.5
  assert out[GOOD.ss58_address]["score"] > 0.9
  assert "TimeoutError" in out[KEY["Slow"].ss58_address]["error"]
  assert "503" in out[KEY["Broken"].ss58_address]["error"]
  assert all(out[KEY[n].ss58_address]["score"] == -0.5 for n in ("Slow", "Broken", "Forger"))


def test_a_reply_signed_by_another_key_is_refused():
  with serve(miner("Good")) as port:  # the forger points to the good miner's address
    out = play([peer("Forger", port)])["miners"][KEY["Forger"].ss58_address]
  assert "401" in out["error"] and out["score"] == -0.5


@pytest.mark.parametrize("head", [b"HTTP/1.1 200 OK\r\nContent-Length: 999999999\r\n\r\n", b"HTTP/1.1 200 OK\r\n\r\n{}", b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}",
                                  b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/\r\nContent-Length: 0\r\n\r\n", b"\x00\xff" * 50_000,
                                  b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-Bittensor-Nonce: 5\r\n\r\n\xff\xfe", b""])
def test_nonsense_from_a_miner_is_only_an_error(head):
  with raw(lambda c: c.sendall(head)) as port:
    assert play([peer("Broken", port)], wait=2)["miners"][KEY["Broken"].ss58_address]["error"]


def test_a_miner_answers_only_validators_and_only_once():
  body = net.question({"document": "x", "questions": []}, "c")
  with serve(miner()) as port:
    head = signed(body)
    assert post(port, body, head)[0] == 200
    assert post(port, body, head)[0] == 401  # sent again by someone who saw it
    assert post(port, body + b" ", signed(body))[0] == 401
    assert post(port, body, {})[0] == 401
    assert post(port, body, signed(body, to=KEY["Slow"]))[0] == 401
    assert post(port, body, signed(body, KEY["Stranger"]))[0] == 403
    assert post(port, b"[]", signed(b"[]"))[0] == 400
    big = json.dumps({"document": "x" * net.LARGEST, "questions": []}).encode()
    assert post(port, big, signed(big))[0] == 413


def test_a_validator_is_not_led_into_its_own_network():
  assert net.reachable("8.8.8.8") and net.reachable("127.0.0.1", local=True)
  for host in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "::1", "::ffff:127.0.0.1", "example.com"):
    assert not net.reachable(host), host
