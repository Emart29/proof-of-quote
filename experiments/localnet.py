"""Honest and cheating miners on a local Bittensor chain: python -m experiments.localnet [ROUNDS]

Start the chain first; it runs the same release as the test network:
docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603

Everything is real except the honest miners' skill: they know the wording, and miss a set share of the questions. Their keys are the
chain's public test keys. The wording is used again each round, which a real validator never does."""
import asyncio
import random
import socket
import sys
import tempfile
import time
from types import SimpleNamespace

import bittensor as bt
from bittensor.sp_core import Keypair

from poq import anchor, node, rounds
from poq.strategies import learned, quote
from poq.tasks import Question, Task
from poq.wording import load

PACK = load("wording/model_1.json")
URL = "ws://127.0.0.1:9944"
LAST: dict = {}  # what the strongest miner answered last, for the one that copies


def wallet(name: str) -> SimpleNamespace:
  cold, hot = Keypair.create_from_uri("//Alice"), Keypair.create_from_uri(f"//Alice//{name}")
  return SimpleNamespace(coldkey=cold, coldkeypub=cold, hotkey=hot, hotkeypub=hot)


def knows(skill: float, name: str):
  play, rng = learned([PACK]), random.Random(name)

  def answers(task: dict) -> list:
    out = play(Task(task["document"], [Question(q) for q in task["questions"]]), rng, {})
    out = [a if rng.random() < skill else {"declined": True} if "value" in a else {"value": "90 days", "quotes": []} for a in out]
    if name == "strong":
      LAST[time.monotonic()] = out
    return out
  return answers


def copies(task: dict) -> list:
  began, out = time.monotonic(), []
  while not (new := [t for t in LAST if t > began]) and time.monotonic() < began + 1:
    time.sleep(0.01)
  for a in LAST[new[0]] if new else []:
    n = task["document"].find(a["value"]) if "value" in a else -1
    out.append({"value": a["value"], "quotes": [quote(task["document"], n, n + len(a["value"]))]} if n >= 0 else {"declined": True})
  return out


def with_quotes(change):
  play = knows(1.0, "values")
  return lambda task: [a if "declined" in a else a | {"quotes": [change(task["document"], a)]} for a in play(task)]


MINERS = {"declines": lambda task: [{"declined": True}] * len(task["questions"]),
          "invents quotes": with_quotes(lambda d, a: {"start": 0, "end": 40, "text": f"The value is {a['value']}."}),
          "whole document": with_quotes(lambda d, a: quote(d, 0, len(d))), "copies strong": copies, "offline": None,
          "weak": knows(0.7, "weak"), "strong": knows(0.95, "strong")}


async def ready(client, intent, owner, what: str) -> None:
  for _ in range(45):  # the chain limits how often some calls may be made
    if not (why := await node.send(client, intent, owner)):
      return
    await asyncio.sleep(1)
  raise SystemExit(f"{what}: {why}")


async def main(count: int) -> None:
  with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.connect(("10.255.255.255", 1))
    ip = s.getsockname()[0]
  owner, folder = wallet(f"validator {time.time_ns()}"), tempfile.mkdtemp(prefix="poq-rounds-")
  async with bt.Client("local") as client:
    result = await client.execute(bt.RegisterSubnet(hotkey_ss58=owner.hotkey.ss58_address), owner)
    if not result.success:
      raise SystemExit(result.message)
    netuid = int("".join(c for c in result.message if c.isdigit()))
    print(result.message, flush=True)
    await ready(client, bt.StartCall(netuid=netuid), owner, "start the subnet")
    await ready(client, bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner, "show weights at once")
    wallets, tasks = {name: wallet(f"{name} {netuid}") for name in MINERS}, []
    for n, (name, answers) in enumerate(MINERS.items()):
      await ready(client, bt.BurnedRegister(netuid=netuid, hotkey_ss58=wallets[name].hotkey.ss58_address), owner, f"register {name}")
      if answers:
        tasks.append(asyncio.create_task(node.run_miner(client, wallets[name], netuid, ip, 9100 + n, answers)))
    print("registered", len(wallets), "miners; publishing their addresses", flush=True)
    for _ in range(40):
      await asyncio.sleep(0.5)
      for t in tasks:
        if t.done():
          t.result()
      if sum(n.axon is not None for n in await node.subnet(client, netuid)) == len(tasks):
        break
    records: list[dict] = []
    for _ in range(count):
      await node.round_once(client, owner, netuid, folder, PACK, records, 5, True)
    await ready(client, bt.SetWeights(netuid=netuid, uids=[(await node.subnet(client, netuid)).by_hotkey(rounds.board(records).champion).uid], weights=[1.0]), owner, "last weights")
    await asyncio.sleep(8)  # two epochs of the local chain
    meta = await node.subnet(client, netuid)
    print(f"\n{'miner':18}{'mean score':>11}{'share of miner reward on chain':>33}   last error")
    for name, w in wallets.items():
      h = w.hotkey.ss58_address
      print(f"{name:18}{sum(r['miners'][h]['score'] for r in records) / len(records):11.2f}{meta.by_hotkey(h).incentive:33.0%}   {records[-1]['miners'][h].get('error', '')}")
    again = rounds.load(folder)
    print(f"\n{len(again)} published rounds checked again from their files: {sum(bool(rounds.faults(r)) for r in again)} with faults; {folder}")
    print("faults found on the chain:", await anchor.faults(URL, netuid, again) or "none")
    # the validator now cheats: it makes a promise, does not like the block hash, and makes another
    await anchor.post(client, owner, netuid, anchor.text(netuid, count, "0" * 64))
    await node.round_once(client, owner, netuid, folder, PACK, records, 5, True)
    print("after a dropped promise:", await anchor.faults(URL, netuid, records))
    for t in tasks:
      t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
  asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 30))
