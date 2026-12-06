"""What one request costs on SubQ Savant and on Claude, at list prices, by prompt length.

    .venv/bin/python -I scripts/f1_prices.py results/f1_prices.json

Prices per million tokens, as published (sources in the output file). Claude Haiku 5.5 charges its higher rates on the
whole request once the prompt passes 100,000 tokens (Anthropic's pricing page: "a request whose prompt is over 100,000
tokens pays higher prices"). Claude's window is 1M, so longer prompts are marked impossible.

Savant's reasoning can't be turned off and is billed as output (docs.subq.ai models page), so output length is a free
parameter here: the same task can produce very different output counts on different models. Two output sizes are shown.
"""

import json
import sys

PRICES = {
    # model: (input, output, cache read) per 1M tokens, and the window in tokens
    "SubQ Savant": {"in": 0.10, "out": 0.50, "cached": 0.01, "window": 4_000_000,
                    "src": "subq.ai/pricing, docs.subq.ai/using-the-api/models (fetched 2026-12-06)"},
    "Claude Haiku 5.5": {"in": 0.10, "out": 0.50, "cached": 0.01, "window": 1_000_000,
                         "long": {"over": 100_000, "in": 0.50, "out": 2.50, "cached": 0.05},
                         "src": "platform.claude.com/docs/en/about-claude/pricing (fetched 2026-12-06)"},
    "Claude Sonnet 5.5": {"in": 2.00, "out": 10.00, "cached": 0.10, "window": 1_000_000,
                          "src": "platform.claude.com/docs/en/about-claude/pricing (fetched 2026-12-06)"},
    "Claude Opus 5.5": {"in": 4.00, "out": 20.00, "cached": 0.20, "window": 1_000_000,
                        "src": "platform.claude.com/docs/en/about-claude/pricing (fetched 2026-12-06)"},
}
PROMPTS = [10_000, 50_000, 100_000, 100_001, 200_000, 500_000, 900_000, 1_000_000, 2_000_000, 3_900_000]
OUTPUTS = [2_000, 20_000]


def cost(model, prompt, output):
    p = PRICES[model]
    if prompt + output > p["window"]:
        return None
    rate = p["long"] if "long" in p and prompt > p["long"]["over"] else p
    return round((prompt * rate["in"] + output * rate["out"]) / 1e6, 5)


def main(out):
    rows = []
    for prompt in PROMPTS:
        for output in OUTPUTS:
            r = {"prompt": prompt, "output": output}
            for m in PRICES:
                r[m] = cost(m, prompt, output)
            s = r["SubQ Savant"]
            r["ratios_vs_savant"] = {m: (round(r[m] / s, 2) if r[m] is not None and s else None) for m in PRICES if m != "SubQ Savant"}
            rows.append(r)
    per_token = {m: {"input_x_savant": round(PRICES[m]["in"] / PRICES["SubQ Savant"]["in"], 2),
                     "output_x_savant": round(PRICES[m]["out"] / PRICES["SubQ Savant"]["out"], 2),
                     "cached_x_savant": round(PRICES[m]["cached"] / PRICES["SubQ Savant"]["cached"], 2)} for m in PRICES}
    res = {"prices": PRICES, "per_token_multiple_of_savant": per_token, "requests": rows}
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(per_token, indent=1))
    for r in rows:
        print(f"{r['prompt']:>9,} in {r['output']:>6,} out  " + "  ".join(
            f"{m.split()[-2] if 'Claude' in m else 'Savant'} {('$%.4f' % r[m]) if r[m] is not None else '   n/a  '}" for m in PRICES))


if __name__ == "__main__":
    main(sys.argv[1])
