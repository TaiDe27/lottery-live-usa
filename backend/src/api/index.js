"use strict";
// Lottery Live USA API: email (magic link) login, membership status, PayPal subscriptions and the
// wheel generator. Runs behind an HTTP API (see backend/template.yaml).

const crypto = require("node:crypto");
const { DynamoDBClient } = require("@aws-sdk/client-dynamodb");
const { DynamoDBDocumentClient, GetCommand, PutCommand, UpdateCommand, DeleteCommand } = require("@aws-sdk/lib-dynamodb");
const { SESv2Client, SendEmailCommand } = require("@aws-sdk/client-sesv2");
const wheel = require("./wheel");

const ddb = DynamoDBDocumentClient.from(new DynamoDBClient({}), { marshallOptions: { removeUndefinedValues: true } });
const ses = new SESv2Client({});
const env = process.env;
const SESSION_DAYS = 30;
const LOGIN_TOKEN_MINUTES = 20;

// Plan id -> { tier, interval } (configured per environment; sandbox and live plan ids differ).
const PLANS = Object.fromEntries(
  [
    [env.PAYPAL_PLAN_GOLD_MONTHLY, { tier: "gold", interval: "month" }],
    [env.PAYPAL_PLAN_GOLD_YEARLY, { tier: "gold", interval: "year" }],
    [env.PAYPAL_PLAN_PLATINUM_MONTHLY, { tier: "platinum", interval: "month" }],
    [env.PAYPAL_PLAN_PLATINUM_YEARLY, { tier: "platinum", interval: "year" }],
  ].filter(([id]) => id)
);

class HttpError extends Error {
  constructor(status, code, message, extra) {
    super(message);
    Object.assign(this, { status, code, extra });
  }
}

const json = (status, body) => ({ statusCode: status, headers: { "content-type": "application/json", "cache-control": "no-store" }, body: JSON.stringify(body) });
const b64url = (buf) => Buffer.from(buf).toString("base64url");
const sha256 = (s) => crypto.createHash("sha256").update(s).digest("hex");
const normEmail = (e) => String(e || "").trim().toLowerCase();
const validEmail = (e) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e) && e.length <= 254;

// MARK: - Sessions (HMAC-signed, revocable via the user's sessionVersion)

function signSession(email, version) {
  const payload = b64url(JSON.stringify({ e: email, v: version, x: Date.now() + SESSION_DAYS * 864e5 }));
  const sig = b64url(crypto.createHmac("sha256", env.SESSION_SECRET).update(payload).digest());
  return `${payload}.${sig}`;
}

function readSession(header) {
  const token = String(header || "").replace(/^Bearer\s+/i, "");
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  const expected = b64url(crypto.createHmac("sha256", env.SESSION_SECRET).update(payload).digest());
  if (sig.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected))) return null;
  try {
    const data = JSON.parse(Buffer.from(payload, "base64url").toString());
    return data.x > Date.now() ? data : null;
  } catch {
    return null;
  }
}

async function getUser(email) {
  const res = await ddb.send(new GetCommand({ TableName: env.USERS_TABLE, Key: { email } }));
  return res.Item || null;
}

async function currentUser(event, required = true) {
  const session = readSession(event.headers?.authorization);
  const user = session && (await getUser(session.e));
  if (!user || (user.sessionVersion || 0) !== session.v) {
    if (required) throw new HttpError(401, "login_required", "Please log in.");
    return null;
  }
  return user;
}

// Paid tier while the subscription is active, or until the end of the period already paid for.
function effectiveTier(user) {
  if (!user || !user.planTier) return "free";
  if (user.subStatus === "ACTIVE") return user.planTier;
  if (user.paidThrough && Date.parse(user.paidThrough) > Date.now()) return user.planTier;
  return "free";
}

const publicUser = (user) => ({
  email: user.email,
  tier: effectiveTier(user),
  plan: user.planTier ? { tier: user.planTier, interval: user.planInterval, status: user.subStatus, paidThrough: user.paidThrough || null, renews: user.subStatus === "ACTIVE" } : null,
});

// MARK: - Login by email link

