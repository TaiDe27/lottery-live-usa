/* Lottery Live USA — Google Ads conversion measurement, only for visitors who came from one of our ads.
   Loaded only when the build has an Ads tag ID (ADS_TAG_ID). Google's tag is fetched only if this visit, or one
   in the last 90 days, arrived with an ad click ID (gclid / gbraid / wbraid) and the browser does not send a
   Global Privacy Control signal. Ad personalization (remarketing) signals are off. */
(function () {
  const cfg = (window.LLU || {}).ads || {};
  if (!cfg.id || navigator.globalPrivacyControl) return;
  const KEY = "llu_ad_visit", DAYS = 90;
  const params = new URLSearchParams(location.search);
  const now = Date.now();
  let since = Number(localStorage.getItem(KEY) || 0);
  if (["gclid", "gbraid", "wbraid"].some((k) => params.has(k))) {
    since = now;
    localStorage.setItem(KEY, String(now));
  }
  if (!since || now - since > DAYS * 864e5) {
    localStorage.removeItem(KEY);
    return;
  }
  window.dataLayer = window.dataLayer || [];
  window.gtag = function () { window.dataLayer.push(arguments); };
  gtag("js", new Date());
  gtag("config", cfg.id, { allow_ad_personalization_signals: false });
  const s = document.createElement("script");
  s.async = true;
  s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(cfg.id);
  document.head.appendChild(s);

  const convert = (label, extra) => label && gtag("event", "conversion", Object.assign({ send_to: cfg.id + "/" + label, transport_type: "beacon" }, extra || {}));
  window.LLUAds = {
    // Membership bought (member.js, after PayPal approval and activation).
    purchase(tier, interval, subscriptionId) {
      const price = (((window.LLU || {}).prices || {})[tier] || {})[interval];
      convert(cfg.purchase, { value: price || 0, currency: "USD", transaction_id: subscriptionId || "" });
    },
  };
  // Taps through to the App Store.
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest('a[href^="https://apps.apple.com/"]');
    if (a) convert(cfg.app);
  });
})();
