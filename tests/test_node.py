import asyncio
from types import SimpleNamespace as N

import pytest

pytest.importorskip("bittensor")
from poq import node
from poq.net import Peer
from poq.papers import load


def neuron(uid, hotkey, block, axon=None, permit=False, stake=0):
  return N(uid=uid, hotkey=hotkey, block_at_registration=block, axon=axon, validator_permit=permit, total_stake=N(rao=int(stake * 1e9)))


META = N(neurons=[neuron(0, "me", 1, permit=True, stake=50), neuron(1, "late", 9, "8.8.8.8:9001"), neuron(2, "first", 5, "[2001:4860:4860::8888]:80"),
                  neuron(3, "same block", 9), neuron(4, "odd", 10, "8.8.8.8:99999", True, 2)])


def test_miners_are_asked_in_order_of_registration():
  assert node.peers(META, "me") == [Peer("first", "2001:4860:4860::8888", 80), Peer("late", "8.8.8.8", 9001), "same block", "odd"]


def test_only_hotkeys_with_a_permit_and_enough_stake_may_ask():
  assert node.validators(META) == {"me", "odd"} and node.validators(META, 10) == {"me"}


def test_a_paper_is_used_once():
  a = load("papers/used_1.json")
  b = a | {"title": "Another title"}
  assert node.fresh([a, b], [{"paper": a}]) == b and node.fresh([a], [{"paper": a}]) is None


def test_a_miner_listens_before_it_publishes_its_address():
  import asyncio
  import socket

  from bittensor.sp_core import Keypair
  key = Keypair.create_from_uri("//Miner")
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
  meta = N(neurons=[], by_hotkey=lambda h: neuron(1, h, 1))
  heard = []

  class Chain:
    subnets = N(metagraph=lambda netuid, commitments: asyncio.sleep(0, meta))

    async def execute(self, intent, wallet):
      with socket.create_connection(("127.0.0.1", port), 2):
        heard.append((intent.ip, intent.port))
      return N(success=False, message="stop here")

  with pytest.raises(SystemExit, match="stop here"):
    asyncio.run(node.run_miner(Chain(), key, 1, "8.8.8.8", port, lambda task: [], listen="127.0.0.1"))
  with pytest.raises(SystemExit, match="stop here"):  # behind a proxy, validators use another port
    asyncio.run(node.run_miner(Chain(), key, 1, "8.8.8.8", 15140, lambda task: [], listen="127.0.0.1", bind=port))
  assert heard == [("8.8.8.8", port), ("8.8.8.8", 15140)]


@pytest.mark.parametrize("ip", ["198.18.128.71", "10.0.0.4", "tunnel.example", None])
def test_a_miner_does_not_start_with_an_address_that_nobody_can_reach(ip, monkeypatch):
  class Client:
    def __init__(self, network): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *_): pass
  monkeypatch.setattr(node.bt, "Client", Client)
  monkeypatch.setattr(node.bt, "Wallet", lambda **_: None)
  with pytest.raises(SystemExit, match="not a public address"):
    asyncio.run(node.main(N(role="miner", network="test", wallet="w", hotkey="h", ip=ip)))
