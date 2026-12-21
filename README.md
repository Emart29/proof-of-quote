# Proof-of-Quote

A Bittensor subnet for answers you can check. Miners answer questions about a set of documents, and every claim in an answer must carry an exact quote from those documents. Validators score the answers with code, not opinion, so miners are rewarded for being correct and provably grounded, and nothing else.

Built for the 2026 Bittensor Global Hackathon, Track 1: Build a Subnet.

> **Status (Dec 21, 2026): design stage.** This repository holds the design. The miner and validator code, local-chain tests and testnet registration are scheduled for Phase 4 (Jan 3–18, 2027). Nothing below is claimed as running yet.

## The problem

Language models answer fluently and sometimes invent facts. For many users that is not acceptable: compliance and legal teams need every statement tied to a document, and AI agents that act on facts (paying, approving, reporting) need facts they can verify before acting. Today, checking an AI answer means a person re-reading the sources.

Proof-of-Quote makes grounding a property the network enforces: an answer is only worth something if each claim points to text that really exists in the source.

## How it works

```
validator                                   miners
   | 1. pick a fresh document set + questions  |
   |------------- Query synapse -------------->|
   |                                           | 2. answer: claims, each with
   |                                           |    an exact quote + source ref
   |<------------- Answer ---------------------|
   | 3. verify every quote by exact match      |
   | 4. compare with hidden reference answers  |
   | 5. score -> set weights on chain          |
```

**Query.** Each round the validator builds a task from documents the miners have not seen before: a document set plus questions. Fresh documents every round mean answers cannot be cached or memorised.

**Answer.** A miner returns a list of claims. Each claim carries one or more quotes and a reference to where each quote sits (document id and character span).

**Scoring.** A miner's score for a round combines:

| Part | What it checks | How |
|---|---|---|
| Quote validity | Every quote appears in the cited document, word for word | Exact match after whitespace normalisation; one invented quote zeroes the claim |
| Correctness | The claims answer the question | Compared with hidden reference answers the validator prepared for this round |
| Coverage | The answer covers the key facts, not one safe quote | Share of reference facts supported by the miner's quotes |
| Cost | Short, precise answers beat padded ones | Small penalty for quotes that support no claim |

The validator turns scores into weights with the subnet's standard moving average, so a single lucky round does not decide rewards.

## Why it is hard to game

| Attack | Why it fails |
|---|---|
| Invent a quote | Exact match fails, the claim scores zero |
| Paste a real but irrelevant quote | It supports no reference fact: no correctness, coverage or relevance credit |
| Copy another miner's answer | Answers are scored on fresh documents each round; copying needs the answer before the deadline, and identical answers can be detected and split |
| Cache answers | Documents and questions are new every round |
| Return the whole document as one quote | Coverage credit needs claims tied to specific facts, and unsupported text is penalised |

A planned experiment will run honest miners against each of these cheating miners on a local chain and report who earns what. The subnet only works if cheating earns less, so that comparison is the main result to show.

## Who would use it

- **Compliance, legal and audit teams** who need answers where every sentence links to a source paragraph.
- **AI agents** that must verify a fact before acting on it, through a simple API that returns claims with their quotes.
- **Builders of retrieval (RAG) systems** who want a grounded-answer service without hosting their own models.

The demand-side demo for the final submission: a small API that sends a question and documents to the subnet and returns a checked answer with its quotes.

## Roadmap

| When | Step |
|---|---|
| Dec 2026 | Design (this document) |
| Jan 3–8 | Miner and validator on the Bittensor subnet template; quote verifier and scoring with unit tests |
| Jan 8–12 | Local chain: honest vs. cheating miners experiment |
| Jan 12–16 | Testnet registration (NetUID), demo API, documentation |
| Jan 19 | Final submission: repository, NetUID, demo video, pitch |

## Background

The quote-grounded answering approach comes from the author's earlier work on research agents that answer only with verbatim quotes or decline (Halo post-training competition, December 2026).

## License

MIT
