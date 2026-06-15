# Vera — Merchant AI Message Engine

Deterministic compose engine for the magicpin AI Challenge. No LLM at runtime: fast, predictable, and grounded in pushed context only.

## Approach

**Trigger-routed composition.** Each `trigger.kind` maps to a dedicated template function that pulls facts from category, merchant, and optional customer context — mirroring how production Vera should reason: *why now* first, then *what to say*.

**Design choices:**
- Rule-based templates over LLM calls → sub-30s responses, zero API cost, full determinism
- Category voice baked into handlers (clinical for dentists, operator for restaurants, coach for gyms)
- Merchant personalization via real metrics, offers, owner name, locality
- Customer-facing messages use `send_as: merchant_on_behalf` with language-pref awareness
- Multi-turn: auto-reply detection, intent-to-action on commitment, graceful exit on hostility

**Tradeoffs:** Generated copy is less flexible than a frontier LLM on novel triggers; generic fallback handles expanded dataset placeholders. Adding an LLM post-processor behind the same router would be the natural upgrade path.

## Project layout

```
composer.py              # compose(category, merchant, trigger, customer?)
conversation_handlers.py # respond() for /v1/reply
bot.py                   # FastAPI: /v1/context, /tick, /reply, /healthz, /metadata
generate_submission.py   # Builds submission.jsonl (30 test pairs)
dataset/                 # Shared seed data
```

## Quick start

```bash
# Expand dataset (optional — seeds work for local dev)
python dataset/generate_dataset.py --seed-dir dataset --out expanded

# Install + run bot
pip install -r requirements.txt
uvicorn bot:app --host 0.0.0.0 --port 8080

# Generate submission file
python generate_submission.py

# Self-test with judge simulator (set LLM_API_KEY in judge_simulator.py)
python judge_simulator.py
```

## API

| Endpoint | Purpose |
|----------|---------|
| `POST /v1/context` | Idempotent context push (category, merchant, customer, trigger) |
| `POST /v1/tick` | Proactive sends — up to 20 actions, urgency-sorted, suppression-aware |
| `POST /v1/reply` | Multi-turn reply → `send`, `wait`, or `end` |
| `GET /v1/healthz` | Liveness + context counts |
| `GET /v1/metadata` | Team / approach metadata |

## Composition example

```python
from composer import compose
# category, merchant, trigger dicts from dataset JSON
result = compose(category, merchant, trigger, customer=None)
# → { body, cta, send_as, suppression_key, rationale }
```

## What would help most

Live conversation engagement tags and A/B results on which compulsion levers convert per category — would let the router prioritize triggers with evidence, not just urgency.
