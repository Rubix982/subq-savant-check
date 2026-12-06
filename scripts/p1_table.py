"""One row per paid request, as a CSV: what was sent, what came back, and how long it took.

    .venv/bin/python -I scripts/p1_table.py results/p1_requests.csv

Times are UTC request start times and seconds measured by the client. A question's answer is empty when the request
returned no answer (finish_reason "length": the output allowance was used up).
"""

import csv
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
KIND = {"full": "test", "rerun": "repeat", "probe": "timing"}


def main(out):
    rows = []
    for f in sorted((ROOT / "results" / "p1_runs").glob("*.json")):
        r = json.loads(f.read_text())
        u = r.get("usage") or {}
        kind = "pilot" if r["seed"] == 0 else KIND[r.get("kind", "full")]
        row = {"id": r["id"], "kind": kind, "started_utc": r["started"], "seed": r["seed"], "target_tokens": r["target_tokens"],
               "prompt_tokens": u.get("prompt_tokens"), "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
               "max_tokens": r.get("max_tokens", 32_000), "stream": r["stream"], "finish_reason": r["finish_reason"],
               "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
               "completion_tokens": u.get("completion_tokens"), "t_headers_s": r.get("t_headers"),
               "t_first_chunk_s": r.get("t_first_chunk"), "t_total_s": r["t_total"], "cost_usd": r["cost_usd"]}
        got = r.get("answers_got") or {}
        for q in ("q1", "q2", "q3", "q4"):
            if kind == "timing":
                row[f"{q}_expected"] = row[f"{q}_got"] = row[f"{q}_right"] = ""
                continue
            row[f"{q}_expected"] = r["answers_expected"][q]
            row[f"{q}_got"] = got.get(q, "")
            row[f"{q}_right"] = bool(r["score"][q])
        row["q3_within_10pct"] = "" if kind == "timing" else bool(r["score"]["q3_within_10pct"])
        rows.append(row)
    order = {"pilot": 0, "test": 1, "repeat": 2, "timing": 3}
    rows.sort(key=lambda x: (order[x["kind"]], x["target_tokens"], x["seed"]))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} requests written to {out}")


if __name__ == "__main__":
    main(sys.argv[1])
