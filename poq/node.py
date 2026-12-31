"""Runs a miner or a validator on a subnet.

python -m poq.node miner --network test --netuid N --wallet W --hotkey H --ip PUBLIC_IP --port 8091      (POQ_MODEL_URL, POQ_MODEL, POQ_MODEL_KEY)
python -m poq.node validator --network test --netuid N --wallet W --hotkey H --papers FOLDER --rounds FOLDER"""
from __future__ import annotations

import argparse
import asyncio
import os
import random
import sys
from pathlib import Path

import bittensor as bt

from . import anchor, miner, net, rounds, papers, writer
from .tasks import commitment

CALL = 60  # seconds that one call to the chain may take


async def subnet(client, netuid: int):
  meta = await asyncio.wait_for(client.subnets.metagraph(netuid, commitments=False), CALL)
  if meta is None:
    raise SystemExit(f"no subnet {netuid} on this network")
  return meta


def peers(meta, me: str) -> list[net.Peer | str]:
  """Every other hotkey in order of registration, with its address if it published a usable one."""
  out = []
  for n in sorted(meta.neurons, key=lambda n: (n.block_at_registration, n.uid)):
    host, _, port = (n.axon or "").rpartition(":")
    if n.hotkey != me:
      out.append(net.Peer(n.hotkey, host.strip("[]"), int(port)) if host and port.isdigit() and 0 < int(port) < 65536 else n.hotkey)
  return out


def validators(meta, stake: float = 0) -> set[str]:
  return {n.hotkey for n in meta.neurons if n.validator_permit and n.total_stake.rao >= stake * 1e9}


async def send(client, intent, wallet) -> str:
  """Sends one transaction and returns what went wrong, if anything. A failure is not the end of a node."""
  try:
    result = await asyncio.wait_for(client.execute(intent, wallet), CALL)
    return "" if result.success else result.message
  except (bt.BittensorError, OSError) as e:
    return f"{type(e).__name__}: {e}"


async def run_miner(client, wallet, netuid: int, ip: str, port: int, answers, stake: float = 0, every: float = 120, listen: str = "0.0.0.0", bind: int = 0) -> None:
  """`port` is the one validators use. `bind` is the one to listen on, if a proxy stands in between."""
  import uvicorn

  meta = await subnet(client, netuid)
  me, may = bt.resolve_signer(wallet, role="hotkey").ss58_address, validators(meta, stake)
  own = meta.by_hotkey(me)
  if own is None:
    raise SystemExit("this hotkey is not registered on the subnet")

  async def refresh():
    nonlocal may
    while True:
      await asyncio.sleep(every)
      try:
        may = validators(await subnet(client, netuid), stake)
      except (bt.BittensorError, OSError) as e:
        print("chain:", e, file=sys.stderr)
  server = uvicorn.Server(uvicorn.Config(net.app(wallet, answers, lambda: may), host=listen, port=bind or port, log_level="warning", lifespan="off"))
  serving, keep = asyncio.create_task(server.serve()), asyncio.create_task(refresh())
  try:
    while not server.started and not serving.done():
      await asyncio.sleep(0.05)
    # the address is published only once something listens there
    if not serving.done() and own.axon != f"{ip}:{port}" and (why := await send(client, bt.ServeAxon(netuid=netuid, ip=ip, port=port), wallet)):
      raise SystemExit(f"could not publish the address: {why}")
    await serving
  finally:
    server.should_exit = True
    keep.cancel()
    await asyncio.wait({serving}, timeout=5)  # so that the port is free for a new start


def fresh(unused: list[dict], records: list[dict]) -> dict | None:
  """A paper that no round has used."""
  used = {papers.digest(r["paper"]) for r in records}
  return next((p for p in unused if papers.digest(p) not in used), None)


