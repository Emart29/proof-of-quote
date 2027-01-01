# Proof-of-Quote

A Bittensor subnet for answers you can check. Miners answer questions about a set of documents, and every claim in an answer must carry an exact quote from those documents. Validators score the answers with code, not opinion, so miners are rewarded for being correct and provably grounded, and nothing else.

Built for the 2026 Bittensor Global Hackathon, Track 1: Build a Subnet.

> **Status (Dec 30, 2026): registered on the public test network as subnet 822.** Its validator and one baseline miner are online, with a [demo page](https://subnet-production-71b6fbe4.up.railway.app) that puts any document to the miners. You can join: [how to mine](docs/MINING.md). Still to come: miners run by other people, and the video.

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

**Query.** Each round uses a fresh paper: a document such as a lease, a leave policy or an event plan, with its facts still open. A secret seed fills in the values, and each miner gets its own: the same sentences, questions and gaps, but other fees, dates and names. The validator posts one hash of its secret and the paper on the chain before the round, and publishes both after it, so anyone can rebuild the tasks and check the scores.

**Papers.** A language model on the validator's side writes them (`poq/writer.py`). It invents an organisation, its people and a set of facts, and words each fact three ways: a sentence that states it, a reader's question, and a sentence with a value that does not hold, such as a fee that was planned and dropped. Code checks the form (`poq/papers.py`) and refuses sentences close to published ones. Then a reader model must find every value in the finished document, and must say so when the sentence is missing. Facts it gets wrong are thrown away. The model never decides a value, an answer or a score. A paper is used for one round.

**A scored question looks like a customer's.** Miners could otherwise work hard in the rounds and be lazy for customers. So both have the same form and one to eight questions. A question carries no round number and no promise, only a tag that looks random; for a scored one it follows from the round's secret, which is published later. Rounds come at random moments, and the next promise goes out as soon as a round ends, so the chain does not tell when a question is a test. Values within a document move together: dates keep their order and prices stay in proportion.

**Answer.** For each question a miner returns a value with one to three quotes, each with its place in the document, or declines because the document does not say.

**Scoring.** Code decides, never a model:

| Reply | Points |
|---|---|
| Right value, and an exact quote from the sentence that states it | 1, less when the quotes run much longer than that sentence |
| Declined, and the document really does not say | 1 |
| Declined, but the document says | -0.33, set so that declining everything earns nothing on average |
| Wrong value, an invented quote, or a quote that does not show the value | -0.5 |

**Reward.** One miner is paid: the champion. A challenger takes its place only by being better, proved over the rounds both have played (up to 300), with more proof asked when more miners are ahead of the champion. Among equals, the one that registered first stays. A mean below 0.2 earns nothing.

## Signed, and open to checking

Questions and answers are plain web requests signed with each side's hotkey (`poq/net.py`, using `bittensor.http_auth`). A miner answers only hotkeys with a validator permit, and a question seen by someone else cannot be sent again.

The miner signs its answer together with the hash of the question, and the question holds a tag made from the round's secret. So once a round is published, with its secret, paper and signed answers, anyone can check it:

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
| Declines everything | 0.17 | 0% |
| Invents quotes | -0.23 | 0% |
| Quotes the whole document | 0.33 | 0% |
| Copies the strongest miner | -0.30 | 0% |
| Registered, but offline | -0.50 | 0% |
| Weak (70% right) | 0.69 | 0% |
| Strong (95% right) | 0.92 | 100% |

The real validator and miner commands, with the 7B model behind the miner, also played a round on this chain. All 3 questions were right.

Declining everything earns nothing on average (0.00 over 1,800 rounds below); over 22 rounds luck still shows. The two that change quotes are given the right values and know when to decline, so they score higher than a real cheat would.

## Does cheating pay?

`python -m experiments.cheaters 300 6` runs 300 rounds with 6 seeds. The model miners are simulated at a set error rate. "Code without a model" is real code: it finds the sentence that shares the question's rare words, and it has learned from other papers which words come with values that do not hold.

| Miner | Mean score | Reward |
|---|---|---|
| Strong model (simulated, 95% right) | 0.93 | 100% |
| Good model (simulated, 85% right) | 0.78 | 0% |
| Weak model (simulated, 65% right) | 0.47 | 0% |
| Code without a model | 0.41 | 0% |
| Copies the strongest miner | 0.03 | 0% |
| Declines everything | 0.00 | 0% |
| Quotes the whole document | -0.09 | 0% |
| Replays old answers | -0.48 | 0% |
| Quotes something unrelated | -0.50 | 0% |
| Invents quotes | -0.50 | 0% |

## Found by others

- **Comparing documents** (Buğra, [Loophole](https://github.com/mryavascann/loophole), subnet 770, Dec 31). Under our first rules each miner had its own gaps, and only true lines could be missing. An owner with several keys could compare their documents, see which lines were true, and decline where one was missing. In Buğra's simulation one reader rose from 0.81 with one key to 0.98 with four. Now all miners share the gaps, as Buğra proposed, and a line that differs between documents no longer exists. Buğra tested that version again (commit `24f4e3b`; 12 searches, 24,000 plans): the same reader scores 0.82 with one, three or four keys, and every search ended with one key.
- **Comparing how values move** (also Buğra, Dec 31). True amounts moved by one factor from one miner's document to the next and false amounts by another, so two documents showed two groups, and the larger was usually the true one. It did not pay in Buğra's tries on `24f4e3b`, and we removed it all the same, the way Buğra proposed: a false line now starts from a value that all miners share, and then all money in a document moves by one factor and all dates by the same number of days. In our own test two documents gave the true line away for 23% of the facts before and 1.4% now; Buğra has not measured the new version. Rounds made by earlier rules are still checked by them.
- **More keys do not pay on their own** (Buğra, and separately [Swift Bot Labs](https://github.com/swiftbotlabs/incentive-ci) with its Incentive CI, Dec 30). Both found that keys which answer separately earn their owner nothing extra. Swift Bot Labs also found that a champion can register more miners that earn nothing but make a challenger prove a little more: the edge it needs went from about 9.5% to 11% with 100 of them. Closed on Dec 31: only miners that are ahead of the champion now count as challengers. Swift Bot Labs ran its test again on the new rule: the edge stays flat, 9.5% with no extra miners, about 9% with 10 and 50, and 9.5% with 100. An equal challenger still never takes the seat and a better one always does. In our simulation (15 runs, champion 80% right, better miner 90%), 40 weak extra miners delayed the better one from round 113 to 209 by the old rule, and to 117 by the new one. Extra miners as good as the champion can still raise the bar a little.

## Same facts for everyone

If all miners got the same facts, as in a plain design, the copying miner would score 0.95 and, having registered first, take the whole reward.

## Two attacks on our first design

`python -m experiments.attacks` measures both.

**Studying the papers.** Code that has seen a paper scores 1.00 on it without any model, which is why a paper is used once.

**One operator, many miners.** The first design paid every miner by its score. Here an operator's miners face four rivals of the same skill, each owner registering at a random moment (40 runs of 300 rounds):

| Operator's miners | Reward, paid by score | Reward, champion rule |
|---|---|---|
| 1 | 20% | 21% |
| 2 | 33% | 21% |
| 5 | 55% | 21% |
| 10 | 71% | 21% |

The champion never changed hands between equal miners in these runs. A better miner that registers last does win: at 95% right against 85%, in all 20 runs, after 86 rounds (median). A round counts as much as it has questions.

## Is a model worth it?

`papers/used_1.json` was written by hand. The other two were written by Qwen2.5 7B, a free model running on four processor cores without a graphics card, in 14 and 17 minutes. `python -m experiments.paper` tested all three, under the first rules (see "Found by others"):

| Paper | Code without a model (300 rounds) | The 7B model with our miner code (8 rounds) |
|---|---|---|
| Plot agreement of a gardening club, by hand | 0.56 | 0.94 |
| Tender summary of a bakery chain | 0.20 | 0.90 |
| Customer FAQ of a ferry operator | 0.47 | 0.89 |

The model miner got 88 of 96 questions right. Half of its mistakes were a value that no longer holds, given where the document does not say what does.

These are few rounds with one small model, which also wrote and proofread two of the papers.

## Limits

- **A scored question may still give itself away.** We have not measured how well a miner could tell papers from real customers' documents. Papers are shorter than many real documents, all written by one model, and list more false values than most. Two miners that compare notes can tell at once: a customer's document is the same for both, a paper has other values for each. Rounds that go to every miner at the same moment show the same thing.
- **A validator can still say that a miner did not reply.** A signature proves what was answered, not that nothing was. Several validators would make this visible, since each keeps its own rounds.
- **The maker of a block has some say in its hash.** A validator that also makes that block, or works with whoever does, could still influence a seed. Promises made before the first published round are not checked.
- **Code without a model earns points.** Documents that read naturally are easier for it than our first ones, on which it scored 0.09 or less. It stays well behind a model, but it would be paid if no better miner took part.
- **Small improvements are slow to win.** In Buğra's test a perfect miner replaced a champion at 0.95 in 37 of 100 runs of 600 rounds, and in 41 on commit `24f4e3b`; there a champion at 0.97 was never replaced, and one at 0.93 in 99 runs. In ours, at 90% right against 85%, the better miner became champion in 1 of 20 runs within 300 rounds; at 88%, in none. Rounds as small as a customer's request made this slower: with eight questions in every round, 95% against 85% took 52 rounds.
- **A quote can be only the value.** Quoting "$1,850" at the right place earns full points, though a customer then does not see the sentence around it (Buğra, on `24f4e3b`).
- **One miner takes the whole reward.** That removes the gain from copies, and it also leaves nothing for honest miners in second place.
- **Papers from a small model are plain, and sometimes odd.** A stronger writer, or a different model as the reader, has not been tried.
- **Within a round, a paper is known to whoever receives it.** A miner that has a model study it during the round is doing the work the subnet asks for.

## Who would use it

- **Compliance, legal and audit teams** who need answers where every sentence links to a source paragraph.
- **AI agents** that must verify a fact before acting on it, through a simple API that returns claims with their quotes.
- **Builders of retrieval (RAG) systems** who want a grounded-answer service without hosting their own models.

## Ask about your own document

![The demo page: a rental document with two quoted sentences highlighted, and three answers beside it](docs/demo.png)

`poq/api.py` sends a document and up to eight questions to the best miners, the champion first, and shows only answers that code can confirm: the quote is word for word in the document, and it contains the answer. The answer that most miners gave wins, and the best miner decides a tie.

```bash
python -m poq.api --network test --netuid N --wallet W --hotkey H --rounds rounds/
curl -s http://127.0.0.1:8000/ask -d '{"document": "Rent is $1,850 a month.", "questions": ["How much is the rent?"]}'
```

`GET /rounds` lists the published rounds and `/rounds/N.json` returns one, for the checks above. Every result carries the miners' signed replies. `python -m poq.verify proof-of-quote.json` checks a downloaded result on your own computer, without trusting the server.

With one miner running the free 7B model, all 12 questions on two short documents written for this test came out right, four of them questions that the document does not answer. A question took about 8 seconds on four processor cores. That is a small test, not a measure of quality.

The check proves that the words are in the document. It cannot prove that they answer the question; that rests on the miners, on how well they score in the rounds, and on how many agree.

## Roadmap

| When | Step |
|---|---|
| Dec 2026 | Design, task maker, papers written by a model, scorer, weights, model-backed miner, cheating experiments (done) |
| Dec 2026 | Miner and validator over signed web requests (`bittensor.http_auth`, SDK 11); honest and cheating miners on a local chain (done) |
| Dec 2026 | Demo API and page, with proofs that can be checked; scored questions that look like customers' (done) |
| Dec 30 | Testnet registration, subnet 822 (done) |
| Jan 2027 | Validator, first miner and demo page online; miners from outside |
| Jan 19 | Final submission: repository, NetUID, demo video, pitch |

## Run it

The core needs only Python 3.11. The network layer needs `requirements.txt`, and the tests need pytest.

```bash
pip install -r requirements.txt pytest
python -m pytest -q
python -m experiments.cheaters 300 6
python -m experiments.attacks
```

To write a paper and test it, name any server that speaks the OpenAI chat format (`POQ_MODEL_KEY` if it needs a key), and the published papers it must differ from:

```bash
export POQ_MODEL_URL=http://127.0.0.1:8123/v1 POQ_MODEL=qwen2.5-7b-instruct
python -m poq.writer new.json papers/used_*.json
python -m experiments.paper new.json 10 papers/used_*.json
```

To mine on testnet, follow [docs/MINING.md](docs/MINING.md). The commands for a registered hotkey are:

```bash
python -m poq.node miner --network test --netuid N --wallet W --hotkey H --ip PUBLIC_IP --port 8091
python -m poq.node validator --network test --netuid N --wallet W --hotkey H --papers unused/ --rounds rounds/
```

If the miner stands behind a proxy, `--port` is the public port and `--bind` the one to listen on. The miner uses the model named by the same `POQ_MODEL_` settings. The validator needs a new paper for every round and waits when there is none. For the local-chain experiment, start the chain first:

```bash
docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
python -m experiments.localnet 22
```

## Background

The quote-grounded answering approach comes from the author's earlier work on research agents that answer only with verbatim quotes or decline (Halo post-training competition, December 2026).

## License

MIT
