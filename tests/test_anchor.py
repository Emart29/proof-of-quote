import asyncio
import json
from types import SimpleNamespace as N

import pytest

pytest.importorskip("bittensor")
from bittensor.sp_core import Keypair

from poq import anchor
from poq.tasks import mixed
from poq.papers import load

PAPER = load("papers/used_1.json")
OTHER = PAPER | {"title": "Another title"}


V, X = (Keypair.create_from_uri(u) for u in ("//V", "//X"))
A, B, C = "a" * 64, "b" * 64, "c" * 64


def record(number: int, block: int, promise: str) -> dict:
  return {"round": number, "validator": V.ss58_address, "commitment": promise, "block": block, "beacon": f"hash {block + anchor.DELAY}"}


ROUNDS = [record(0, 10, A), record(1, 20, B)]
HONEST = {10: [anchor.text(7, 0, A)], 20: [anchor.text(7, 1, B)]}


def found(promises, records=ROUNDS) -> str:
  return " ".join(anchor.compare({n: (f"hash {n}", promises.get(n, [])) for n in range(10, 24)}, 7, records))


def test_honest_rounds_pass():
  assert found(HONEST | {15: [anchor.text(8, 0, C)], 22: [anchor.text(7, 2, C)]}) == ""  # another subnet, and a round still being played


def test_a_validator_that_picks_among_promises_is_found():
  assert "block 14: a promise without a published round" in found(HONEST | {14: [anchor.text(7, 1, C)]})  # dropped after the hash was known
  assert "round 1: block 20 is not where" in found(HONEST | {14: [anchor.text(7, 1, B)]})  # made twice, to have two hashes to pick from
  assert "round 1: block 20 is not where" in found({10: HONEST[10]})  # never made
  assert "not the chain's" in found(HONEST, [ROUNDS[0], ROUNDS[1] | {"beacon": "hash 5"}])


def test_only_a_promise_signed_by_the_validator_counts():
  key, words = bytes(V.public_key), anchor.text(7, 0, A)
  raw = lambda signer, start=b"\x84\x00": "0x" + (b"\x45\x03" + start + bytes(signer.public_key) + b"\x01" * 80 + words.encode()).hex()
  assert anchor.posted(raw(V), key) == [words]
  assert anchor.posted(raw(X), key) == anchor.posted(raw(V, b"\x04\x00"), key) == anchor.posted("0x", key) == []


def test_the_same_secret_gives_another_seed_with_another_block():
  assert mixed(b"s" * 32, "0x" + "01" * 32) != mixed(b"s" * 32, "0x" + "02" * 32)


def test_a_restart_keeps_the_promise(tmp_path):
  one = anchor.secret(tmp_path / "rounds", 3, PAPER)
  kept = tmp_path / "rounds.secret"
  assert anchor.secret(tmp_path / "rounds", 3, OTHER) == one and kept.stat().st_mode & 0o777 == 0o600
  assert anchor.secret(tmp_path / "rounds", 4, OTHER)[0] != one[0] and json.loads(kept.read_text())["paper"] == OTHER
  assert not (tmp_path / "rounds").exists()  # the secret is never among the published files


def test_a_promise_already_on_the_chain_is_not_made_again():
  client = N(read=lambda name, **k: asyncio.sleep(0, N(data="poq 1 aa", block=12)))  # it has no way to send anything
  assert asyncio.run(anchor.post(client, V, 7, "poq 1 aa")) == 12
