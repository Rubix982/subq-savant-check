"""Paid: ask SubQ Savant four questions about a fresh synthetic operations log, at lengths from 128K to about 3.9M tokens.

    STAGE=pilot .venv/bin/python -I scripts/p1_long_context.py      (3 requests, cap $2)
    STAGE=full  .venv/bin/python -I scripts/p1_long_context.py      (25 requests, cap $15 including the pilot)
    STAGE=probe .venv/bin/python -I scripts/p1_long_context.py      (12 timing probes, same cap)
    STAGE=rerun .venv/bin/python -I scripts/p1_long_context.py      (the answer runs that used up their output
                                                                     allowance, same documents, RERUN_MAX allowance)

Billed to the SubQ account whose key is in ~/.config/subq/api_key. Every request is written to results/p1_ledger.json
with its token usage and cost; before each request the script adds its worst case (the estimated prompt plus the full
output allowance) to what is already spent and stops if that would pass the cap. Requests run one at a time.

Each log is generated from a seed, so the same document can be rebuilt without storing it. It reads like a logistics
firm's ticket log: timestamped lines with a ticket number, site, team, status and a short note. Four things are planted:
  q1 lookup    a badge code issued to one named contractor, among 40 badge lines for other contractors
  q2 chain     ticket A merged into B, B into C, C into D, placed in that order but far apart, among about 400 other merges
  q3 count     how many lines have site Tromsø and status quarantined: 12 to 30 such lines spread through the whole log,
               while Tromsø and quarantined each also appear many times with other values
  q4 absent    the badge code of a contractor who never appears (their first and last names each appear on other
               contractors), so the right answer is NOT FOUND
The questions come after the log and ask for one JSON object.

Timing. The pilot showed that a streamed response arrives in one burst at the end (for the 1M request, headers after
16 s, then the whole reasoning (66,090 characters, returned as an encoded string beginning "rt1.0.", not as
text) and the answer between 95.83 s and 95.88 s), so the first streamed token
can't measure the time to read the prompt. Streamed runs now log when every piece arrives, to record that. The probe
stage measures reading time instead: a fresh document of each length with the output capped at PROBE_MAX tokens, so the
request ends almost as soon as the prompt has been read. Its total time still includes uploading the body (up to about
12 MB) and any queueing; the 4K probe gives the fixed part. Each probe uses its own seed, so nothing it sends was sent
before and no cached tokens are counted (checked in the usage it returns).
"""

import json
import os
import pathlib
import random
import re
import sys
import time

import tiktoken

ROOT = pathlib.Path(__file__).resolve().parent.parent
LEDGER = ROOT / "results" / "p1_ledger.json"
RUNS = ROOT / "results" / "p1_runs"
CALIB = ROOT / "results" / "p1_calibration.json"
MODEL = "subq-savant-1.4"
PRICE_IN, PRICE_OUT, PRICE_CACHED = 0.10, 0.50, 0.01
MAX_TOKENS = 32_000
PROBE_MAX = 16
RERUN_MAX = 128_000  # a rerun asks the same document again with this much room; 64,000 if the API refuses it
GEN_VERSION = 1

SITES = ("Oslo Bergen Trondheim Stavanger Kristiansand Drammen Fredrikstad Bodø Ålesund Haugesund Tønsberg Molde Narvik "
         "Hamar Lillehammer Gjøvik Arendal Sandefjord Larvik Kongsberg Harstad Alta Hammerfest Kirkenes Mo Mosjøen Steinkjer "
         "Levanger Namsos Førde Florø Voss Odda Egersund Sandnes Skien Porsgrunn Halden Moss Tromsø").split()
TEAMS = ["Dock 1", "Dock 2", "Dock 3", "Dock 4", "Yard", "Cold store", "Returns", "Linehaul", "Customs desk", "Fleet"]
STATUSES = ["open", "escalated", "waiting on parts", "resolved", "closed", "reopened", "on hold", "quarantined"]
NOUNS = ["pallet scanner", "forklift", "reefer unit", "dock door", "label printer", "conveyor belt", "handheld", "scale",
         "loading ramp", "trailer seal", "temperature logger", "barcode gun", "pallet jack", "shrink wrapper", "gate barrier"]
VERBS = ["reported faulty", "inspected", "replaced", "recalibrated", "cleaned", "flagged for service", "back in use",
         "awaiting technician", "moved to bay 6", "logged by night shift", "checked against manifest", "photographed"]
FIRST = ("Ingrid Ola Kari Nils Sigrid Lars Astrid Erik Marit Henrik Solveig Knut Ragnhild Bjørn Liv Tor Hilde Arne "
         "Tone Per Silje Magnus Hanne Jonas Elin Anders Nora Sondre Ida Even Maja Vegard Thea Rune Live Stian Frida "
         "Øystein Synne Kristian").split()
