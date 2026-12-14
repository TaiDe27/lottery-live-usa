#!/usr/bin/env node
// Creates the PayPal product, the 4 membership plans and the webhook, then writes their ids into
// backend/.secrets.env. Run through setup-paypal.sh (which asks for the credentials).
const fs = require("node:fs");
const path = require("node:path");

const SECRETS = path.join(__dirname, "..", ".secrets.env");
const { PAYPAL_CLIENT_ID: id, PAYPAL_CLIENT_SECRET: secret, PAYPAL_API_BASE: base, API_URL: apiUrl } = process.env;
const PLANS = [
  ["PAYPAL_PLAN_GOLD_MONTHLY", "Gold – monthly", "MONTH", "4.95"],
  ["PAYPAL_PLAN_GOLD_YEARLY", "Gold – yearly", "YEAR", "44.55"],
  ["PAYPAL_PLAN_PLATINUM_MONTHLY", "Platinum – monthly", "MONTH", "7.95"],
  ["PAYPAL_PLAN_PLATINUM_YEARLY", "Platinum – yearly", "YEAR", "71.55"],
];
const EVENTS = ["BILLING.SUBSCRIPTION.ACTIVATED", "BILLING.SUBSCRIPTION.UPDATED", "BILLING.SUBSCRIPTION.CANCELLED",
  "BILLING.SUBSCRIPTION.SUSPENDED", "BILLING.SUBSCRIPTION.EXPIRED", "BILLING.SUBSCRIPTION.PAYMENT.FAILED",
  "PAYMENT.SALE.COMPLETED", "PAYMENT.SALE.REFUNDED", "PAYMENT.SALE.REVERSED"];

async function call(token, method, p, body) {
  const res = await fetch(base + p, { method, headers: { authorization: `Bearer ${token}`, "content-type": "application/json" }, body: body && JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`${method} ${p} -> ${res.status} ${JSON.stringify(data)}`);
  return data;
}

(async () => {
  const auth = await fetch(`${base}/v1/oauth2/token`, {
    method: "POST",
    headers: { authorization: "Basic " + Buffer.from(`${id}:${secret}`).toString("base64"), "content-type": "application/x-www-form-urlencoded" },
    body: "grant_type=client_credentials",
  });
  if (!auth.ok) throw new Error(`PayPal login failed (${auth.status}). Check the client id / secret and sandbox vs live.`);
  const token = (await auth.json()).access_token;
  const product = await call(token, "POST", "/v1/catalogs/products", {
    name: "Lottery Live USA Membership", description: "Lottery number-organizing software tools (lottery wheels and filters)",
    type: "SERVICE", category: "SOFTWARE", home_url: "https://lotteryliveusa.com",
  });
  const values = { PAYPAL_CLIENT_ID: id, PAYPAL_CLIENT_SECRET: secret, PAYPAL_API_BASE: base };
  for (const [key, name, unit, price] of PLANS) {
    const plan = await call(token, "POST", "/v1/billing/plans", {
      product_id: product.id, name: `Lottery Live USA ${name}`, status: "ACTIVE",
      billing_cycles: [{ frequency: { interval_unit: unit, interval_count: 1 }, tenure_type: "REGULAR", sequence: 1, total_cycles: 0, pricing_scheme: { fixed_price: { value: price, currency_code: "USD" } } }],
      payment_preferences: { auto_bill_outstanding: true, payment_failure_threshold: 1 },
    });
    values[key] = plan.id;
    console.log(`${name}: ${plan.id}`);
  }
  const hooks = await call(token, "GET", "/v1/notifications/webhooks");
  const url = `${apiUrl}/paypal/webhook`;
  const existing = (hooks.webhooks || []).find((w) => w.url === url);
  const hook = existing || (await call(token, "POST", "/v1/notifications/webhooks", { url, event_types: EVENTS.map((name) => ({ name })) }));
  values.PAYPAL_WEBHOOK_ID = hook.id;
  console.log(`Webhook: ${hook.id} -> ${url}`);
  let text = fs.readFileSync(SECRETS, "utf8");
  for (const [k, v] of Object.entries(values)) {
    text = new RegExp(`^${k}=.*$`, "m").test(text) ? text.replace(new RegExp(`^${k}=.*$`, "m"), `${k}=${v}`) : text + `${k}=${v}\n`;
  }
  fs.writeFileSync(SECRETS, text, { mode: 0o600 });
  console.log("Saved to backend/.secrets.env");
})().catch((e) => { console.error(e.message); process.exit(1); });
