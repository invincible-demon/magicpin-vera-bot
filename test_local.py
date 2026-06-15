#!/usr/bin/env python3
"""Local smoke test for Vera bot API."""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8080"
ROOT = Path(__file__).parent
DATASET = ROOT / "dataset"

passed = 0
failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  [PASS] {name}" + (f" — {detail}" if detail else ""))
    else:
        failed += 1
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))


def req(method, path, body=None):
    url = f"{BASE}{path}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {"error": str(e)}


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main():
    print("\n=== Vera Bot Local Smoke Test ===\n")
    print(f"Target: {BASE}\n")

    # 1. Health
    print("--- GET /v1/healthz ---")
    code, data = req("GET", "/v1/healthz")
    check("healthz returns 200", code == 200, f"status={code}")
    check("status is ok", data.get("status") == "ok")
    check("has uptime_seconds", isinstance(data.get("uptime_seconds"), int))
    check("has contexts_loaded", isinstance(data.get("contexts_loaded"), dict))

    # 2. Metadata
    print("\n--- GET /v1/metadata ---")
    code, data = req("GET", "/v1/metadata")
    check("metadata returns 200", code == 200)
    for key in ("team_name", "model", "approach", "version"):
        check(f"metadata has {key}", key in data)

    # 3. Context push
    print("\n--- POST /v1/context ---")
    cat = load_json(DATASET / "categories" / "dentists.json")
    merchant = load_json(DATASET / "merchants_seed.json")["merchants"][0]
    customer = load_json(DATASET / "customers_seed.json")["customers"][0]
    trigger = load_json(DATASET / "triggers_seed.json")["triggers"][0]

    for scope, cid, payload in [
        ("category", "dentists", cat),
        ("merchant", merchant["merchant_id"], merchant),
        ("customer", customer["customer_id"], customer),
        ("trigger", trigger["id"], trigger),
    ]:
        code, data = req("POST", "/v1/context", {
            "scope": scope, "context_id": cid, "version": 1,
            "payload": payload, "delivered_at": "2026-04-26T10:00:00Z",
        })
        check(f"context push {scope}/{cid}", code == 200 and data.get("accepted") is True)

    # Idempotent re-push same version
    code, data = req("POST", "/v1/context", {
        "scope": "category", "context_id": "dentists", "version": 1,
        "payload": cat, "delivered_at": "2026-04-26T10:00:00Z",
    })
    check("same version is accepted (idempotent)", code == 200 and data.get("accepted") is True)

    # 4. Tick
    print("\n--- POST /v1/tick ---")
    code, data = req("POST", "/v1/tick", {
        "now": "2026-04-26T10:30:00Z",
        "available_triggers": [trigger["id"]],
    })
    check("tick returns 200", code == 200)
    actions = data.get("actions", [])
    check("tick returns actions list", isinstance(actions, list))
    check("tick has at least 1 action", len(actions) >= 1, f"got {len(actions)}")

    if actions:
        a = actions[0]
        for key in ("body", "cta", "send_as", "suppression_key", "rationale", "merchant_id", "trigger_id"):
            check(f"action has {key}", key in a and bool(a.get(key) if key == "body" else a.get(key) is not None))
        check("body mentions Dr. Meera or Meera", "Meera" in a.get("body", ""))
        check("body has specificity (numbers)", any(c.isdigit() for c in a.get("body", "")))
        check("send_as is vera", a.get("send_as") == "vera")
        print(f"\n  Sample message:\n  {a['body'][:200]}...\n")

    # 5. Reply scenarios
    print("--- POST /v1/reply ---")
    mid = merchant["merchant_id"]

    code, data = req("POST", "/v1/reply", {
        "conversation_id": "conv_test_intent",
        "merchant_id": mid, "customer_id": None,
        "from_role": "merchant", "message": "Ok lets do it. Whats next?",
        "received_at": "2026-04-26T10:45:00Z", "turn_number": 2,
    })
    check("intent reply returns 200", code == 200)
    check("intent -> action send", data.get("action") == "send")
    check("intent body mentions drafting/action", "draft" in data.get("body", "").lower() or "on it" in data.get("body", "").lower())

    code, data = req("POST", "/v1/reply", {
        "conversation_id": "conv_test_hostile",
        "merchant_id": mid, "customer_id": None,
        "from_role": "merchant", "message": "Stop messaging me. This is useless spam.",
        "received_at": "2026-04-26T10:45:00Z", "turn_number": 2,
    })
    check("hostile reply returns 200", code == 200)
    check("hostile -> end", data.get("action") == "end")

    code, data = req("POST", "/v1/reply", {
        "conversation_id": "conv_test_auto",
        "merchant_id": mid, "customer_id": None,
        "from_role": "merchant",
        "message": "Thank you for contacting us! Our team will respond shortly.",
        "received_at": "2026-04-26T10:45:00Z", "turn_number": 2,
    })
    check("auto-reply returns 200", code == 200)
    check("auto-reply -> send (bypass attempt)", data.get("action") == "send")

    # 6. Customer-facing tick
    print("\n--- Customer-facing tick ---")
    recall = load_json(DATASET / "triggers_seed.json")["triggers"][2]  # recall_due
    req("POST", "/v1/context", {
        "scope": "trigger", "context_id": recall["id"], "version": 1,
        "payload": recall, "delivered_at": "2026-04-26T10:00:00Z",
    })
    code, data = req("POST", "/v1/tick", {
        "now": "2026-04-26T10:30:00Z",
        "available_triggers": [recall["id"]],
    })
    actions = data.get("actions", [])
    if actions:
        a = actions[0]
        check("recall send_as merchant_on_behalf", a.get("send_as") == "merchant_on_behalf")
        check("recall mentions Priya", "Priya" in a.get("body", ""))

    # Summary
    print("\n" + "=" * 40)
    print(f"  PASSED: {passed}")
    print(f"  FAILED: {failed}")
    print("=" * 40)
    if failed == 0:
        print("\n  Bot is working correctly locally.\n")
    else:
        print("\n  Some checks failed — review above.\n")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
