"""Build the writeup page from the results: every number on the page comes from here.

    .venv/bin/python -I page/build.py

Reads results/*.json, results/p1_runs/*.json and sources/claude_context_2023.json, rebuilds each paid run's document
from its seed (no API call) to find where its planted lines sit, and writes page/index.html from page/template.html
with the data embedded as one JSON block.
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import p1_long_context as p1  # noqa: E402

R = ROOT / "results"


def load(name):
    return json.loads((R / name).read_text())


def rebuild(run):
    """The document this run sent, rebuilt from its seed and checked against the run's record."""
    calib = json.loads((R / "p1_calibration.json").read_text())
    cpt = calib["chars_per_savant_token"] if run["id"] != calib["from"] else None
    if cpt is None:  # the first request was built before the calibration existed: the o200k stand-in
        enc = p1.tiktoken.get_encoding("o200k_base")
        sample = p1.Doc(0, 20_000, 3.5).text
        cpt = len(sample) / len(enc.encode(sample))
    doc = p1.Doc(run["seed"], run["target_tokens"], cpt)
    prompt = doc.prompt()
    assert len(prompt) == run["chars"], (run["id"], len(prompt), run["chars"])  # same document as was sent
    assert doc.answers == run["answers_expected"], run["id"]
    return doc


def positions(run):
    """Where the planted lines sit in this run's document, as fractions of its characters."""
    doc = rebuild(run)
    t, n = doc.text, len(doc.text)
    target = re.search(r"issued to contractor (.+)\?", doc.q["q1"]).group(1)
    badge_at = t.index(f"contractor badge issued to {target}: code") / n
    start = re.search(r"Ticket (T-\d+)", doc.q["q2"]).group(1)
    merges = {m.group(1): (m.group(2), m.start() / n) for m in re.finditer(r"ticket (T-\d+) merged into ticket (T-\d+)", t)}
    chain, hops, cur = [start], [], start
    while cur in merges:
        nxt, at = merges[cur]
        hops.append(round(at, 4))
        chain.append(nxt)
        cur = nxt
    count_at = [round(m.start() / n, 4) for m in re.finditer(r"site Tromsø \| team [^|]+\| status quarantined", t)]
    got = (run.get("answers_got") or {}).get("q2")
    return {"badge": round(badge_at, 4), "chain": chain, "hops": hops, "count": count_at,
            "q2_hops_done": chain.index(got) if got in chain else None, "lines": t.count("\n")}


def example(rid):
    """Real lines from one document, for the page's running example."""
    run = json.loads((R / "p1_runs" / f"{rid}.json").read_text())
    doc = rebuild(run)
    lines = doc.text.splitlines()
    at = lambda pat: next(i for i, ln in enumerate(lines) if pat in ln)
    target = re.search(r"issued to contractor (.+)\?", doc.q["q1"]).group(1)
    chain = positions(run)["chain"]
    count_lines = [i for i, ln in enumerate(lines) if re.search(r"site Tromsø \| team [^|]+\| status quarantined", ln)]
    pick = lambda i: {"n": i + 1, "text": lines[i]}
    return {"id": rid, "seed": run["seed"], "target_tokens": run["target_tokens"], "prompt_tokens": run["usage"]["prompt_tokens"],
            "lines": len(lines), "first": [pick(0), pick(1)], "badge": pick(at(f"contractor badge issued to {target}: code")),
            "merges": [pick(at(f"ticket {chain[k]} merged into ticket {chain[k + 1]}")) for k in range(3)],
            "count": pick(count_lines[0]), "count_lines": len(count_lines),
            "troms_lines": sum("| site Tromsø |" in ln for ln in lines), "quar_lines": sum("| status quarantined |" in ln for ln in lines),
            "questions": doc.q, "expected": doc.answers, "got": run["answers_got"]}


def runs():
    out = []
    for f in sorted((R / "p1_runs").glob("*.json")):
        r = json.loads(f.read_text())
        u = r.get("usage") or {}
        rec = {k: r.get(k) for k in ("id", "seed", "target_tokens", "stream", "t_headers", "t_first_chunk",
                                     "t_total", "finish_reason", "cost_usd", "answers_expected", "answers_got",
                                     "score", "error", "started", "max_tokens")}
        rec["kind"] = r.get("kind", "full")
        rec["prompt_tokens"] = u.get("prompt_tokens")
        rec["completion_tokens"] = u.get("completion_tokens")
        rec["reasoning_tokens"] = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
        rec["cached_tokens"] = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        if rec["kind"] != "probe":
            rec["where"] = positions(r)
        out.append(rec)
    return out


def main():
    f1, f2, f3, f4 = (load(n) for n in ("f1_prices.json", "f2_vendor_charts.json", "f3_attention_share.json",
                                        "f4_schema_size.json"))
    data = {
        "prices": f1["prices"],
        "vendor": {"ttft": f2["ttft"], "ttft_fit": f2["ttft_fit_seconds"], "ruler": f2["ruler"],
                   "compute": f2["compute_chart"]["points"], "sha256": f2["sources"]},
        "shapes": [{"name": m["model"]["name"], "src": m["model"]["src"], "lin": m["linear_flop_per_token"],
                    "layers": m["model"]["layers"], "q": m["attention_width_q"],
                    "even": m["tokens_where_quadratic_part_equals_the_rest"], "share": m["quadratic_share"],
                    "tenx": m["ten_x_input"]} for m in f3],
        "schema": f4,
        "claude2023": json.loads((ROOT / "sources" / "claude_context_2023.json").read_text()),
        "runs": runs(),
        "calibration": load("p1_calibration.json"),
        "example": example("s1-3900000"),
        "cap_usd": 15,
    }
    data["spent_usd"] = round(sum(r["cost_usd"] for r in load("p1_ledger.json")), 4)
    tpl = (ROOT / "page" / "template.html").read_text()
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    assert tpl.count("/*DATA*/") == 1
    (ROOT / "page" / "index.html").write_text(tpl.replace("/*DATA*/", blob))
    kinds = [r["kind"] for r in data["runs"]]
    print(f"page/index.html: {kinds.count('full')} answer runs, {kinds.count('probe')} timing, {kinds.count('rerun')} repeats, spent ${data['spent_usd']}")


if __name__ == "__main__":
    main()