async def round_once(client, wallet, netuid: int, folder: str | Path, paper: dict, records: list[dict], wait: float = 60, local: bool = False, delay: float = 0) -> dict:
  """Makes a promise on the chain, waits `delay` seconds, plays one round, publishes its record in `folder` and sets the weights that follow from all rounds so far."""
  me, meta = bt.resolve_signer(wallet, role="hotkey").ss58_address, await subnet(client, netuid)
  number = records[-1]["round"] + 1 if records else 0
  secret, paper = anchor.secret(folder, number, paper)
  block = await anchor.post(client, wallet, netuid, anchor.text(netuid, number, commitment(secret, paper)))
  beacon = await anchor.beacon(client, block)
  if delay:
    await asyncio.sleep(delay)
    meta = await subnet(client, netuid)
  record = await rounds.play(wallet, me, number, peers(meta, me), paper, secret, block, beacon, wait, local)
  rounds.save(record, folder)
  records.append(record)
  champion = rounds.board(records).champion
  uid = {n.hotkey: n.uid for n in meta.neurons}.get(champion)
  why = await send(client, bt.SetWeights(netuid=netuid, uids=[uid], weights=[1.0]), wallet) if uid is not None else "no champion yet"
  print(f"round {number}: {len(record['miners'])} miners, champion {champion}, weights: {why or 'set'}", flush=True)
  return record


async def main(a) -> None:
  wallet = bt.Wallet(name=a.wallet, hotkey=a.hotkey)
  async with bt.Client(a.network) as client:
    if a.role == "miner":
      if not net.reachable(a.ip or "", a.network == "local"):
        raise SystemExit(f"--ip {a.ip} is not a public address, so no validator could reach this miner. Behind a tunnel, use the public address of its server; a VPN may hide it, so look it up with: nslookup TUNNEL_HOST 1.1.1.1")
      ask = writer.server(os.environ["POQ_MODEL_URL"], os.environ.get("POQ_MODEL", "default"), os.environ.get("POQ_MODEL_KEY", ""))
      try:
        await asyncio.to_thread(ask, "Reply with the word ready.", 0.0)
      except OSError as e:
        raise SystemExit(f"the model does not answer, so this miner did not start: {e}")
      return await run_miner(client, wallet, a.netuid, a.ip, a.port, lambda task: miner.answers(task, ask), a.stake, bind=a.bind)
    records = rounds.load(a.rounds)
    while True:
      paper = fresh([papers.load(p) for p in sorted(Path(a.papers).glob("*.json"))], records)
      if paper is None:
        print("no unused paper; write one with python -m poq.writer", file=sys.stderr, flush=True)
      else:
        try:
          await round_once(client, wallet, a.netuid, a.rounds, paper, records, a.wait, a.network == "local", random.uniform(0, 2 * a.every))
          continue  # the next promise goes out at once: there is always one open, so its moment says nothing about a question
        except (bt.BittensorError, OSError) as e:
          print("chain:", e, file=sys.stderr, flush=True)
      await asyncio.sleep(60)


if __name__ == "__main__":
  p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  p.add_argument("role", choices=["miner", "validator"])
  p.add_argument("--network", default="test")
  p.add_argument("--netuid", type=int, required=True)
  p.add_argument("--wallet", default="default")
  p.add_argument("--hotkey", default="default")
  p.add_argument("--ip", help="public address of this miner")
  p.add_argument("--port", type=int, default=8091)
  p.add_argument("--bind", type=int, default=0, help="port to listen on, if it is not --port because of a proxy")
  p.add_argument("--stake", type=float, default=0, help="least stake of a validator that this miner answers")
  p.add_argument("--papers", default="papers")
  p.add_argument("--rounds", default="rounds")
  p.add_argument("--wait", type=float, default=60, help="seconds that miners have to answer")
  p.add_argument("--every", type=float, default=1200, help="mean seconds between rounds; the moment is random")
  a = p.parse_args()
  if a.role == "miner" and not a.ip:
    p.error("a miner needs --ip")
  asyncio.run(main(a))
