// Shared prototype helpers (static mock only — not production code).
// - Theme: 3-state (system / light / dark) via <meta name="color-scheme">, per
//   modern-web-guidance "dark-mode-toggle": CSS keeps `color-scheme: light dark`
//   as the base and maps the meta value with :has(); JS only syncs the meta.
// - Charts: tiny SVG renderers reading colours from CSS custom properties so the
//   same core draws every direction (mirrors the proposed `charts/` core).
(function () {
  "use strict";

  // ---------- theme ----------
  const meta = document.querySelector('meta[name="color-scheme"]');
  function setScheme(value) {
    if (!meta) return;
    meta.content = value;
    try {
      if (value === "light dark") localStorage.removeItem("color-scheme");
      else localStorage.setItem("color-scheme", value);
    } catch (_) { /* storage blocked: still works for this view */ }
    document.querySelectorAll("[data-scheme]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.scheme === value)));
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-scheme]");
    if (b) setScheme(b.dataset.scheme);
  });
  if (meta) setScheme(meta.content);

  // ---------- helpers ----------
  const NS = "http://www.w3.org/2000/svg";
  const css = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();
  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  // Deterministic pseudo-random so screenshots are stable.
  function rng(seed) {
    let s = seed >>> 0;
    return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  }
  const fmt = (v) => Math.round(v).toLocaleString("vi-VN");

  // Price series: random walk ending at `last`.
  function series(seed, n, last, vol) {
    const r = rng(seed);
    const out = [last];
    for (let i = 1; i < n; i++) out.unshift(out[0] * (1 - (r() - 0.5) * vol));
    return out;
  }

  // ---------- price chart ----------
  // <figure data-chart="price" data-seed data-last data-n data-levels='[{"v":108000,"label":"Mức sai","tone":"down"}]'>
  function priceChart(fig) {
    const host = fig.querySelector(".chart-plot") || fig;
    const n = +fig.dataset.n || 120;
    const data = series(+fig.dataset.seed || 7, n, +fig.dataset.last, +fig.dataset.vol || 0.035);
    const levels = JSON.parse(fig.dataset.levels || "[]");
    const W = host.clientWidth || 640, H = +fig.dataset.h || 220;
    const pad = { t: 10, r: 64, b: 22, l: 8 };
    const all = data.concat(levels.map((l) => l.v));
    const lo = Math.min(...all) * 0.985, hi = Math.max(...all) * 1.015;
    const x = (i) => pad.l + (i / (n - 1)) * (W - pad.l - pad.r);
    const y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * (H - pad.t - pad.b);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", height: H, role: "img",
      "aria-label": fig.dataset.label || "Biểu đồ giá" });
    const grid = css(fig, "--chart-grid"), ink = css(fig, "--chart-ink"),
      muted = css(fig, "--text-muted");
    // recessive grid: 4 horizontal lines with right-hand labels
    for (let k = 0; k <= 3; k++) {
      const v = lo + ((hi - lo) * k) / 3;
      el("line", { x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: grid, "stroke-width": 1 }, svg);
      const t = el("text", { x: W - pad.r + 6, y: y(v) + 4, fill: muted, "font-size": 11,
        class: "num" }, svg);
      t.textContent = fmt(Math.round(v / 500) * 500);
    }
    // area + line
    const d = data.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    el("path", { d: `${d}L${x(n - 1)},${H - pad.b}L${x(0)},${H - pad.b}Z`, fill: ink,
      "fill-opacity": 0.07 }, svg);
    el("path", { d, fill: "none", stroke: ink, "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    el("circle", { cx: x(n - 1), cy: y(data[n - 1]), r: 4, fill: ink,
      stroke: css(fig, "--surface"), "stroke-width": 2 }, svg);
    // plan levels (dashed) with direct labels
    levels.forEach((l) => {
      const c = css(fig, `--${l.tone}`) || muted;
      el("line", { x1: pad.l, x2: W - pad.r, y1: y(l.v), y2: y(l.v), stroke: c,
        "stroke-width": 1, "stroke-dasharray": "4 4" }, svg);
      const t = el("text", { x: pad.l + 4, y: y(l.v) - 5, fill: c, "font-size": 11, "font-weight": 600,
        stroke: css(fig, "--surface"), "stroke-width": 4, "paint-order": "stroke" }, svg);
      t.textContent = `${l.label} ${fmt(l.v)}`;
    });
    // hover layer: crosshair + tooltip
    const cross = el("line", { y1: pad.t, y2: H - pad.b, stroke: muted, "stroke-width": 1,
      visibility: "hidden" }, svg);
    const dot = el("circle", { r: 4, fill: ink, visibility: "hidden" }, svg);
    const tip = document.createElement("div");
    tip.className = "chart-tip";
    tip.hidden = true;
    host.style.position = "relative";
    host.innerHTML = "";
    host.append(svg, tip);
    svg.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(n - 1, Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (n - 1))));
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i));
      dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(data[i]));
      cross.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
      tip.hidden = false;
      tip.textContent = `${n - 1 - i === 0 ? "Phiên gần nhất" : (n - 1 - i) + " phiên trước"} · ${fmt(data[i])}`;
      tip.style.left = `${Math.min(r.width - 150, Math.max(0, (x(i) / W) * r.width - 60))}px`;
    });
    svg.addEventListener("pointerleave", () => {
      cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden");
      tip.hidden = true;
    });
  }

  // ---------- precedent outcome strip (one mark per episode) ----------
  // <figure data-chart="episodes" data-values="-11,-4,2,..."> — each episode's
  // return after 120 sessions, sorted, placed on a shared % axis with 0 marked.
  function episodes(fig) {
    const host = fig.querySelector(".chart-plot") || fig;
    const vals = fig.dataset.values.split(",").map(Number).sort((a, b) => a - b);
    const W = host.clientWidth || 480, H = +fig.dataset.h || 96;
    const pad = { l: 12, r: 12, t: 12, b: 24 };
    const lo = Math.min(-20, ...vals) - 2, hi = Math.max(20, ...vals) + 2;
    const x = (v) => pad.l + ((v - lo) / (hi - lo)) * (W - pad.l - pad.r);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", height: H, role: "img",
      "aria-label": fig.dataset.label || "Kết quả từng đợt tiền lệ" });
    const muted = css(fig, "--text-muted"), grid = css(fig, "--chart-grid");
    el("line", { x1: pad.l, x2: W - pad.r, y1: H - pad.b, y2: H - pad.b, stroke: grid }, svg);
    [-20, -10, 0, 10, 20].forEach((t) => {
      el("line", { x1: x(t), x2: x(t), y1: pad.t - 4, y2: H - pad.b + 4, stroke: t ? grid : muted,
        "stroke-width": 1, "stroke-dasharray": t ? "2 3" : "" }, svg);
      const tx = el("text", { x: x(t), y: H - 6, fill: muted, "font-size": 11, "text-anchor": "middle" }, svg);
      tx.textContent = (t > 0 ? "+" : t < 0 ? "−" : "") + Math.abs(t) + "%";
    });
    // stack equal-ish values so marks never overlap
    const rows = {};
    vals.forEach((v) => {
      const b = Math.round(v / 2.5);
      rows[b] = (rows[b] || 0) + 1;
      const cy = H - pad.b - 8 - (rows[b] - 1) * 12;
      const up = v >= 0;
      // shape + colour: filled circle = lãi, hollow diamond-ish ring = lỗ (not colour alone)
      if (up) el("circle", { cx: x(v), cy, r: 5, fill: css(fig, "--up") }, svg);
      else el("rect", { x: x(v) - 4.5, y: cy - 4.5, width: 9, height: 9, rx: 1.5, fill: "none",
        stroke: css(fig, "--down"), "stroke-width": 2, transform: `rotate(45 ${x(v)} ${cy})` }, svg);
    });
    const med = vals[Math.floor(vals.length / 2)];
    el("line", { x1: x(med), x2: x(med), y1: pad.t - 6, y2: H - pad.b, stroke: css(fig, "--chart-ink"),
      "stroke-width": 2 }, svg);
    const mt = el("text", { x: x(med) + 4, y: pad.t + 2, fill: css(fig, "--text"), "font-size": 11 }, svg);
    mt.textContent = "trung vị";
    host.innerHTML = "";
    host.append(svg);
  }

  // ---------- sparkline ----------
  function spark(fig) {
    const data = series(+fig.dataset.seed || 3, 30, 100, 0.04);
    const W = 96, H = 28;
    const lo = Math.min(...data), hi = Math.max(...data);
    const d = data.map((v, i) => `${i ? "L" : "M"}${(i / 29) * W},${H - 2 - ((v - lo) / (hi - lo)) * (H - 4)}`).join("");
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, "aria-hidden": "true" });
    el("path", { d, fill: "none", stroke: css(fig, "--chart-ink"), "stroke-width": 1.5 }, svg);
    fig.innerHTML = "";
    fig.append(svg);
  }

  function renderAll() {
    document.querySelectorAll('[data-chart="price"]').forEach(priceChart);
    document.querySelectorAll('[data-chart="episodes"]').forEach(episodes);
    document.querySelectorAll('[data-chart="spark"]').forEach(spark);
  }
  renderAll();
  let t;
  addEventListener("resize", () => { clearTimeout(t); t = setTimeout(renderAll, 150); });
  // re-render on scheme change so SVG picks up new token values
  if (meta) new MutationObserver(renderAll).observe(meta, { attributes: true });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", renderAll);
})();
