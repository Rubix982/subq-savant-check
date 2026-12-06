"""Read the numbers behind the vendor's compute and latency charts and check them against each other.

    .venv/bin/python -I scripts/f2_vendor_charts.py sources/raw results/f2_vendor_charts.json

Compute chart: the homepage's "Rewriting the Scaling Laws of AI" SVG (same numbers as the launch post's Figure 1), read
from the saved page: the y axis is linear (0 at y=322, 250 PFLOP per 61.1 px) and the x axis is linear (0 at x=96, 4M
tokens = 4,194,304 at x=592.9). Each dot is converted back to PFLOP and tokens.

Latency chart: the launch post's Figure 2 is a PNG; its six labelled values are transcribed here, with the image's
SHA-256 so the transcription can be checked against the same file.
"""

import hashlib
import json
import pathlib
import re
import sys

TTFT_PNG = "images/time-to-first-token.png"
TTFT = {4_096: 0.17, 524_288: 5.85, 1_048_576: 10.28, 2_097_152: 21.35, 3_145_728: 32.8, 4_194_304: 45.0}
RULER_PNG = "images/ruler.png"
RULER = {131_072: 98.0, 1_048_576: 97.5, 2_097_152: 97.2, 3_145_728: 95.0, 4_194_304: 92.6}
STATED_RATIOS = {131_072: 23, 524_288: 72, 1_048_576: 114, 2_097_152: 266, 4_194_304: 575}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def compute_chart(html):
    i = html.index('<section class="ssa"')
    sec = html[i:html.index("</section>", i)]
    dots = [(float(x), float(y), c) for x, y, c in re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="7.5" fill="(#[0-9a-fA-F]+)"', sec)]
    y0, per_pflop = 322.0, 61.1 / 250
    x0, per_token = 96.0, (592.9 - 96.0) / 4_194_304
    dense, ssa = {}, {}
    for x, y, c in dots:
        n = round((x - x0) / per_token)
        target = min(STATED_RATIOS, key=lambda k: abs(k - n))
        (dense if c.lower() == "#8c877f" else ssa)[target] = round((y0 - y) / per_pflop, 2)
    return dense, ssa, sec


def main(raw, out):
    raw = pathlib.Path(raw)
    html = (raw / "subq.ai.html").read_text()
    dense, ssa, sec = compute_chart(html)
    labels = re.findall(r">([\d,.]+) PFLOP<", sec)

    # Dense curve: is it 4·n²·d (every query against every key, no causal mask) for some d?
    a = dense[4_194_304] / 4_194_304 ** 2 * 1e15  # FLOP per n² at 4M
    checks = {}
    for n, p in sorted(dense.items()):
        checks[n] = {"dense_pflop_read": p, "pflop_if_4_n2_16384": round(4 * n * n * 16384 / 1e15, 2),
                     "ssa_pflop_read": ssa.get(n), "stated_ratio": STATED_RATIOS[n],
                     "ssa_pflop_implied_by_ratio": round(p / STATED_RATIOS[n], 3),
                     "ssa_flop_per_token_implied": round(p / STATED_RATIOS[n] * 1e15 / n / 1e8, 2)}
    causal_4m = dense[4_194_304] / 2
    ttft = {n: {"seconds": s, "seconds_per_million": round(s / (n / 1e6), 2)} for n, s in TTFT.items()}
    # fit t = a·n + b·n² through 1M and 4M (n in millions)
    n1, n4 = 1_048_576 / 1e6, 4_194_304 / 1e6
    b = (TTFT[4_194_304] - TTFT[1_048_576] * n4 / n1) / (n4 * n4 - n1 * n4)
    a_lin = (TTFT[1_048_576] - b * n1 * n1) / n1
    res = {
        "sources": {"homepage_html_sha256": sha(raw / "subq.ai.html"), "ttft_png_sha256": sha(raw / TTFT_PNG),
                    "ruler_png_sha256": sha(raw / RULER_PNG)},
        "compute_chart": {
            "labels_in_svg": labels,
            "points": checks,
            "dense_flop_per_n_squared_at_4M": round(a),
            "reading": "dense = 4·n²·d with d about 16,384: every query scored against every key, the full square",
            "dense_4M_if_causal_half_pflop": round(causal_4m, 1),
            "ratio_at_4M_if_dense_counted_causal": round(causal_4m / (dense[4_194_304] / STATED_RATIOS[4_194_304])),
            "ssa_cost_per_token_note": "implied SSA FLOP per token (×1e8) by length; constant if SSA were exactly linear",
        },
        "ttft": ttft,
        "ttft_ratio_4M_over_1M": round(TTFT[4_194_304] / TTFT[1_048_576], 2),
        "ttft_fit_seconds": {"linear_s_per_million": round(a_lin, 2), "quadratic_s_per_million_sq": round(b, 3),
                             "quadratic_share_at_4M": round(b * n4 * n4 / TTFT[4_194_304], 3)},
        "ruler": RULER,
    }
    pathlib.Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
