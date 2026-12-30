"""Asks the subnet's best miners about any document and returns only answers that code has checked.

python -m poq.api --network test --netuid N --wallet W --hotkey H --rounds FOLDER      then open http://127.0.0.1:8000
The hotkey needs a validator permit, because miners answer nobody else."""
from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import time
from collections import deque
from pathlib import Path

import bittensor as bt

from . import net, node, rounds
from .score import normal, supported
from .tasks import MOST

LONGEST = 20_000  # characters in a document
PAGE = Path(__file__).with_name("page.html")


def best(records: list[dict], peers: list[net.Peer], count: int) -> list[net.Peer]:
  """The champion, then the others by mean score. Without published rounds, the miners that registered first."""
  board = rounds.board(records)
  return sorted(peers, key=lambda p: (p.hotkey != board.champion, -(board.mean(p.hotkey) if p.hotkey in board.scores else -1.0)))[:count]


def settle(document: str, ranked: list[tuple[str, object]]) -> dict:
  """One answer from several. Those that code cannot confirm are dropped; of the rest, the one most miners gave, or else the best miner's."""
  votes: dict[str | None, list] = {}
  dropped = 0
  for miner, a in ranked:
    if isinstance(a, dict) and a.get("declined") is True:
      votes.setdefault(None, []).append((miner, a))
    elif supported(document, a):
      votes.setdefault(normal(a["value"]), []).append((miner, a))
    else:
      dropped += 1
  count = {"asked": len(ranked), "dropped": dropped}
  if not votes:
    return {"status": "no checked answer"} | count
  most = max(votes.values(), key=len)  # the first of equals, so the best miner decides
  said = {"miner": most[0][0], "agree": len(most)} | count
  a = most[0][1]
  if "declined" in a:
    return {"status": "the document does not say"} | said
  return {"status": "checked", "value": a["value"], "quotes": [{k: x[k] for k in ("start", "end", "text")} for x in a["quotes"]]} | said


async def ask(wallet, peers: list[net.Peer], document: str, questions: list[str], wait: float = 60, local: bool = False) -> dict:
  """`peers` is in order of trust. The signed replies come along, so whoever gets the result can check who said what (`verify`)."""
  body = net.question({"document": document, "questions": questions}, secrets.token_hex(32))
  replies = await net.ask_all(wallet, dict.fromkeys(peers, body), wait, local)
  given = {h: a for h, r in replies.items() if isinstance(a := r.answers(), list) and len(a) == len(questions)}
  out = []
  for n, q in enumerate(questions):
    one = settle(document, [(h, given[h][n] if h in given else None) for h in replies])
    out.append({"question": q} | one)
  return {"answers": out, "proof": {"validator": bt.resolve_signer(wallet, role="hotkey").ss58_address, "asked": body.decode(),
                                    "replies": {h: {"reply": r.body, "signed": r.signed} if not r.error else {"error": r.error} for h, r in replies.items()}}}


def verify(result: dict) -> list[str]:
  """What is wrong with a result, for the one who receives it. Needs no trust in the server that sent it."""
  proof, out, ranked = result["proof"], [], []
  asked = json.loads(proof["asked"])
  for h, r in proof["replies"].items():
    reply = net.Reply(r.get("reply", ""), r.get("signed"), r.get("error", ""))
    if not reply.error:
      try:
        net.check(reply, proof["asked"].encode(), h, proof["validator"])
      except net.http_auth.AuthError as e:
        out.append(f"{h}: {e}")
    a = reply.answers()
    ranked.append((h, a if isinstance(a, list) and len(a) == len(asked["questions"]) else None))
  again = [{"question": q} | settle(asked["document"], [(h, a[n] if a else None) for h, a in ranked]) for n, q in enumerate(asked["questions"])]
  return out + (["the answers do not follow from the replies"] if again != result["answers"] else [])


def app(answer, per_hour: int = 60, folder: str | Path = "rounds"):
  """The web app. `answer` takes a document and its questions. `folder` holds the published rounds, which anyone may download."""
  from starlette.applications import Starlette
  from starlette.responses import FileResponse, JSONResponse
  from starlette.routing import Route

  recent: deque = deque()

  async def post(request):
    raw = b""
    async for part in request.stream():
      raw += part
      if len(raw) > LONGEST * 4:
        return JSONResponse({"error": f"A document may have {LONGEST:,} characters."}, 413)
    try:
      task = json.loads(raw)
      document, questions = task["document"], task["questions"]
    except (ValueError, KeyError, TypeError, RecursionError):
      return JSONResponse({"error": 'Send {"document": "...", "questions": ["..."]}.'}, 400)
    if not isinstance(document, str) or not 0 < len(document.strip()) <= len(document) <= LONGEST:
      return JSONResponse({"error": f"A document must have text, at most {LONGEST:,} characters."}, 400)
    if not isinstance(questions, list) or not 1 <= len(questions) <= MOST or not all(isinstance(q, str) and 0 < len(q.strip()) and len(q) <= 300 for q in questions):
      return JSONResponse({"error": f"Ask one to {MOST} questions of at most 300 characters."}, 400)
    now = time.monotonic()
    while recent and now - recent[0] > 3600:
      recent.popleft()
    if len(recent) >= per_hour:
      return JSONResponse({"error": "The questions for this hour are used up. Please try later."}, 429)
    recent.append(now)
    try:
      return JSONResponse(await answer(document, questions))
    except (bt.BittensorError, OSError) as e:
      print("chain:", e, flush=True)
      return JSONResponse({"error": "The subnet cannot be reached right now."}, 503)

  async def listing(request):
    return JSONResponse({"rounds": [p.name for p in sorted(Path(folder).glob("*.json"))]})

  async def published(request):
    path = Path(folder) / f"{request.path_params['number']:08d}.json"
    return FileResponse(path, media_type="application/json") if path.is_file() else JSONResponse({"error": "No such round."}, 404)
  return Starlette(routes=[Route("/", lambda request: FileResponse(PAGE)), Route("/ask", post, methods=["POST"]),
                           Route("/rounds", listing), Route("/rounds/{number:int}.json", published)])


async def main(a) -> None:
  import uvicorn

  wallet = bt.Wallet(name=a.wallet, hotkey=a.hotkey)
  me = bt.resolve_signer(wallet, role="hotkey").ss58_address
  async with bt.Client(a.network) as client:
    async def answer(document: str, questions: list[str]) -> dict:
      known = [p for p in node.peers(await node.subnet(client, a.netuid), me) if isinstance(p, net.Peer)]
      return await ask(wallet, best(rounds.load(a.rounds), known, a.miners), document, questions, a.wait, a.network == "local")
    await uvicorn.Server(uvicorn.Config(app(answer, a.per_hour, a.rounds), host=a.host, port=a.port, log_level="warning", lifespan="off")).serve()


if __name__ == "__main__":
  p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  p.add_argument("--network", default="test")
  p.add_argument("--netuid", type=int, required=True)
  p.add_argument("--wallet", default="default")
  p.add_argument("--hotkey", default="default")
  p.add_argument("--rounds", default="rounds", help="the validator's published rounds, which say whom to ask")
  p.add_argument("--miners", type=int, default=3, help="how many miners answer each question")
  p.add_argument("--wait", type=float, default=60)
  p.add_argument("--per-hour", type=int, default=60, help="requests accepted in an hour, from everyone together")
  p.add_argument("--host", default="127.0.0.1")
  p.add_argument("--port", type=int, default=8000)
  asyncio.run(main(p.parse_args()))
