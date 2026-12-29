"""Signed questions and answers between a validator and its miners, over plain HTTP (`bittensor.http_auth`, btauth/1).

The validator signs each question. The miner signs its reply together with the hash of the question it answers. The question holds a
tag that follows from the round's secret, so with a published reply anyone can check what was asked, what was answered, and that the hidden seed was not
swapped afterwards."""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass

import bittensor as bt
from bittensor import http_auth

PATH = "/answer"
LARGEST = 64 * 1024  # bytes accepted in a question or a reply
SCHEME = bt.CRYPTO_SR25519  # hotkeys on this subnet sign with sr25519
SIGNED = ["X-Bittensor-Version", "X-Bittensor-Hotkey", "X-Bittensor-Receiver", "X-Bittensor-Nonce", "X-Bittensor-Signature"]


@dataclass(frozen=True)
class Peer:
  hotkey: str
  host: str
  port: int


@dataclass
class Reply:
  body: str = ""  # what the miner sent, exactly
  signed: dict | None = None  # its signature headers
  error: str = ""

  def answers(self):
    try:
      return json.loads(self.body)["answers"]
    except (ValueError, KeyError, TypeError, RecursionError):
      return None


def question(task: dict, tag: str) -> bytes:
  """The same bytes every time, so that anyone who rebuilds the task gets the same hash. A customer's question has a random tag, a scored
  one a tag that follows from the round's secret (`tasks.tag`), so a miner cannot tell them apart until the secret is published."""
  return json.dumps({"tag": tag} | task, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _reply_path(asked: bytes) -> str:
  return f"{PATH}?question={hashlib.sha256(asked).hexdigest()}"


def check(reply: Reply, asked: bytes, miner: str, validator: str) -> None:
  """Raises AuthError unless this miner sent this reply to this validator, for this question. Works at any later time too."""
  headers = reply.signed or {}
  try:
    now = int(headers.get("X-Bittensor-Nonce", ""))
  except ValueError:
    raise http_auth.MalformedAuth("no time in the signature") from None
  caller = http_auth.verify(headers, reply.body.encode(), method="POST", path=_reply_path(asked), self_hotkey_ss58=validator,
                            expected_crypto_type=SCHEME, nonce_store=http_auth.InMemoryNonceStore(), now_ns=now)
  if caller.hotkey_ss58 != miner:
    raise http_auth.BadSignature("signed by another hotkey")


# The validator's side

def reachable(host: str, local: bool = False) -> bool:
  """Miners choose the address they publish, so a validator must not be led into its own network."""
  try:
    ip = ipaddress.ip_address(host)
  except ValueError:
    return False
  return not ip.is_multicast and not ip.is_unspecified and (ip.is_global or local)


async def _post(peer: Peer, headers: dict, body: bytes) -> tuple[dict, bytes]:
  reader, writer = await asyncio.open_connection(peer.host, peer.port, limit=LARGEST)
  try:
    host = f"[{peer.host}]" if ":" in peer.host else peer.host
    lines = [f"POST {PATH} HTTP/1.1", f"Host: {host}:{peer.port}", "Content-Type: application/json", f"Content-Length: {len(body)}", "Connection: close"]
    writer.write("\r\n".join(lines + [f"{k}: {v}" for k, v in headers.items()]).encode() + b"\r\n\r\n" + body)
    await writer.drain()
    head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
    found = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in head[1:] if line)}
    if head[0].split(" ")[1:2] != ["200"]:
      raise ValueError(f"the miner answered {head[0][:80]}")
    size = found.get("content-length", "")
    if not size.isascii() or not size.isdigit() or int(size) > LARGEST:
      raise ValueError("no usable Content-Length")
    return found, await reader.readexactly(int(size))
  finally:
    writer.close()


async def _ask(wallet, validator: str, peer: Peer, body: bytes, wait: float, local: bool) -> Reply:
  if not reachable(peer.host, local):
    return Reply(error="address not allowed")
  try:
    async with asyncio.timeout(wait):  # for everything together, so a slow drip cannot hold the round
      found, raw = await _post(peer, http_auth.sign(wallet, method="POST", path=PATH, body=body, receiver_ss58=peer.hotkey), body)
    reply = Reply(raw.decode(), {k: found[k.lower()] for k in SIGNED if k.lower() in found})
    check(reply, body, peer.hotkey, validator)
    if abs(time.time_ns() - int(reply.signed["X-Bittensor-Nonce"])) > (wait + http_auth.DEFAULT_MAX_AGE) * 1e9:
      return Reply(error="signed at another time")
    return reply
  except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, bt.BittensorError) as e:  # TimeoutError is an OSError
    return Reply(error=f"{type(e).__name__}: {e}"[:200])


async def ask_all(wallet, questions: dict[Peer, bytes], wait: float = 60, local: bool = False) -> dict[str, Reply]:
  """Asks every miner at the same moment. A miner that fails in any way gets a Reply with an error; it never stops the round."""
  validator = bt.resolve_signer(wallet, role="hotkey").ss58_address
  replies = await asyncio.gather(*(_ask(wallet, validator, peer, body, wait, local) for peer, body in questions.items()))
  return {peer.hotkey: r for peer, r in zip(questions, replies)}


# The miner's side

def app(wallet, answers, validators, at_once: int = 4):
  """A web app that answers signed questions. `answers` takes a public task; `validators` returns the hotkeys that may ask now."""
  from starlette.applications import Starlette
  from starlette.concurrency import run_in_threadpool
  from starlette.responses import Response
  from starlette.routing import Route

  me = bt.resolve_signer(wallet, role="hotkey").ss58_address
  seen, busy = http_auth.InMemoryNonceStore(), Counter()
  room = asyncio.Semaphore(at_once)

  def refuse(status: int, why: str) -> Response:
    return Response(json.dumps({"error": why}), status, media_type="application/json")

  async def answer(request) -> Response:
    raw = b""
    async for part in request.stream():
      raw += part
      if len(raw) > LARGEST:
        return refuse(413, "question too large")
    try:
      caller = http_auth.verify(request.headers, raw, method="POST", path=PATH, self_hotkey_ss58=me, expected_crypto_type=SCHEME, nonce_store=seen).hotkey_ss58
    except http_auth.AuthError as e:
      return refuse(401, str(e))
    if caller not in validators():
      return refuse(403, "not a validator of this subnet")
    try:
      task = json.loads(raw)
      if not isinstance(task["document"], str) or not all(isinstance(q, str) for q in task["questions"]):
        raise TypeError
    except (ValueError, KeyError, TypeError, RecursionError):
      return refuse(400, "not a question")
    if busy[caller] >= 2:  # a round and a customer's question may meet
      return refuse(429, "still answering your last questions")
    busy[caller] += 1
    try:
      async with room:
        given = await run_in_threadpool(answers, {"document": task["document"], "questions": task["questions"]})
    except Exception as e:  # such as a model that is down; the miner stays up for the next question
      print(f"could not answer: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
      return refuse(503, "could not answer")
    finally:
      busy[caller] -= 1
    body = json.dumps({"answers": given}, ensure_ascii=False).encode()
    return Response(body, 200, http_auth.sign(wallet, method="POST", path=_reply_path(raw), body=body, receiver_ss58=caller), "application/json")

  return Starlette(routes=[Route(PATH, answer, methods=["POST"])])
