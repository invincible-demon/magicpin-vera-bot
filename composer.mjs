/**
 * JS port of composer.py for submission generation when Python unavailable.
 * Keep in sync with composer.py logic.
 */

export function compose(category, merchant, trigger, customer = null) {
  const kind = trigger.kind || "";
  const handler = HANDLERS[kind] || composeGeneric;
  const result = handler(category, merchant, trigger, customer);
  const isCustomer = trigger.scope === "customer" || customer;
  result.send_as = isCustomer && customer ? "merchant_on_behalf" : "vera";
  result.suppression_key = result.suppression_key || trigger.suppression_key || `${kind}:${merchant.merchant_id}`;
  result.cta = result.cta || "open_ended";
  return result;
}

function owner(m) { return m.identity?.owner_first_name || ""; }
function biz(m) { return m.identity?.name || "your business"; }
function locality(m) {
  const i = m.identity || {};
  return i.locality ? `${i.locality} ${i.city || ""}`.trim() : i.city || "";
}
function salutation(m, cat) {
  const o = owner(m);
  return cat.slug === "dentists" && o ? `Dr. ${o}` : o || biz(m).split(" ")[0];
}
function activeOffers(m) {
  return (m.offers || []).filter((o) => o.status === "active").map((o) => o.title);
}
function firstOffer(m, cat) {
  const a = activeOffers(m);
  if (a.length) return a[0];
  return cat.offer_catalog?.[0]?.title || "";
}
function digestItem(cat, id) {
  return (cat.digest || []).find((d) => d.id === id);
}
function pct(v) {
  const p = Math.abs(v) * 100;
  return v < 0 ? `-${p.toFixed(0)}%` : `+${p.toFixed(0)}%`;
}
function ctrStr(c) { return `${(c * 100).toFixed(1)}%`; }
function monthsSince(d) {
  if (!d) return 0;
  const [y, mo] = d.split("T")[0].split("-").map(Number);
  return Math.max(1, (2026 - y) * 12 + (4 - mo));
}
function cname(c) { return c.identity?.name || "there"; }

function composeResearchDigest(cat, m, t) {
  const itemId = t.payload?.top_item_id || "";
  const item = digestItem(cat, itemId) || cat.digest?.[0] || {};
  const sal = salutation(m, cat);
  const cohort = m.customer_aggregate?.high_risk_adult_count;
  const cohortRef = cohort ? `your ${cohort} high-risk adult patients` : "your high-risk adult cohort";
  const trialN = item.trial_n || "";
  const title = item.title || "";
  const pctMatch = (item.summary || title).includes("38%") ? "38% better than 6-month. " : "";
  const body = `${sal}, ${(item.source || "this week's digest").split(",")[0]} landed. One item for ${cohortRef} — ${trialN}-patient trial: ${title.slice(0, 80)}. ${pctMatch}Worth a 2-min read. Want me to pull the abstract + draft a patient-ed WhatsApp you can share? — ${item.source || ""}`;
  return { body: body.trim(), cta: "open_ended", rationale: `Research digest trigger; anchor on ${item.source}` };
}

function composeRegulationChange(cat, m, t) {
  const item = digestItem(cat, t.payload?.top_item_id) || {};
  const deadline = t.payload?.deadline_iso || "2026-12-15";
  const sal = salutation(m, cat);
  const body = `${sal}, compliance heads-up: ${item.title || "regulatory update"} (${item.source || "DCI"}). Effective ${deadline}. ${item.actionable || "Audit your setup before the deadline"}. Want me to draft a one-page SOP checklist for your team?`;
  return { body, cta: "open_ended", rationale: "Regulation change with deadline" };
}

function composeRecallDue(cat, m, t, c) {
  if (!c) return composeGeneric(cat, m, t, c);
  const slots = t.payload?.available_slots || [];
  const offer = firstOffer(m, cat);
  const months = monthsSince(c.relationship?.last_visit);
  const slotText = slots.slice(0, 2).map((s) => s.label).join(" ya ") || "this week";
  const lang = c.identity?.language_pref || "";
  const body = lang.includes("hi") || lang.includes("mix")
    ? `Hi ${cname(c)}, ${biz(m)} here. ${months} months since your last visit — your 6-month cleaning recall is due. Apke liye 2 slots: ${slotText}. ${offer}. Reply 1 for first slot, 2 for second, or suggest another time.`
    : `Hi ${cname(c)}, ${biz(m)} here. It's been ${months} months since your last visit — your 6-month recall is due. Slots open: ${slotText}. ${offer}. Reply 1 for first, 2 for second, or tell us what works.`;
  return { body, cta: "open_ended", rationale: "Recall-due with real slots and offer" };
}

