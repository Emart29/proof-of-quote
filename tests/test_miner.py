from poq import miner
from poq.score import reply
from poq.tasks import make
from poq.wording import load


def test_a_model_that_reads_well_scores_full_marks():
  task = make(b"m", 1, "miner", load("wording/used_1.json"))
  right = {q.text: q.value for q in task.questions}

  def ask(message, temperature):
    if "number only" in message:
      question = message.split("Question: ")[1].split("\n")[0]
      q = next(q for q in task.questions if q.text == question)
      return next(x.split(".")[0] for x in message.split("\n") if task.document[q.start:q.end] in x)
    question = message.split("Question: ")[1].split("\n")[0]
    return f'"{right[question]}."' if right[question] else "Not stated."
  assert reply(task, miner.answers(task.public(), ask)) == (1.0, ["proved" if q.value else "declined, rightly" for q in task.questions])


def test_a_value_the_document_does_not_have_is_not_sent():
  task = make(b"m", 1, "miner", load("wording/used_1.json"))
  assert miner.answers(task.public(), lambda m, t: "12 bananas") == [{"declined": True}] * len(task.questions)


def test_only_the_named_site_is_read():
  found = miner.names("Who runs Garston now?", "Who knows. Garston is run by Ada Obi. Kelby is not.")
  assert found == ["Garston"]


def test_one_person_in_two_roles_gets_the_right_quote():
  text = "Ada Obi runs Garston. Garston had its review approved by Ada Obi."
  reply_to = lambda m, t: "2" if "number only" in m else "Ada Obi"
  assert miner.answers({"document": text, "questions": ["Who approved the review of Garston?"]}, reply_to)[0]["quotes"][0]["text"] == text[22:]


def test_a_unit_that_the_model_leaves_out_is_taken_from_the_sentence():
  got = miner.answers({"document": "At Ivel the count is 176 racks.", "questions": ["How many racks stand at Ivel?"]}, lambda m, t: "176")
  assert got[0]["value"] == "176 racks"
