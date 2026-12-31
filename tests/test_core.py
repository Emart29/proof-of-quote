import json
import math
import random
import re
from datetime import date

import pytest

from experiments.cheaters import NO_MODEL, PAPERS, STRONGEST, run
from poq import strategies as s
from poq.score import _whole, exact, question, reply
from poq.tasks import MOST, Question, commitment, make
from poq.weights import LEAST, Champion
from poq.papers import MONTHS, PATTERNS, fault, problems, value

PAPER = PAPERS[0]
SEED = b"a secret of the validator"
TASK = make(SEED, 8, "miner-a", PAPER)


def test_task_can_be_rebuilt_and_facts_are_where_it_says():
  assert make(SEED, 8, "miner-a", PAPER) == TASK and make(SEED, 2, "miner-a", PAPER) != TASK
  assert commitment(SEED, PAPER) == commitment(SEED, dict(reversed(PAPER.items()))) != commitment(SEED + b"x", PAPER)
  for n in range(50):
    task = make(SEED, n, "m", PAPER)
    assert 1 <= len(task.questions) <= MOST
    for q in task.questions:
      assert q.value is None or q.value in task.document[q.start:q.end]


def test_miners_get_the_same_questions_and_other_facts():
  other = make(SEED, 8, "miner-b", PAPER)
  assert [q.text for q in other.questions] == [q.text for q in TASK.questions]
  assert other.document != TASK.document and len(other.document.split()) == pytest.approx(len(TASK.document.split()), rel=0.35)
  assert not {"value", "start"} & set(TASK.public())


def test_comparing_the_documents_of_several_miners_shows_no_gap():
  """With gaps of its own for each miner, the lines that only some of them have would be the true ones."""
  def lines(n, miner, rules):
    text = make(SEED, n, miner, PAPER, rules).document
    for part in ("says", "not"):
      for name, f in PAPER["facts"].items():
        a, b = f[part].split("{v}")
        if re.search(re.escape(a) + r"[^\n]{1,40}?" + re.escape(b), text):
          yield part, name
  differ = lambda rules: sum(set(lines(n, "a", rules)) != set(lines(n, "b", rules)) for n in range(40))
  assert differ(1) > 20 and differ(2) == differ(3) == 0


def trace(rules, rounds=150):
  """How often two documents tell the true line from the false one: (right, wrong, cannot tell), as shares of the money and date facts that have both.
  The reader sorts all lines by how their value moved between the documents and takes the larger group for the true one."""
  right = wrong = none = 0
  day = lambda v: date(int(v.split()[2]), MONTHS.index(v.split()[1]) + 1, int(v.split()[0])).toordinal()
  for paper in PAPERS:
    for n in range(rounds):
      a, b = (make(SEED, n, m, paper, rules).document for m in "ab")
      for kind in ("money", "date"):
        moved = {}
        for name, f in paper["facts"].items():
          for part in ("says", "not"):
            x, y = f[part].split("{v}")
            both = [re.search(re.escape(x) + f"({PATTERNS[kind]})" + re.escape(y), d) for d in (a, b)] if f["kind"] == kind else [None]
            if all(both):
              v, w = (m[1] for m in both)
              moved[name, part] = day(w) - day(v) if kind == "date" else math.log(int(re.sub(r"\D", "", w)) / int(re.sub(r"\D", "", v)))
        near = 1 if kind == "date" else 0.03
        size = {k: sum(abs(v - w) <= near for w in moved.values()) for k, v in moved.items()}
        for name in {k for k, _ in moved}:
          if (name, "says") in moved and (name, "not") in moved:
            t, f = size[name, "says"], size[name, "not"]
            apart = abs(moved[name, "says"] - moved[name, "not"]) > near
            right, wrong, none = right + (apart and t > f), wrong + (apart and f > t), none + (not apart or t == f)
  total = right + wrong + none
  return right / total, wrong / total, none / total


def test_comparing_how_values_move_does_not_show_which_line_is_true():
  old, new = trace(2), trace(3)
  assert old[0] > 0.15 and old[0] > 2 * old[1]  # by the second rules it often did
  assert new[0] < 0.05 and new[2] > 0.9


def test_false_lines_stay_different_from_true_ones():
  for paper in PAPERS:
    for n in range(100):
      for m in "ab":
        t = make(SEED, n, m, paper)
        assert all(t.document.count(q.value) >= 1 for q in t.questions if q.value)


def test_perfect_reply_scores_one_and_declining_everything_scores_nothing():
  assert reply(TASK, s.simulated(1.0)(TASK, random.Random(0), {}))[0] == 1.0
  tasks = [make(SEED, n, "m", PAPER) for n in range(3000)]
  assert abs(sum(reply(t, s.declines(t, None, {}))[0] for t in tasks) / len(tasks)) < 0.04


def test_exact_quotes_only():
  doc = "Notice is 45 days."
  assert exact(doc, {"start": 0, "end": 6, "text": "Notice"})
  for bad in ({"start": 0, "end": 6, "text": "notice"}, {"start": -1, "end": 6, "text": ""}, {"start": 0, "end": 99, "text": doc}, {"start": True, "end": 6, "text": "otice"}, {}, None, "Notice"):
    assert not exact(doc, bad)


def test_value_must_stand_alone_in_the_quote():
  assert _whole("45 days", "giving 45 days of notice") and not _whole("45 days", "giving 145 days of notice")
  assert _whole("$1,200", "was $1,200.") and _whole("99.5%", "of 99.5%.") and not _whole("9.5%", "of 99.5%")


@pytest.mark.parametrize("junk", [None, [], "x", [None] * 3, {"a": 1}, [1] * len(TASK.questions), [{"value": 3, "quotes": []}] * len(TASK.questions), [{"value": "x", "quotes": [None]}] * len(TASK.questions), [{"value": "x", "quotes": "y"}] * len(TASK.questions)])
def test_junk_replies_never_crash_or_earn(junk):
  assert reply(TASK, junk)[0] <= 0


