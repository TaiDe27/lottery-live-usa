/* Lottery Live USA — lotto wheel and Pick 3/4 positional wheel generators (computed by the API). */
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
      b.addEventListener("click", () => { b.classList.toggle("on"); onChange && onChange(); });
      container.append(b);
    }
  }
  const selected = (container) => $$(".pool-n.on", container).map((b) => Number(b.dataset.n));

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
      ${res.cost != null ? `<div><b>$${res.cost.toLocaleString("en-US", { minimumFractionDigits: 2 })}</b><span>cost at $${game.price.toFixed(2)}/line</span></div>` : ""}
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
      list.append(li);
    });
    out.append(list);
    if (res.lines.length > 2000) out.append(Object.assign(document.createElement("p"), { className: "fine", textContent: "Showing the first 2,000 lines. Copy or download to get all of them." }));
  }

  async function generate(root, body, game, specialFirst) {
    const out = $("[data-out]", root);
    const err = $("[data-err]", root);
    const btn = $("[data-generate]", root);
    err.innerHTML = "";
    btn.disabled = true;
    btn.textContent = "Generating…";
    try {
      const res = await window.LLUMember.api("/wheel", { method: "POST", body });
      renderResult(out, res, game, specialFirst);
      out.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      err.innerHTML = e.status === 402 ? upgradeMessage(e) : e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate wheel";
    }
  }

  // MARK: - Lotto wheels

  function initLotto(root, games) {
    const select = $("[data-game]", root);
    const poolGrid = $("[data-pool]", root);
    const keyGrid = $("[data-keys]", root);
    const specialGrid = $("[data-specials]", root);
    const guarantee = $("[data-guarantee]", root);
    const count = $("[data-pool-count]", root);
    let game = null;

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
    const refreshGuarantees = async () => {
      const v = selected(poolGrid).length;
      guarantee.innerHTML = "<option value=''>Loading…</option>";
      try {
        const res = await window.LLUMember.api(`/wheel/options?k=${game.k}&v=${v}`);
        const opts = Object.entries(res.guarantees);
        guarantee.innerHTML = opts.length
          ? opts.map(([g, n]) => { const [t, m] = g.split("-"); return `<option value="${g}">Match ${t} if ${m} of the winning numbers are in your pool — ${n} lines</option>`; }).join("")
          : `<option value="">No abbreviated wheel for ${v} numbers (available for ${game.k + 1}–${game.k === 4 ? 16 : 18})</option>`;
      } catch {
        guarantee.innerHTML = "<option value=''>Couldn't load guarantees</option>";
      }
    };
    const onPool = () => {
      const v = selected(poolGrid).length;
      count.textContent = `${v} selected`;
      if (type() === "key") refreshKeys();
      if (type() === "abbreviated") refreshGuarantees();
    };
    const setGame = (id) => {
      game = games.find((g) => g.id === id) || games[0];
      grid(poolGrid, game.lo, game.hi, onPool);
      $("[data-special-box]", root).hidden = !game.special;
      if (game.special) {
        grid(specialGrid, game.special[0], game.special[1]);
        $("[data-special-name]", root).textContent = game.specialName || "Special ball";
      }
      $("[data-rules]", root).textContent = `Pick ${game.k} from ${game.lo}–${game.hi}${game.special ? ` + ${game.specialName || "special ball"} ${game.special[0]}–${game.special[1]}` : ""} · $${game.price.toFixed(2)} per line`;
      $("[data-game-link]", root).href = game.path;
      onPool();
    };
    $$("input[name=type]", root).forEach((r) => r.addEventListener("change", () => {
      $("[data-key-box]", root).hidden = type() !== "key";
      $("[data-guarantee-box]", root).hidden = type() !== "abbreviated";
      onPool();
    }));
    select.addEventListener("change", () => setGame(select.value));
    $("[data-clear]", root).onclick = () => { $$(".pool-n.on", poolGrid).forEach((b) => b.classList.remove("on")); onPool(); };
    $("[data-generate]", root).addEventListener("click", () => {
      const f = {};
      $$("[data-filter]", root).forEach((i) => {
        const v = i.type === "checkbox" ? (i.checked || undefined) : num(i.value);
        if (v !== undefined) f[i.dataset.filter] = v;
      });
      generate(root, {
        kind: "lotto", k: game.k, lo: game.lo, hi: game.hi, price: game.price, type: type(),
        pool: selected(poolGrid), keys: selected(keyGrid), guarantee: guarantee.value,
        specials: game.special ? selected(specialGrid) : [], specialRange: game.special, specialMode: $("[data-special-mode]", root).value,
        filters: f, history: game.history,
      }, game, game.id === "2by2");
    });
    const start = new URLSearchParams(location.search).get("game");
    if (start) select.value = start;
    setGame(select.value);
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
      $("[data-rules]", root).textContent = `${game.digits} digits from 0–9 · $${game.price.toFixed(2)} per line`;
      $("[data-game-link]", root).href = game.path;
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
    if (lotto) initLotto(lotto, games);
    if (digits) initDigits(digits, games);
  });
})();
