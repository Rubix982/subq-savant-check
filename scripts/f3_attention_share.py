"""How much of a transformer's prefill compute is the quadratic part, by context length.

    .venv/bin/python -I scripts/f3_attention_share.py sources/configs results/f3_attention_share.json

The post says attention "is O(n²), so 10x the input requires 100x the compute". Only one part of the model grows with
the square of the input: each token scoring and reading every earlier token. The projections, the feed-forward layers
and the output layer cost the same for every token. This counts both, for three public model shapes, and asks what 10x
the input does to the total.

Forward FLOPs, counting a multiply-add as 2:
  per token, per layer   projections 2·d·(q + 2·kv) + 2·q·d, feed-forward 6·d·f (SwiGLU; for a mixture of experts,
                         the experts each token uses, plus the router)
  per token, once        output layer 2·d·vocab
  attention core         a causal model's token i scores and reads i earlier tokens: 4·i·q per layer, which sums to
                         about 2·n²·q per layer over a prompt of n tokens (q = heads × head size)
Grouped-query attention changes memory, not these FLOPs. Shapes: Llama 3.1 405B from Meta's paper (arXiv 2407.21783,
Table 3); Qwen3-32B and Qwen3-235B-A22B from their config.json files on Hugging Face (sources/configs).
"""

import json
import pathlib
import sys

LLAMA_405B = {"name": "Llama 3.1 405B (dense)", "d": 16384, "layers": 126, "heads": 128, "kv_heads": 8, "head_dim": 128,
              "ffn": 53248, "vocab": 128256, "src": "arXiv 2407.21783, Table 3"}


def qwen(path, name):
    c = json.loads(path.read_text())
    m = {"name": name, "d": c["hidden_size"], "layers": c["num_hidden_layers"], "heads": c["num_attention_heads"],
         "kv_heads": c["num_key_value_heads"], "head_dim": c["head_dim"], "vocab": c["vocab_size"], "src": path.name}
    if c.get("num_experts"):
        m.update(experts=c["num_experts"], active=c["num_experts_per_tok"], moe_ffn=c["moe_intermediate_size"])
    else:
        m["ffn"] = c["intermediate_size"]
    return m


def per_token_linear(m):
    d, q, kv = m["d"], m["heads"] * m["head_dim"], m["kv_heads"] * m["head_dim"]
    proj = 2 * d * (q + 2 * kv) + 2 * q * d
    ffn = m["active"] * 6 * d * m["moe_ffn"] + 2 * d * m["experts"] if "experts" in m else 6 * d * m["ffn"]
    return m["layers"] * (proj + ffn) + 2 * d * m["vocab"]


def prefill(m, n):
    q = m["heads"] * m["head_dim"]
    linear = n * per_token_linear(m)
    quad = m["layers"] * 2 * n * n * q
    return linear, quad


def main(cfg_dir, out):
    cfg_dir = pathlib.Path(cfg_dir)
    models = [LLAMA_405B, qwen(cfg_dir / "Qwen_Qwen3-32B.json", "Qwen3-32B (dense)"),
              qwen(cfg_dir / "Qwen_Qwen3-235B-A22B.json", "Qwen3-235B-A22B (mixture of experts, 22B active)")]
    lengths = [8_192, 32_768, 131_072, 1_048_576, 4_194_304]
    res = []
    for m in models:
        q = m["heads"] * m["head_dim"]
        crossover = per_token_linear(m) / (m["layers"] * 2 * q)  # n where quadratic total equals linear total
        row = {"model": m, "attention_width_q": q, "linear_flop_per_token": per_token_linear(m),
               "tokens_where_quadratic_part_equals_the_rest": round(crossover),
               "quadratic_share": {}, "ten_x_input": {}}
        for n in lengths:
            lin, quad = prefill(m, n)
            row["quadratic_share"][n] = round(quad / (lin + quad), 3)
        for n in [8_192, 102_400, 409_600]:
            a, b = prefill(m, n), prefill(m, 10 * n)
            row["ten_x_input"][f"{n:,} -> {10 * n:,}"] = round(sum(b) / sum(a), 1)
        res.append(row)
        print(f"{m['name']}: quadratic part equals the rest at {crossover:,.0f} tokens")
        print("   share of prefill compute that is quadratic:", {f"{k:,}": v for k, v in row["quadratic_share"].items()})
        print("   10x the input multiplies compute by:", row["ten_x_input"])
    pathlib.Path(out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
