#!/usr/bin/env python3
"""Generate submission.jsonl from dataset seeds or expanded test_pairs."""

from __future__ import annotations

import json
from pathlib import Path

from composer import compose

ROOT = Path(__file__).parent
DATASET = ROOT / "dataset"
EXPANDED = ROOT / "expanded"


def load_json(path: Path) -> dict | list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_categories() -> dict:
    cats = {}
    for f in (DATASET / "categories").glob("*.json"):
        data = load_json(f)
        cats[data["slug"]] = data
    if (EXPANDED / "categories").exists():
        for f in (EXPANDED / "categories").glob("*.json"):
            data = load_json(f)
            cats[data["slug"]] = data
    return cats


def load_merchants() -> dict:
    merchants = {}
    seed = load_json(DATASET / "merchants_seed.json")
    for m in seed["merchants"]:
        merchants[m["merchant_id"]] = m
    mdir = EXPANDED / "merchants"
    if mdir.exists():
        for f in mdir.glob("*.json"):
            m = load_json(f)
            merchants[m["merchant_id"]] = m
    return merchants


def load_customers() -> dict:
    customers = {}
    seed = load_json(DATASET / "customers_seed.json")
    for c in seed["customers"]:
        customers[c["customer_id"]] = c
    cdir = EXPANDED / "customers"
    if cdir.exists():
        for f in cdir.glob("*.json"):
            c = load_json(f)
            customers[c["customer_id"]] = c
    return customers


def load_triggers() -> dict:
    triggers = {}
    seed = load_json(DATASET / "triggers_seed.json")
    for t in seed["triggers"]:
        triggers[t["id"]] = t
    tdir = EXPANDED / "triggers"
    if tdir.exists():
        for f in tdir.glob("*.json"):
            t = load_json(f)
            triggers[t["id"]] = t
    return triggers


def load_test_pairs(triggers: dict) -> list[dict]:
    pairs_path = EXPANDED / "test_pairs.json"
    if pairs_path.exists():
        return load_json(pairs_path)["pairs"]
    by_kind: dict[str, list] = {}
    for t in triggers.values():
        by_kind.setdefault(t["kind"], []).append(t)
    pairs = []
    tid = 1
    for kind in sorted(by_kind):
        for t in by_kind[kind][:2]:
            pairs.append({
                "test_id": f"T{tid:02d}",
                "trigger_id": t["id"],
                "merchant_id": t["merchant_id"],
                "customer_id": t.get("customer_id"),
            })
            tid += 1
            if len(pairs) >= 30:
                return pairs
    return pairs


def main():
    categories = load_categories()
    merchants = load_merchants()
    customers = load_customers()
    triggers = load_triggers()
    pairs = load_test_pairs(triggers)

    out_path = ROOT / "submission.jsonl"
    with open(out_path, "w", encoding="utf-8") as out:
        for pair in pairs:
            trg = triggers[pair["trigger_id"]]
            merchant = merchants[pair["merchant_id"]]
            category = categories[merchant["category_slug"]]
            customer = customers.get(pair.get("customer_id")) if pair.get("customer_id") else None
            result = compose(category, merchant, trg, customer)
            line = {
                "test_id": pair["test_id"],
                "body": result["body"],
                "cta": result["cta"],
                "send_as": result["send_as"],
                "suppression_key": result["suppression_key"],
                "rationale": result["rationale"],
            }
            out.write(json.dumps(line, ensure_ascii=False) + "\n")

    print(f"Wrote {len(pairs)} lines to {out_path}")


if __name__ == "__main__":
    main()
