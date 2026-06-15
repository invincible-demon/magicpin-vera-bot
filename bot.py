"""
Vera bot HTTP API — magicpin AI Challenge submission.

Run: uvicorn bot:app --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from composer import compose
from conversation_handlers import respond

app = FastAPI(title="Vera Bot", version="1.0.0")
START = time.time()

contexts: dict[tuple[str, str], dict] = {}
conversations: dict[str, list[dict]] = {}
sent_suppression: set[str] = set()
tick_merchants_sent: dict[str, str] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _get_payload(scope: str, context_id: str) -> Optional[dict]:
    entry = contexts.get((scope, context_id))
    return entry["payload"] if entry else None


def _resolve_contexts(trigger: dict) -> tuple[Optional[dict], Optional[dict], Optional[dict], Optional[dict]]:
    merchant_id = trigger.get("merchant_id")
    customer_id = trigger.get("customer_id")
    merchant = _get_payload("merchant", merchant_id) if merchant_id else None
    customer = _get_payload("customer", customer_id) if customer_id else None
    category = None
    if merchant:
        category = _get_payload("category", merchant.get("category_slug", ""))
    if not category:
        cat_slug = trigger.get("payload", {}).get("category")
        if cat_slug:
            category = _get_payload("category", cat_slug)
    return category, merchant, trigger, customer


def _template_name(trigger: dict, send_as: str) -> str:
    kind = trigger.get("kind", "generic")
    if send_as == "merchant_on_behalf":
        return f"merchant_{kind}_v1"
    return f"vera_{kind}_v1"


@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _), _ in contexts.items():
        if scope in counts:
            counts[scope] += 1
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START),
        "contexts_loaded": counts,
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": "Vera Challenge Team",
        "team_members": ["Ashish"],
        "model": "deterministic-rule-composer",
        "approach": "Trigger-routed deterministic composer with category-specific templates; no LLM at runtime",
        "contact_email": "team@example.com",
        "version": "1.0.0",
        "submitted_at": "2026-04-26T08:00:00Z",
    }


class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str


@app.post("/v1/context")
async def push_context(body: CtxBody):
    valid_scopes = {"category", "merchant", "customer", "trigger"}
    if body.scope not in valid_scopes:
        return JSONResponse(
            status_code=400,
            content={"accepted": False, "reason": "invalid_scope", "details": body.scope},
        )
    key = (body.scope, body.context_id)
    cur = contexts.get(key)
    if cur and cur["version"] > body.version:
        return JSONResponse(
            status_code=409,
            content={"accepted": False, "reason": "stale_version", "current_version": cur["version"]},
        )
    if cur and cur["version"] == body.version:
        return {
            "accepted": True,
            "ack_id": f"ack_{body.context_id}_v{body.version}",
            "stored_at": _utc_now(),
        }
    contexts[key] = {"version": body.version, "payload": body.payload}
    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": _utc_now(),
    }


class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = Field(default_factory=list)


@app.post("/v1/tick")
async def tick(body: TickBody):
    tick_merchants_sent.clear()
    triggers_with_urgency: list[tuple[int, str, dict]] = []

    for trg_id in body.available_triggers:
        trg = _get_payload("trigger", trg_id)
        if not trg:
            continue
        sup = trg.get("suppression_key", "")
        if sup and sup in sent_suppression:
            continue
        triggers_with_urgency.append((trg.get("urgency", 1), trg_id, trg))

    triggers_with_urgency.sort(key=lambda x: -x[0])
    actions = []

    for _, trg_id, trg in triggers_with_urgency[:20]:
        if len(actions) >= 20:
            break
        merchant_id = trg.get("merchant_id")
        if merchant_id and merchant_id in tick_merchants_sent:
            continue

        category, merchant, trigger, customer = _resolve_contexts(trg)
        if not merchant or not category:
            continue

        composed = compose(category, merchant, trigger, customer)
        sup_key = composed.get("suppression_key", "")
        if sup_key in sent_suppression:
            continue

        conv_id = f"conv_{merchant_id}_{trg_id}"
        send_as = composed.get("send_as", "vera")
        customer_id = trg.get("customer_id")
        owner = merchant.get("identity", {}).get("owner_first_name", "")
        biz = merchant.get("identity", {}).get("name", "")

        actions.append({
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "send_as": send_as,
            "trigger_id": trg_id,
            "template_name": _template_name(trg, send_as),
            "template_params": [owner or biz, trg.get("kind", ""), composed["body"][:40]],
            "body": composed["body"],
            "cta": composed.get("cta", "open_ended"),
            "suppression_key": sup_key,
            "rationale": composed.get("rationale", ""),
        })
        sent_suppression.add(sup_key)
        tick_merchants_sent[merchant_id] = trg_id
        conversations.setdefault(conv_id, []).append({
            "from": "vera",
            "msg": composed["body"],
            "trigger_id": trg_id,
        })

    return {"actions": actions}


class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str
    message: str
    received_at: str
    turn_number: int


@app.post("/v1/reply")
async def reply_endpoint(body: ReplyBody):
    history = conversations.setdefault(body.conversation_id, [])
    history.append({"from": body.from_role, "msg": body.message})

    merchant = _get_payload("merchant", body.merchant_id) if body.merchant_id else None
    result = respond(
        conversation_id=body.conversation_id,
        merchant_id=body.merchant_id,
        customer_id=body.customer_id,
        from_role=body.from_role,
        message=body.message,
        turn_number=body.turn_number,
        history=history,
        merchant=merchant,
    )

    if result.get("action") == "send" and result.get("body"):
        history.append({"from": "vera", "msg": result["body"]})

    return result


@app.post("/v1/teardown")
async def teardown():
    contexts.clear()
    conversations.clear()
    sent_suppression.clear()
    tick_merchants_sent.clear()
    return {"cleared": True}