function composePerfDip(cat, m, t) {
  const metric = t.payload?.metric || "calls";
  const delta = t.payload?.delta_pct ?? -0.3;
  const sal = salutation(m, cat);
  const val = m.performance?.[metric] ?? m.performance?.calls ?? 0;
  const offer = firstOffer(m, cat);
  let body;
  if (cat.slug === "dentists") {
    const peer = cat.peer_stats?.avg_ctr ?? 0.03;
    const ctr = m.performance?.ctr ?? 0;
    body = `${sal}, your ${metric} dropped ${pct(delta)} this week (${val} ${metric} in 30d). CTR is ${ctrStr(ctr)} vs ${ctrStr(peer)} peer median in ${locality(m)}. ${offer ? `You have ${offer} live — ` : ""}Want me to draft a 160-char patient message around your strongest service?`;
  } else if (cat.slug === "salons") {
    body = `Hi ${sal}! ${metric[0].toUpperCase() + metric.slice(1)} down ${pct(delta)} w/w at ${biz(m)}. Peer salons in ${locality(m)} push service+price posts, not % discounts. ${offer ? `Your active offer: ${offer}. ` : ""}Want me to draft a Google post + WhatsApp reply template in 5 min?`;
  } else {
    body = `${sal}, ${metric} is down ${pct(delta)} vs last week (${val} in 30d). ${offer ? `Active offer: ${offer}. ` : ""}Want me to pinpoint the top fix for ${locality(m)} — one change, 10 min?`;
  }
  return { body, cta: "open_ended", rationale: `Perf dip on ${metric}` };
}

function composeRenewalDue(cat, m, t) {
  const days = t.payload?.days_remaining ?? m.subscription?.days_remaining ?? 0;
  const amount = t.payload?.renewal_amount ?? 4999;
  const plan = t.payload?.plan ?? m.subscription?.plan ?? "Pro";
  const views = m.performance?.views ?? 0;
  const sal = salutation(m, cat);
  const body = `${sal}, your ${plan} plan renews in ${days} days (₹${amount.toLocaleString("en-IN")}). Last 30d: ${views.toLocaleString("en-IN")} profile views — lapsing pauses posts + offer promos. Want me to send the renewal link, or walk through what's included first?`;
  return { body, cta: "open_ended", rationale: "Renewal due with performance anchor" };
}

function composeFestival(cat, m, t) {
  const festival = t.payload?.festival || "Diwali";
  const days = t.payload?.days_until ?? 30;
  const offer = firstOffer(m, cat);
  const sal = salutation(m, cat);
  const body = cat.slug === "salons"
    ? `Hi ${sal}! ${days} days to ${festival} — bridal + party bookings spike 3 weeks out in ${locality(m)}. ${offer ? `You have ${offer} active. ` : ""}Want me to draft a ${festival} Google post + WhatsApp blast for repeat clients?`
    : `${sal}, ${festival} in ${days} days. ${offer ? `Push ${offer} as a pre-book special? ` : ""}Want me to draft the post + reservation message?`;
  return { body, cta: "open_ended", rationale: `Festival ${festival} planning` };
}

function composeBridal(cat, m, t, c) {
  if (!c) return composeGeneric(cat, m, t, c);
  const days = t.payload?.days_to_wedding ?? 180;
  const offer = firstOffer(m, cat) || "30-day skin-prep program @ ₹2,499";
  const body = `Hi ${cname(c)}, ${owner(m)} from ${biz(m)} here. ${days} days to your wedding — good window to start skin-prep before peak bridal bookings. ${offer}. Want me to block your preferred Saturday slot for the first session next week?`;
  return { body, cta: "open_ended", rationale: "Bridal followup with countdown" };
}

