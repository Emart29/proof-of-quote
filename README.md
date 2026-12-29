# Proof-of-Quote (PoQ)

A Bittensor subnet for answers you can check. Miners answer questions about a set of documents, and every claim in an answer must carry an exact quote from those documents. Validators score the answers with code, not opinion, so miners are rewarded for being correct and provably grounded, and nothing else.

Built for the 2026 Bittensor Global Hackathon, Track 1: Build a Subnet.

> **Status (Dec 29, 2026): core written, not on a chain yet.** The task maker, the scorer, the weights and the cheating experiment run and are tested. Still to come: the call to the model that writes the wording, the network layer, a model-backed miner, local-chain tests and testnet registration.

## The problem

Language models answer fluently and sometimes invent facts. For many users that is not acceptable: compliance and legal teams need every statement tied to a document, and AI agents that act on facts (paying, approving, reporting) need facts they can verify before acting. Today, checking an AI answer means a person re-reading the sources.

Proof-of-Quote makes grounding a property the network enforces: an answer is only worth something if each claim points to text that really exists in the source.

## How it works

```
validator                                   miners
   | 1. pick a fresh document set + questions  |
   |---- question (signed web request) ------->|
   |                                           | 2. answer: claims, each with
   |                                           |    an exact quote + source ref
   |<--- answer (signed web request) ----------|
   | 3. verify every quote by exact match      |
   | 4. compare with hidden reference answers  |
   | 5. score -> set weights on chain          |
```

**Query.** Each round a secret seed and a fresh wording pack make a document, questions and hidden answers. Every miner gets the same sentences and the same questions, with its own facts inside: other fees, dates, names, and other gaps. The validator publishes one hash of the seed and the wording before the round, and both after it, so anyone can rebuild the tasks and check the scores.

**Wording.** A language model on the validator's side words the sentences, and code checks them (`poq/wording.py`): the site and the value stand where they should, and no sentence is close to a published one. Facts come in pairs with the same kind of value, such as days of notice and days to pay, so the look of a value does not give the answer away. The model never decides a fact, an answer or a score. A pack is used for one round.

**Answer.** For each question a miner returns a value with one to three quotes, each with its place in the document, or declines because the document does not say.

**Scoring.** Code decides, never a model:

| Reply | Points |
|---|---|
| Right value, and an exact quote from the sentence that states it | 1, less when the quotes run much longer than that sentence |
| Declined, and the document really does not say | 1 |
| Declined, but the document says | a small loss, set so that declining everything earns exactly nothing |
| Wrong value, an invented quote, or a quote that does not show the value | -0.5 |

**Reward.** One miner is paid: the champion. A challenger takes its place only by being better, proved over the rounds both have played (up to 300), with more proof asked when there are more challengers. Among equals, the one that registered first stays. A mean below 0.2 earns nothing.

## Does cheating pay?

`python -m experiments.cheaters 300 6` runs 300 rounds with 6 seeds. The model miners are simulated at a set error rate. "Studied old wording" is real code without a model that has learned an earlier pack.

| Miner | Mean score | Reward |
|---|---|---|
| Strong model (simulated, 95% right) | 0.93 | 100% |
| Good model (simulated, 85% right) | 0.78 | 0% |
| Weak model (simulated, 65% right) | 0.49 | 0% |
| Declines everything | 0.00 | 0% |
| Copies the strongest miner | -0.03 | 0% |
| Quotes the whole document | -0.11 | 0% |
| Studied old wording, no model | -0.21 | 0% |
| Replays old answers | -0.37 | 0% |
| Quotes something unrelated | -0.48 | 0% |
| Invents quotes | -0.50 | 0% |

If all miners got the same facts, as in a plain design, the copying miner would score 0.89 and, having registered first, take the whole reward.

## Two attacks on our first design

`python -m experiments.attacks` measures both.

**Studying the sentences.** Code that has learned a wording pack scores 1.00 on that pack without any model. On a pack it has not seen it scores -0.21 and -0.30 (200 rounds each), which is why a pack is used once.

**One operator, many miners.** The first design paid every miner by its score. Here an operator's miners face four rivals of the same skill, each owner registering at a random moment (40 runs of 300 rounds):

| Operator's miners | Reward, paid by score | Reward, champion rule |
|---|---|---|
| 1 | 20% | 21% |
| 2 | 33% | 21% |
| 5 | 55% | 21% |
| 10 | 71% | 21% |

The champion never changed hands between equal miners in these runs. A better miner that registers last does win: at 95% right against 85%, in all 20 runs, after 52 rounds (median).

## Limits

- **Small improvements are slow to win.** At 90% right against 85%, the better miner became champion in 8 of 20 runs within 300 rounds; at 88%, in none. More questions per round would help.
- **One miner takes the whole reward.** That removes the gain from copies, and it also leaves nothing for honest miners in second place.
- **Both wording packs here are examples** written by one author for the experiment. Packs written by a model still have to be tested, and code cannot check that a sentence means what it should.
- **Within a round, wording is known to whoever receives it.** A miner that has a model learn the patterns during the round is doing the work the subnet asks for.

## Who would use it

- **Compliance, legal and audit teams** who need answers where every sentence links to a source paragraph.
- **AI agents** that must verify a fact before acting on it, through a simple API that returns claims with their quotes.
- **Builders of retrieval (RAG) systems** who want a grounded-answer service without hosting their own models.

The demand-side demo for the final submission: a small API that sends a question and documents to the subnet and returns a checked answer with its quotes.

## Roadmap

| When | Step |
|---|---|
| Dec 2026 | Design, task maker, scorer, weights, cheating experiment (done) |
| Jan 3–8 | Miner and validator over signed web requests (`bittensor.http_auth`, SDK 11); a model-backed miner; wording packs written by a model |
| Jan 8–12 | Local chain: honest vs. cheating miners experiment |
| Jan 12–16 | Testnet registration (NetUID), demo API, documentation |
| Jan 19 | Final submission: repository, NetUID, demo video, pitch |

## Run it

The core needs only Python 3.11; the tests need pytest.

```bash
python -m pytest -q
python -m experiments.cheaters 300 6
python -m experiments.attacks
```

## Background

The quote-grounded answering approach comes from the author's earlier work on research agents that answer only with verbatim quotes or decline (Halo post-training competition, December 2026).

## License

MIT
