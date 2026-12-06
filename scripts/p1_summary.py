"""Summarise the paid runs: answers right per length, time to first token, tokens and cost.

    .venv/bin/python -I scripts/p1_summary.py results/p1_runs results/p1_summary.json

Reads every run file written by p1_long_context.py. Seed 0 is the pilot and is reported on its own line, so the
per-length rows are the five seeds of the full run; the timing probes are listed separately. Nothing here calls the API.
"""

import json
import pathlib
import statistics
import sys

QS = ("q1", "q2", "q3", "q4")


def median(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 3) if xs else None


def row(runs):
    usage = [r.get("usage") or {} for r in runs]
    prompt = [u.get("prompt_tokens") for u in usage]
    reason = [((u.get("completion_tokens_details") or {}).get("reasoning_tokens")) for u in usage]
    ttft = [r.get("t_first_token") for r in runs]
    per_m = [t / (p / 1e6) for t, p in zip(ttft, prompt) if t is not None and p]
    return {
        "runs": len(runs),
        "errors": [r["id"] + ": " + r["error"] for r in runs if r.get("error")],
        "finish_reasons": sorted({str(r.get("finish_reason")) for r in runs}),
        "right": {q: sum(bool((r.get("score") or {}).get(q)) for r in runs) for q in QS},
        "q3_within_10pct": sum(bool((r.get("score") or {}).get("q3_within_10pct")) for r in runs),
        "q3_expected_vs_got": [[r["answers_expected"]["q3"], (r.get("score") or {}).get("q3_got")] for r in runs],
        "prompt_tokens_median": median(prompt),
        "reasoning_tokens_median": median(reason),
        "completion_tokens_median": median([u.get("completion_tokens") for u in usage]),
        "t_headers_median_s": median([r.get("t_headers") for r in runs]),
        "t_first_token_median_s": median(ttft),
        "t_first_token_per_million_prompt_tokens_s": median(per_m),
        "t_total_median_s": median([r.get("t_total") for r in runs]),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in runs), 4),
    }


def main(runs_dir, out):
    runs = [json.loads(p.read_text()) for p in sorted(pathlib.Path(runs_dir).glob("*.json"))]
    answers = [r for r in runs if r.get("kind", "full") != "probe"]
    probes = [r for r in runs if r.get("kind") == "probe"]
    res = {"pilot_seed_0": {r["id"]: row([r]) for r in answers if r["seed"] == 0}, "by_length": {}, "probes": {}}
    for n in sorted({r["target_tokens"] for r in answers if r["seed"] != 0}):
        res["by_length"][n] = row([r for r in answers if r["seed"] != 0 and r["target_tokens"] == n])
    for n in sorted({r["target_tokens"] for r in probes}):
        ps = [r for r in probes if r["target_tokens"] == n]
        res["probes"][n] = {"prompt_tokens": [(r.get("usage") or {}).get("prompt_tokens") for r in ps],
                            "t_total_s": [r.get("t_total") for r in ps], "errors": [r["error"] for r in ps if r.get("error")],
                            "cached_tokens": [((r.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens") for r in ps]}
    res["total_cost_usd"] = round(sum(r.get("cost_usd") or 0 for r in runs), 4)
    pathlib.Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(f"{'length':>10} {'runs':>4}  q1 q2 q3 q4  q3±10%  prompt_tok  ttft_s  s/Mtok  reason_tok  cost$")
    for label, r in list(res["pilot_seed_0"].items()) + [(f"{k:,}", v) for k, v in res["by_length"].items()]:
        g = r["right"]
        print(f"{label:>10} {r['runs']:>4}  {g['q1']:>2} {g['q2']:>2} {g['q3']:>2} {g['q4']:>2}  {r['q3_within_10pct']:>6}"
              f"  {r['prompt_tokens_median'] or '-':>10}  {r['t_first_token_median_s'] or '-':>6}"
              f"  {r['t_first_token_per_million_prompt_tokens_s'] or '-':>6}  {r['reasoning_tokens_median'] or '-':>10}"
              f"  {r['cost_usd']:>5}" + (f"  ERRORS {r['errors']}" if r["errors"] else ""))
    for n, pr in res["probes"].items():
        print(f"probe {n:>9,}: prompt {pr['prompt_tokens']}, total {pr['t_total_s']} s, cached {pr['cached_tokens']}" + (f", ERRORS {pr['errors']}" if pr["errors"] else ""))
    print(f"total cost ${res['total_cost_usd']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
