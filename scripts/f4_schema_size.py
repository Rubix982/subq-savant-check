"""How many tokens the post's example schema would take: 700 tables, 10K columns each on average.

    .venv/bin/python -I scripts/f4_schema_size.py results/f4_schema_size.json

Savant's tokenizer isn't public, so this counts with OpenAI's o200k_base (tiktoken) as a stand-in; the paid pilot
measures Savant's own count for a known text, which gives the factor to convert. Column names are made from a fixed
list of business words, 2 to 4 per name, joined by underscores, seeded so the count can be repeated. Two layouts: a bare
comma-separated list of names, and SQL lines with a type.
"""

import json
import random
import sys

import tiktoken

WORDS = ("customer account billing shipping address line city region postal code order item quantity unit price "
         "discount tax total amount currency invoice payment method status created updated deleted date time "
         "timestamp user id name first last email phone mobile company department employee manager product sku "
         "category brand supplier warehouse stock level reorder threshold lead days return reason refund flag "
         "is active primary secondary contract start end renewal tier score risk segment channel campaign source "
         "medium session device browser country language preference opt marketing consent version hash notes").split()
TYPES = ["VARCHAR(255)", "INTEGER", "BIGINT", "DECIMAL(12,2)", "BOOLEAN", "TIMESTAMP", "DATE", "TEXT"]


def columns(n, rng):
    seen, out = set(), []
    while len(out) < n:
        name = "_".join(rng.choice(WORDS) for _ in range(rng.randint(2, 4)))
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


def main(out):
    enc = tiktoken.get_encoding("o200k_base")
    rng = random.Random(20261206)
    cols = columns(10_000, rng)
    bare = ", ".join(cols)
    ddl = "CREATE TABLE t (\n" + ",\n".join(f"  {c} {rng.choice(TYPES)}" for c in cols) + "\n);"
    res = {"tokenizer": "o200k_base", "columns_per_table": 10_000, "tables": 700}
    for label, text in (("bare_names", bare), ("sql_ddl", ddl)):
        t = len(enc.encode(text))
        res[label] = {"tokens_one_table": t, "tokens_per_column": round(t / 10_000, 2),
                      "tokens_700_tables": t * 700, "times_savant_4M_window": round(t * 700 / 4_000_000, 1)}
    res["sample_columns"] = cols[:8]
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
