/* Lottery Live USA — membership: session storage, API calls, account / pricing pages. */
(function () {
  "use strict";
  const cfg = window.LLU || {};
  const KEY = "llu_session";
  const TIER_NAMES = { free: "Free", gold: "Gold", platinum: "Platinum" };

  const session = {
    get: () => localStorage.getItem(KEY),
    set: (v) => localStorage.setItem(KEY, v),
    clear: () => localStorage.removeItem(KEY),
  };

  async function api(path, { method = "GET", body } = {}) {
    const headers = { "content-type": "application/json" };
    const token = session.get();
    if (token) headers.authorization = "Bearer " + token;
    let res;
    try {
      res = await fetch(cfg.api + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
    } catch {
      throw Object.assign(new Error("Network error. Check your connection and try again."), { code: "network" });
    }
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && token) session.clear();
    if (!res.ok) throw Object.assign(new Error(data.message || "Request failed."), { status: res.status, code: data.error, data });
    return data;
  }

  let mePromise = null;
  const me = (fresh) => {
    if (!session.get()) return Promise.resolve(null);
    if (!mePromise || fresh) mePromise = api("/me").then((d) => d.user).catch(() => null);
    return mePromise;
  };

  const $ = (sel, root) => (root || document).querySelector(sel);
  const fmtDate = (iso) => (iso ? new Date(iso).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" }) : "");

  function updateNav(user) {
    document.querySelectorAll("[data-account-link]").forEach((a) => {
      a.textContent = user ? `Account${user.tier !== "free" ? " · " + TIER_NAMES[user.tier] : ""}` : "Log in";
    });
  }

  // MARK: - Account page

  async function initAccount(root) {
    const params = new URLSearchParams(location.search);
    const msg = $("[data-msg]", root);
    const show = (name) => root.querySelectorAll("[data-view]").forEach((v) => (v.hidden = v.dataset.view !== name));
    const say = (text, kind) => { msg.textContent = text || ""; msg.className = "form-msg " + (kind || ""); };
    if (params.get("next")) localStorage.setItem("llu_next", params.get("next"));

    const token = params.get("token");
    if (token) {
      show("loading");
      history.replaceState(null, "", location.pathname);
      try {
        const res = await api("/auth/verify", { method: "POST", body: { token } });
        session.set(res.session);
        mePromise = Promise.resolve(res.user);
        const next = localStorage.getItem("llu_next");
        localStorage.removeItem("llu_next");
        if (next && next.startsWith("/") && !next.startsWith("//")) { location.href = next; return; }
      } catch (e) {
        show("login");
        say(e.message, "error");
        return;
      }
    }

    const user = await me();
    updateNav(user);
    if (!user) {
      show("login");
      const form = $("[data-login-form]", root);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = form.email.value.trim();
        const btn = $("button", form);
        btn.disabled = true;
        say("Sending…");
        try {
          await api("/auth/request", { method: "POST", body: { email } });
          say(`Check ${email} for a login link. It expires in 20 minutes.`, "ok");
        } catch (err) {
          say(err.message, "error");
        } finally {
          btn.disabled = false;
        }
      });
      return;
    }

    show("member");
    $("[data-email]", root).textContent = user.email;
    $("[data-tier]", root).textContent = TIER_NAMES[user.tier];
    const plan = user.plan;
    const planBox = $("[data-plan]", root);
    if (plan && user.tier !== "free") {
      planBox.textContent = plan.renews
        ? `${TIER_NAMES[plan.tier]} · billed ${plan.interval === "year" ? "yearly" : "monthly"} · renews ${fmtDate(plan.paidThrough)}`
        : `${TIER_NAMES[plan.tier]} · cancelled · access until ${fmtDate(plan.paidThrough)}`;
    } else {
      planBox.textContent = "No active subscription.";
    }
    const cancel = $("[data-cancel]", root);
    cancel.hidden = !(plan && plan.renews);
    cancel.addEventListener("click", async () => {
      if (!confirm("Cancel your subscription? You keep access until the end of the period you've paid for.")) return;
      cancel.disabled = true;
      try {
        const res = await api("/paypal/cancel", { method: "POST" });
        mePromise = Promise.resolve(res.user);
        location.reload();
      } catch (e) {
        say(e.message, "error");
        cancel.disabled = false;
      }
    });
    $("[data-logout]", root).addEventListener("click", () => { session.clear(); location.reload(); });
    $("[data-logout-all]", root).addEventListener("click", async () => {
      await api("/auth/logout-all", { method: "POST" }).catch(() => {});
      session.clear();
      location.reload();
    });
  }

  // MARK: - Pricing page

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error("Could not load PayPal. Disable blockers and try again."));
      document.head.append(s);
    });
  }

  async function initPricing(root) {
    const msg = $("[data-msg]", root);
    const say = (text, kind) => { msg.textContent = text || ""; msg.className = "form-msg " + (kind || ""); };
    let interval = "month";
    root.querySelectorAll("[data-interval]").forEach((btn) =>
      btn.addEventListener("click", () => {
        interval = btn.dataset.interval;
        root.querySelectorAll("[data-interval]").forEach((b) => b.classList.toggle("on", b === btn));
        root.querySelectorAll("[data-price]").forEach((p) => (p.hidden = p.dataset.price !== interval));
        render();
      })
    );
    const [user, config] = await Promise.all([me(), api("/config").catch(() => null)]);
    updateNav(user);
    let paypalReady = null;

    async function render() {
      for (const slot of root.querySelectorAll("[data-buy]")) {
        const tier = slot.dataset.buy;
        slot.innerHTML = "";
        if (!user) {
          slot.innerHTML = `<a class="btn" href="${cfg.account}?next=${encodeURIComponent(location.pathname)}">Log in to subscribe</a>`;
          continue;
        }
        if (user.tier === tier) {
          slot.innerHTML = `<div class="current-plan">Your current plan</div>`;
          continue;
        }
        const planId = config && config.plans && config.plans[tier] && config.plans[tier][interval];
        const planInterval = interval;
        if (!config || !config.paypalClientId || !planId) {
          slot.innerHTML = `<div class="current-plan muted">Subscriptions open soon</div>`;
          continue;
        }
        try {
          paypalReady ||= loadScript(`https://www.paypal.com/sdk/js?client-id=${encodeURIComponent(config.paypalClientId)}&vault=true&intent=subscription&disable-funding=credit`);
          await paypalReady;
        } catch (e) {
          say(e.message, "error");
          return;
        }
        window.paypal.Buttons({
          style: { layout: "vertical", label: "subscribe", height: 40 },
          createSubscription: (data, actions) => actions.subscription.create({ plan_id: planId, custom_id: user.email }),
          onApprove: async (data) => {
            say("Activating your membership…");
            try {
              await api("/paypal/activate", { method: "POST", body: { subscriptionId: data.subscriptionID } });
              say("You're all set! Your membership is active.", "ok");
              if (window.LLUAds) window.LLUAds.purchase(tier, planInterval, data.subscriptionID);
              setTimeout(() => (location.href = cfg.account), 1200);
            } catch (e) {
              say(`Payment received but activation failed: ${e.message} Contact support with subscription ID ${data.subscriptionID}.`, "error");
            }
          },
          onError: () => say("PayPal couldn't complete the payment. Please try again.", "error"),
        }).render(slot);
      }
    }
    render();
  }

  window.LLUMember = { api, me, session, TIER_NAMES };

  document.addEventListener("DOMContentLoaded", async () => {
    const account = document.getElementById("account-app");
    const pricing = document.getElementById("pricing-app");
    if (account) return initAccount(account);
    if (pricing) return initPricing(pricing);
    updateNav(await me());
  });
})();
