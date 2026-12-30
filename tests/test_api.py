import asyncio
import copy
import json

import pytest

pytest.importorskip("bittensor")
from poq import api, net, rounds
from poq.miner import answers, fitting
from poq.score import supported
from poq.strategies import quote
from tests.test_net import GOOD, VALIDATOR, miner, peer, serve

DOC = "Halden Works: terms\n\nRent is $1,850 a month. Tenants give 45 days of notice.\nRepairs: Ruth Okafor"


def says(value: str, text: str) -> dict:
  at = DOC.find(text)
  return {"value": value, "quotes": [quote(DOC, at, at + len(text))]}


NOTICE = says("45 days", "Tenants give 45 days of notice.")
FAKE = {"value": "90 days", "quotes": [{"start": 0, "end": 7, "text": "90 days"}]}


def test_only_answers_that_code_can_confirm_pass():
  assert supported(DOC, NOTICE)
  for bad in (None, 5, {}, FAKE, NOTICE | {"value": "5 days"}, NOTICE | {"value": " "}, NOTICE | {"quotes": []}, NOTICE | {"quotes": NOTICE["quotes"] * 4}):
    assert not supported(DOC, bad), bad


def test_most_miners_decide_and_the_best_one_breaks_a_tie():
  no, rent = {"declined": True}, says("$1,850", "Rent is $1,850 a month.")
  assert api.settle(DOC, [("a", no), ("b", NOTICE), ("c", NOTICE)]) == {"status": "checked", **NOTICE, "miner": "b", "agree": 2, "asked": 3, "dropped": 0}
  assert api.settle(DOC, [("a", rent), ("b", NOTICE)])["value"] == "$1,850"
  assert api.settle(DOC, [("a", FAKE), ("b", no), ("c", None)]) == {"status": "the document does not say", "miner": "b", "agree": 1, "asked": 3, "dropped": 2}
  assert api.settle(DOC, [("a", FAKE)]) == {"status": "no checked answer", "asked": 1, "dropped": 1}


def test_the_champion_is_asked_first():
  peers = [net.Peer(h, "8.8.8.8", 1) for h in "abc"]
  records = [{"round": n, "questions": 2, "miners": {"a": {"score": 0.1}, "b": {"score": 0.5}, "c": {"score": 0.9}}} for n in range(25)]
  assert [p.hotkey for p in api.best(records, peers, 2)] == ["c", "b"] and api.best([], peers, 2) == peers[:2]


def test_a_customer_can_check_the_result_without_trusting_the_server():
  with serve(miner("Good", lambda task: [NOTICE])) as one, serve(miner("Slow", lambda task: [FAKE])) as two:
    result = asyncio.run(api.ask(VALIDATOR, [peer("Slow", two), peer("Good", one)], DOC, ["How much notice?"], 5, True))
  result = json.loads(json.dumps(result))
  assert result["answers"][0]["value"] == "45 days" and result["answers"][0]["dropped"] == 1 and api.verify(result) == []

  def changed(act):
    r = copy.deepcopy(result)
    act(r)
    return " ".join(api.verify(r))
  assert "do not follow" in changed(lambda r: r["answers"][0].update(value="9 days"))
  assert "signature does not verify" in changed(lambda r: r["proof"]["replies"][GOOD.ss58_address].update(reply='{"answers": [{"declined": true}]}'))
  assert "signature does not verify" in changed(lambda r: r["proof"].update(asked=r["proof"]["asked"].replace("notice", "warning")))


def test_the_web_app_refuses_what_it_cannot_serve():
  import urllib.error
  import urllib.request

  async def answer(document, questions):
    if document == "down":
      raise OSError("secret detail")
    return {"answers": len(questions)}

  def send(port, body):
    try:
      with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/ask", body if isinstance(body, bytes) else json.dumps(body).encode()), timeout=5) as r:
        return r.status, json.load(r)
    except urllib.error.HTTPError as e:
      return e.code, json.load(e)
  with serve(api.app(answer, per_hour=2)) as port:
    for bad in (b"no", [], {"document": DOC}, {"document": " ", "questions": ["a"]}, {"document": DOC, "questions": []}, {"document": DOC, "questions": ["a"] * 9},
                {"document": DOC, "questions": [5]}, {"document": "x" * 20_001, "questions": ["a"]}):
      assert send(port, bad)[0] == 400, bad
    assert send(port, b"x" * 100_000)[0] == 413
    assert send(port, {"document": DOC, "questions": ["a", "b"]}) == (200, {"answers": 2})
    status, body = send(port, {"document": "down", "questions": ["a"]})
    assert status == 503 and "secret" not in body["error"]
    assert send(port, {"document": DOC, "questions": ["a"]})[0] == 429
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
      assert b"Answers you can check" in r.read()


def test_the_miner_reads_ordinary_documents():
  assert [DOC[a:b] for a, b in fitting("How much notice?", DOC)] == ["Halden Works: terms", "Rent is $1,850 a month.", "Tenants give 45 days of notice.", "Repairs: Ruth Okafor"]
  assert len(fitting("Who does repairs at Halden?", DOC)) == 4  # the name is only in the title
  long = " ".join(f"Item {n} is grey." for n in range(200)) + " The gate opens at nine."
  assert "The gate opens at nine." in [long[a:b] for a, b in fitting("when does the gate open?", long)]
  assert answers({"document": DOC, "questions": ["Who does repairs?"]}, lambda m, t: "Ruth Okafor") == [says("Ruth Okafor", "Repairs: Ruth Okafor")]


def test_anyone_can_download_the_published_rounds(tmp_path):
  import urllib.error
  import urllib.request

  (tmp_path / "00000003.json").write_text('{"round": 3}')
  (tmp_path / "rounds.secret").write_text("hidden")
  with serve(api.app(None, folder=tmp_path)) as port:
    def get(path):
      with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return json.load(r)
    assert get("/rounds") == {"rounds": ["00000003.json"]} and get("/rounds/3.json") == {"round": 3}
    assert rounds.download(f"http://127.0.0.1:{port}/", tmp_path / "copy") == 1 and rounds.load(tmp_path / "copy") == [{"round": 3}]
    assert rounds.download(f"http://127.0.0.1:{port}", tmp_path / "copy") == 0
    for path in ("/rounds/4.json", "/rounds/rounds.secret", "/rounds/../rounds.secret"):
      with pytest.raises(urllib.error.HTTPError, match="404"):
        get(path)
