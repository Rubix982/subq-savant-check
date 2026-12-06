"""Rebuild the exact prompt any recorded request sent, so it can be sent again or inspected.

    .venv/bin/python -I scripts/export_prompt.py s1-3900000 prompt.txt

The argument is a run id from results/p1_runs (s = test, r = repeat with a larger allowance, p = timing request,
s0-* = pilot). The log is rebuilt from its seed with the characters-per-token figure in force when it was sent, then
checked against the run record (same length in characters, same right answers) before it is written. The request was
one user message holding this text, sent to subq-savant-1.4 with the max_tokens printed below; nothing else was set
except stream, also printed.
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import p1_long_context as p1  # noqa: E402


def rebuild(run):
    calib = json.loads((ROOT / "results" / "p1_calibration.json").read_text())
    if run["id"] == calib["from"]:  # the first request was built before the calibration existed: the o200k stand-in
        enc = p1.tiktoken.get_encoding("o200k_base")
        sample = p1.Doc(0, 20_000, 3.5).text
        cpt = len(sample) / len(enc.encode(sample))
    else:
        cpt = calib["chars_per_savant_token"]
    doc = p1.Doc(run["seed"], run["target_tokens"], cpt, plain=run.get("kind") == "probe")
    prompt = doc.prompt()
    assert len(prompt) == run["chars"], f"{run['id']}: rebuilt {len(prompt)} characters, sent {run['chars']}"
    if run.get("kind") != "probe":
        assert doc.answers == run["answers_expected"], f"{run['id']}: answers differ"
    return prompt


def main(run_id, out):
    run = json.loads((ROOT / "results" / "p1_runs" / f"{run_id}.json").read_text())
    prompt = rebuild(run)
    pathlib.Path(out).write_text(prompt)
    print(f"{run_id}: {len(prompt):,} characters written to {out}")
    print(f"  model subq-savant-1.4, max_tokens {run.get('max_tokens', 32_000):,}, stream {run['stream']}, "
          f"sent {run['started']} UTC, prompt_tokens reported {(run.get('usage') or {}).get('prompt_tokens')}")
    if run.get("kind") != "probe":
        print(f"  right answers: {run['answers_expected']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
