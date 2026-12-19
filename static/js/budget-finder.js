/* Lottery Live USA — Budget Wheel Finder: set a budget, then see every wheel that fits it.
 * Option lists come from wheel-rules.js (shared with the wheel builder); line counts are baked into the page. */
(function () {
  "use strict";
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => [...(root || document).querySelectorAll(sel)];
  const cfg = window.LLU || {};
  const R = window.LLUWheelRules;
  const TIER_RANK = { free: 0, gold: 1, platinum: 2 };

  function init(root, data) {
    const select = $("[data-game]", root);
    const stateSel = $("[data-state]", root);
    const priceInput = $("[data-price]", root);
    const results = $("[data-results]", root);
    let budget = 20;
    let game = null;
    let userTier = "free";

    const effectiveGame = () => {
      const base = data.games.find((g) => g.id === select.value) || data.games[0];
      const g = { ...base };
      if (g.editablePrice) {
        const p = Number(priceInput.value);
        if (p > 0) g.price = p;
      } else {
        const sp = R.priceForState(g, stateSel.value);
        g.price = sp.price;
        g.priceIncludes = sp.includes;
      }
      return g;
    };

    const builderUrl = (opt) => {
      const page = game.kind === "keno" ? root.dataset.kenoUrl : root.dataset.lottoUrl;
      const q = new URLSearchParams({ game: game.id, type: opt.type, v: String(opt.v) });
      if (opt.type === "abbreviated") q.set("g", opt.g);
      if (game.editablePrice) q.set("price", String(game.price));
      return `${page}?${q}`;
    };

    const guaranteeText = (opt) => {
      if (opt.type === "full") {
        if (game.kind === "keno") return `Full wheel — every ${game.k}-spot combination`;
        return game.special
          ? `Full wheel — all ${game.k} main numbers if all ${game.k} drawn main numbers are in your pool (the jackpot also needs the ${game.specialName || "special ball"})`
          : `Full wheel — every combination; the jackpot line if all ${game.k} winning numbers are in your pool`;
      }
      return `Match ${opt.t} if ${opt.m}`;
    };

    const render = () => {
      game = effectiveGame();
      const sort = $("[data-sort]", root).value;
      const options = R.sortOptions(R.finderOptions(game, data.counts, budget), sort);
      $("[data-rules]", root).textContent = `${game.kind === "keno" ? `${game.k} spots from ${game.lo}–${game.hi}` : `Pick ${game.k} from ${game.lo}–${game.hi}`} · ${R.priceText(game)}`;
      const note = $("[data-price-note]", root);
      const notes = [];
      if (game.priceIncludes) notes.push(`Price includes the ${game.priceIncludes}${stateSel.value && game.statePrices && game.statePrices[stateSel.value] ? ` in ${stateSel.selectedOptions[0].textContent}` : ""}.`);
      if (game.priceRule === "lottomax") notes.push("Lotto Max is sold 4 lines for $6: costs round up to whole sets, and extra lines in the last set are quick picks.");
      if (game.note && game.id !== "lotto-max") notes.push(game.note);
      notes.push("Optional add-ons (such as Power Play) aren't included unless your state includes them in the ticket price.");
      note.hidden = false;
      note.textContent = notes.join(" ");
      $("[data-summary]", root).textContent = options.length
        ? `${options.length} wheel${options.length === 1 ? "" : "s"} fit a budget of ${R.money(budget)}.`
        : `No wheel fits a budget of ${R.money(budget)} for this game. Try a larger budget.`;
      results.innerHTML = options.map((o) => {
        const lock = o.lock && TIER_RANK[userTier] < TIER_RANK[o.lock];
        const badge = o.pinned ? `<em class="tier free">${o.pinLabel || "Recommended"}</em> ` : "";
        const cls = `<em class="tier ${o.lock || "free"}">${o.lock ? (lock ? "🔒 " : "") + (o.lock === "gold" ? "Gold" : "Platinum") : "Free"}</em>`;
        const strength = o.type === "full" ? "" : ` · ${o.strong ? "Strong" : "Weak"} guarantee`;
        const href = lock ? cfg.pricing : builderUrl(o);
        return `<div class="finder-row${o.pinned ? " pinned" : ""}" role="button" tabindex="0" aria-expanded="false">
          <span class="finder-main">${badge}<b>${o.v} numbers</b> · ${guaranteeText(o)}${strength}</span>
          <span class="finder-meta">${o.lines.toLocaleString("en-US")} ${game.kind === "keno" ? "ticket" : "line"}${o.lines === 1 ? "" : "s"} · total cost <b>${R.money(o.cost)}</b> · minimum prize: ${o.floor} ${cls}</span>
          ${o.pinNote ? `<span class="finder-meta">${o.pinNote}</span>` : ""}
          ${lock ? `<span class="finder-meta">Needs ${o.lock === "gold" ? "Gold" : "Platinum"}</span>` : ""}
          <span class="finder-more">How does this wheel work? <i aria-hidden="true">▾</i></span>
          <div class="finder-explain" hidden>
            ${R.explainOption(game, o).map((t) => `<p>${t}</p>`).join("")}
            <a class="btn${lock ? " btn-light" : ""}" href="${href}">${lock ? `See ${o.lock === "gold" ? "Gold" : "Platinum"} plans` : "Open this wheel"} →</a>
          </div>
        </div>`;
      }).join("");
    };

    const setGame = () => {
      const g = data.games.find((x) => x.id === select.value) || data.games[0];
      const states = g.states || [];
      $("[data-state-box]", root).hidden = g.editablePrice || states.length < 2;
      stateSel.innerHTML = '<option value="">Any state (standard price)</option>' + states.map(([c, n]) => `<option value="${c}">${n}</option>`).join("");
      $("[data-price-box]", root).hidden = !g.editablePrice;
      priceInput.value = (g.price || 1).toFixed(2);
      render();
    };

    // Tapping a row opens its plain-English explanation (the link to the wheel or plans is inside it).
    const toggle = (row) => {
      const box = $(".finder-explain", row);
      box.hidden = !box.hidden;
      row.classList.toggle("open", !box.hidden);
      row.setAttribute("aria-expanded", String(!box.hidden));
    };
    results.addEventListener("click", (e) => {
      const row = e.target.closest(".finder-row");
      if (row && !e.target.closest("a")) toggle(row);
    });
    results.addEventListener("keydown", (e) => {
      if ((e.key === "Enter" || e.key === " ") && e.target.classList.contains("finder-row")) { e.preventDefault(); toggle(e.target); }
    });

    $$("[data-budget]", root).forEach((b) => b.addEventListener("click", () => {
      $$("[data-budget]", root).forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      $("[data-custom-budget]", root).value = "";
      budget = Number(b.dataset.budget);
      render();
    }));
    $("[data-custom-budget]", root).addEventListener("input", (e) => {
      const v = Number(e.target.value);
      if (!(v > 0)) return;
      $$("[data-budget]", root).forEach((x) => x.classList.remove("on"));
      budget = v;
      render();
    });
    select.addEventListener("change", setGame);
    stateSel.addEventListener("change", render);
    priceInput.addEventListener("input", render);
    $("[data-sort]", root).addEventListener("change", render);

    const start = new URLSearchParams(location.search).get("game");
    if (start && data.games.some((g) => g.id === start)) select.value = start;
    setGame();
    if (window.LLUMember) window.LLUMember.me().then((u) => { if (u && u.tier) { userTier = u.tier; render(); } });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("budget-finder-app");
    const data = document.getElementById("finder-data");
    if (root && data) init(root, JSON.parse(data.textContent));
  });
})();
