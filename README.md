# Proof-of-Quote (PoQ)

A Bittensor subnet for answers you can check. Miners answer questions about a set of documents, and every claim in an answer must carry an exact quote from those documents. Validators score the answers with code, not opinion, so miners are rewarded for being correct and provably grounded, and nothing else.

Built for the 2026 Bittensor Global Hackathon, Track 1: Build a Subnet.

> **Status (Dec 29, 2026): runs on a local Bittensor chain, not on the public test network yet.** A validator and miners find each other through the chain, exchange signed questions and answers, and the weights are set. A demo page puts any document to the miners. Still to come: testnet registration and the video.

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

**Query.** Each round a seed and a fresh wording pack make a document, questions and hidden answers. Every miner gets the same sentences and the same questions, with its own facts inside: other fees, dates, names, and other gaps. The validator posts one hash of its secret and the wording on the chain before the round, and publishes both after it, so anyone can rebuild the tasks and check the scores.

**Wording.** A language model on the validator's side words the sentences (`poq/writer.py`), and code checks them (`poq/wording.py`): the site and the value stand where they should, and no sentence is close to a published one. Code cannot judge meaning, so a reader model must then pick the right value out of four that look alike. Sentences it cannot answer from are thrown away. Facts come in pairs with the same kind of value, such as days of notice and days to pay, so the look of a value does not give the answer away. The model never decides a fact, an answer or a score. A pack is used for one round.

**Answer.** For each question a miner returns a value with one to three quotes, each with its place in the document, or declines because the document does not say.

**Scoring.** Code decides, never a model:

| Reply | Points |
|---|---|
| Right value, and an exact quote from the sentence that states it | 1, less when the quotes run much longer than that sentence |
| Declined, and the document really does not say | 1 |
| Declined, but the document says | a small loss, set so that declining everything earns exactly nothing |
| Wrong value, an invented quote, or a quote that does not show the value | -0.5 |

**Reward.** One miner is paid: the champion. A challenger takes its place only by being better, proved over the rounds both have played (up to 300), with more proof asked when there are more challengers. Among equals, the one that registered first stays. A mean below 0.2 earns nothing.

## Signed, and open to checking

Questions and answers are plain web requests signed with each side's hotkey (`poq/net.py`, using `bittensor.http_auth`). A miner answers only hotkeys with a validator permit, and a question seen by someone else cannot be sent again.

The miner signs its answer together with the hash of the question, and the question holds the round's commitment. So once a round is published, with its secret, wording and signed answers, anyone can check it:

```bash
python -m poq.rounds rounds/
```

This builds every task again from the seed, checks every signature, scores every answer again and names the champion. If a validator changes a score, an answer or its secret afterwards, the check finds it. The published rounds are also the validator's only memory, so its standing can be recomputed from them.

**The validator cannot pick a seed either.** If it could, it might try many and keep one that suits a friend. So the seed is its secret mixed with the hash of a block made three blocks after the promise reached the chain (`poq/anchor.py`). When the validator learns what its secret leads to, it is too late to choose another. The promise is signed by the hotkey, costs nothing, and can be checked by anyone:

```bash
python -m poq.anchor rounds/ --network test --netuid N
```

This reads every block from the first promise to the last. It finds a promise that was made twice, never made, or dropped because its seed was not liked. In a test on the local chain, a validator that dropped one promise and made another was found.

A miner that is slow, offline or sends nonsense gets the lowest score for that round and never holds up the others.

## On a local chain

`python -m experiments.localnet 22` registers a subnet, a validator and seven miners on a local chain with the release that the public test network runs (v603). Everything is real except the honest miners' skill, which is simulated. The table is one run of 22 rounds:

| Miner, in order of registration | Mean score | Share of the miner reward on the chain |
|---|---|---|
| Declines everything | 0.00 | 0% |
| Invents quotes | -0.12 | 0% |
| Quotes the whole document | 0.27 | 0% |
| Copies the strongest miner | -0.23 | 0% |
| Registered, but offline | -0.50 | 0% |
| Weak (70% right) | 0.61 | 0% |
| Strong (95% right) | 0.95 | 100% |

The real miner command with the 7B model behind it also ran for two rounds on this chain and scored 0.81 in each.

The two that change quotes are given the right values and know when to decline, so they score higher than a real cheat would.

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

## Wording written by a model

`wording/model_1.json` was written by Qwen2.5 7B, a free model running on four processor cores without a graphics card. `python -m experiments.pack` then tested it, next to a pack written by hand to be harder:

| Miner | Pack written by the model | Pack written by hand |
|---|---|---|
| No model, studied the published packs (400 rounds) | 0.09 | -0.20 |
| The same 7B model with our miner code (10 and 6 rounds) | 0.76 | 0.58 |

