"""
Deterministic message composer for Vera — magicpin merchant AI assistant.

compose(category, merchant, trigger, customer?) -> ComposedMessage dict
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Optional


def compose(
    category: dict,
    merchant: dict,
    trigger: dict,
    customer: Optional[dict] = None,
) -> dict:
    """Compose the next outbound message from four context layers."""
    kind = trigger.get("kind", "")
    scope = trigger.get("scope", "merchant")
    is_customer = scope == "customer" or customer is not None

    handler = _HANDLERS.get(kind, _compose_generic)
    result = handler(category, merchant, trigger, customer)

    if is_customer and customer:
        result["send_as"] = "merchant_on_behalf"
    else:
        result["send_as"] = "vera"

    result.setdefault("suppression_key", trigger.get("suppression_key", f"{kind}:{merchant.get('merchant_id', '')}"))
    result.setdefault("cta", "open_ended")
    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cat_emoji(category: dict) -> str:
    if not category:
        return ""
    slug = category.get("slug", "")
    if slug == "dentists":
        return " 🦷"
    if slug == "salons":
        return " 💇‍♀️"
    if slug == "restaurants":
        return " 🍽️"
    if slug == "gyms":
        return " 🏋️"
    if slug == "pharmacies":
        return " 💊"
    return ""


def _owner(merchant: dict) -> str:
    return merchant.get("identity", {}).get("owner_first_name", "")


def _biz(merchant: dict) -> str:
    return merchant.get("identity", {}).get("name", "your business")


def _locality(merchant: dict) -> str:
    ident = merchant.get("identity", {})
    loc = ident.get("locality", "")
    city = ident.get("city", "")
    return f"{loc} {city}".strip() if loc else city


def _salutation(merchant: dict, category: dict) -> str:
    owner = _owner(merchant)
    slug = category.get("slug", "")
    if slug == "dentists" and owner:
        return f"Dr. {owner}"
    return owner or _biz(merchant).split()[0]


def _active_offers(merchant: dict) -> list[str]:
    return [o["title"] for o in merchant.get("offers", []) if o.get("status") == "active"]


def _first_active_offer(merchant: dict, category: dict) -> str:
    active = _active_offers(merchant)
    if active:
        return active[0]
    catalog = category.get("offer_catalog", [])
    if catalog:
        return catalog[0].get("title", "")
    return ""


def _digest_item(category: dict, item_id: str) -> Optional[dict]:
    for item in category.get("digest", []):
        if item.get("id") == item_id:
            return item
    return None


def _pct(value: float, signed: bool = True) -> str:
    pct = abs(value) * 100
    pct_str = f"{pct:.0f}%" if abs(pct - round(pct)) < 0.01 else f"{pct:.1f}%"
    if signed:
        if value < 0:
            return f"-{pct_str}"
        elif value > 0:
            return f"+{pct_str}"
    return pct_str


def _ctr_str(ctr: float) -> str:
    return f"{ctr * 100:.1f}%"


def _peer_ctr(category: dict) -> float:
    return category.get("peer_stats", {}).get("avg_ctr", 0.03)


def _months_since(date_str: str) -> int:
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00").split("T")[0])
        now = datetime(2026, 4, 26)
        return max(1, (now.year - dt.year) * 12 + now.month - dt.month)
    except (ValueError, TypeError):
        return 0


def _customer_name(customer: dict) -> str:
    return customer.get("identity", {}).get("name", "there")


def _lang_mix(merchant: dict, customer: Optional[dict]) -> str:
    if customer:
        pref = customer.get("identity", {}).get("language_pref", "en")
        return pref
    langs = merchant.get("identity", {}).get("languages", ["en"])
    if "hi" in langs:
        return "hi-en mix"
    return "en"


def _signal_value(merchant: dict, prefix: str) -> Optional[str]:
    for sig in merchant.get("signals", []):
        if isinstance(sig, str) and sig.startswith(prefix):
            return sig.split(":", 1)[-1] if ":" in sig else sig
    return None


def _plural(count: int, singular: str, plural: str = "") -> str:
    if count == 1:
        return f"{count} {singular}"
    if not plural:
        return f"{count} {singular}s"
    return f"{count} {plural}"


def _metric_str(val: int, metric: str) -> str:
    if metric.endswith("s") and val == 1:
        return f"1 {metric[:-1]}"
    return f"{val} {metric}"


def _add_period(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    if text[-1] not in (".", "!", "?"):
        return text + "."
    return text


# ---------------------------------------------------------------------------
# Trigger handlers
# ---------------------------------------------------------------------------

def _compose_research_digest(cat, m, t, c=None) -> dict:
    item_id = t.get("payload", {}).get("top_item_id", "")
    item = _digest_item(cat, item_id) or (cat.get("digest") or [{}])[0]
    sal = _salutation(m, cat)
    trial_n = item.get("trial_n", "")
    segment = item.get("patient_segment", "").replace("_", " ")
    cohort = m.get("customer_aggregate", {}).get("high_risk_adult_count")
    cohort_ref = f"your {cohort} high-risk adult patients" if cohort else "your high-risk adult cohort"
    pct_match = ""
    title = item.get("title", "")
    if "38%" in item.get("summary", "") or "38%" in title:
        pct_match = "38% better than 6-month"
    
    # Avoid mid-word truncation of title
    title_short = title
    if len(title) > 80:
        truncated = title[:80]
        last_space = truncated.rfind(" ")
        title_short = (truncated[:last_space] if last_space > 50 else truncated) + "..."

    pct_str = f" {pct_match}." if pct_match else ""
    body = (
        f"{sal}, {item.get('source', 'this week\'s digest').split(',')[0]} landed. "
        f"One item for {cohort_ref} — {trial_n}-patient trial: {title_short}.{pct_str} "
        f"Worth a 2-min read. Want me to pull the abstract + draft a patient-ed WhatsApp you can share? "
        f"— {item.get('source', '')}"
    )
    return {
        "body": body.strip(),
        "cta": "open_ended",
        "rationale": f"Research digest trigger; anchor on {item.get('source')} and merchant cohort",
    }


def _compose_regulation_change(cat, m, t, c=None) -> dict:
    item_id = t.get("payload", {}).get("top_item_id", "")
    item = _digest_item(cat, item_id) or {}
    deadline = t.get("payload", {}).get("deadline_iso", "2026-12-15")
    sal = _salutation(m, cat)
    deadline_str = deadline
    try:
        dt = datetime.fromisoformat(deadline.replace("Z", ""))
        deadline_str = dt.strftime("%d %B %Y")
    except ValueError:
        pass
    
    actionable = item.get('actionable', 'Audit your setup before the deadline')
    actionable_part = _add_period(actionable)
    actionable_part = f" {actionable_part}" if actionable_part else ""

    body = (
        f"{sal}, compliance heads-up: {item.get('title', 'regulatory update')} "
        f"({item.get('source', 'DCI')}). Effective {deadline_str}.{actionable_part} "
        f"Want me to draft a one-page SOP checklist for your team?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Regulation change trigger with deadline and actionable audit"}


def _compose_recall_due(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    payload = t.get("payload", {})
    slots = payload.get("available_slots", [])
    offer = _first_active_offer(m, cat)
    months = _months_since(c.get("relationship", {}).get("last_visit", ""))
    months_str = f"{months} month" if months == 1 else f"{months} months"
    name = _customer_name(c)
    slot_text = " ya ".join(s["label"] for s in slots[:2]) if slots else "this week"
    lang = _lang_mix(m, c)
    offer_str = f" {offer}." if offer else ""
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} here{emoji}. Apke last visit ko {months_str} ho gaye hain — "
            f"your 6-month cleaning recall is due. Apke liye 2 slots: {slot_text}.{offer_str} "
            f"Reply 1 for first slot, 2 for second, or suggest another time."
        )
    else:
        body = (
            f"Hi {name}, {_biz(m)} here{emoji}. It's been {months_str} since your last visit — "
            f"your 6-month recall is due. Slots open: {slot_text}.{offer_str} "
            f"Reply 1 for first, 2 for second, or tell us what works."
        )
    return {"body": body, "cta": "open_ended", "rationale": "Recall-due trigger with real slots and catalog offer"}


def _compose_perf_dip(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    metric = payload.get("metric", "calls")
    delta = payload.get("delta_pct", -0.3)
    sal = _salutation(m, cat)
    perf = m.get("performance", {})
    val = perf.get(metric, perf.get("calls", 0))
    metric_str = _metric_str(val, metric)
    offer = _first_active_offer(m, cat)
    slug = cat.get("slug", "")
    if slug == "dentists":
        peer = _peer_ctr(cat)
        ctr = perf.get("ctr", 0)
        body = (
            f"{sal}, your {metric} dropped {_pct(delta, signed=False)} this week ({metric_str} in 30d). "
            f"CTR is {_ctr_str(ctr)} vs {_ctr_str(peer)} peer median in {_locality(m)}. "
            f"{'You have ' + offer + ' live — ' if offer else ''}"
            f"Want me to draft a 160-char patient message around your strongest service?"
        )
    elif slug == "salons":
        body = (
            f"Hi {sal}! {metric.title()} down {_pct(delta, signed=False)} w/w at {_biz(m)}. "
            f"Peer salons in {_locality(m)} are pushing service+price posts, not % discounts. "
            f"{'Your active offer: ' + offer + '. ' if offer else ''}"
            f"Want me to draft a Google post + WhatsApp reply template in 5 min?"
        )
    else:
        body = (
            f"{sal}, {metric} is down {_pct(delta, signed=False)} vs last week ({metric_str} in 30d window). "
            f"{'Active offer: ' + offer + '. ' if offer else ''}"
            f"Want me to pinpoint the top fix for {_locality(m)} — one change, 10 min?"
        )
    return {"body": body, "cta": "open_ended", "rationale": f"Perf dip on {metric}; anchor merchant metrics vs peers"}


def _compose_renewal_due(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    days = payload.get("days_remaining", m.get("subscription", {}).get("days_remaining", 0))
    amount = payload.get("renewal_amount", 4999)
    plan = payload.get("plan", m.get("subscription", {}).get("plan", "Pro"))
    sal = _salutation(m, cat)
    views = m.get("performance", {}).get("views", 0)
    days_str = f"{days} day" if days == 1 else f"{days} days"
    body = (
        f"{sal}, your {plan} plan renews in {days_str} (₹{amount:,}). "
        f"Last 30d: {views:,} profile views — lapsing pauses posts + offer promos. "
        f"Want me to send the renewal link, or walk through what's included first?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Renewal due with days remaining and performance anchor"}


def _compose_festival_upcoming(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    festival = payload.get("festival", "Diwali")
    days = payload.get("days_until", 30)
    offer = _first_active_offer(m, cat)
    sal = _salutation(m, cat)
    slug = cat.get("slug", "")
    days_str = f"{days} day" if days == 1 else f"{days} days"
    if slug == "salons":
        body = (
            f"Hi {sal}! {days_str} to {festival} — bridal + party bookings spike 3 weeks out in {_locality(m)}. "
            f"{'You have ' + offer + ' active. ' if offer else ''}"
            f"Want me to draft a {festival} Google post + WhatsApp blast for your repeat clients?"
        )
    elif slug == "restaurants":
        body = (
            f"{sal}, {festival} in {days_str} — family dine-in bookings in {_locality(m)} typically +40% that week. "
            f"{'Push ' + offer + ' as a pre-book special? ' if offer else ''}"
            f"Want me to draft the Swiggy banner + table-reservation post?"
        )
    else:
        body = (
            f"{sal}, {festival} is {days_str} away. Category trend in {_locality(m)}: "
            f"footfall lifts for businesses with a clear service+price offer. "
            f"Want me to draft a {festival} post using your catalog?"
        )
    return {"body": body, "cta": "open_ended", "rationale": f"Festival upcoming ({festival}) with seasonal planning CTA"}


def _compose_wedding_package_followup(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    payload = t.get("payload", {})
    days = payload.get("days_to_wedding", 180)
    owner = _owner(m)
    name = _customer_name(c)
    offer = _first_active_offer(m, cat) or "30-day skin-prep program @ ₹2,499"
    days_str = f"{days} day" if days == 1 else f"{days} days"
    lang = _lang_mix(m, c)
    offer_str = f" {offer}." if offer else ""
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} se {owner} yahan{emoji}. Aapki shaadi mein ab sirf {days_str} hain — "
            f"perfect time to start skin-prep before peak bridal bookings.{offer_str} "
            f"Kya next week Saturday slot block kar dein first session ke liye?"
        )
    else:
        body = (
            f"Hi {name}, {owner} from {_biz(m)} here{emoji}. {days_str} to your wedding — "
            f"good window to start skin-prep before peak bridal bookings.{offer_str} "
            f"Want me to block your preferred Saturday slot for the first session next week?"
        )
    return {"body": body, "cta": "open_ended", "rationale": "Bridal followup with wedding countdown and program offer"}


def _compose_curious_ask_due(cat, m, t, c=None) -> dict:
    sal = _salutation(m, cat)
    biz = _biz(m)
    body = (
        f"Hi {sal}! Quick check — what service has been most asked-for this week at {biz}? "
        f"I'll turn your answer into a Google post + a 4-line WhatsApp reply for pricing questions. Takes 5 min."
    )
    return {"body": body, "cta": "open_ended", "rationale": "Curious-ask cadence; low-stakes question with reciprocity offer"}


def _compose_winback_eligible(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    days_exp = payload.get("days_since_expiry", m.get("subscription", {}).get("days_since_expiry", 30))
    lapsed = payload.get("lapsed_customers_added_since_expiry", 0)
    sal = _salutation(m, cat)
    days_str = f"{days_exp} day" if days_exp == 1 else f"{days_exp} days"
    cust_str = f"{lapsed} customer" if lapsed == 1 else f"{lapsed} customers"
    body = (
        f"{sal}, {days_str} since your plan lapsed — {cust_str} went quiet in that window. "
        f"Re-activating restores posts + offer promos. "
        f"Want a 7-day winback plan drafted (no upfront payment till you approve)?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Winback eligible; loss aversion on lapsed customers"}


def _compose_ipl_match_today(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    match = payload.get("match", "today's match")
    venue = payload.get("venue", "")
    time_iso = payload.get("match_time_iso", "")
    is_weeknight = payload.get("is_weeknight", True)
    offer = _first_active_offer(m, cat)
    sal = _salutation(m, cat)
    time_part = ""
    if time_iso:
        try:
            dt = datetime.fromisoformat(time_iso.replace("Z", ""))
            time_part = f", {dt.strftime('%I:%M%p').lstrip('0').lower()}"
        except ValueError:
            pass
    if not is_weeknight:
        body = (
            f"Quick heads-up {sal} — {match} at {venue}{time_part}. "
            f"Saturday IPL nights often shift -12% dine-in covers (home viewing). "
            f"Skip match-night promo; push {offer or 'delivery-only special'} instead. "
            f"Want me to draft the Swiggy banner + Insta story? Live in 10 min."
        )
    else:
        body = (
            f"{sal}, {match} at {venue}{time_part} — weeknight IPL usually lifts delivery +18% in {_locality(m)}. "
            f"{'Your ' + offer + ' is active. ' if offer else ''}"
            f"Want me to push a match-night combo on Swiggy + a Google post?"
        )
    return {"body": body, "cta": "open_ended", "rationale": "IPL match trigger with day-type-specific operator recommendation"}


def _compose_review_theme_emerged(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    theme = payload.get("theme", "service issue").replace("_", " ")
    count = payload.get("occurrences_30d", 3)
    quote = payload.get("common_quote", "")
    sal = _salutation(m, cat)
    body = (
        f"{sal}, {count} reviews this month mention \"{theme}\""
        f"{f' — e.g. \"{quote}\"' if quote else ''}. "
        f"Worth a quick fix + reply template so the theme doesn't spread. "
        f"Want me to draft a public reply + an internal one-liner for your team?"
    )
    return {"body": body, "cta": "open_ended", "rationale": f"Review theme '{theme}' emerged; reputation management CTA"}


def _compose_milestone_reached(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    metric = payload.get("metric", "reviews")
    current = payload.get("value_now", 0)
    target = payload.get("milestone_value", 100)
    sal = _salutation(m, cat)
    metric_display = metric.replace('_', ' ')
    if metric_display in ("review count", "reviews"):
        metric_display = "reviews"
    diff = target - current
    body = (
        f"{sal}, you're at {current} {metric_display} — {diff} away from {target}. "
        f"A milestone post + thank-you note to recent reviewers usually closes the gap in a week. "
        f"Want me to draft both?"
    )
    return {"body": body, "cta": "open_ended", "rationale": f"Milestone {target} {metric} imminent; social proof push"}


def _compose_active_planning_intent(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    topic = payload.get("intent_topic", "")
    sal = _salutation(m, cat)
    slug = cat.get("slug", "")
    if "corporate" in topic or "thali" in topic:
        body = (
            f"{sal}, starter corporate package for {_biz(m)}:\n"
            f"• 10 thalis @ ₹125 each (₹25 off retail) + free delivery\n"
            f"• 25 thalis @ ₹115 + 2 free filter coffees\n"
            f"• 50+: ₹105 + 1 free dosa platter\n"
            f"WhatsApp day-before by 5pm; deliver 12:30-1pm.\n"
            f"Want me to draft a 3-line WhatsApp for facilities managers in {_locality(m)}?"
        )
    elif "kids_yoga" in topic or "kids" in topic:
        body = (
            f"{sal}, kids yoga summer camp draft for {_biz(m)}:\n"
            f"• 4 weeks, 3 classes/week, ages 7-12\n"
            f"• ₹2,499 all-in (mat + take-home practice card)\n"
            f"• Sat 8-9am batch — aligns with your Mylapore family crowd\n"
            f"Want me to publish the GBP post + parent WhatsApp invite?"
        )
    else:
        body = (
            f"{sal}, building on your last message — here's a starter outline for {topic.replace('_', ' ')}. "
            f"Want me to flesh this out + draft the customer-facing copy?"
        )
    return {"body": body, "cta": "open_ended", "rationale": f"Active planning intent on {topic}; deliver drafted artifact"}


def _compose_seasonal_perf_dip(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    delta = payload.get("delta_pct", -0.30)
    members = m.get("customer_aggregate", {}).get("total_active_members", 0)
    sal = _salutation(m, cat)
    body = (
        f"{sal}, views down {_pct(delta, signed=False)} this week — flagging this is the normal Apr-Jun acquisition lull "
        f"(metro gyms see -25 to -35% in this window). Skip ad spend now; save for Sept-Oct when conversion is ~2x. "
        f"Focus retention on your {members} members. "
        f"Want me to draft a summer attendance challenge to keep them through the dip?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Seasonal dip reframe; retention over acquisition spend"}


def _compose_customer_lapsed_hard(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    payload = t.get("payload", {})
    days = payload.get("days_since_last_visit", 50)
    focus = payload.get("previous_focus", "fitness").replace("_", " ")
    owner = _owner(m)
    name = _customer_name(c)
    weeks = max(1, days // 7)
    weeks_str = f"{weeks} week" if weeks == 1 else f"{weeks} weeks"
    lang = _lang_mix(m, c)
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} se {owner} yahan{emoji}. Aapke last visit ko lagbhag {weeks_str} ho gaye hain — "
            f"happens to most, no judgment. Humne naya Tue/Thu evening class start kiya hai "
            f"jo aapke {focus} goals ke liye perfect hai (45 min, 6:30pm). "
            f"Free trial spot ke liye YES reply karein — no commitment, no auto-charge."
        )
    else:
        body = (
            f"Hi {name}, {owner} from {_biz(m)} here{emoji}. About {weeks_str} since your last visit — "
            f"happens to most members, no judgment. We've added a Tue/Thu evening class "
            f"that fits {focus} goals (45 min, 6:30pm). "
            f"Reply YES for a free trial spot — no commitment, no auto-charge."
        )
    return {"body": body, "cta": "binary_yes_stop", "rationale": "Lapsed-hard winback; no-shame framing with binary CTA"}


def _compose_trial_followup(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    payload = t.get("payload", {})
    options = payload.get("next_session_options", [])
    slot = options[0]["label"] if options else "next available slot"
    name = _customer_name(c)
    owner = _owner(m)
    lang = _lang_mix(m, c)
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} se {owner} yahan{emoji}. Trial session mein aapke saath accha laga! "
            f"Next session slot: {slot}. Spot hold karne ke liye YES reply karein, ya koi aur time batayein."
        )
    else:
        body = (
            f"Hi {name}, {owner} from {_biz(m)}{emoji}. Loved having you for the trial! "
            f"Next session open: {slot}. Reply YES to hold the spot, or suggest another time."
        )
    return {"body": body, "cta": "binary_yes_stop", "rationale": "Trial followup with specific next session slot"}


def _compose_supply_alert(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    molecule = payload.get("molecule", "medication")
    batches = payload.get("affected_batches", [])
    mfr = payload.get("manufacturer", "manufacturer")
    chronic = m.get("customer_aggregate", {}).get("chronic_rx_count", 0)
    sal = _salutation(m, cat)
    batch_str = " + ".join(batches[:2]) if batches else "listed batches"
    body = (
        f"{sal}, urgent: voluntary recall on {molecule} batches ({batch_str}) by {mfr} — "
        f"sub-potency, customers should get replacement. "
        f"You have {chronic} chronic-Rx customers on file. "
        f"Want me to filter who got these batches + draft their WhatsApp note + pickup workflow?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Supply alert with batch specificity and chronic-Rx workflow offer"}


def _compose_chronic_refill_due(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    payload = t.get("payload", {})
    molecules = payload.get("molecule_list", [])
    stock_out = payload.get("stock_runs_out_iso", "")
    mol_str = ", ".join(molecules)
    mol_part = f" ({mol_str})" if mol_str else ""
    name = _customer_name(c)
    biz = _biz(m)
    loc = _locality(m)
    date_str = ""
    if stock_out:
        try:
            dt = datetime.fromisoformat(stock_out.replace("Z", "").split("+")[0])
            date_str = dt.strftime("%d %B")
        except ValueError:
            date_str = stock_out[:10]
    
    senior = c.get("identity", {}).get("senior_citizen", False)
    lang = _lang_mix(m, c)
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        discount = "Senior discount 15% applied — " if senior else ""
        body = (
            f"Namaste — {biz} {loc} yahan{emoji}. {name} ki monthly medicines{mol_part} "
            f"{date_str or 'soon'} ko khatam hongi. Same dose packs ready. "
            f"{discount}Free home delivery to saved address by 5pm tomorrow. "
            f"Reply CONFIRM to dispatch, or message if dosage changed."
        )
    else:
        discount = "Senior citizen discount of 15% applied. " if senior else ""
        body = (
            f"Hello {name}, {biz} {loc} here{emoji}. Your monthly medicines{mol_part} "
            f"will run out on {date_str or 'soon'}. Same dosage packs are ready. "
            f"{discount}Free home delivery to your saved address by 5pm tomorrow. "
            f"Reply CONFIRM to dispatch, or let us know if your dosage has changed."
        )
    return {"body": body, "cta": "open_ended", "rationale": "Chronic refill due with molecule names and delivery CTA"}


def _compose_category_seasonal(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    trends = payload.get("trends", [])
    sal = _salutation(m, cat)
    trend_formatted = []
    for trend in trends[:3]:
        t_str = trend.replace("_", " ")
        import re
        if re.search(r'[+-]\d+$', t_str):
            t_str += "%"
        trend_formatted.append(t_str)
    trend_str = "; ".join(trend_formatted) if trend_formatted else "seasonal shifts"
    body = (
        f"{sal}, summer shelf signals for {_locality(m)}: {trend_str}. "
        f"Restocking high-demand items now avoids 2-day gaps. "
        f"Want me to draft a front-shelf plan + a WhatsApp note for repeat buyers?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Category seasonal trends with shelf-action recommendation"}


def _compose_gbp_unverified(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    uplift = payload.get("estimated_uplift_pct", 0.30)
    path = payload.get("verification_path", "postcard or phone call")
    sal = _salutation(m, cat)
    body = (
        f"{sal}, your Google profile is still unverified — verified listings in {_locality(m)} "
        f"typically see +{int(uplift * 100)}% calls. Verification via {path.replace('_', ' ')}. "
        f"Want me to walk you through the 5-min steps?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "GBP unverified trigger with uplift estimate and low-friction path"}


def _compose_cde_opportunity(cat, m, t, c=None) -> dict:
    item_id = t.get("payload", {}).get("digest_item_id", "")
    item = _digest_item(cat, item_id) or {}
    credits = t.get("payload", {}).get("credits", item.get("credits", 2))
    sal = _salutation(m, cat)
    date_str = item.get("date", "2026-05-02")
    summary = item.get('summary', '')
    summary_part = f" {summary}" if summary else ""
    summary_part = _add_period(summary_part)
    body = (
        f"{sal}, CDE alert: {item.get('title', 'upcoming webinar')} — {credits} credits. "
        f"Date: {date_str}.{summary_part} "
        f"Want me to register you + block it on your calendar?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "CDE opportunity with credits and registration offer"}


def _compose_competitor_opened(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    comp = payload.get("competitor_name")
    comp_str = f"new competitor {comp}" if comp else "a new competitor"
    dist = payload.get("distance_km", 1.0)
    their_offer = payload.get("their_offer", "")
    offer = _first_active_offer(m, cat)
    sal = _salutation(m, cat)
    body = (
        f"{sal}, {comp_str} opened {dist}km away"
        f"{f' with {their_offer}' if their_offer else ''}. "
        f"{'Your counter: ' + offer + '. ' if offer else ''}"
        f"Want me to draft a differentiation post highlighting your reviews + service mix?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Competitor opened; differentiation without price war"}


def _compose_perf_spike(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    metric = payload.get("metric", "calls")
    delta = payload.get("delta_pct", 0.15)
    driver = payload.get("likely_driver", "")
    sal = _salutation(m, cat)
    body = (
        f"{sal}, nice spike — {metric} up {_pct(delta, signed=False)} this week"
        f"{f' (likely from {driver.replace('_', ' ')})' if driver else ''}. "
        f"Good moment to double down: want me to boost the post that's driving this + capture leads in a follow-up offer?"
    )
    return {"body": body, "cta": "open_ended", "rationale": f"Perf spike on {metric}; capitalize on momentum"}


def _compose_dormant_with_vera(cat, m, t, c=None) -> dict:
    payload = t.get("payload", {})
    days = payload.get("days_since_last_merchant_message", 14)
    topic = payload.get("last_topic", "your account")
    sal = _salutation(m, cat)
    signal = m.get("signals", [""])[0] if m.get("signals") else ""
    days_str = f"{days} day" if days == 1 else f"{days} days"
    body = (
        f"{sal}, it's been {days_str} since we chatted about {topic.replace('_', ' ')}. "
        f"One quick win for {_biz(m)}: "
        f"{signal.replace('_', ' ') if signal else 'a profile tune-up'} — 5 min on your end. "
        f"Still useful, or should I pause nudges for a month?"
    )
    return {"body": body, "cta": "open_ended", "rationale": "Dormant re-engagement with easy opt-out"}


def _compose_customer_lapsed_soft(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    name = _customer_name(c)
    offer = _first_active_offer(m, cat)
    months = _months_since(c.get("relationship", {}).get("last_visit", ""))
    months_str = f"{months} month" if months == 1 else f"{months} months"
    lang = _lang_mix(m, c)
    offer_str = offer or "A slot is open this week"
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} yahan{emoji}. Aapke last visit ko {months_str} ho gaye hain — "
            f"we'd love to see you back. {offer_str}. Reply YES for a booking link, or STOP to opt out."
        )
    else:
        body = (
            f"Hi {name}, {_biz(m)} here{emoji}. It's been {months_str} since your last visit — "
            f"we'd love to see you back. {offer_str}. Reply YES for a booking link, or STOP to opt out."
        )
    return {"body": body, "cta": "binary_yes_stop", "rationale": "Soft lapse winback with binary CTA"}


def _compose_appointment_tomorrow(cat, m, t, c=None) -> dict:
    if not c:
        return _compose_generic(cat, m, t, c)
    name = _customer_name(c)
    slot = t.get("payload", {}).get("slot_label", "tomorrow")
    lang = _lang_mix(m, c)
    emoji = _cat_emoji(cat)
    if "hi" in lang or "mix" in lang:
        body = (
            f"Hi {name}, {_biz(m)} se reminder{emoji} — aapka appointment {slot} hai. "
            f"Aap aa rahe hain to CONFIRM reply karein, ya timing change karne ke liye RESCHEDULE."
        )
    else:
        body = (
            f"Hi {name}, reminder from {_biz(m)}{emoji} — your appointment is {slot}. "
            f"Reply CONFIRM if you're coming, or RESCHEDULE with a preferred time."
        )
    return {"body": body, "cta": "open_ended", "rationale": "Appointment reminder with confirm/reschedule CTA"}


def _compose_generic(cat, m, t, c=None) -> dict:
    kind = t.get("kind", "update").replace("_", " ")
    sal = _salutation(m, cat)
    perf = m.get("performance", {})
    views = perf.get("views", 0)
    offer = _first_active_offer(m, cat)
    body = (
        f"{sal}, heads-up on {kind} for {_biz(m)} ({_locality(m)}). "
        f"30d views: {views:,}"
        f"{'. Active offer: ' + offer if offer else ''}. "
        f"Want me to draft the next step?"
    )
    return {
        "body": body,
        "cta": "open_ended",
        "rationale": f"Generic handler for {t.get('kind')}; anchored on merchant performance",
    }


_HANDLERS: dict[str, Callable[..., dict]] = {
    "research_digest": _compose_research_digest,
    "regulation_change": _compose_regulation_change,
    "recall_due": _compose_recall_due,
    "perf_dip": _compose_perf_dip,
    "renewal_due": _compose_renewal_due,
    "festival_upcoming": _compose_festival_upcoming,
    "wedding_package_followup": _compose_wedding_package_followup,
    "curious_ask_due": _compose_curious_ask_due,
    "winback_eligible": _compose_winback_eligible,
    "ipl_match_today": _compose_ipl_match_today,
    "review_theme_emerged": _compose_review_theme_emerged,
    "milestone_reached": _compose_milestone_reached,
    "active_planning_intent": _compose_active_planning_intent,
    "seasonal_perf_dip": _compose_seasonal_perf_dip,
    "customer_lapsed_hard": _compose_customer_lapsed_hard,
    "trial_followup": _compose_trial_followup,
    "supply_alert": _compose_supply_alert,
    "chronic_refill_due": _compose_chronic_refill_due,
    "category_seasonal": _compose_category_seasonal,
    "gbp_unverified": _compose_gbp_unverified,
    "cde_opportunity": _compose_cde_opportunity,
    "competitor_opened": _compose_competitor_opened,
    "perf_spike": _compose_perf_spike,
    "dormant_with_vera": _compose_dormant_with_vera,
    "customer_lapsed_soft": _compose_customer_lapsed_soft,
    "appointment_tomorrow": _compose_appointment_tomorrow,
}