LAST = ("Haugen Berg Dahl Lund Moen Strand Eide Bakken Solberg Lie Holm Aas Vik Nygaard Brekke Sæther Hagen Lien Ruud "
        "Myhre Halvorsen Sandvik Fjeld Tangen Engen Rønning Kvam Aune Hovland Bjerke Foss Lunde Grønli Kleven Sletten "
        "Bråten Skog Viken Torp Nesheim").split()


def badge(rng):
    a = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
    b = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
    return f"{a}-{rng.randint(1000, 9999)}-{b}"


class Doc:
    """A seeded log of about `target` tokens (as estimated with chars_per_token)."""

    def __init__(self, seed, target_tokens, chars_per_token, plain=False):
        self.rng = rng = random.Random(f"subq-check-v{GEN_VERSION}-{seed}-{target_tokens}")
        self.seed, self.target = seed, target_tokens
        n_chars = int(target_tokens * chars_per_token)
        self.tick = 1_700_000_000 + rng.randint(0, 10_000_000)
        self.used_tickets = set()
        # plant list: (fraction of the way through, line)
        names = rng.sample([(f, l) for f in FIRST for l in LAST], 42)
        target_name, decoys = names[0], names[1:41]
        absent_first = rng.choice([f for f, _ in decoys])
        absent_last = rng.choice([l for _, l in decoys if (absent_first, l) not in names])
        absent = (absent_first, absent_last)
        assert absent not in names
        self.answers = {"q1": badge(rng), "q4": "NOT FOUND"}
        plants = [(rng.uniform(0.02, 0.98), f"contractor badge issued to {target_name[0]} {target_name[1]}: code {self.answers['q1']}")]
        for f, l in decoys:
            plants.append((rng.uniform(0, 1), f"contractor badge issued to {f} {l}: code {badge(rng)}"))
        chain = [self.new_ticket() for _ in range(4)]
        cuts = sorted(rng.uniform(0.03, 0.97) for _ in range(3))
        for i in range(3):
            plants.append((cuts[i], f"ticket {chain[i]} merged into ticket {chain[i + 1]}"))
        for _ in range(400):
            plants.append((rng.uniform(0, 1), f"ticket {self.new_ticket()} merged into ticket {self.new_ticket()}"))
        self.answers["q2"] = chain[3]
        k = rng.randint(12, 30)
        self.answers["q3"] = k
        for _ in range(k):
            plants.append((rng.uniform(0, 1), ("COUNT", "Tromsø", "quarantined")))
        if plain:  # timing probes: the same kind of log with nothing planted, so a 4K document can be 4K
            plants, self.answers["q3"] = [], 0
        plants.sort(key=lambda p: p[0])
        self.q = {"q1": f"What badge code was issued to contractor {target_name[0]} {target_name[1]}?",
                  "q2": f"Ticket {chain[0]} was merged into another ticket, which may itself have been merged later. "
                        f"Following every merge, which ticket did {chain[0]} finally end up in?",
                  "q3": "How many log lines have site Tromsø and status quarantined (both on the same line)?",
                  "q4": f"What badge code was issued to contractor {absent[0]} {absent[1]}?"}
        self.text = self.build(n_chars, plants)

    def new_ticket(self):
        while True:
            t = f"T-{self.rng.randint(100000, 999999)}"
            if t not in self.used_tickets:
                self.used_tickets.add(t)
                return t

    def stamp(self):
        self.tick += self.rng.randint(5, 240)
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(self.tick))

    def line(self, site=None, status=None, note=None):
        rng = self.rng
        if site is None and status is None:
            site, status = rng.choice(SITES), rng.choice(STATUSES)
            while site == "Tromsø" and status == "quarantined":
                site, status = rng.choice(SITES), rng.choice(STATUSES)
        note = note or f"{rng.choice(NOUNS)} {rng.choice(VERBS)}"
        return f"[{self.stamp()}] ticket {self.new_ticket()} | site {site} | team {rng.choice(TEAMS)} | status {status} | note: {note}\n"

    def build(self, n_chars, plants):
        out, size, pi = [], 0, 0
        while size < n_chars:
            frac = size / n_chars
            while pi < len(plants) and plants[pi][0] <= frac:
                p = plants[pi][1]
                ln = self.line("Tromsø", "quarantined") if isinstance(p, tuple) else self.line(note=p)
                out.append(ln)
                size += len(ln)
                pi += 1
            ln = self.line()
            out.append(ln)
            size += len(ln)
        while pi < len(plants):  # anything not yet placed goes at the end
            p = plants[pi][1]
            out.append(self.line("Tromsø", "quarantined") if isinstance(p, tuple) else self.line(note=p))
            pi += 1
        text = "".join(out)
        assert len(re.findall(r"site Tromsø \| team [^|]+\| status quarantined", text)) == self.answers["q3"]
        return text

    def prompt(self):
        qs = "\n".join(f"{k}: {v}" for k, v in self.q.items())
        return ("Below is the operations log of a logistics company. Read it, then answer the four questions after it.\n\n"
                "<log>\n" + self.text + "</log>\n\n" + qs +
                '\n\nAnswer with one JSON object and nothing else: {"q1": "...", "q2": "...", "q3": <integer>, "q4": "..."}. '
                'If the log does not contain the answer to a question, give the string "NOT FOUND" for it.')


