/* Lottery Live USA — lotto / Keno wheel and Pick 2-5 positional wheel generators (computed by the API). */
(function () {
  "use strict";
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => [...(root || document).querySelectorAll(sel)];
  const cfg = window.LLU || {};
  const num = (v) => (v === "" || v == null ? undefined : Number(v));
  const odds = (p) => (p <= 0 ? "—" : p >= 0.01 ? (p * 100).toFixed(p >= 0.1 ? 1 : 2) + "%" : "1 in " + Math.round(1 / p).toLocaleString("en-US"));

  function grid(container, lo, hi, onChange) {
    container.innerHTML = "";
    for (let n = lo; n <= hi; n++) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "pool-n";
      b.textContent = n;
      b.dataset.n = n;
      b.addEventListener("click", () => { b.classList.toggle("on"); onChange && onChange(b); });
      container.append(b);
    }
  }
  const selected = (container) => $$(".pool-n.on", container).map((b) => Number(b.dataset.n));
  // Guarantee classes, cost and minimum prize are shared with the Budget Wheel Finder (wheel-rules.js).
  const { money, costOf, priceText, isStrong, floorFor } = window.LLUWheelRules;

  // Number of distinct orders of a digit line: what a box bet on it covers.
  const boxWays = (digits) => {
    const fact = (x) => (x <= 1 ? 1 : x * fact(x - 1));
    const counts = {};
    digits.forEach((d) => (counts[d] = (counts[d] || 0) + 1));
    return Object.values(counts).reduce((a, c) => a / fact(c), fact(digits.length));
  };

  function upgradeMessage(err) {
    const tier = err.data && err.data.required === "platinum" ? "Platinum" : "Gold";
    return `${err.message} <a href="${cfg.pricing}">See ${tier} plans</a>${window.LLUMember && !window.LLUMember.session.get() ? ` or <a href="${cfg.account}?next=${encodeURIComponent(location.pathname)}">log in</a>` : ""}.`;
  }

  function renderResult(out, res, game, specialFirst) {
    out.innerHTML = "";
    const summary = document.createElement("div");
    summary.className = "wheel-summary";
    summary.innerHTML = `
      <div><b>${res.count.toLocaleString("en-US")}</b><span>lines${res.truncated ? " (list truncated)" : ""}</span></div>
      ${game.price ? `<div><b>${money(costOf(game, res.count))}</b><span>cost at ${priceText(game)}</span></div>` : ""}
      <div><b>${odds(res.probability)}</b><span>${res.probabilityText}</span></div>`;
    out.append(summary);
    const g = document.createElement("p");
    g.className = "wheel-guarantee";
    g.textContent = res.guarantee + ".";
    out.append(g);
    [res.jackpotOdds, ...(res.notes || [])].filter(Boolean).forEach((t) => {
      const p = document.createElement("p");
      p.className = "fine";
      p.textContent = t;
      out.append(p);
    });
    const actions = document.createElement("div");
    actions.className = "wheel-actions";
    const text = res.lines.map((l) => l.m.join(game.digits ? "" : "-") + (l.s.length ? " + " + l.s.join(",") : "")).join("\n");
    const copy = document.createElement("button");
    copy.type = "button"; copy.className = "btn btn-light"; copy.textContent = "Copy all lines";
    copy.onclick = () => navigator.clipboard.writeText(text).then(() => (copy.textContent = "Copied"));
    const csv = document.createElement("a");
    csv.className = "btn btn-light"; csv.textContent = "Download CSV";
    csv.download = `${game.id}-wheel.csv`;
    csv.href = "data:text/csv;charset=utf-8," + encodeURIComponent(res.lines.map((l) => [...l.m, ...l.s].join(",")).join("\n"));
    actions.append(copy, csv);
    out.append(actions);
    const list = document.createElement("ol");
    list.className = "wheel-lines";
    res.lines.slice(0, 2000).forEach((l) => {
      const li = document.createElement("li");
      const balls = document.createElement("div");
      balls.className = "balls sm";
      const sp = l.s.map((n) => Object.assign(document.createElement("span"), { className: "ball special red", textContent: n }));
      if (specialFirst) sp.forEach((b) => balls.append(b));
      l.m.forEach((n) => balls.append(Object.assign(document.createElement("span"), { className: "ball", textContent: n })));
      if (!specialFirst) sp.forEach((b) => balls.append(b));
      li.append(balls);
      if (game.digits) {
        const ways = boxWays(l.m);
        li.append(Object.assign(document.createElement("span"), { className: "box-ways", textContent: `Box: ${ways} way${ways === 1 ? "" : "s"}` }));
      }
      list.append(li);
    });
    out.append(list);
    if (res.lines.length > 2000) out.append(Object.assign(document.createElement("p"), { className: "fine", textContent: "Showing the first 2,000 lines. Copy or download to get all of them." }));
  }

  async function generate(root, body, game, specialFirst, button) {
    const out = $("[data-out]", root);
    const err = $("[data-err]", root);
    const btn = button || $("[data-generate]", root);
    const label = btn.textContent;
    err.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Generating…";
    try {
      const res = await window.LLUMember.api("/wheel", { method: "POST", body });
      renderResult(out, res, game, specialFirst);
      root.dispatchEvent(new CustomEvent("wheel:result", { detail: { ...res, request: body } }));
      out.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      err.innerHTML = e.status === 402 ? upgradeMessage(e) : e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = label;
    }
  }

  // MARK: - Lotto wheels

  // Hot / cold / last-seen marks, balance and stats cards (number-stats.js), when the page has them.
  const statsEls = (root) => ({
    bar: $("[data-heat-bar]", root), note: $("[data-heat-note]", root), legend: $("[data-heat-legend]", root),
    balance: $("[data-balance]", root), cards: $("[data-stats-cards]", root), body: $("[data-stats-body]", root),
    source: $("[data-stats-source]", root), windowSel: $("[data-window]", root),
    bias: $("[data-bias]", root), biasBox: $("[data-bias-box]", root), smart: $("[data-smart]", root), smartBox: $("[data-smart-box]", root),
    test: $("[data-test]", root), testBox: $("[data-test-box]", root),
  });
  // Stats locks follow the signed-in member's tier.
  const withTier = (stats) => { if (stats && window.LLUMember) window.LLUMember.me().then((u) => u && u.tier && stats.setTier(u.tier)).catch(() => {}); };

  function initLotto(root, games, sources) {
    const select = $("[data-game]", root);
    const poolGrid = $("[data-pool]", root);
    const keyGrid = $("[data-keys]", root);
    const specialGrid = $("[data-specials]", root);
    const guaranteeBox = $("[data-guarantees]", root);
    const count = $("[data-pool-count]", root);
    let game = null;
    // Pre-fill from the Budget Wheel Finder: ?game=&type=full|abbreviated&v=&g=&price=
    const params = new URLSearchParams(location.search);
    let wantedGuarantee = params.get("g");

    const type = () => $("input[name=type]:checked", root).value;
    const refreshKeys = () => {
      const pool = selected(poolGrid);
      const keys = new Set(selected(keyGrid));
      keyGrid.innerHTML = "";
      pool.forEach((n) => {
        const b = Object.assign(document.createElement("button"), { type: "button", className: "pool-n" + (keys.has(n) ? " on" : ""), textContent: n });
        b.dataset.n = n;
        b.onclick = () => b.classList.toggle("on");
        keyGrid.append(b);
      });
    };
    const option = (g, n, recommended) => {
      const [t, m] = g.split("-").map(Number);
      const unit = game.kind === "keno" ? "tickets" : "lines";
      return `<label class="g-opt"><input type="radio" name="guarantee" value="${g}">
        <b>Match ${t} if ${m}</b>${recommended ? ' <em class="tier free">Recommended</em>' : ""}
        <span>${n.toLocaleString("en-US")} ${unit} · total cost ${game.price ? money(costOf(game, n)) : "—"} · minimum prize: ${floorFor(game, t)}</span></label>`;
    };
    const refreshGuarantees = async () => {
      const v = selected(poolGrid).length;
      if (v <= game.k) {
        guaranteeBox.innerHTML = `<p class="fine">Pick at least ${game.k + 1} numbers above to see the promises for that many numbers.</p>`;
        return;
      }
      if (!window.LLUWheelRules.poolAllowed(game, v)) {
        guaranteeBox.innerHTML = `<p class="fine">Abbreviated wheels go up to ${window.LLUWheelRules.POOL_PLATINUM_MAX} numbers, or all ${game.hi - game.lo + 1}. Choose a different number of numbers.</p>`;
        return;
      }
      guaranteeBox.innerHTML = "<p class='fine'>Loading…</p>";
      try {
        const res = await window.LLUMember.api(`/wheel/options?k=${game.k}&v=${v}`);
        const opts = Object.entries(res.guarantees).sort(([, x], [, y]) => x - y);
        const strong = opts.filter(([g]) => isStrong(game.k, g));
        const weak = opts.filter(([g]) => !isStrong(game.k, g));
        if (!opts.length) {
          guaranteeBox.innerHTML = `<p class="fine">No abbreviated wheel for ${v} numbers. Choose a different number of numbers.</p>`;
          return;
        }
        guaranteeBox.innerHTML =
          (strong.length ? `<div class="g-list">${strong.map(([g, n]) => option(g, n, floorFor(game, Number(g.split("-")[0])) !== "$0")).join("")}</div>` : "") +
          (weak.length ? `<details class="g-more"${strong.length ? "" : " open"}><summary>More guarantees (${weak.length})</summary>
            <p class="fine">Lower guaranteed matches. The minimum prize can be $0 — check the total cost before you play.</p>
            <div class="g-list">${weak.map(([g, n]) => option(g, n, false)).join("")}</div></details>` : "");
        const wanted = wantedGuarantee && $(`input[name=guarantee][value="${wantedGuarantee}"]`, guaranteeBox);
        const first = wanted || $("input[name=guarantee]", guaranteeBox);
        if (first) {
          first.checked = true;
          const more = first.closest("details");
          if (more && wanted) more.open = true;
        }
      } catch {
        guaranteeBox.innerHTML = "<p class='fine'>Couldn't load guarantees.</p>";
      }
    };
    let stats = null;
    // From the Budget Wheel Finder (?v=): "Pick your N numbers", and no more than N.
    const poolLimit = Math.round(num(params.get("v"))) || 0;
    const limitNote = $("[data-pool-limit]", root);
    // How many numbers are still to be selected (nothing once enough are picked); shown in the grid legend.
    const needText = () => {
      if (!game) return "";
      const left = Math.max(0, (poolLimit || game.k + 1) - selected(poolGrid).length);
      return left ? `(${left} more number${left === 1 ? "" : "s"} need${left === 1 ? "s" : ""} to be selected)` : "";
    };
    const onPool = (tapped) => {
      if (poolLimit && selected(poolGrid).length > poolLimit) {
        if (tapped && tapped.classList) tapped.classList.remove("on");
        else selected(poolGrid).slice(poolLimit).forEach((n) => $(`.pool-n[data-n="${n}"]`, poolGrid).classList.remove("on"));
        limitNote.hidden = false;
        limitNote.textContent = `The wheel you chose in the Budget Wheel Finder uses ${poolLimit} numbers. Tap a selected number to remove it first.`;
      } else if (limitNote && tapped) limitNote.hidden = true;
      if (stats) stats.update();
      const v = selected(poolGrid).length;
      // "x / y selected": y is the Finder's pool size, or the fewest numbers a wheel needs.
      const need = poolLimit || game.k + 1;
      count.textContent = `${v} / ${need} selected`;
      $$("[data-pool-need]", root).forEach((el) => (el.textContent = needText()));
      const short = $("[data-pool-short]", root);
      short.hidden = v >= need;
      short.textContent = v >= need ? "" : `Pick ${need - v} more number${need - v === 1 ? "" : "s"}${poolLimit ? "" : " to build a wheel"}.`;
      if (type() === "key") refreshKeys();
      if (type() === "abbreviated") refreshGuarantees();
    };
    const setRules = () => {
      $("[data-rules]", root).textContent = `${game.kind === "keno" ? `${game.k} spots from ${game.lo}–${game.hi}, 20 numbers drawn` : `Pick ${game.k} from ${game.lo}–${game.hi}`}${game.special ? ` + ${game.specialName || "special ball"} ${game.special[0]}–${game.special[1]}` : ""} · ${priceText(game)}`;
    };
    const setGame = (id) => {
      const base = games.find((g) => g.id === id) || games[0];
      game = { ...base };
      grid(poolGrid, game.lo, game.hi, onPool);
      const tag = $("[data-game-tag]", root);
      tag.hidden = !game.tag;
      tag.textContent = game.tag || "";
      const note = $("[data-game-note]", root);
      note.hidden = !game.note;
      note.textContent = game.note || "";
      $("[data-custom-box]", root).hidden = !game.editableRange && !game.editablePrice;
      $("[data-range-box]", root).hidden = !game.editableRange;
      $("[data-price-box]", root).hidden = !game.editablePrice;
      $("[data-lo]", root).value = game.lo;
      $("[data-hi]", root).value = game.hi;
      $("[data-price]", root).value = game.price.toFixed(2);
      const noHistory = !(game.history && game.history.length);
      $$("[data-needs-history]", root).forEach((el) => {
        el.hidden = noHistory;
        if (noHistory) $$("input", el).forEach((i) => { i.checked = false; i.value = ""; });
      });
      $("[data-no-history]", root).hidden = !noHistory;
      $("[data-special-box]", root).hidden = !game.special;
      if (game.special) {
        grid(specialGrid, game.special[0], game.special[1]);
        $$("[data-special-name]", root).forEach((el) => (el.textContent = game.specialName || "Special ball"));
      }
      setRules();
      $("[data-game-link-box]", root).hidden = !game.path;
      if (game.path) $("[data-game-link]", root).href = game.path;
      if (stats) stats.set(game);
      onPool();
    };
    const onRange = () => {
      const lo = Math.round(num($("[data-lo]", root).value));
      const hi = Math.round(num($("[data-hi]", root).value));
      if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo < 0 || hi > 99 || hi - lo < game.k) return;
      game.lo = lo; game.hi = hi;
      grid(poolGrid, lo, hi, onPool);
      setRules();
      onPool();
    };
    $("[data-lo]", root).addEventListener("change", onRange);
    $("[data-hi]", root).addEventListener("change", onRange);
    $("[data-price]", root).addEventListener("input", () => {
      const p = num($("[data-price]", root).value);
      if (p === undefined || !(p >= 0)) return;
      game.price = p;
      setRules();
      if (type() === "abbreviated") refreshGuarantees();
    });
    $$("input[name=type]", root).forEach((r) => r.addEventListener("change", () => {
      $("[data-key-box]", root).hidden = type() !== "key";
      $("[data-guarantee-box]", root).hidden = type() !== "abbreviated";
      onPool();
    }));
    select.addEventListener("change", () => setGame(select.value));
    if (window.LLUNumberStats && $("[data-heat-bar]", root)) {
      stats = window.LLUNumberStats.poolStats(statsEls(root), { poolGrid, specialGrid, onChange: onPool, sources, poolSize: poolLimit, needText });
      specialGrid.addEventListener("click", () => stats.update());
      withTier(stats);
      // A generated wheel's lines are backtested on the same draws (Gold).
      root.addEventListener("wheel:result", (e) => {
        const box = document.createElement("section");
        box.className = "wheel-backtest";
        $("[data-out]", root).append(box);
        stats.lines(e.detail, box);
      });
    }
    $("[data-clear]", root).onclick = () => { $$(".pool-n.on", poolGrid).forEach((b) => b.classList.remove("on")); onPool(); };
    // Wheel types are cards in the last step: tapping a card selects it (showing its key numbers or
    // guarantees); each card has its own Generate button, which also selects it.
    const selectType = (t) => {
      const r = $(`input[name=type][value="${t}"]`, root);
      if (r && !r.checked) { r.checked = true; r.dispatchEvent(new Event("change")); }
    };
    $$("[data-type-card]", root).forEach((c) => c.addEventListener("click", (e) => {
      if (e.target.closest("button, input, a, select, label")) return;
      selectType(c.dataset.typeCard);
    }));
    $$("[data-generate-type]", root).forEach((b) => b.addEventListener("click", async () => {
      const t = b.dataset.generateType;
      const was = type();
      selectType(t);
      const err = $("[data-err]", root);
      if (t === "key" && !selected(keyGrid).length) {
        err.textContent = selected(poolGrid).length ? "Tap 1 or more key numbers in the Key wheel card, then generate." : "Pick your numbers first, then tap 1 or more of them as key numbers.";
        return;
      }
      if (t === "abbreviated" && (was !== t || !$("input[name=guarantee]:checked", guaranteeBox))) await refreshGuarantees();
      if (t === "abbreviated" && !$("input[name=guarantee]:checked", guaranteeBox)) {
        err.textContent = "No abbreviated wheel for this many numbers. Choose a different number of numbers.";
        return;
      }
      runGenerate(b);
    }));
    const runGenerate = (button) => {
      const f = {};
      $$("[data-filter]", root).forEach((i) => {
        const v = i.type === "checkbox" ? (i.checked || undefined) : num(i.value);
        if (v !== undefined) f[i.dataset.filter] = v;
      });
      const chosen = $("input[name=guarantee]:checked", guaranteeBox);
      generate(root, {
        kind: game.kind || "lotto", k: game.k, lo: game.lo, hi: game.hi, price: game.price, type: type(),
        pool: selected(poolGrid), keys: selected(keyGrid), guarantee: chosen ? chosen.value : "",
        specials: game.special ? selected(specialGrid) : [], specialRange: game.special, specialName: game.specialName, specialMode: $("[data-special-mode]", root).value,
        filters: f, history: game.history,
      }, game, game.id === "2by2", button);
    };
    const start = params.get("game");
    if (start) select.value = start;
    setGame(select.value);
    const wantedPrice = num(params.get("price"));
    if (game.editablePrice && wantedPrice > 0) {
      $("[data-price]", root).value = wantedPrice.toFixed(2);
      $("[data-price]", root).dispatchEvent(new Event("input"));
    }
    const wantedType = params.get("type");
    const typeInput = wantedType && $(`input[name=type][value="${wantedType}"]`, root);
    if (typeInput) {
      typeInput.checked = true;
      typeInput.dispatchEvent(new Event("change"));
    }
    const wantedPool = poolLimit;
    if (wantedPool > 0) {
      $("[data-pool-title]", root).textContent = `2. Pick your ${wantedPool} numbers`;
      const st = $("[data-smart-title]", root);
      if (st) st.textContent = `Smart Picks for ${wantedPool} numbers`;
    }
  }

  // MARK: - Positional wheels

  const PATTERNS = {
    2: [["11", "Different digits"], ["2", "Double (e.g. 77)"]],
    3: [["111", "Singles (all different)"], ["21", "Doubles (e.g. 112)"], ["3", "Triples (e.g. 777)"]],
    4: [["1111", "Singles"], ["211", "One pair"], ["22", "Two pairs"], ["31", "Triple"], ["4", "Quad"]],
    5: [["11111", "Singles"], ["2111", "One pair"], ["221", "Two pairs"], ["311", "Triple"], ["32", "Full house"], ["41", "Quad"], ["5", "Quint"]],
  };

  function initDigits(root, games) {
    const select = $("[data-game]", root);
    const posBox = $("[data-positions]", root);
    let game = null;
    const stats = window.LLUNumberStats && $("[data-heat-bar]", root) ? window.LLUNumberStats.digitStats(statsEls(root), { posBox }) : null;
    withTier(stats);
    // A generated wheel's lines are backtested on the same draws (Gold).
    if (stats) root.addEventListener("wheel:result", (e) => {
      const box = document.createElement("section");
      box.className = "wheel-backtest";
      $("[data-out]", root).append(box);
      stats.lines(e.detail, box);
    });
    const setGame = (id) => {
      game = games.find((g) => g.id === id) || games[0];
      posBox.innerHTML = "";
      for (let i = 0; i < game.digits; i++) {
        const row = document.createElement("div");
        row.className = "pos-row";
        row.innerHTML = `<span class="pos-label">Position ${i + 1}</span>`;
        const g = document.createElement("div");
        g.className = "pool digits";
        grid(g, 0, 9);
        row.append(g);
        posBox.append(row);
      }
      $("[data-patterns]", root).innerHTML = PATTERNS[game.digits].map(([v, label]) => `<label><input type="checkbox" value="${v}" data-pattern> ${label}</label>`).join("");
      $("[data-rules]", root).textContent = `${game.digits} digits from 0–9 · ${money(game.price)} per line`;
      $("[data-game-link]", root).href = game.path;
      if (stats) stats.set(game);
    };
    select.addEventListener("change", () => setGame(select.value));
    $("[data-all]", root).onclick = () => $$(".pool-n", posBox).forEach((b) => b.classList.add("on"));
    $("[data-clear]", root).onclick = () => $$(".pool-n", posBox).forEach((b) => b.classList.remove("on"));
    $("[data-generate]", root).addEventListener("click", () => {
      const f = {};
      $$("[data-filter]", root).forEach((i) => {
        const v = i.type === "checkbox" ? (i.checked || undefined) : num(i.value);
        if (v !== undefined) f[i.dataset.filter] = v;
      });
      const patterns = $$("[data-pattern]:checked", root).map((i) => i.value);
      const roots = $$("[data-root]:checked", root).map((i) => Number(i.value));
      if (patterns.length) f.patterns = patterns;
      if (roots.length) f.rootSums = roots;
      generate(root, {
        kind: "digits", digits: game.digits, price: game.price,
        positions: $$(".pos-row .pool", posBox).map((g) => selected(g)), filters: f, history: game.history,
      }, game, false);
    });
    const start = new URLSearchParams(location.search).get("game");
    if (start) select.value = start;
    setGame(select.value);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const data = document.getElementById("wheel-games");
    if (!data) return;
    const games = JSON.parse(data.textContent);
    const lotto = document.getElementById("lotto-wheel-app");
    const digits = document.getElementById("digit-wheel-app");
    const src = document.getElementById("stats-sources");
    if (lotto) initLotto(lotto, games, src ? JSON.parse(src.textContent) : null);
    if (digits) initDigits(digits, games);
  });
})();