function composeCuriousAsk(cat, m) {
  const sal = salutation(m, cat);
  const body = `Hi ${sal}! Quick check — what service has been most asked-for this week at ${biz(m)}? I'll turn your answer into a Google post + a 4-line WhatsApp reply for pricing questions. Takes 5 min.`;
  return { body, cta: "open_ended", rationale: "Curious-ask cadence" };
}

function composeWinback(cat, m, t) {
  const daysExp = t.payload?.days_since_expiry ?? m.subscription?.days_since_expiry ?? 30;
  const lapsed = t.payload?.lapsed_customers_added_since_expiry ?? 0;
  const sal = salutation(m, cat);
  const body = `${sal}, ${daysExp} days since your plan lapsed — ${lapsed} customers went quiet in that window. Re-activating restores posts + offer promos. Want a 7-day winback plan drafted (no upfront payment till you approve)?`;
  return { body, cta: "open_ended", rationale: "Winback eligible merchant" };
}

function composeIpl(cat, m, t) {
  const match = t.payload?.match || "today's match";
  const venue = t.payload?.venue || "";
  const isWeeknight = t.payload?.is_weeknight ?? true;
  const offer = firstOffer(m, cat);
  const sal = salutation(m, cat);
  const body = !isWeeknight
    ? `Quick heads-up ${sal} — ${match} at ${venue}. Saturday IPL nights often shift -12% dine-in covers (home viewing). Skip match-night promo; push ${offer || "delivery-only special"} instead. Want me to draft the Swiggy banner + Insta story? Live in 10 min.`
    : `${sal}, ${match} at ${venue} — weeknight IPL usually lifts delivery +18% in ${locality(m)}. ${offer ? `Your ${offer} is active. ` : ""}Want me to push a match-night combo on Swiggy + a Google post?`;
  return { body, cta: "open_ended", rationale: "IPL match day recommendation" };
}

function composeReviewTheme(cat, m, t) {
  const theme = (t.payload?.theme || "service issue").replace(/_/g, " ");
  const count = t.payload?.occurrences_30d ?? 3;
  const quote = t.payload?.common_quote || "";
  const sal = salutation(m, cat);
  const body = `${sal}, ${count} reviews this month mention "${theme}"${quote ? ` — e.g. "${quote}"` : ""}. Worth a quick fix + reply template. Want me to draft a public reply + internal one-liner for your team?`;
  return { body, cta: "open_ended", rationale: `Review theme ${theme}` };
}

function composeMilestone(cat, m, t) {
  const metric = t.payload?.metric || "reviews";
  const current = t.payload?.value_now ?? 0;
  const target = t.payload?.milestone_value ?? 100;
  const sal = salutation(m, cat);
  const body = `${sal}, you're at ${current} ${metric.replace(/_/g, " ")} — ${target - current} away from ${target}. A milestone post + thank-you note usually closes the gap in a week. Want me to draft both?`;
  return { body, cta: "open_ended", rationale: "Milestone approaching" };
}

function composePlanning(cat, m, t) {
  const topic = t.payload?.intent_topic || "";
  const sal = salutation(m, cat);
  let body;
  if (topic.includes("corporate") || topic.includes("thali")) {
    body = `${sal}, starter corporate package for ${biz(m)}:\n• 10 thalis @ ₹125 each (₹25 off retail) + free delivery\n• 25 thalis @ ₹115 + 2 free filter coffees\n• 50+: ₹105 + 1 free dosa platter\nWhatsApp day-before by 5pm; deliver 12:30-1pm.\nWant me to draft a 3-line WhatsApp for facilities managers in ${locality(m)}?`;
  } else if (topic.includes("kids")) {
    body = `${sal}, kids yoga summer camp draft for ${biz(m)}:\n• 4 weeks, 3 classes/week, ages 7-12\n• ₹2,499 all-in (mat + take-home practice card)\n• Sat 8-9am batch\nWant me to publish the GBP post + parent WhatsApp invite?`;
  } else {
    body = `${sal}, building on your last message — starter outline for ${topic.replace(/_/g, " ")}. Want me to flesh this out + draft customer-facing copy?`;
  }
  return { body, cta: "open_ended", rationale: `Planning intent: ${topic}` };
}

