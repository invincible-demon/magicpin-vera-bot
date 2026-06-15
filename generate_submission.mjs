import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { compose } from "./composer.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DATASET = path.join(__dirname, "dataset");

function loadJson(p) {
  return JSON.parse(fs.readFileSync(p, "utf8"));
}

const categories = {};
for (const f of fs.readdirSync(path.join(DATASET, "categories"))) {
  if (f.endsWith(".json")) {
    const d = loadJson(path.join(DATASET, "categories", f));
    categories[d.slug] = d;
  }
}

const merchants = {};
for (const m of loadJson(path.join(DATASET, "merchants_seed.json")).merchants) {
  merchants[m.merchant_id] = m;
}

const customers = {};
for (const c of loadJson(path.join(DATASET, "customers_seed.json")).customers) {
  customers[c.customer_id] = c;
}

const triggers = {};
for (const t of loadJson(path.join(DATASET, "triggers_seed.json")).triggers) {
  triggers[t.id] = t;
}

const byKind = {};
for (const t of Object.values(triggers)) {
  (byKind[t.kind] ||= []).push(t);
}

const pairs = [];
let tid = 1;
for (const kind of Object.keys(byKind).sort()) {
  for (const t of byKind[kind].slice(0, 2)) {
    pairs.push({
      test_id: `T${String(tid++).padStart(2, "0")}`,
      trigger_id: t.id,
      merchant_id: t.merchant_id,
      customer_id: t.customer_id,
    });
    if (pairs.length >= 30) break;
  }
  if (pairs.length >= 30) break;
}

const lines = pairs.map((pair) => {
  const trg = triggers[pair.trigger_id];
  const merchant = merchants[pair.merchant_id];
  const category = categories[merchant.category_slug];
  const customer = pair.customer_id ? customers[pair.customer_id] : null;
  const result = compose(category, merchant, trg, customer);
  return JSON.stringify({
    test_id: pair.test_id,
    body: result.body,
    cta: result.cta,
    send_as: result.send_as,
    suppression_key: result.suppression_key,
    rationale: result.rationale,
  });
});

const out = path.join(__dirname, "submission.jsonl");
fs.writeFileSync(out, lines.join("\n") + "\n", "utf8");
console.log(`Wrote ${pairs.length} lines to ${out}`);