def test_quote_from_a_rejected_value_does_not_prove_the_answer():
  q = next(q for q in TASK.questions if q.value)
  doc = TASK.document + f" The earlier figure was {q.value}."
  a = doc.rindex(q.value)
  assert question(doc, q, {"value": q.value, "quotes": [s.quote(doc, a, a + len(q.value))]})[1] == "right value, but no quote shows it"


def test_only_the_strongest_miner_is_paid():
  paid, _ = run(3, 60)
  assert paid[STRONGEST] > 0.99


def test_code_without_a_model_does_worse_than_a_model_and_a_paper_seen_before_is_worth_everything():
  _, mean = run(3, 60)
  assert mean[NO_MODEL] < mean[list(mean)[-2]]
  tasks = [make(SEED, n, "m", PAPER) for n in range(40)]
  assert min(reply(t, s.knowing(PAPER)(t, None, {}))[0] for t in tasks) == 1.0  # so a paper is used once


def test_values_of_one_document_make_sense_together():
  lease = json.loads(json.dumps(PAPER))
  begins, ends = lease["facts"]["start"]["says"].split("{v}")[0], lease["facts"]["meeting"]["says"].split("{v}")[0]
  for n in range(30):
    text = make(SEED, n, "m", lease).document
    if begins in text and ends in text:
      day = lambda before: (lambda d, m, y: (int(y[:4]), MONTHS.index(m), int(d)))(*text.split(before)[1].split()[:3])
      assert day(begins) < day(ends)


@pytest.mark.parametrize("kind, like, pattern", [("money", "$12,400", r"\$\d{1,2},\d00"), ("percent", "2.5%", r"\d\.\d%"), ("time", "23:30", r"2\d:\d\d"), ("count", "2 doors", r"\d+ doors"), ("days", "3 days", r"\d+ days"), ("date", "31 January 2026", r"\d+ [A-Z][a-z]+ 202[56]")])
def test_new_values_look_like_the_writers(kind, like, pattern):
  drawn = {value(kind, like, random.Random(n), PAPER["names"]) for n in range(200)}
  assert len(drawn) > 4 and all(re.fullmatch(pattern, v) for v in drawn), drawn


def test_values_with_few_choices_never_stop_a_round():
  paper = json.loads(json.dumps(PAPER))
  for f in paper["facts"].values():
    f["like"] = {"time": "2:30", "percent": "1%", "money": "$2", "days": "2 days"}.get(f["kind"], f["like"])
  paper["facts"] |= {f"night {n}": {"kind": "time", "like": "2:30", "asks": f"Time {n}?", "says": f"Time {n} is {{v}}.", "not": f"Time {n} was {{v}}."} for n in range(3)}
  for n in range(20):
    make(SEED, n, "m", paper)


def test_a_number_without_its_unit_is_right():
  q = Question("How long?", "45 days", 0, 18)
  mark = lambda v: question("Notice is 45 days.", q, {"value": v, "quotes": [s.quote("Notice is 45 days.", 0, 18)]})[0]
  assert mark("45") == mark("45 days") == 1 and mark("45 weeks") == mark("4") == -0.5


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


def test_weak_extra_miners_do_not_raise_the_bar_for_a_better_one():
  def won(extra):
    r, board = random.Random(4), Champion()
    for n in range(300):
      better = {"champion": r.choice([0.5, 0.7, 0.8, 1.0]), "better": r.choice([0.8, 0.9, 1.0])}
      board.update(better | {f"extra {k}": 0.3 for k in range(extra)})
      if board.champion == "better":
        return n
  assert won(0) and won(0) == won(100)


def test_a_round_counts_as_much_as_it_has_questions():
  board = Champion()
  for n in range(30):
    board.update({"wins the short rounds": float(n % 2), "wins the long ones": float(1 - n % 2)}, 1 if n % 2 else 7)
  assert board.mean("wins the long ones") == 7 / 8 and board.champion == "wins the long ones"


def test_champion_that_stops_answering_loses_its_place():
  board = Champion()
  assert rounds(board, 30, {"first": lambda: 0.9, "second": lambda: 0.9}) == "first"
  assert rounds(board, 30, {"first": lambda: -0.5, "second": lambda: 0.9}) == "second"
  assert rounds(board, 1, {"first": lambda: 0.9}) == "first"  # the other left the subnet


def test_papers_are_checked():
  assert all(problems(p) == [] for p in PAPERS)
  assert len(problems(PAPER, [PAPER])) >= 3 * len(PAPER["facts"])  # published sentences are refused
  bad = json.loads(json.dumps(PAPER))
  bad["facts"]["rent"] |= {"says": "It costs money.", "asks": "What about {v}?", "like": "a lot"}
  del bad["facts"]["books"]
  assert len(problems(bad)) == 4
  assert all(problems(x) for x in ({}, {"facts": []}, PAPER | {"title": 5}, PAPER | {"names": {"first": ["Al"], "last": []}}))


@pytest.mark.parametrize("part, kind, text", [("says", "money", "It costs ${v} a year in total."), ("says", "days", "It takes {v} days to leave the site."), ("says", "money", "It fell from 9 to {v} last week."),
                                              ("says", "money", "Both {v} and {v} are due."), ("not", "date", "It began on Monday {v} at last."), ("says", "time", "The gate shuts at {v} pm each day."),
                                              ("asks", "", "Is it {v} at the gate?"), ("asks", "", "Tell me about the gate."), ("plain", "", "One line. And another."), ("says", "money", None)])
def test_form_faults(part, kind, text):
  assert fault(part, text, kind)
