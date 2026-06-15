"""
Multi-turn conversation handlers for Vera bot replies.
"""

from __future__ import annotations

import re
from typing import Any, Optional


AUTO_REPLY_PATTERNS = [
    r"thank you for contacting",
    r"bahut.?bahut shukriya",
    r"automated assistant",
    r"our team will respond",
    r"jaankari ke liye",
]

COMMITMENT_PATTERNS = [
    r"\blets do it\b",
    r"\bok lets do it\b",
    r"\byes\b.*\b(send|go|draft|do it)\b",
    r"\bgo ahead\b",
    r"\bsend me\b",
    r"\bwhats next\b",
    r"\bwhat's next\b",
    r"\bplease do\b",
    r"\bconfirm\b",
]

HOSTILE_PATTERNS = [
    r"\bstop messaging\b",
    r"\bstop\b.*\bmessage",
    r"\bspam\b",
    r"\buseless\b",
    r"\bnot interested\b",
    r"\bleave me alone\b",
    r"\bunsubscribe\b",
]


def _matches_any(text: str, patterns: list[str]) -> bool:
    lower = text.lower().strip()
    return any(re.search(p, lower) for p in patterns)


def _is_auto_reply(message: str, history: list[dict]) -> bool:
    if _matches_any(message, AUTO_REPLY_PATTERNS):
        return True
    merchant_msgs = [t["msg"] for t in history if t.get("from") == "merchant"]
    if len(merchant_msgs) >= 2:
        normalized = message.strip().lower()
        repeats = sum(1 for m in merchant_msgs if m.strip().lower() == normalized)
        if repeats >= 2:
            return True
    return False


def _is_commitment(message: str) -> bool:
    return _matches_any(message, COMMITMENT_PATTERNS)


def _is_hostile(message: str) -> bool:
    return _matches_any(message, HOSTILE_PATTERNS)


def respond(
    conversation_id: str,
    merchant_id: Optional[str],
    customer_id: Optional[str],
    from_role: str,
    message: str,
    turn_number: int,
    history: list[dict],
    merchant: Optional[dict] = None,
) -> dict:
    """Produce the bot's next move given merchant/customer reply."""
    history = history or []
    owner = ""
    if merchant:
        owner = merchant.get("identity", {}).get("owner_first_name", "there")

    if _is_hostile(message):
        return {
            "action": "end",
            "rationale": "Merchant signaled not interested; graceful exit",
        }

    if _is_auto_reply(message, history):
        auto_count = sum(
            1 for t in history
            if t.get("from") == "merchant" and _matches_any(t.get("msg", ""), AUTO_REPLY_PATTERNS)
        )
        if auto_count >= 2 or turn_number >= 4:
            return {
                "action": "end",
                "rationale": "Auto-reply pattern detected; stopping to avoid wasted turns",
            }
        return {
            "action": "send",
            "body": (
                f"Samajh gayi — looks like an auto-reply. "
                f"If you're the owner, 2-min check: want me to show exactly what's missing on Google? "
                f"Reply YES and I'll send a screenshot checklist."
            ),
            "cta": "binary_yes_stop",
            "rationale": "Detected auto-reply; one direct owner bypass attempt",
        }

    if _is_commitment(message):
        return {
            "action": "send",
            "body": (
                f"On it, {owner}! Drafting now — you'll get a ready-to-send version in ~2 min. "
                f"Anything specific to emphasize (price, timing, or a service name)?"
            ),
            "cta": "open_ended",
            "rationale": "Merchant committed; switched to action mode immediately",
        }

    if "?" in message or any(w in message.lower() for w in ["how", "what", "when", "why", "kya", "kaise"]):
        return {
            "action": "send",
            "body": (
                f"Good question. Short answer: I pull from your live profile + offers — "
                f"no extra setup needed. Want me to show a preview with your actual numbers first?"
            ),
            "cta": "open_ended",
            "rationale": "Answering merchant question with preview offer",
        }

    if any(w in message.lower() for w in ["wait", "later", "busy", "kal", "baad mein"]):
        return {
            "action": "wait",
            "wait_seconds": 1800,
            "rationale": "Merchant asked for time; backing off 30 min",
        }

    return {
        "action": "send",
        "body": (
            f"Got it, {owner}. I'll adjust the draft accordingly. "
            f"Reply YES when you want me to send the final version."
        ),
        "cta": "binary_yes_stop",
        "rationale": "Acknowledged merchant input; binary confirm for next step",
    }