The miner without a model stays under the 0.2 that earns anything. The model miner got 67 of 80 questions right on the first pack and 34 of 48 on the second. Its most common mistake was to take a value that was refused or is out of date.

These are few rounds with one small model, which also wrote and proofread the first pack.

## Limits

- **Miners can tell a customer's question from a scored one.** Scored documents follow a set pattern, so a miner could work hard in the rounds and be lazy for customers. Making the scored documents look like real ones is the next thing to improve.

- **A validator can still say that a miner did not reply.** A signature proves what was answered, not that nothing was. Several validators would make this visible, since each keeps its own rounds.
- **The maker of a block has some say in its hash.** A validator that also makes that block, or works with whoever does, could still influence a seed. Promises made before the first published round are not checked.

- **Small improvements are slow to win.** At 90% right against 85%, the better miner became champion in 8 of 20 runs within 300 rounds; at 88%, in none. More questions per round would help.
- **One miner takes the whole reward.** That removes the gain from copies, and it also leaves nothing for honest miners in second place.
- **Wording from a small model is plain, and sometimes awkward.** Code without a model does better on it (0.09) than on the pack written by hand (-0.20). A few questions are unclear although the reader answered them, such as asking for the "theoretical limit for racks". A stronger writer, or a different model as the reader, has not been tried.
- **Within a round, wording is known to whoever receives it.** A miner that has a model learn the patterns during the round is doing the work the subnet asks for.

## Who would use it

- **Compliance, legal and audit teams** who need answers where every sentence links to a source paragraph.
- **AI agents** that must verify a fact before acting on it, through a simple API that returns claims with their quotes.
- **Builders of retrieval (RAG) systems** who want a grounded-answer service without hosting their own models.

## Ask about your own document

![The demo page: a rental document with two quoted sentences highlighted, and three answers beside it](docs/demo.png)

`poq/api.py` sends a document and up to five questions to the best miners, the champion first, and shows only answers that code can confirm: the quote is word for word in the document, and it contains the answer. The answer that most miners gave wins, and the best miner decides a tie.

```bash
python -m poq.api --network test --netuid N --wallet W --hotkey H --rounds rounds/
curl -s http://127.0.0.1:8000/ask -d '{"document": "Rent is $1,850 a month.", "questions": ["How much is the rent?"]}'
```

Every result carries the miners' signed replies. `python -m poq.verify proof-of-quote.json` checks a downloaded result on your own computer, without trusting the server.

With one miner running the free 7B model, all 12 questions on two short documents written for this test came out right, four of them questions that the document does not answer. A question took about 8 seconds on four processor cores. That is a small test, not a measure of quality.

The check proves that the words are in the document. It cannot prove that they answer the question; that rests on the miners, on how well they score in the rounds, and on how many agree.

## Roadmap

| When | Step |
|---|---|
| Dec 2026 | Design, task maker, wording written by a model, scorer, weights, model-backed miner, cheating experiments (done) |
| Dec 2026 | Miner and validator over signed web requests (`bittensor.http_auth`, SDK 11); honest and cheating miners on a local chain (done) |
| Dec 2026 | Demo API and page, with proofs that can be checked (done) |
| Jan 12–16 | Testnet registration (NetUID), documentation |
| Jan 19 | Final submission: repository, NetUID, demo video, pitch |

## Run it

The core needs only Python 3.11. The network layer needs `requirements.txt`, and the tests need pytest.

```bash
pip install -r requirements.txt pytest
python -m pytest -q
python -m experiments.cheaters 300 6
python -m experiments.attacks
```

To write a wording pack and test it, name any server that speaks the OpenAI chat format (`POQ_MODEL_KEY` if it needs a key):

```bash
export POQ_MODEL_URL=http://127.0.0.1:8123/v1 POQ_MODEL=qwen2.5-7b-instruct
python -m poq.writer new.json wording/used_1.json wording/used_2.json wording/model_1.json
python -m experiments.pack new.json 10 wording/used_1.json wording/used_2.json wording/model_1.json
```

To run a node on a subnet, with a registered hotkey:

```bash
python -m poq.node miner --network test --netuid N --wallet W --hotkey H --ip PUBLIC_IP --port 8091
python -m poq.node validator --network test --netuid N --wallet W --hotkey H --packs packs/ --rounds rounds/
```

The miner uses the model named by the same `POQ_MODEL_` settings. The validator needs a new wording pack for every round and waits when there is none. For the local-chain experiment, start the chain first:

```bash
docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
python -m experiments.localnet 22
```

## Background

The quote-grounded answering approach comes from the author's earlier work on research agents that answer only with verbatim quotes or decline (Halo post-training competition, December 2026).

## License

MIT