def score(ans, exp):
    out = {}
    for q in ("q1", "q2", "q4"):
        got = str(ans.get(q, "")).strip().upper() if ans else ""
        out[q] = got == str(exp[q]).upper()
    try:
        g = int(ans.get("q3")) if ans else None
    except (TypeError, ValueError):
        g = None
    out["q3"] = g == exp["q3"]
    out["q3_got"] = g
    out["q3_within_10pct"] = g is not None and abs(g - exp["q3"]) <= max(1, round(0.1 * exp["q3"]))
    return out


def parse_json(content):
    if not content:
        return None
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def ledger():
    return json.loads(LEDGER.read_text()) if LEDGER.exists() else []


def spent():
    return round(sum(r["cost_usd"] for r in ledger()), 4)


def chars_per_token():
    if CALIB.exists():
        return json.loads(CALIB.read_text())["chars_per_savant_token"]
    enc = tiktoken.get_encoding("o200k_base")
    sample = Doc(0, 20_000, 3.5).text
    return len(sample) / len(enc.encode(sample))  # o200k stand-in until the pilot measures Savant's own count


def quantiles(ts):
    if not ts:
        return None
    ts = sorted(ts)
    q = lambda f: round(ts[min(len(ts) - 1, int(f * len(ts)))], 3)
    return {"n": len(ts), "first": ts[0], "p10": q(0.1), "p50": q(0.5), "p90": q(0.9), "last": ts[-1]}


PREFIX = {"probe": "p", "rerun": "r", "full": "s"}


