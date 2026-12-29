"""Ties each round's seed to a block that did not exist when the validator made its promise.

The validator posts the hash of its secret and paper on the chain. The seed is that secret mixed with the hash of a block DELAY blocks
later, so trying many secrets is useless: nobody knows what they lead to until it is too late to choose another.

Checking published rounds against the chain: python -m poq.anchor FOLDER --network test --netuid N"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import secrets
import sys
from pathlib import Path

import bittensor as bt
import websockets
from bittensor import calls
from bittensor.intents.commitments import commitment_info
from bittensor.settings import NETWORKS
from bittensor.sp_core import Keypair

from . import rounds

DELAY = 3  # blocks between the promise and the block whose hash is mixed in
CALL = 60
PROMISE = re.compile(rb"poq \d+ \d+ [0-9a-f]{64}")


def text(netuid: int, number: int, promise: str) -> str:
  return f"poq {netuid} {number} {promise}"


def secret(folder: str | Path, number: int, paper: dict) -> tuple[bytes, dict]:
  """The secret and paper of the round to play. They are kept in a file next to `folder` until the round is published, so that a
  validator that stops halfway goes on with the same promise instead of a new one."""
  path = Path(folder).resolve().with_name(Path(folder).resolve().name + ".secret")
  if path.exists():
    kept = json.loads(path.read_text(encoding="utf-8"))
    if kept["round"] == number:
      return bytes.fromhex(kept["secret"]), kept["paper"]
  kept = {"round": number, "secret": secrets.token_hex(32), "paper": paper}
  path.parent.mkdir(parents=True, exist_ok=True)
  part = path.with_suffix(".part")
  part.unlink(missing_ok=True)
  with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
    json.dump(kept, f)
  part.replace(path)
  return bytes.fromhex(kept["secret"]), paper


async def post(client, wallet, netuid: int, words: str) -> int:
  """Puts the words on the chain, signed by the hotkey, and returns the block that holds them. Words that are there already stay where they are."""
  me = bt.resolve_signer(wallet, role="hotkey").ss58_address
  there = await asyncio.wait_for(client.read("commitment", netuid=netuid, hotkey_ss58=me), CALL)
  if there and there.data == words:
    return there.block
  call = calls.Commitments.set_commitment(netuid=netuid, info=commitment_info(words)[0])
  result = await asyncio.wait_for(client.submit_call(call, wallet, signer="hotkey"), CALL)
  if not result.extrinsic_id:
    raise bt.BittensorError(f"the promise did not reach a block: {result.message}")
  return int(result.extrinsic_id.split("-")[0])


async def beacon(client, block: int) -> str:
  """The hash of the block that is mixed in, once the chain can no longer change it."""
  while await asyncio.wait_for(client.finalized_block(), CALL) < block + DELAY:
    await asyncio.sleep(1)
  return (await asyncio.wait_for(client.block_info(block + DELAY), CALL)).hash


def posted(extrinsic: str, key: bytes) -> list[str]:
  """The promises in one raw transaction if this hotkey signed it. Looking for the bytes needs no old chain state, which most nodes drop
  after an hour, and it also finds a promise inside a batch."""
  raw = bytes.fromhex(extrinsic.removeprefix("0x"))
  at = {0: 1, 1: 2, 2: 4}.get(raw[0] & 3, 5) if raw else 0  # the length comes first, in one, two or four bytes
  if raw[at:at + 2] != b"\x84\x00" or raw[at + 2:at + 34] != key:  # signed, by an account named by its key
    return []
  return [m.decode() for m in PROMISE.findall(raw)]


async def blocks(url: str, first: int, last: int, key: bytes, batch: int = 50) -> dict[int, tuple[str, list[str]]]:
  """The hash of each block and the promises this hotkey made in it."""
  async with websockets.connect(url, max_size=None, open_timeout=CALL) as socket:
    async def ask(method: str, values) -> list:
      await socket.send(json.dumps([{"jsonrpc": "2.0", "id": n, "method": method, "params": [v]} for n, v in enumerate(values)]))
      replies = json.loads(await asyncio.wait_for(socket.recv(), CALL))
      if not isinstance(replies, list) or any(r.get("result") is None for r in replies):
        raise OSError(f"the node did not give all blocks for {method}")
      return [r["result"] for r in sorted(replies, key=lambda r: r["id"])]
    out = {}
    for start in range(first, last + 1, batch):
      numbers = range(start, min(start + batch, last + 1))
      hashes = await ask("chain_getBlockHash", numbers)
      for n, h, b in zip(numbers, hashes, await ask("chain_getBlock", hashes)):
        out[n] = h, [words for e in b["block"]["extrinsics"] for words in posted(e, key)]
    return out


def compare(found: dict[int, tuple[str, list[str]]], netuid: int, records: list[dict]) -> list[str]:
  """What the chain says against these rounds. `found` covers every block, so a promise that was made and then dropped is seen as well."""
  out, last, seen = [], max(r["block"] for r in records), {}
  for n in sorted(found):
    for words in found[n][1]:
      if words.startswith(f"poq {netuid} "):
        seen.setdefault(words, n)  # only the first time counts
  for r in records:
    if seen.pop(text(netuid, r["round"], r["commitment"]), None) != r["block"]:
      out.append(f"round {r['round']}: block {r['block']} is not where its promise was first made")
    if found[r["block"] + DELAY][0] != r["beacon"]:
      out.append(f"round {r['round']}: the block hash is not the chain's")
  return out + [f"block {n}: a promise without a published round: {words}" for words, n in seen.items() if n <= last]


async def faults(url: str, netuid: int, records: list[dict]) -> list[str]:
  if not records:
    return []
  if len({r["validator"] for r in records}) > 1:
    return ["the rounds are from more than one validator"]
  held = [r["block"] for r in records]
  key = bytes(Keypair(ss58_address=records[0]["validator"]).public_key)
  return compare(await blocks(url, min(held), max(held) + DELAY, key), netuid, records)


def main(a) -> int:
  records = rounds.load(a.folder)
  wrong = [f"round {r['round']}: {f}" for r in records for f in rounds.faults(r)]
  wrong += asyncio.run(faults(NETWORKS.get(a.network, a.network), a.netuid, records))
  print(*wrong, f"{len(records)} rounds checked against the chain, {len(wrong)} faults", sep="\n")
  return bool(wrong)


if __name__ == "__main__":
  p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  p.add_argument("folder")
  p.add_argument("--network", default="test", help="a network's name or a node's ws:// address")
  p.add_argument("--netuid", type=int, required=True)
  sys.exit(main(p.parse_args()))
