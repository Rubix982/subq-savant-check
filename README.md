# subq-savant-check

Checks on the claims made for SubQ Savant, Subquadratic's 4M-token model launched on 2 December 2026: the launch post
on subq.ai, the API docs, and a LinkedIn post by the company's founder about it (sparse attention, 4M tokens in one
request, "20x lower cost than Sonnet").

## Setup

```sh
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
```

**For the Subquadratic team:** [REPORT.md](REPORT.md) has the settings, the results, the observations and the
questions in one place; `results/p1_requests.csv` has one row per request; `scripts/export_prompt.py <id> <file>`
rebuilds the exact prompt any request sent. Images of the findings are in `docs/`.

The write-up is the page in `page/` ([SubQ Savant check](https://rubix982.github.io/open-concept-lab/demos/subq-savant-check/index.html)
on Open Concept Lab).

`sources/` holds what the checks read: two public Qwen3 model configs, Anthropic's 2023 context-window announcements,
and the SHA-256 fingerprints of SubQ's pages, scripts and chart images as downloaded on 6 Dec 2026
(`sources/raw/SHA256SUMS`). The SubQ files themselves aren't in the repository; F2 needs them:

```sh
sh scripts/fetch_sources.sh      # downloads them into sources/raw and checks them against SHA256SUMS
```

## Checks

| | Question | Command | Output |
|---|---|---|---|
| F1 | What does one request cost on Savant and on Claude, by prompt length, at list prices? | `.venv/bin/python -I scripts/f1_prices.py results/f1_prices.json` | `results/f1_prices.json` |
| F2 | Do the vendor's compute chart, latency chart and stated ratios agree with each other and with "linear"? | `.venv/bin/python -I scripts/f2_vendor_charts.py sources/raw results/f2_vendor_charts.json` | `results/f2_vendor_charts.json` |
| F3 | How much of a transformer's prefill compute grows with the square of the input, and what does 10x the input cost? | `.venv/bin/python -I scripts/f3_attention_share.py sources/configs results/f3_attention_share.json` | `results/f3_attention_share.json` |
| F4 | How many tokens is the post's example, 700 tables of 10K columns? | `.venv/bin/python -I scripts/f4_schema_size.py results/f4_schema_size.json` | `results/f4_schema_size.json` |
| P1 | Does Savant find, follow, count and decline correctly in fresh synthetic logs from 128K to 3.9M tokens, and how long until its first token? (paid) | `STAGE=pilot .venv/bin/python -I scripts/p1_long_context.py`, then `STAGE=full` | `results/p1_ledger.json`, `results/p1_runs/` |

| P1 timing | How long does Savant take to read a prompt, from 4K to 3.9M tokens? (paid) | `STAGE=probe .venv/bin/python -I scripts/p1_long_context.py` | `results/p1_runs/p*.json` |

`scripts/p1_summary.py results/p1_runs results/p1_summary.json` tabulates the paid runs (right answers per length, timings,
tokens, cost) without calling the API.

P1 calls the SubQ API with the key in `~/.config/subq/api_key` and is billed to that account. It runs one request at a
time and stops before any request whose worst case would take the total recorded in `results/p1_ledger.json` past
`CAP_USD` ($2 for the pilot, $15 for everything).

## Known limits

- The vendor publishes no model dimensions, so the compute charts can't be recomputed from first principles; F2 only
  checks them against each other.
- F3 uses public model shapes as stand-ins. Savant's own shape isn't public.
- Savant's tokenizer isn't public. F4 counts with OpenAI's o200k_base; P1 measures Savant's count on its own documents.
- P1's documents are synthetic, like RULER's. The vendor says it post-trained on synthetic long documents with
  checkable answers, so this tests the kind of task it trained for, not real documents.
- Savant returns its reasoning as an encoded string beginning `rt1.0.`, not as text, so how the model reached an answer
  isn't known. The run files record its length; the strings go to `results/p1_reasoning/`, which isn't in the repository.
- `STAGE=rerun` sends the answer runs that used up their 32,000-token allowance again, with the same documents and a
  128,000-token allowance.
- A streamed answer arrives in one burst at the end, so the first streamed token doesn't measure reading time; the probe
  stage does that instead, and its times include the upload from the machine that ran it.

## The page

`page/build.py` writes `page/index.html` from `page/template.html` and the results: it rebuilds every paid run's document
from its seed (no API call) to locate the planted lines, checks that each rebuilt document has the length and answers of
the one sent, and embeds everything as one JSON block. Every number on the page is computed from that block.

```sh
.venv/bin/python -I page/build.py
```

