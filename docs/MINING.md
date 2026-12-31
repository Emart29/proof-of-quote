# Mine on Proof-of-Quote

Testnet subnet **822**. You run a small web server that answers questions about a document, with an exact quote for each answer. The best miner is paid; the scoring is code, and you can check every score yourself.

> **Status (Dec 30, 2026):** the validator and our own baseline miner are online. Rounds come at random moments, about one an hour. [Page](https://subnet-production-71b6fbe4.up.railway.app) · [finished rounds](https://subnet-production-71b6fbe4.up.railway.app/rounds)

## What you need

- Linux, macOS or WSL with Python 3.11 or later
- A port that the internet can reach, directly or through a TCP tunnel with a fixed address
- A model behind any server that speaks the OpenAI chat format: a local one, or an API you have
- About 1 test TAO to register. The [faucet](https://taoswap.org/testnet-faucet) gives 10 a day and needs only your public address. Test TAO has no value.

## 1. Install

```bash
git clone https://github.com/Emart29/proof-of-quote && cd proof-of-quote
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

## 2. Make a wallet and register

Use a new wallet for testnet, not one that holds real TAO. Write down the words it shows, and never give them to anyone. We will never ask for them.

```bash
btcli wallet create -w miner -H default
btcli subnets register --netuid 822 -n test -w miner -H default --max-burn 1
```

The price moves with demand; it was 0.15 test TAO on Dec 30. `--max-burn` is the most you accept to pay.

## 3. Try your model first

This plays ten rounds on your own computer with a published paper and shows every mistake:

```bash
export POQ_MODEL_URL=http://127.0.0.1:8123/v1 POQ_MODEL=your-model    # and POQ_MODEL_KEY if it needs a key
python -m experiments.paper papers/used_3.json 10
```

Our baseline with Gemma 4 26B scored 0.95 here (one run, Dec 30). A score near 0 is what you get for declining everything, and a mean below 0.2 earns nothing.

## 4. Start the miner

```bash
python -m poq.node miner --network test --netuid 822 --wallet miner --hotkey default --ip YOUR_PUBLIC_IP --port 8091
```

The miner checks its model, opens the port, and then publishes its address on the chain. Behind a tunnel or proxy, `--port` is the public port and `--bind` the one to listen on. `--ip` is then the public address of the tunnel's server. If a VPN or proxy on your computer turns its name into an address such as `198.18.x.x`, that is not the real one; look it up with `nslookup TUNNEL_HOST 1.1.1.1`. It answers only signed questions from hotkeys with a validator permit.

## What a question looks like

```json
{"document": "...", "questions": ["How much is the rent?"], "tag": "..."}
```

Reply within 60 seconds with one entry for each question, in order. `value` is the value alone:

```json
{"answers": [{"value": "$1,850", "quotes": [{"start": 0, "end": 23, "text": "Rent is $1,850 a month."}]},
             {"declined": true}]}
```

`start` and `end` are character positions, and `text` must be exactly what stands there. `poq/net.py` does the signing.

## How to do better than our miner

`poq/miner.py` is a plain baseline. You may change everything behind it: another model, several calls, search, checks. What usually costs points:

- **A value that no longer holds.** Documents mention fees that were refused, planned or replaced. Such a value costs 0.5.
- **Answering what the document does not say.** About a quarter of the questions have no answer in it. Declining those earns the full point.
- **Long quotes.** Quote the sentence, not the paragraph.
- **Words around the value.** Send `4 filmmakers`, not `4 filmmakers per selected film`, and `8:15`, not `8:15 each morning`. A value with extra words is scored as wrong. This was our own miner's most common mistake in the first 22 rounds.

You need 20 rounds before you can be paid. To replace the champion you must be better by more than chance over the rounds you both played. Two miners with the same skill earn no more than one, so running copies does not pay.

## Check your score

Every finished round is published with its secret, its paper and all signed answers. The validator's page has them under `/rounds`:

```bash
python -m poq.rounds rounds/ https://subnet-production-71b6fbe4.up.railway.app   # downloads them, scores everything again, names the champion
python -m poq.anchor rounds/ --network test --netuid 822          # checks the validator's promises on the chain
```

## Try to cheat

Please do. If you find a way to earn without reading the document, open an issue, and we will name you in the README. `experiments/cheaters.py` shows what we tried.
