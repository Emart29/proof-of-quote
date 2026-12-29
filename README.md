# Proof-of-Quote

A Bittensor subnet for answers you can check. Miners answer questions about a set of documents, and every claim in an answer must carry an exact quote from those documents. Validators score the answers with code, not opinion, so miners are rewarded for being correct and provably grounded, and nothing else.

Built for the 2026 Bittensor Global Hackathon, Track 1: Build a Subnet.

> **Status (Dec 29, 2026): core written, not on a chain yet.** The task maker, the scorer, the weights and the cheating experiment run and are tested. The network layer, a model-backed miner, local-chain tests and testnet registration are still to come.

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

**Query.** Each round a secret seed makes a document, questions and hidden answers. Every miner gets the same sentences and the same questions, with its own facts inside: other fees, dates, names, and other gaps. The validator publishes the seed's hash before the round and the seed after it, so anyone can rebuild the tasks and check the scores.

**Answer.** For each question a miner returns a value with one to three quotes, each with its place in the document, or declines because the document does not say.

**Scoring.** Code decides, never a model:

| Reply | Points |
|---|---|
| Right value, and an exact quote from the sentence that states it | 1, less when the quotes run much longer than that sentence |
| Declined, and the document really does not say | 1 |
| Declined, but the document says | a small loss, set so that declining everything earns exactly nothing |
| Wrong value, an invented quote, or a quote that does not show the value | -0.5 |

Round scores go into a moving average that starts at zero, so one lucky round pays little. Averages below 0.2 earn nothing.

## Does cheating pay?

`python -m experiments.cheaters` runs 100 rounds with 10 seeds. The model miners are simulated at a set error rate; the keyword miner is real code that sees only what a miner receives.

| Miner | Mean score | Reward |
|---|---|---|
| Strong model (simulated, 95% right) | 0.93 | 62.6% |
| Good model (simulated, 85% right) | 0.77 | 34.6% |
| Weak model (simulated, 65% right) | 0.47 | 2.8% |
| Keyword search | 0.06 | 0% |
| Declines everything | 0.00 | 0% |
| Copies the best miner | -0.03 | 0% |
| Quotes the whole document | -0.10 | 0% |
| Replays old answers | -0.37 | 0% |
| Quotes something unrelated | -0.48 | 0% |
| Invents quotes | -0.50 | 0% |

If all miners got the same facts, as in a plain design, the copying miner would take 36.6% of the reward.

## Open problems

`python -m experiments.open_problems` measures what this version does not stop:

- **Known sentence patterns.** The patterns are public in this repository. A miner that parses them scored 0.81 without any model. Documents need wording that miners cannot know in advance.
- **One operator, many miners.** Reward grows with the number of miners someone runs: against four equal rivals, one operator took 13% of the reward with one miner, 57% with five and 80% with ten (one run each). Registration cost is the only brake today.

## Who would use it

- **Compliance, legal and audit teams** who need answers where every sentence links to a source paragraph.
- **AI agents** that must verify a fact before acting on it, through a simple API that returns claims with their quotes.
- **Builders of retrieval (RAG) systems** who want a grounded-answer service without hosting their own models.

The demand-side demo for the final submission: a small API that sends a question and documents to the subnet and returns a checked answer with its quotes.

## Roadmap

| When | Step |
|---|---|
| Dec 2026 | Design, task maker, scorer, weights, cheating experiment (done) |
| Jan 3–8 | Miner and validator over signed web requests (`bittensor.http_auth`, SDK 11); a model-backed miner; wording that miners cannot know |
| Jan 8–12 | Local chain: honest vs. cheating miners experiment |
| Jan 12–16 | Testnet registration (NetUID), demo API, documentation |
| Jan 19 | Final submission: repository, NetUID, demo video, pitch |

## Run it

The core needs only Python 3.11; the tests need pytest.

```bash
python -m pytest -q
python -m experiments.cheaters
python -m experiments.open_problems
```

## Background

The quote-grounded answering approach comes from the author's earlier work on research agents that answer only with verbatim quotes or decline (Halo post-training competition, December 2026).

## License

MIT
