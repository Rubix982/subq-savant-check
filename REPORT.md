# SubQ Savant: test results, for the Subquadratic team

This repository holds an independent test of SubQ Savant (`subq-savant-1.4`) through the public API, run on
6 December 2026, and checks of the claims in Alexander Whedon's LinkedIn post of 4 December 2026. Subquadratic did not
commission or review it. The write-up with every chart is
[on Open Concept Lab](https://rubix982.github.io/open-concept-lab/demos/subq-savant-check/index.html). Everything below
can be rebuilt from this repository, and any request can be sent again with the exact same prompt.

![The title and first six findings of the write-up](docs/overview-square.png)

## What was sent

- **Model and endpoint:** `subq-savant-1.4`, Chat Completions at `https://api.subq.ai/v1`, through the OpenAI Python
  SDK (version pinned in `requirements.txt`).
- **The message:** one user message per request: a synthetic logistics ticket log inside `<log>` tags, then four
  questions, then an instruction to answer with one JSON object and to say "NOT FOUND" when the log doesn't hold the
  answer.
- **Parameters set:** `max_tokens` (32,000 for the test, 128,000 for the repeats, 16 for the timing requests), and
  `stream` with `include_usage` for the test requests. `reasoning_effort` and `temperature` were not set, so the
  defaults applied ("high", and 1).
- **Pacing:** one request at a time, no retries, a 1,800-second client timeout, from one laptop on a home network.
- **Logs:** five at each of 128K, 512K, 1M, 2M and 3.9M tokens (seeds 1 to 5), plus a 3-request pilot (seed 0) and
  12 timing requests (seeds 101 and 102, logs with nothing planted). Each log plants the answers to four questions:
  1. a badge code issued to one contractor, among 40 badge lines for other contractors;
  2. a ticket merged into another three times, the merges far apart, among about 400 other merges;
  3. a count of lines with site Tromsø and status quarantined (12 to 30 of them, while each value also appears on
     hundreds to thousands of other lines);
  4. the badge code of a contractor who never appears (right answer: NOT FOUND).

Every request is one row of [`results/p1_requests.csv`](results/p1_requests.csv), with its UTC start time, the token
counts the API reported, the finish reason, the timings and every answer. We didn't keep response IDs, so the start
time and `prompt_tokens` are the way to find a request in your logs.

## What came back

Test requests, five per length. "Answered" means the request returned a JSON answer; the question columns count right
answers among those.

| Length | Answered | 1. Badge | 2. Chain | 3. Count exact | 3. Count within 10% | 4. NOT FOUND | Median reasoning tokens | Median time |
|---|---|---|---|---|---|---|---|---|
| 128K | 4 of 5 | 4 | 4 | 1 | 4 | 4 | 9,195 | 44 s |
| 512K | 1 of 5 | 1 | 1 | 0 | 0 | 1 | 32,000 | 139 s |
| 1M | 3 of 5 | 3 | 2 | 0 | 1 | 3 | 25,151 | 145 s |
| 2M | 5 of 5 | 5 | 4 | 0 | 1 | 5 | 17,210 | 146 s |
| 3.9M | 5 of 5 | 5 | 4 | 0 | 0 | 5 | 17,272 | 216 s |

All three pilot requests (128K, 1M, 3.9M) answered. They got the badge and NOT FOUND right each time, missed the
chain at 3.9M, and counted 25, 78 and 288 where the true counts were 27, 23 and 18.

## Observations that may be useful to you

Each of these comes from the data above; the request ids point into `results/p1_runs/` and the CSV.

1. **Requests at middle lengths used up their output allowance on reasoning.** 7 of 25 test requests reached 32,000
   reasoning tokens and returned no content (finish reason `length`): 1 at 128K, 4 at 512K, 2 at 1M, none at 2M or
   3.9M. The ids are `s5-131072`, `s1/s2/s4/s5-524288` and `s1/s4-1048576`.
2. **Four times the allowance helped three of them.** Sent again with `max_tokens` 128,000 (ids `r*`), `r5-131072`,
   `r4-524288` and `r1-524288` answered after 27,311, 53,418 and 117,848 reasoning tokens, and got the badge,
   NOT FOUND and the chain right. `r2-524288`, `r5-524288`, `r1-1048576` and `r4-1048576` used all 128,000 tokens
   again, taking 10.5 to 11.7 minutes each.
3. **Finding and declining held up at every length.** When a request answered, the badge code was right 18 of 18 times
   and NOT FOUND 18 of 18 times, including 5 of 5 at 3.9M.
4. **The ticket chain was followed in 15 of 18 answers.** Two misses (`s2-1048576`, `s1-3900000`) gave the ticket from
   just before the last merge; one (`s3-2097152`) stopped after the first merge.
5. **Counts grew far too high with length.** At 128K, all 4 counts were within 10% of the truth. At 3.9M, all 5 were
   5.5 to 28 times too high: 105, 280, 337, 385 and 420 against 19, 22, 19, 14 and 15. In `s1-3900000` the true count
   is 22, 2,124 lines mention Tromsø and 11,968 are quarantined, and the answer was 280.
6. **Streamed responses arrived in one burst at the end.** For the pilot's 1M request, response headers arrived after
   16.0 s, and then the whole reasoning field and the answer arrived between 95.83 s and 95.88 s. In all 32 streamed
   requests that logged each piece (the test and the repeats), the reasoning and the answer arrived within 0.22 s of
   each other, at the end. An empty first chunk arrived earlier, and later for longer prompts: 2.0 to 4.5 s at 128K,
   8.6 to 15.6 s at 512K, 18.1 to 29.6 s at 1M, 35.4 to 52.8 s at 2M and 65.1 to 119.0 s at 3.9M.
7. **Reading time grew close to in proportion to length, at about twice your chart's figures.** The timing requests
   (16-token allowance, no questions) took 1.3 to 1.5 s at 4K, 9.2 to 14.6 s at 512K, 19.4 and 50.3 s at 1M, 36.1 and
   49.5 s at 2M, and 86.8 and 97.0 s at 3.9M. "Introducing SubQ Savant", Figure 2, gives 5.85 s at 512K, 10.28 s at 1M
   and 45.0 s at 4M. Ours include uploading up to 12 MB from one laptop, which we didn't time separately.
8. **The reasoning field is encoded.** It arrives as a string beginning `rt1.0.`, not as text. We didn't try to decode
   it, and the strings aren't in this repository; the run files record only their length.
9. **The home page's compute chart implies a per-token cost that varies with length.** Dividing its dense-attention
   compute by the stated ratios (23×, 72×, 114×, 266×, 575×) and by the number of tokens gives 4.08, 4.99, 6.06, 5.19
   and 4.80 × 10⁸ FLOPs per token at 128K, 512K, 1M, 2M and 4M, where the launch post says the cost per token is
   "always the same" (`results/f2_vendor_charts.json`).

## The post's claims

| Claim in the post | What we found | Where |
|---|---|---|
| Sparse attention, "so compute grows with the input instead of its square" | Close to linear in your time-to-first-token chart and in our timing; the mechanism isn't published, so it wasn't checked | observations 7, 9 |
| "reads 4M tokens in a single request, more than 4x that of frontier models" | Holds against Claude: 4,194,304 against 1,000,000, and every request up to 3,869,309 prompt tokens was accepted. Other models weren't checked | `results/p1_requests.csv` |
| "20x lower cost than Sonnet" | Holds per token against Sonnet 5.5's list prices; Claude Haiku 5.5 charges the same as Savant up to 100,000 prompt tokens and five times as much above | `scripts/f1_prices.py` |
| "10x the input requires 100x the compute" | For three open models, 14× to 30× starting from 8K tokens and 71× to 94× from 400K | `scripts/f3_attention_share.py` |
| "Claude's context window was 32K tokens" (2023) | Anthropic's 2023 announcements give 9K, then 100K from 11 May, then 200K from 21 November; none gives 32K | `sources/claude_context_2023.json` |
| "700+ tables … averaged 10K columns" | One such table is 43,979 to 75,299 tokens; 700 come to 30.8 to 52.7 million, 7.3 to 12.6 times Savant's window | `scripts/f4_schema_size.py` |
| "replace attention entirely in 2027" | A plan, nothing to check yet | |

## Questions we couldn't answer from outside

If you're able to share any of these, the write-up will be updated with your answer and the date.

1. How Figure 2's time to first token was measured: from which client, starting the clock where, and whether streamed.
   That would let our timing requests be compared like with like.
2. Whether streamed responses are meant to deliver reasoning and content as they're generated. We saw every streamed
   response arrive in one burst at the end.
3. What output allowance you'd recommend for prompts of 512K to 1M tokens, given that 4 of 7 requests there used
   128,000 reasoning tokens without answering.
4. The figures behind the home page's compute chart (the attention width and how dense attention is counted), so the
   per-token numbers in observation 9 can be checked properly.
5. Which Claude model or deployment the post's 2023 figure of 32K tokens refers to.

## Rebuild any request

```sh
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -I scripts/export_prompt.py s1-3900000 prompt.txt     # the exact prompt that request sent, checked
.venv/bin/python -I scripts/p1_table.py results/p1_requests.csv        # the table above, one row per request
```

`export_prompt.py` rebuilds the log from its seed, checks it against the run record (same length in characters, same
right answers), writes the prompt, and prints the `max_tokens` and `stream` the request used. Running the whole test
again is `STAGE=pilot`, `STAGE=full`, `STAGE=probe` and `STAGE=rerun` of `scripts/p1_long_context.py` (see the README);
it cost $6.92 at list prices.

## Limits

- Five logs per length is a small sample: a difference of one or two answers between lengths could be chance.
- The logs are synthetic. They test finding, following, counting and declining in text the model hasn't seen, not
  long reports, code or contracts.
- One client, one network, one afternoon, all at the default reasoning effort.

Questions or corrections: open an issue on this repository.