async function requestLogin(body) {
  const email = normEmail(body.email);
  if (!validEmail(email)) throw new HttpError(400, "bad_email", "Enter a valid email address.");
  const now = Math.floor(Date.now() / 1000);
  try {
    await ddb.send(new PutCommand({
      TableName: env.TOKENS_TABLE,
      Item: { tokenHash: `rate#${email}`, expiresAt: now + 60 },
      ConditionExpression: "attribute_not_exists(tokenHash) OR expiresAt < :now",
      ExpressionAttributeValues: { ":now": now },
    }));
  } catch (e) {
    if (e.name === "ConditionalCheckFailedException") throw new HttpError(429, "slow_down", "We just sent you a link. Please wait a minute before asking for another.");
    throw e;
  }
  const token = b64url(crypto.randomBytes(32));
  await ddb.send(new PutCommand({ TableName: env.TOKENS_TABLE, Item: { tokenHash: sha256(token), email, expiresAt: now + LOGIN_TOKEN_MINUTES * 60 } }));
  const link = `${env.SITE_URL}/account/?token=${encodeURIComponent(token)}`;
  await ses.send(new SendEmailCommand({
    FromEmailAddress: env.MAIL_FROM,
    Destination: { ToAddresses: [email] },
    Content: {
      Simple: {
        Subject: { Data: "Your Lottery Live USA login link" },
        Body: {
          Text: { Data: `Click to log in to Lottery Live USA:\n\n${link}\n\nThis link works once and expires in ${LOGIN_TOKEN_MINUTES} minutes. If you didn't ask for it, ignore this email.` },
          Html: { Data: `<p>Click the button to log in to Lottery Live USA.</p><p><a href="${link}" style="display:inline-block;background:#b91c1c;color:#fff;padding:12px 22px;border-radius:10px;text-decoration:none;font-weight:700">Log in</a></p><p style="color:#666;font-size:13px">This link works once and expires in ${LOGIN_TOKEN_MINUTES} minutes. If you didn't ask for it, ignore this email.</p>` },
        },
      },
    },
  }));
  return { ok: true };
}

async function verifyLogin(body) {
  const token = String(body.token || "");
  if (!token) throw new HttpError(400, "bad_token", "Missing login token.");
  const deleted = await ddb.send(new DeleteCommand({ TableName: env.TOKENS_TABLE, Key: { tokenHash: sha256(token) }, ReturnValues: "ALL_OLD" }));
  const item = deleted.Attributes;
  if (!item || !item.email || item.expiresAt < Math.floor(Date.now() / 1000)) throw new HttpError(400, "bad_token", "This login link is invalid or has expired. Request a new one.");
  const res = await ddb.send(new UpdateCommand({
    TableName: env.USERS_TABLE,
    Key: { email: item.email },
    UpdateExpression: "SET createdAt = if_not_exists(createdAt, :now), sessionVersion = if_not_exists(sessionVersion, :zero), lastLoginAt = :now",
    ExpressionAttributeValues: { ":now": new Date().toISOString(), ":zero": 0 },
    ReturnValues: "ALL_NEW",
  }));
  const user = res.Attributes;
  return { session: signSession(user.email, user.sessionVersion || 0), user: publicUser(user) };
}

async function logoutEverywhere(user) {
  await ddb.send(new UpdateCommand({ TableName: env.USERS_TABLE, Key: { email: user.email }, UpdateExpression: "ADD sessionVersion :one", ExpressionAttributeValues: { ":one": 1 } }));
  return { ok: true };
}

// MARK: - PayPal