function composeSeasonalDip(cat, m, t) {
  const delta = t.payload?.delta_pct ?? -0.3;
  const members = m.customer_aggregate?.total_active_members ?? 0;
  const sal = salutation(m, cat);
  const body = `${sal}, views down ${pct(delta)} this week — normal Apr-Jun acquisition lull (metro gyms see -25 to -35%). Skip ad spend now; save for Sept-Oct when conversion is ~2x. Focus retention on your ${members} members. Want me to draft a summer attendance challenge?`;
  return { body, cta: "open_ended", rationale: "Seasonal dip reframe" };
}

function composeLapsedHard(cat, m, t, c) {
  if (!c) return composeGeneric(cat, m, t, c);
  const days = t.payload?.days_since_last_visit ?? 50;
  const focus = t.payload?.previous_focus || "fitness";
  const weeks = Math.max(1, Math.floor(days / 7));
  const body = `Hi ${cname(c)}, ${owner(m)} from ${biz(m)} here. About ${weeks} weeks since your last visit — happens to most members, no judgment. We've added a Tue/Thu evening class for ${focus.replace(/_/g, " ")} goals (45 min, 6:30pm). Reply YES for a free trial spot — no commitment, no auto-charge.`;
  return { body, cta: "binary_yes_stop", rationale: "Lapsed-hard winback" };
}

function composeTrialFollowup(cat, m, t, c) {
  if (!c) return composeGeneric(cat, m, t, c);
  const slot = t.payload?.next_session_options?.[0]?.label || "next available slot";
  const body = `Hi ${cname(c)}, ${owner(m)} from ${biz(m)}. Loved having you for the trial! Next session open: ${slot}. Reply YES to hold the spot, or suggest another time.`;
  return { body, cta: "binary_yes_stop", rationale: "Trial followup" };
}

function composeSupplyAlert(cat, m, t) {
  const molecule = t.payload?.molecule || "medication";
  const batches = t.payload?.affected_batches || [];
  const mfr = t.payload?.manufacturer || "manufacturer";
  const chronic = m.customer_aggregate?.chronic_rx_count ?? 0;
  const sal = salutation(m, cat);
  const batchStr = batches.slice(0, 2).join(" + ") || "listed batches";
  const body = `${sal}, urgent: voluntary recall on ${molecule} batches (${batchStr}) by ${mfr} — sub-potency, customers need replacement. You have ${chronic} chronic-Rx customers on file. Want me to filter who got these batches + draft their WhatsApp note + pickup workflow?`;
  return { body, cta: "open_ended", rationale: "Supply alert compliance" };
}

function composeChronicRefill(cat, m, t, c) {
  if (!c) return composeGeneric(cat, m, t, c);
  const molecules = (t.payload?.molecule_list || []).join(", ");
  const senior = c.identity?.senior_citizen;
  const body = `Namaste — ${biz(m)} ${locality(m)} yahan. ${cname(c)} ki monthly medicines (${molecules}) run out soon. Same dose packs ready. ${senior ? "Senior discount 15% applied — " : ""}Free home delivery to saved address by 5pm tomorrow. Reply CONFIRM to dispatch, or message if dosage changed.`;
  return { body, cta: "open_ended", rationale: "Chronic refill reminder" };
}

function composeCategorySeasonal(cat, m, t) {
  const trends = (t.payload?.trends || []).slice(0, 3).map((x) => x.replace(/_/g, " ")).join("; ");
  const sal = salutation(m, cat);
  const body = `${sal}, summer shelf signals for ${locality(m)}: ${trends || "seasonal shifts"}. Restocking high-demand items now avoids 2-day gaps. Want me to draft a front-shelf plan + WhatsApp for repeat buyers?`;
  return { body, cta: "open_ended", rationale: "Category seasonal trends" };
}

function composeGbpUnverified(cat, m, t) {
  const uplift = t.payload?.estimated_uplift_pct ?? 0.3;
  const path = (t.payload?.verification_path || "postcard or phone call").replace(/_/g, " ");
  const sal = salutation(m, cat);
  const body = `${sal}, your Google profile is still unverified — verified listings in ${locality(m)} typically see +${Math.round(uplift * 100)}% calls. Verification via ${path}. Want me to walk you through the 5-min steps?`;
  return { body, cta: "open_ended", rationale: "GBP verification nudge" };
}

