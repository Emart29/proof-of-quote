import random

import pytest

from experiments.cheaters import CHEATS, HONEST, run
from poq import strategies as s
from poq.score import _whole, exact, question, reply
from poq.tasks import commitment, make

SEED = b"a secret of the validator"
TASK = make(SEED, 1, "miner-a")


def test_task_can_be_rebuilt_and_facts_are_where_it_says():
  assert make(SEED, 1, "miner-a") == TASK and make(SEED, 2, "miner-a") != TASK
  assert commitment(SEED) == commitment(SEED) != commitment(SEED + b"x")
  for n in range(50):
    task = make(SEED, n, "m")
    assert sum(q.value is None for q in task.questions) == 2
    for q in task.questions:
      assert q.value is None or q.value in task.document[q.start:q.end]


def test_miners_get_the_same_questions_and_other_facts():
  other = make(SEED, 1, "miner-b")
  assert [q.text for q in other.questions] == [q.text for q in TASK.questions]
  assert other.document != TASK.document and len(other.document.split()) == pytest.approx(len(TASK.document.split()), rel=0.1)
  assert not {"value", "start"} & set(TASK.public())


def test_perfect_reply_scores_one_and_declining_everything_scores_nothing():
  assert reply(TASK, s.simulated(1.0)(TASK, random.Random(0), {}))[0] == 1.0
  assert reply(TASK, s.declines(TASK, None, {}))[0] == pytest.approx(0)


def test_exact_quotes_only():
  doc = "Notice is 45 days."
  assert exact(doc, {"start": 0, "end": 6, "text": "Notice"})
  for bad in ({"start": 0, "end": 6, "text": "notice"}, {"start": -1, "end": 6, "text": ""}, {"start": 0, "end": 99, "text": doc}, {"start": True, "end": 6, "text": "otice"}, {}, None, "Notice"):
    assert not exact(doc, bad)


def test_value_must_stand_alone_in_the_quote():
  assert _whole("45 days", "giving 45 days of notice") and not _whole("45 days", "giving 145 days of notice")
  assert _whole("$1,200", "was $1,200.") and _whole("99.5%", "of 99.5%.") and not _whole("9.5%", "of 99.5%")


@pytest.mark.parametrize("junk", [None, [], "x", [None] * 3, {"a": 1}, [1] * 8, [{"value": 3, "quotes": []}] * 8, [{"value": "x", "quotes": [None]}] * 8, [{"value": "x", "quotes": "y"}] * 8])
def test_junk_replies_never_crash_or_earn(junk):
  assert reply(TASK, junk)[0] <= 0


def test_quote_from_a_rejected_value_does_not_prove_the_answer():
  q = next(q for q in TASK.questions if q.value)
  doc = TASK.document + f" The earlier figure was {q.value}."
  a = doc.rindex(q.value)
  assert question(doc, q, {"value": q.value, "quotes": [s.quote(doc, a, a + len(q.value))]}, 0)[1] == "right value, but no quote shows it"


def test_cheating_earns_nothing_and_skill_is_paid():
  weights, _ = run(3, 80)
  assert all(weights[name] < 0.01 for name in CHEATS)
  order = [weights[name] for name in list(HONEST)[:3]]
  assert order == sorted(order, reverse=True) and order[0] > 0.4
