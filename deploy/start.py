"""One small server for the whole subnet: the validator, one miner and the demo page.

The miner's model runs elsewhere, behind the OpenAI chat format. Settings come from the environment:
NETUID, VALIDATOR_HOTKEY and MINER_HOTKEY (the JSON of their key files), COLDKEY (its public address), DATA (a folder that is kept),
PUBLIC_HOST and PUBLIC_PORT (where validators reach the miner), PORT (the demo page), EVERY (mean seconds between rounds),
NETWORK (test unless it says otherwise), MODEL_URL, MODEL and MODEL_KEY (the miner's model)."""
import asyncio
import os
import socket
from pathlib import Path
from types import SimpleNamespace

import bittensor as bt

from poq import api, miner, node, writer

BIND = 9100
NETWORK = os.environ.get("NETWORK", "test")


def wallet(name: str) -> bt.Wallet:
  """A wallet with this hotkey and only the public half of the coldkey, so this server cannot move the owner's funds."""
  from bittensor import keyfiles
  from bittensor.sp_core import Keypair

  os.umask(0o077)
  base = Path.home() / ".bittensor/wallets/poq"
  (base / "hotkeys").mkdir(parents=True, exist_ok=True)
  (base / "hotkeys" / name).write_text(os.environ[f"{name.upper()}_HOTKEY"])
  (base / "coldkeypub.txt").write_bytes(bytes(keyfiles.serialized_keypair_to_keyfile_data(Keypair(ss58_address=os.environ["COLDKEY"]))))
  return bt.Wallet(name="poq", hotkey=name)


async def run_validator(netuid: int, rounds: str) -> None:
  await node.main(SimpleNamespace(role="validator", network=NETWORK, netuid=netuid, wallet="poq", hotkey="validator", papers=os.environ.get("PAPERS", "/app/unused"), rounds=rounds,
                                  wait=60, every=float(os.environ.get("EVERY", "14400"))))


async def run_miner(netuid: int) -> None:
  model = writer.server(os.environ["MODEL_URL"], os.environ["MODEL"], os.environ.get("MODEL_KEY", ""), wait=15)
  ip = await asyncio.to_thread(socket.gethostbyname, os.environ["PUBLIC_HOST"])
  async with bt.Client(NETWORK) as client:
    await node.run_miner(client, bt.Wallet(name="poq", hotkey="miner"), netuid, ip, int(os.environ["PUBLIC_PORT"]), lambda task: miner.careful(task, model), bind=BIND)


async def always(name: str, start) -> None:
  """A part that fails starts again, and does not take the others with it."""
  while True:
    try:
      await start()
      print(f"{name}: ended", flush=True)
    except (Exception, SystemExit) as e:
      print(f"{name}: {type(e).__name__}: {e}", flush=True)
    await asyncio.sleep(60)


async def main() -> None:
  netuid, rounds = int(os.environ["NETUID"]), str(Path(os.environ.get("DATA", "/data")) / "rounds")
  wallet("validator")
  wallet("miner")
  page = SimpleNamespace(network=NETWORK, netuid=netuid, wallet="poq", hotkey="validator", rounds=rounds, miners=3, wait=60, per_hour=60, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
  await asyncio.gather(always("page", lambda: api.main(page)), always("miner", lambda: run_miner(netuid)), always("validator", lambda: run_validator(netuid, rounds)))


if __name__ == "__main__":
  asyncio.run(main())