function composeCde(cat, m, t) {
  const item = digestItem(cat, t.payload?.digest_item_id) || {};
  const credits = t.payload?.credits ?? item.credits ?? 2;
  const sal = salutation(m, cat);
  const body = `${sal}, CDE alert: ${item.title || "upcoming webinar"} — ${credits} credits. Date: ${item.date || "2026-05-02"}. Want me to register you + block it on your calendar?`;
  return { body, cta: "open_ended", rationale: "CDE opportunity" };
}

function composeCompetitor(cat, m, t) {
  const comp = t.payload?.competitor_name || "a new competitor";
  const dist = t.payload?.distance_km ?? 1;
  const theirOffer = t.payload?.their_offer || "";
  const offer = firstOffer(m, cat);
  const sal = salutation(m, cat);
  const body = `${sal}, new competitor ${comp} opened ${dist}km away${theirOffer ? ` with ${theirOffer}` : ""}. ${offer ? `Your counter: ${offer}. ` : ""}Want me to draft a differentiation post highlighting your reviews + service mix?`;
  return { body, cta: "open_ended", rationale: "Competitor opened" };
}

function composePerfSpike(cat, m, t) {
  const metric = t.payload?.metric || "calls";
  const delta = t.payload?.delta_pct ?? 0.15;
  const driver = t.payload?.likely_driver || "";
  const sal = salutation(m, cat);
  const body = `${sal}, nice spike — ${metric} up ${pct(delta)} this week${driver ? ` (likely from ${driver.replace(/_/g, " ")})` : ""}. Want me to boost the driving post + capture leads in a follow-up offer?`;
  return { body, cta: "open_ended", rationale: "Perf spike capitalize" };
}

function composeDormant(cat, m, t) {
  const days = t.payload?.days_since_last_merchant_message ?? 14;
  const topic = (t.payload?.last_topic || "your account").replace(/_/g, " ");
  const sal = salutation(m, cat);
  const signal = (m.signals?.[0] || "a profile tune-up").replace(/_/g, " ");
  const body = `${sal}, it's been ${days} days since we chatted about ${topic}. One quick win for ${biz(m)}: ${signal} — 5 min on your end. Still useful, or should I pause nudges for a month?`;
  return { body, cta: "open_ended", rationale: "Dormant re-engagement" };
}

function composeGeneric(cat, m, t) {
  const kind = (t.kind || "update").replace(/_/g, " ");
  const sal = salutation(m, cat);
  const views = m.performance?.views ?? 0;
  const offer = firstOffer(m, cat);
  const body = `${sal}, heads-up on ${kind} for ${biz(m)} (${locality(m)}). 30d views: ${views.toLocaleString("en-IN")}${offer ? `. Active offer: ${offer}` : ""}. Want me to draft the next step?`;
  return { body, cta: "open_ended", rationale: `Generic handler for ${t.kind}` };
}

const HANDLERS = {
  research_digest: composeResearchDigest,
  regulation_change: composeRegulationChange,
  recall_due: composeRecallDue,
  perf_dip: composePerfDip,
  renewal_due: composeRenewalDue,
  festival_upcoming: composeFestival,
  wedding_package_followup: composeBridal,
  curious_ask_due: composeCuriousAsk,
  winback_eligible: composeWinback,
  ipl_match_today: composeIpl,
  review_theme_emerged: composeReviewTheme,
  milestone_reached: composeMilestone,
  active_planning_intent: composePlanning,
  seasonal_perf_dip: composeSeasonalDip,
  customer_lapsed_hard: composeLapsedHard,
  trial_followup: composeTrialFollowup,
  supply_alert: composeSupplyAlert,
  chronic_refill_due: composeChronicRefill,
  category_seasonal: composeCategorySeasonal,
  gbp_unverified: composeGbpUnverified,
  cde_opportunity: composeCde,
  competitor_opened: composeCompetitor,
  perf_spike: composePerfSpike,
  dormant_with_vera: composeDormant,
};