let paypalToken = null;
async function paypal(method, path, body) {
  if (!paypalToken || paypalToken.expires < Date.now()) {
    const res = await fetch(`${env.PAYPAL_API_BASE}/v1/oauth2/token`, {
      method: "POST",
      headers: { authorization: "Basic " + Buffer.from(`${env.PAYPAL_CLIENT_ID}:${env.PAYPAL_CLIENT_SECRET}`).toString("base64"), "content-type": "application/x-www-form-urlencoded" },
      body: "grant_type=client_credentials",
    });
    if (!res.ok) throw new Error(`PayPal auth failed: ${res.status}`);
    const data = await res.json();
    paypalToken = { value: data.access_token, expires: Date.now() + (data.expires_in - 60) * 1000 };
  }
  const res = await fetch(`${env.PAYPAL_API_BASE}${path}`, {
    method,
    headers: { authorization: `Bearer ${paypalToken.value}`, "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) throw Object.assign(new Error(`PayPal ${method} ${path} failed: ${res.status}`), { paypal: data, status: res.status });
  return data;
}

// Copies a PayPal subscription onto the user record. paidThrough never moves backwards and is kept
// when PayPal drops next_billing_time after a cancellation, so cancelled members keep access until
// the end of the period they paid for.
async function syncSubscription(email, sub) {
  const plan = PLANS[sub.plan_id];
  if (!plan) throw new HttpError(400, "unknown_plan", "This subscription is not for a Lottery Live USA plan.");
  const next = sub.billing_info?.next_billing_time || null;
  const user = await getUser(email);
  const keep = user?.subId === sub.id && user.paidThrough && (!next || Date.parse(user.paidThrough) > Date.parse(next)) ? user.paidThrough : null;
  const res = await ddb.send(new UpdateCommand({
    TableName: env.USERS_TABLE,
    Key: { email },
    UpdateExpression: "SET subId = :id, planId = :plan, planTier = :tier, planInterval = :interval, subStatus = :status, paidThrough = :paid, syncedAt = :now, createdAt = if_not_exists(createdAt, :now), sessionVersion = if_not_exists(sessionVersion, :zero)",
    ExpressionAttributeValues: {
      ":id": sub.id, ":plan": sub.plan_id, ":tier": plan.tier, ":interval": plan.interval, ":status": sub.status,
      ":paid": keep || next || user?.paidThrough || null, ":now": new Date().toISOString(), ":zero": 0,
    },
    ReturnValues: "ALL_NEW",
  }));
  return res.Attributes;
}

async function activateSubscription(user, body) {
  const id = String(body.subscriptionId || "");
  if (!/^I-[A-Z0-9]+$/.test(id)) throw new HttpError(400, "bad_subscription", "Invalid subscription id.");
  const sub = await paypal("GET", `/v1/billing/subscriptions/${id}`);
  if (normEmail(sub.custom_id) !== user.email) throw new HttpError(403, "not_yours", "This subscription belongs to a different account.");
  if (!["ACTIVE", "APPROVED"].includes(sub.status)) throw new HttpError(400, "not_active", `Subscription status is ${sub.status}.`);
  const previous = user.subId && user.subId !== id ? user.subId : null;
  const updated = await syncSubscription(user.email, sub);
  if (previous) {
    // Switching plans: stop billing the old subscription so the member isn't charged twice.
    await paypal("POST", `/v1/billing/subscriptions/${previous}/cancel`, { reason: "Switched to a different Lottery Live USA plan" }).catch((e) => console.error("cancel previous failed", previous, e.paypal || e));
  }
  return { user: publicUser(updated) };
}

async function cancelSubscription(user) {
  if (!user.subId || user.subStatus !== "ACTIVE") throw new HttpError(400, "no_subscription", "There is no active subscription to cancel.");
  await paypal("POST", `/v1/billing/subscriptions/${user.subId}/cancel`, { reason: "Cancelled by the member on lotteryliveusa.com" });
  const sub = await paypal("GET", `/v1/billing/subscriptions/${user.subId}`);
  return { user: publicUser(await syncSubscription(user.email, sub)) };
}

async function refreshIfStale(user) {
  if (!user.subId) return user;
  const stale = !user.syncedAt || Date.now() - Date.parse(user.syncedAt) > 6 * 3600e3 || (user.paidThrough && Date.parse(user.paidThrough) < Date.now());
  if (!stale || !env.PAYPAL_CLIENT_SECRET) return user;
  try {
    return await syncSubscription(user.email, await paypal("GET", `/v1/billing/subscriptions/${user.subId}`));
  } catch (e) {
    console.error("refresh failed", user.email, e.paypal || e.message);
    return user;
  }
}

async function paypalWebhook(event) {
  const h = Object.fromEntries(Object.entries(event.headers || {}).map(([k, v]) => [k.toLowerCase(), v]));
  const raw = event.isBase64Encoded ? Buffer.from(event.body || "", "base64").toString() : event.body || "";
  const body = JSON.parse(raw || "{}");
  const check = await paypal("POST", "/v1/notifications/verify-webhook-signature", {
    auth_algo: h["paypal-auth-algo"], cert_url: h["paypal-cert-url"], transmission_id: h["paypal-transmission-id"],
    transmission_sig: h["paypal-transmission-sig"], transmission_time: h["paypal-transmission-time"],
    webhook_id: env.PAYPAL_WEBHOOK_ID, webhook_event: body,
  });
  if (check.verification_status !== "SUCCESS") throw new HttpError(400, "bad_signature", "Webhook signature verification failed.");
  const type = body.event_type || "";
  const subId = type.startsWith("BILLING.SUBSCRIPTION.") ? body.resource?.id : type.startsWith("PAYMENT.SALE.") ? body.resource?.billing_agreement_id : null;
  if (!subId) return { ok: true, ignored: type };
  const sub = await paypal("GET", `/v1/billing/subscriptions/${subId}`);
  const email = normEmail(sub.custom_id);
  if (!validEmail(email) || !PLANS[sub.plan_id]) return { ok: true, ignored: "unknown subscription" };
  const user = await getUser(email);
  if (user?.subId && user.subId !== subId && type !== "BILLING.SUBSCRIPTION.ACTIVATED") return { ok: true, ignored: "superseded subscription" };
  await syncSubscription(email, sub);
  return { ok: true };
}

// MARK: - Router

const routes = {
  "GET /config": async () => ({
    paypalClientId: env.PAYPAL_CLIENT_ID || null,
    paypalEnv: (env.PAYPAL_API_BASE || "").includes("sandbox") ? "sandbox" : "live",
    plans: {
      gold: { month: env.PAYPAL_PLAN_GOLD_MONTHLY || null, year: env.PAYPAL_PLAN_GOLD_YEARLY || null },
      platinum: { month: env.PAYPAL_PLAN_PLATINUM_MONTHLY || null, year: env.PAYPAL_PLAN_PLATINUM_YEARLY || null },
    },
  }),
  "POST /auth/request": (e, body) => requestLogin(body),
  "POST /auth/verify": (e, body) => verifyLogin(body),
  "POST /auth/logout-all": async (e) => logoutEverywhere(await currentUser(e)),
  "GET /me": async (e) => ({ user: publicUser(await refreshIfStale(await currentUser(e))) }),
  "POST /paypal/activate": async (e, body) => activateSubscription(await currentUser(e), body),
  "POST /paypal/cancel": async (e) => cancelSubscription(await currentUser(e)),
  "POST /paypal/webhook": (e) => paypalWebhook(e),
  "GET /wheel/options": async (e) => {
    const k = Number(e.queryStringParameters?.k);
    const v = Number(e.queryStringParameters?.v);
    const table = (require("./wheels-data.json")[String(k)] || {})[String(v)] || {};
    return { guarantees: Object.fromEntries(Object.entries(table).map(([g, lines]) => [g, lines.length])) };
  },
  "POST /wheel": async (e, body) => {
    const user = await currentUser(e, false);
    return wheel.generate(body, user ? effectiveTier(await refreshIfStale(user)) : "free");
  },
};

exports.handler = async (event) => {
  const key = `${event.requestContext?.http?.method} ${event.rawPath || event.requestContext?.http?.path}`;
  const route = routes[key];
  if (!route) return json(404, { error: "not_found" });
  try {
    let body = {};
    if (event.body && key !== "POST /paypal/webhook") {
      const raw = event.isBase64Encoded ? Buffer.from(event.body, "base64").toString() : event.body;
      if (raw.length > 200000) throw new HttpError(413, "too_large", "Request too large.");
      body = JSON.parse(raw);
    }
    return json(200, await route(event, body));
  } catch (e) {
    if (e instanceof HttpError || e instanceof wheel.WheelError) return json(e.status, { error: e.code, message: e.message, ...(e.extra || {}) });
    if (e instanceof SyntaxError) return json(400, { error: "bad_json", message: "Invalid JSON." });
    console.error(key, e.paypal || e);
    return json(500, { error: "server_error", message: "Something went wrong. Please try again." });
  }
};

exports._test = { signSession, readSession, effectiveTier, publicUser };
