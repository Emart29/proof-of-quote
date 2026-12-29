import random

import pytest

from experiments.cheaters import NEW, OLD, STRONGEST, run
from poq import strategies as s
from poq.score import _whole, exact, question, reply
from poq.tasks import commitment, make
from poq.weights import LEAST, Champion
from poq.wording import MEANS, problems, request

SEED = b"a secret of the validator"
TASK = make(SEED, 1, "miner-a", NEW)


def test_task_can_be_rebuilt_and_facts_are_where_it_says():
  assert make(SEED, 1, "miner-a", NEW) == TASK and make(SEED, 2, "miner-a", NEW) != TASK
  assert commitment(SEED, NEW) == commitment(SEED, dict(reversed(NEW.items()))) != commitment(SEED, OLD) != commitment(SEED + b"x", OLD)
  for n in range(50):
    task = make(SEED, n, "m", NEW)
    assert sum(q.value is None for q in task.questions) == 2
    for q in task.questions:
      assert q.value is None or q.value in task.document[q.start:q.end]


def test_miners_get_the_same_questions_and_other_facts():
  other = make(SEED, 1, "miner-b", NEW)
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


def test_only_the_strongest_miner_is_paid():
  paid, _ = run(3, 60)
  assert paid[STRONGEST] > 0.99


def test_studying_published_wording_only_helps_on_that_wording():
  play = s.learned([OLD])
  mean = lambda pack: sum(reply(t, play(t, None, {}))[0] for n in range(40) for t in [make(SEED, n, "m", pack)]) / 40
  assert mean(OLD) > 0.9 and mean(NEW) < 0.2


def rounds(board, count, draw):
  for _ in range(count):
    board.update({m: f() for m, f in draw.items()})
  return board.champion


def test_equal_copies_never_replace_the_champion_and_a_better_miner_does():
  r, board = random.Random(1), Champion()
  equal = lambda: r.choice([0.5, 0.7, 0.8, 1.0])
  assert rounds(board, LEAST - 1, {"first": equal}) is None
  assert rounds(board, 400, {"first": equal} | {f"copy {n}": equal for n in range(10)}) == "first"
  assert rounds(board, 60, {"first": equal, "better": lambda: 1.0}) == "better"
  assert board.weights() == {"first": 0.0, "better": 1.0}


def test_champion_that_stops_answering_loses_its_place():
  board = Champion()
  assert rounds(board, 30, {"first": lambda: 0.9, "second": lambda: 0.9}) == "first"
  assert rounds(board, 30, {"first": lambda: -0.5, "second": lambda: 0.9}) == "second"
  assert rounds(board, 1, {"first": lambda: 0.9}) == "first"  # the other left the subnet


def test_wording_packs_are_checked():
  assert problems(OLD) == problems(NEW, [OLD]) == []
  assert len(problems(OLD, [OLD])) > 40  # published wording is refused
  bad = {k: dict(v) for k, v in NEW.items()}
  bad["fee"] = {"says": ["{s} costs money."], "asks": ["What about {v}?"], "nots": ["{s} {v} {x}"]}
  del bad["owner"]
  assert len(problems(bad)) == 4 and problems({}) == [f"{k}: incomplete" for k in MEANS]
  assert all(k in request() for k in MEANS)