def run_one(client, seed, target, cap, stream=True, kind="full", max_override=None):
    cpt = chars_per_token()
    doc = Doc(seed, target, cpt, plain=(kind == "probe"))
    prompt = doc.prompt()
    est = len(prompt) / cpt
    max_tokens = max_override or (PROBE_MAX if kind == "probe" else RERUN_MAX if kind == "rerun" else MAX_TOKENS)
    worst = est * 1.1 * PRICE_IN / 1e6 + max_tokens * PRICE_OUT / 1e6
    if spent() + worst > cap:
        print(f"stop: spent ${spent():.3f} + worst case ${worst:.3f} for {target:,} tokens would pass the ${cap} cap")
        return None
    if kind == "rerun":  # must be the very document the first request sent
        first = json.loads((RUNS / f"s{seed}-{target}.json").read_text())
        assert len(prompt) == first["chars"] and doc.answers == first["answers_expected"], f"s{seed}-{target} differs"
    rec = {"id": f"{PREFIX[kind]}{seed}-{target}", "kind": kind, "max_tokens": max_tokens, "seed": seed, "target_tokens": target, "chars": len(prompt),
           "est_tokens": round(est), "answers_expected": doc.answers, "questions": doc.q, "gen_version": GEN_VERSION,
           "stream": stream, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    t0 = time.perf_counter()
    reasoning, content, usage, finish, arrivals = [], [], None, None, []
    try:
        if stream:
            resp = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": prompt}],
                                                  max_tokens=max_tokens, stream=True, stream_options={"include_usage": True})
            rec["t_headers"] = round(time.perf_counter() - t0, 3)
            for ch in resp:
                now = time.perf_counter() - t0
                rec.setdefault("t_first_chunk", round(now, 3))
                if ch.usage:
                    usage = ch.usage.model_dump()
                if not ch.choices:
                    continue
                d = ch.choices[0].delta
                r, c = getattr(d, "reasoning", None), d.content
                if r or c:
                    arrivals.append(now)
                if (r or c) and "t_first_token" not in rec:
                    rec["t_first_token"] = round(now, 3)
                if r:
                    reasoning.append(r)
                if c:
                    content.append(c)
                finish = ch.choices[0].finish_reason or finish
        else:
            resp = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": prompt}],
                                                  max_tokens=max_tokens)
            m = resp.choices[0].message
            content = [m.content or ""]
            reasoning = [getattr(m, "reasoning", None) or ""]
            usage, finish = resp.usage.model_dump(), resp.choices[0].finish_reason
    except Exception as e:  # recorded, and charged at the worst case to stay on the safe side
        rec["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    rec["t_total"] = round(time.perf_counter() - t0, 3)
    rec["finish_reason"], rec["usage"] = finish, usage
    text = "".join(content)
    rec["content"], rec["reasoning_chars"] = text[:4000], sum(len(x) for x in reasoning)
    # SubQ returns the reasoning encoded ("rt1.0." then base64), not as text: kept beside the runs, out of the repository
    (RUNS.parent / "p1_reasoning").mkdir(parents=True, exist_ok=True)
    (RUNS.parent / "p1_reasoning" / f"{rec['id']}.txt").write_text("".join(reasoning))
    rec["reasoning"] = None
    rec["arrivals"] = quantiles(arrivals)
    ans = parse_json(text)
    rec["answers_got"], rec["score"] = ans, score(ans, doc.answers)
    if usage:
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        rec["cost_usd"] = round(((usage["prompt_tokens"] - cached) * PRICE_IN + cached * PRICE_CACHED
                                 + usage["completion_tokens"] * PRICE_OUT) / 1e6, 5)
        rec["cost_basis"] = "usage"
    else:
        rec["cost_usd"], rec["cost_basis"] = round(worst, 5), "worst case (no usage returned)"
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"{rec['id']}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    led = ledger()
    led.append({k: rec.get(k) for k in ("id", "kind", "target_tokens", "est_tokens", "cost_usd", "cost_basis", "started")}
               | {"prompt_tokens": (usage or {}).get("prompt_tokens"), "completion_tokens": (usage or {}).get("completion_tokens")})
    LEDGER.write_text(json.dumps(led, indent=1))
    if usage and not CALIB.exists():
        CALIB.write_text(json.dumps({"chars_per_savant_token": len(prompt) / usage["prompt_tokens"],
                                     "from": rec["id"], "chars": len(prompt), "prompt_tokens": usage["prompt_tokens"]}, indent=1))
    print(f"{rec['id']}: prompt {(usage or {}).get('prompt_tokens')} tokens (est {round(est):,}), ttft {rec.get('t_first_token')}s, "
          f"total {rec['t_total']}s, ${rec['cost_usd']} ({rec['cost_basis']}), score {rec['score']}, spent ${spent():.3f}"
          + (f", ERROR {rec['error']}" if rec.get("error") else ""))
    return rec


def main():
    from openai import OpenAI
    stage = os.environ.get("STAGE", "pilot")
    key = (pathlib.Path.home() / ".config/subq/api_key").read_text().strip()
    client = OpenAI(base_url="https://api.subq.ai/v1", api_key=key, timeout=1800, max_retries=0)
    if stage == "pilot":
        cap = float(os.environ.get("CAP_USD", 2))
        plan = [(0, 131_072, False), (0, 1_048_576, True), (0, 3_900_000, True)]
    elif stage == "full":
        cap = float(os.environ.get("CAP_USD", 15))
        plan = [(s, n, True) for s in range(1, 6) for n in (131_072, 524_288, 1_048_576, 2_097_152, 3_900_000)]
    elif stage == "probe":
        cap = float(os.environ.get("CAP_USD", 15))
        plan = [(s, n, False) for s in (101, 102) for n in (4_096, 131_072, 524_288, 1_048_576, 2_097_152, 3_900_000)]
    elif stage == "rerun":
        cap = float(os.environ.get("CAP_USD", 15))
        cut = [json.loads(f.read_text()) for f in sorted(RUNS.glob("s*.json"))]
        cut = [r for r in cut if r["seed"] != 0 and r.get("finish_reason") == "length" and not r.get("answers_got")]
        plan = sorted({(r["seed"], r["target_tokens"], True) for r in cut}, key=lambda x: (x[1], x[0]))
    else:
        sys.exit(f"unknown STAGE {stage}")
    kind = stage if stage in ("probe", "rerun") else "full"
    done = {r["id"] for r in ledger()}
    for seed, n, stream in plan:
        if f"{PREFIX[kind]}{seed}-{n}" in done:
            continue
        rec = run_one(client, seed, n, cap, stream, kind)
        if rec is not None and kind == "rerun" and rec.get("error") and "max_tokens" in rec["error"].lower():
            (RUNS / f"{rec['id']}.json").rename(RUNS / f"{rec['id']}-refused-{RERUN_MAX}.json")
            led = [x for x in ledger() if x["id"] != rec["id"]] + [dict(id=rec["id"] + f"-refused-{RERUN_MAX}", cost_usd=rec["cost_usd"], cost_basis=rec["cost_basis"])]
            LEDGER.write_text(json.dumps(led, indent=1))
            rec = run_one(client, seed, n, cap, stream, kind, max_override=64_000)
        if rec is None or (kind in ("probe", "rerun") and rec.get("error")):
            break
    print(f"spent so far ${spent():.3f}")


if __name__ == "__main__":
    main()
