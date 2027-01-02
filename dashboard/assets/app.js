const $ = (id) => document.getElementById(id);

function pct(v) {
  if (typeof v !== "number") return "—";
  return (v * 100).toFixed(1) + "%";
}
function num(v, d = 2) {
  if (typeof v !== "number") return "—";
  return v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d });
}
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}
function tickerLink(ticker) {
  if (!ticker || ticker === "—") return "—";
  const symbol = String(ticker).trim().toUpperCase();
  if (!/^[A-Z][A-Z0-9.\-]{0,9}$/.test(symbol)) return esc(symbol);
  const href = `https://robinhood.com/stocks/${encodeURIComponent(symbol)}/`;
  return `<a class="ticker-link" href="${href}" target="_blank" rel="noopener noreferrer">${esc(symbol)}</a>`;
}
function formatCtDate(value) {
  if (!value) return "date unknown";
  const text = String(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
    const [y, m, d] = text.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
      timeZone: "UTC",
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }
  const dt = new Date(text);
  if (Number.isNaN(dt.getTime())) return text;
  return dt.toLocaleDateString("en-US", {
    timeZone: "America/Chicago",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}
function newsSortKey(value) {
  if (!value) return "";
  const text = String(value);
  return text.length === 10 ? `${text}T00:00:00Z` : text;
}
function groupNews(app) {
  const news = app.news || [];
  const positive = news.filter((n) => n.sentiment === "positive");
  const filings = news.filter((n) => n.source === "SEC EDGAR");
  const chosen = [];
  const seen = new Set();
  (positive.length ? positive.concat(filings) : filings).forEach((item) => {
    const key = item.id || `${item.url || ""}|${item.headline || ""}|${item.ticker || ""}`;
    if (seen.has(key)) return;
    seen.add(key);
    chosen.push(item);
  });
  const names = {};
  const ranks = {};
  (app.top50 || []).forEach((row) => {
    if (!row.ticker) return;
    names[row.ticker] = row.name;
    if (row.rank != null) ranks[row.ticker] = row.rank;
  });
  const buckets = {};
  chosen.forEach((item) => {
    const ticker = item.ticker || "—";
    (buckets[ticker] || (buckets[ticker] = [])).push(item);
  });
  const groups = Object.keys(buckets).map((ticker) => {
    const items = buckets[ticker].slice().sort((a, b) => newsSortKey(b.published_at).localeCompare(newsSortKey(a.published_at)));
    return {
      ticker,
      name: names[ticker] || "",
      rank: ranks[ticker],
      count: items.length,
      newest: newsSortKey(items[0] && items[0].published_at),
      items,
    };
  });
  groups.sort((a, b) => {
    const ar = a.rank == null ? 1 : 0;
    const br = b.rank == null ? 1 : 0;
    if (ar !== br) return ar - br;
    if (a.rank != null && b.rank != null && a.rank !== b.rank) return a.rank - b.rank;
    return String(b.newest).localeCompare(String(a.newest));
  });
  return groups;
}
function moveClass(label) {
  if (!label) return "move-flat";
  if (label.startsWith("NEW")) return "move-new";
  if (label.startsWith("▲")) return "move-up";
  if (label.startsWith("▼")) return "move-down";
  return "move-flat";
}

async function load() {
  const res = await fetch("data/app.json", { cache: "no-store" });
  if (!res.ok) throw new Error("Could not load dashboard data");
  return res.json();
}

function ratingBadge(rating) {
  if (typeof rating !== "number") return `<span class="rating-badge tone-na">n/a</span>`;
  const tone = rating >= 7 ? "up" : rating >= 4 ? "neutral" : "down";
  const word = rating >= 7 ? "Higher" : rating >= 4 ? "Middle" : "Lower";
  return `<span class="rating-badge tone-${tone}" title="1-10 research rating, not a guarantee"><span aria-hidden="true">${rating >= 7 ? "▲" : rating >= 4 ? "●" : "▼"}</span> ${rating.toFixed(1)} <small>${word}</small></span>`;
}
function badge(info) {
  const tone = (info && info.tone) || "na";
  const icon = tone === "up" ? "▲" : tone === "down" ? "▼" : tone === "neutral" ? "●" : "–";
  const text = (info && info.text) || "n/a";
  return `<span class="badge tone-${esc(tone)}"><span aria-hidden="true">${icon}</span> ${esc(text)}</span>`;
}
function sparkline(values) {
  const nums = (values || []).filter((v) => typeof v === "number");
  if (nums.length < 2) return `<span class="muted">n/a</span>`;
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1;
  const pts = nums.map((v, i) => {
    const x = (i / (nums.length - 1)) * 72;
    const y = 22 - ((v - min) / span) * 20;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  return `<svg class="spark" viewBox="0 0 72 24" width="72" height="24" aria-hidden="true"><polyline fill="none" stroke="#3dd6c6" stroke-width="1.5" points="${pts}"/></svg>`;
}
function fillRankTable(tableId, rows) {
  const tb = $(tableId).querySelector("tbody");
  tb.innerHTML = "";
  (rows || []).forEach((row) => {
    const badges = ((row.setup || {}).badges) || {};
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${row.rank ?? "—"}</td>
      <td class="${moveClass(row.label)}">${esc(row.label || "—")}</td>
      <td>${tickerLink(row.ticker)}<br><span class="muted">${esc(row.name || "")}</span></td>
      <td>${ratingBadge(row.rating)}</td>
      <td>${num(row.price)}</td>
      <td>${badge(badges.trend)}</td>
      <td>${badge(badges.rsi)}</td>
      <td>${badge(badges.volume)}</td>
      <td>${badge(badges.signals)}</td>
      <td>${sparkline(row.sparkline)}</td>
      <td><button type="button" class="news-toggle detail-toggle" data-ticker="${esc(row.ticker)}" aria-expanded="false" aria-controls="detail-${esc(row.ticker)}" aria-label="Expand details for ${esc(row.ticker)}">+</button></td>`;
    tb.appendChild(tr);
  });
  if (!(rows || []).length) {
    tb.innerHTML = `<tr><td colspan="11">No ranking data yet.</td></tr>`;
  }
}
function metricCard(label, value, tone, meaning) {
  const icon = tone === "up" ? "▲ Up" : tone === "down" ? "▼ Down" : tone === "neutral" ? "● Neutral" : "– n/a";
  return `<article class="metric">
    <button type="button" class="metric-toggle" aria-expanded="false">
      <span class="metric-label">${esc(label)}</span>
      <strong>${esc(value)}</strong>
      <span class="badge tone-${esc(tone)}">${icon}</span>
    </button>
    <p class="metric-help" hidden>${esc(meaning)}</p>
  </article>`;
}
function subsection(id, title, body) {
  return `<section class="detail-sub collapsed">
    <header class="news-card-head">
      <button type="button" class="news-toggle sub-toggle" aria-expanded="false" aria-controls="${id}" aria-label="Expand ${esc(title)}">+</button>
      <div class="news-card-title"><strong>${esc(title)}</strong></div>
    </header>
    <div class="detail-sub-body" id="${id}" hidden>${body}</div>
  </section>`;
}
function detailHtml(row, history) {
  const rating = row.rating_info || {};
  const m = row.metrics || {};
  const cards = [
    ["Price vs 50-day average", (m.ma50 && m.ma50.above) == null ? "n/a" : (m.ma50.above ? "Above" : "Below"), (m.ma50 && m.ma50.above) ? "up" : ((m.ma50 && m.ma50.above) === false ? "down" : "na"), (m.ma50 && m.ma50.reason) || "Price above the 50-day average means the intermediate trend is up."],
    ["50/200 cross", m.cross || "n/a", m.cross === "golden" ? "up" : (m.cross === "death" ? "down" : "na"), m.cross_reason || "Golden cross: 50-day average is above the 200-day average."],
    ["RSI(14)", typeof m.rsi14 === "number" ? m.rsi14.toFixed(0) : "n/a", typeof m.rsi14 === "number" ? (m.rsi14 > 70 ? "down" : m.rsi14 < 30 ? "up" : "neutral") : "na", m.rsi_reason || "Below 30 is oversold, 30-70 normal, above 70 overbought."],
    ["MACD", (m.macd && m.macd.cross) || "no recent cross", (m.macd && m.macd.cross) === "bullish" ? "up" : ((m.macd && m.macd.cross) === "bearish" ? "down" : "neutral"), (m.macd && m.macd.reason) || "A bullish cross means momentum just turned up versus its signal line."],
    ["Relative volume", typeof m.relative_volume === "number" ? m.relative_volume.toFixed(2) + "x" : "n/a", typeof m.relative_volume === "number" && m.relative_volume >= 1.5 ? "up" : "neutral", m.relative_volume_reason || "Today’s volume versus the prior 30-day average."],
    ["52-week range", typeof m.range_position === "number" ? Math.round(m.range_position * 100) + "% of range" : "n/a", "neutral", "Shows where price sits between the 52-week low and high."],
    ["Distance to 20-day high", typeof m.distance_to_breakout === "number" ? (m.distance_to_breakout * 100).toFixed(1) + "%" : "n/a", m.breakout ? "up" : "neutral", "Positive means price is already above the prior 20-day high."],
    ["ATR %", typeof m.atr_pct === "number" ? (m.atr_pct * 100).toFixed(1) + "%" : "n/a", "neutral", "Average daily range as a percent of price. Higher means wider swings."],
    ["Cash runway", typeof m.cash_runway_months === "number" ? m.cash_runway_months.toFixed(0) + " months" : "n/a", typeof m.cash_runway_months === "number" ? (m.cash_runway_months >= 12 ? "up" : "down") : "na", m.cash_runway_reason || "Months of cash at the latest reported burn rate."],
    ["Short interest", typeof m.short_percent_float === "number" ? (m.short_percent_float * 100).toFixed(1) + "% of float" : "n/a", m.squeeze_setup ? "up" : "neutral", m.short_reason || "High short interest plus heavy volume can precede a squeeze, or a sharp drop."],
  ];
  const checks = ((row.setup || {}).checklist || {}).signals || [];
  const hist = (history || []).map((snap) => {
    const hit = (snap.rankings || []).find((r) => r.ticker === row.ticker);
    if (!hit || typeof hit.rating !== "number") return "";
    return `<li>${esc(snap.as_of_date || "")}: rating ${hit.rating.toFixed(1)}, rank ${hit.rank ?? "—"}</li>`;
  }).filter(Boolean).join("") || "<li>Rating history starts with rankings saved after this method began.</li>";
  const safe = String(row.ticker || "x").replace(/[^A-Za-z0-9_-]/g, "");
  return `<article class="detail-panel collapsed" id="detail-${esc(row.ticker)}">
    <header class="news-card-head">
      <button type="button" class="news-toggle detail-toggle" data-ticker="${esc(row.ticker)}" aria-expanded="false" aria-controls="detail-body-${safe}" aria-label="Expand details for ${esc(row.ticker)}">+</button>
      <div class="news-card-title">
        <div>${tickerLink(row.ticker)} ${ratingBadge(row.rating)}</div>
        <div class="meta">${esc((row.setup && row.setup.summary) || "Setup summary unavailable.")}</div>
      </div>
    </header>
    <div class="detail-body" id="detail-body-${safe}" hidden>
      ${subsection(`why-${safe}`, "Why this rating", `<p>${esc(rating.coverage_label || "coverage n/a")} · confidence ${esc(rating.confidence || "n/a")}</p>
        <p>Helped: ${esc((rating.why_positive || []).join(" ") || "n/a")}</p>
        <p>Hurt: ${esc((rating.why_negative || []).join(" ") || "No major red flag recorded.")}</p>
        <p class="muted">Old research score: ${num(row.score, 1)}. Checklist: ${esc(row.signals_label || "n/a")}. ${esc(rating.note || "")}</p>`)}
      ${subsection(`chart-${safe}`, "Chart", `<div class="chart-box" data-chart="${esc(row.ticker)}"></div>`)}
      ${subsection(`metrics-${safe}`, "Metric cards", `<div class="metric-grid">${cards.map((c) => metricCard(c[0], c[1], c[2], c[3])).join("")}</div>`)}
      ${subsection(`signals-${safe}`, "Signals checklist", `<p class="muted">${esc(((row.setup || {}).checklist || {}).note || "Signals are not guarantees.")}</p>
        <ul>${checks.map((s) => `<li>${s.present === true ? "▲ Yes" : s.present === false ? "▼ No" : "– n/a"} · ${esc(s.label)}</li>`).join("")}</ul>`)}
      ${subsection(`hist-${safe}`, "Rating history", `<ul>${hist}</ul>`)}
    </div>
  </article>`;
}
function renderTopDetails(app) {
  const box = $("top10-details");
  box.innerHTML = (app.top10 || []).map((row) => detailHtml(row, app.ranking_history || [])).join("");
  (app.top10 || []).forEach((row) => {
    const slot = box.querySelector(`[data-chart="${row.ticker}"]`);
    if (!slot) return;
    const holder = document.createElement("div");
    holder.id = "detail-chart";
    slot.appendChild(holder);
    drawChart(row.chart || []);
    slot.innerHTML = holder.innerHTML;
  });
}
function setPanelExpanded(panel, button, body, expanded, openLabel, closeLabel) {
  if (!panel || !button || !body) return;
  button.setAttribute("aria-expanded", expanded ? "true" : "false");
  button.textContent = expanded ? "−" : "+";
  button.setAttribute("aria-label", expanded ? closeLabel : openLabel);
  body.hidden = !expanded;
  panel.classList.toggle("collapsed", !expanded);
}
function bindDetailToggles() {
  document.querySelectorAll(".detail-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ticker = btn.dataset.ticker;
      const panel = document.getElementById(`detail-${ticker}`);
      const body = panel && panel.querySelector(".detail-body");
      const expanded = btn.getAttribute("aria-expanded") === "true";
      document.querySelectorAll(`.detail-toggle[data-ticker="${ticker}"]`).forEach((other) => {
        setPanelExpanded(panel, other, body, !expanded, `Expand details for ${ticker}`, `Collapse details for ${ticker}`);
      });
      if (!expanded && panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  document.querySelectorAll(".sub-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const panel = btn.closest(".detail-sub");
      const body = panel && panel.querySelector(".detail-sub-body");
      const expanded = btn.getAttribute("aria-expanded") === "true";
      const title = (panel.querySelector("strong") || {}).textContent || "section";
      setPanelExpanded(panel, btn, body, !expanded, `Expand ${title}`, `Collapse ${title}`);
    });
  });
  document.querySelectorAll(".metric-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const help = btn.parentElement.querySelector(".metric-help");
      const open = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      if (help) help.hidden = open;
    });
  });
  const expandAll = $("detail-expand-all");
  const collapseAll = $("detail-collapse-all");
  if (expandAll) expandAll.onclick = () => {
    document.querySelectorAll("#top10-details .detail-panel").forEach((panel) => {
      const ticker = (panel.id || "").replace("detail-", "");
      const body = panel.querySelector(".detail-body");
      document.querySelectorAll(`.detail-toggle[data-ticker="${ticker}"]`).forEach((btn) => {
        setPanelExpanded(panel, btn, body, true, `Expand details for ${ticker}`, `Collapse details for ${ticker}`);
      });
    });
  };
  if (collapseAll) collapseAll.onclick = () => {
    document.querySelectorAll("#top10-details .detail-panel").forEach((panel) => {
      const ticker = (panel.id || "").replace("detail-", "");
      const body = panel.querySelector(".detail-body");
      document.querySelectorAll(`.detail-toggle[data-ticker="${ticker}"]`).forEach((btn) => {
        setPanelExpanded(panel, btn, body, false, `Expand details for ${ticker}`, `Collapse details for ${ticker}`);
      });
    });
  };
}
function drawChart(points) {
  const box = $("detail-chart");
  if (!points.length) {
    box.innerHTML = `<p class="empty">Chart unavailable: price history missing.</p>`;
    return;
  }
  const closes = points.map((p) => p.close).filter((v) => typeof v === "number");
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const span = max - min || 1;
  const w = 640, h = 220, pad = 8;
  const x = (i) => pad + (i / Math.max(points.length - 1, 1)) * (w - pad * 2);
  const y = (v) => pad + (1 - (v - min) / span) * (h - 70);
  const line = (key, color) => points.map((p, i) => typeof p[key] === "number" ? `${x(i).toFixed(1)},${y(p[key]).toFixed(1)}` : null).filter(Boolean).join(" ");
  const vols = points.map((p) => p.volume || 0);
  const vmax = Math.max(...vols, 1);
  const bars = points.map((p, i) => {
    const bh = ((p.volume || 0) / vmax) * 48;
    return `<rect x="${(x(i) - 1.5).toFixed(1)}" y="${(h - bh).toFixed(1)}" width="3" height="${bh.toFixed(1)}" fill="#345"/>`;
  }).join("");
  box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Price with 20 and 50 day averages and volume">
    ${bars}
    <polyline fill="none" stroke="#e8eef8" stroke-width="1.6" points="${line("close", "")}"/>
    <polyline fill="none" stroke="#3dd6c6" stroke-width="1.4" points="${line("ma20", "")}"/>
    <polyline fill="none" stroke="#f5c451" stroke-width="1.4" points="${line("ma50", "")}"/>
  </svg>
  <p class="muted">White: price · Teal: 20-day average · Gold: 50-day average · Bars: volume</p>`;
}

function renderRatingCheck(app) {
  const box = $("rating-validation");
  const chart = $("rating-chart");
  const info = app.rating_validation || {};
  if (!info.ready) {
    box.innerHTML = `<p>${esc(info.message || "Not enough data yet.")}</p>`;
    chart.innerHTML = "";
    chart.hidden = true;
    return;
  }
  const h = (info.horizons || {})["1"] || {};
  const buckets = h.buckets || {};
  box.innerHTML = `<p>One-day samples: ${h.count ?? 0}. Rank correlation: ${typeof h.spearman === "number" ? h.spearman.toFixed(2) : "n/a"}.</p>
    <p class="muted">${esc(h.spearman_note || "")}</p>`;
  const names = ["1-3", "4-6", "7-8", "9-10"];
  const vals = names.map((n) => (buckets[n] && typeof buckets[n].average_actual_return === "number") ? buckets[n].average_actual_return : 0);
  const maxAbs = Math.max(...vals.map((v) => Math.abs(v)), 0.01);
  chart.innerHTML = `<div class="bucket-chart">${names.map((n, i) => {
    const pctH = Math.round((Math.abs(vals[i]) / maxAbs) * 80);
    return `<div class="bucket"><div class="bucket-bar" style="height:${pctH}px"></div><div>${n}</div><div class="muted">${(vals[i] * 100).toFixed(1)}%</div></div>`;
  }).join("")}</div>`;
}
function positionSize(account, riskPct, entry, stop) {
  if (![account, riskPct, entry, stop].every((v) => typeof v === "number")) return null;
  if (account <= 0 || riskPct <= 0 || entry <= stop) return null;
  const riskDollars = account * (riskPct / 100);
  const shares = Math.floor(riskDollars / (entry - stop));
  return { shares, dollars: shares * entry, riskDollars };
}
function jargon(label, help) {
  return `<button type="button" class="jargon" aria-expanded="false">${esc(label)}</button><p class="jargon-help" hidden>${esc(help)}</p>`;
}
function verdictClass(verdict) {
  if (verdict === "Strong setup") return "verdict-strong";
  if (verdict === "Avoid") return "verdict-avoid";
  return "verdict-watch";
}
function renderTodaysPlan(app) {
  const weather = app.market_weather || {};
  const verdict = weather.verdict || "n/a";
  $("market-weather").innerHTML = `<p class="muted">Market weather</p>
    <div class="weather-verdict weather-${esc(verdict)}">${esc(verdict)}</div>
    <p>${esc(weather.sentence || "Market weather was not available.")}</p>
    <p class="muted">S&P 500 and Nasdaq versus their 50- and 200-day averages, small-cap trend, and the VIX fear gauge.</p>`;
  const box = $("plan-cards");
  box.innerHTML = "";
  (app.top10 || []).forEach((row) => {
    const plan = row.trade_plan || {};
    const card = document.createElement("article");
    card.className = "plan-card";
    card.dataset.entry = plan.entry ?? "";
    card.dataset.stop = plan.stop ?? "";
    const rr = typeof plan.risk_reward === "number" ? `${plan.risk_reward.toFixed(2)} to 1` : "n/a";
    const earn = row.earnings_warning || {};
    const liq = row.liquidity_warning || {};
    card.innerHTML = `<div class="plan-head">
        <span class="plan-rating">${typeof row.rating === "number" ? row.rating.toFixed(1) : "n/a"}</span>
        ${tickerLink(row.ticker)}
        <span>${num(row.price)}</span>
        <span class="verdict ${verdictClass(row.verdict)}">${esc(row.verdict || "Watch")}</span>
      </div>
      <p>${esc(row.verdict_reason || "Reason unavailable.")}</p>
      <div class="plan-box">
        <div>${jargon("Entry zone", "A research guide for a price area near the current price, a pullback, or a breakout. Not a buy order.")}<b>${typeof plan.entry_low === "number" ? num(plan.entry_low) + " – " + num(plan.entry_high) : "n/a"}</b><span class="muted">${esc(plan.entry_note || plan.reason || "")}</span></div>
        <div>${jargon("Stop-loss", "A price below the entry where the research plan says the idea is wrong. Used here only to size risk.")}<b>${typeof plan.stop === "number" ? num(plan.stop) : "n/a"}</b></div>
        <div>${jargon("Target", "A research level near recent resistance or about twice the planned risk.")}<b>${typeof plan.target === "number" ? num(plan.target) : "n/a"}</b></div>
        <div>${jargon("Risk/Reward", "How much the plan could gain compared with what it could lose. 2 to 1 or better is labeled good.")}<b>${esc(rr)}</b><span class="muted">${esc(plan.risk_reward_label || "")}</span></div>
      </div>
      ${earn.warning ? `<p class="warn">${esc(earn.earnings_reason)}</p>` : `<p class="muted">Earnings: ${esc(earn.earnings_date || earn.earnings_reason || "n/a")}</p>`}
      ${liq.warning ? `<p class="warn">${esc(liq.reason)}</p>` : ""}
      <p class="size-out muted">Enter account size to see share count.</p>
      <p class="muted">${esc(plan.label || "Research guide, not advice")}</p>`;
    box.appendChild(card);
  });
  bindPlanHelpers();
  updatePositionSizes();
}
function bindPlanHelpers() {
  document.querySelectorAll(".jargon").forEach((btn) => {
    btn.onclick = () => {
      const help = btn.parentElement.querySelector(".jargon-help");
      const open = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      if (help) help.hidden = open;
    };
  });
  const account = $("calc-account");
  const risk = $("calc-risk");
  if (account) account.oninput = updatePositionSizes;
  if (risk) risk.oninput = updatePositionSizes;
}
function updatePositionSizes() {
  const account = Number(($("calc-account") || {}).value);
  const risk = Number(($("calc-risk") || {}).value);
  document.querySelectorAll(".plan-card").forEach((card) => {
    const out = card.querySelector(".size-out");
    if (!out) return;
    const entry = Number(card.dataset.entry);
    const stop = Number(card.dataset.stop);
    const sized = positionSize(account, risk, entry, stop);
    if (!sized) {
      out.textContent = "Enter account size to see share count. The stop must be below the entry.";
      return;
    }
    out.textContent = `${sized.shares} shares · about $${sized.dollars.toFixed(2)} · risk about $${sized.riskDollars.toFixed(2)}`;
  });
}
function renderTradePlanCheck(app) {
  const box = $("trade-plan-check");
  if (!box) return;
  const info = app.trade_plan_validation || {};
  if (!info.ready) {
    box.innerHTML = `<p>${esc(info.message || "Not enough data yet.")}</p>`;
    return;
  }
  const rows = Object.entries(info.by_verdict || {}).map(([verdict, bucket]) =>
    `<p>${esc(verdict)}: target first ${bucket.target || 0}, stop first ${bucket.stop || 0}, neither ${bucket.neither || 0}.</p>`
  ).join("");
  box.innerHTML = `<p>${esc(info.message || "")}</p>${rows}`;
}
function render(app) {
  $("stamp").innerHTML = `<strong>Last refresh</strong><br>${esc(app.last_refresh_ct || "unknown")}<br><span>As of ${esc(app.as_of_date || "—")}</span>`;
  $("disclaimer").textContent = app.disclaimer || "Research only. Not financial advice.";
  renderTodaysPlan(app);

  fillRankTable("top10", app.top10 || []);
  fillRankTable("top50", app.top50 || []);
  const cards = $("top10-cards");
  cards.innerHTML = "";
  (app.top10 || []).forEach((row) => {
    const badges = ((row.setup || {}).badges) || {};
    const card = document.createElement("article");
    card.className = "rank-card";
    card.innerHTML = `<div class="rank-card-top"><strong>#${row.rank ?? "—"}</strong> ${tickerLink(row.ticker)} <span>${num(row.price)}</span> ${ratingBadge(row.rating)}</div>
      <div class="muted">${esc(row.name || "")}</div>
      <div class="rank-card-badges"><span class="muted">Trend</span> ${badge(badges.trend)} <span class="muted">RSI</span> ${badge(badges.rsi)} <span class="muted">Volume</span> ${badge(badges.volume)} <span class="muted">Signals</span> ${badge(badges.signals)}</div>
      ${sparkline(row.sparkline)}
      <button type="button" class="news-toggle detail-toggle" data-ticker="${esc(row.ticker)}" aria-expanded="false" aria-controls="detail-${esc(row.ticker)}" aria-label="Expand details for ${esc(row.ticker)}">+</button>`;
    cards.appendChild(card);
  });
  renderTopDetails(app);
  bindDetailToggles();

  const hot = $("hot");
  hot.innerHTML = "";
  if (!(app.hot || []).length) {
    hot.innerHTML = `<p class="empty">No near-term hot stocks flagged on this refresh.</p>`;
  } else {
    (app.hot || []).forEach((row) => {
      const card = document.createElement("div");
      card.className = "card";
      const reasons = (row.reasons || []).map((r) => `<span class="pill">${esc(r)}</span>`).join("");
      card.innerHTML = `<h3>${tickerLink(row.ticker)} <span class="muted">${num(row.price)}</span></h3>
        <div>${reasons}</div>
        <p class="empty">${esc(row.flag || "Further research")} · volume vs avg ${typeof row.volume_ratio === "number" ? row.volume_ratio.toFixed(2) + "x" : "—"}</p>`;
      hot.appendChild(card);
    });
  }

  const news = $("news");
  news.innerHTML = "";
  const groups = groupNews(app);
  if (!groups.length) {
    news.innerHTML = `<p class="empty">No positive catalyst headlines stored for this refresh.</p>`;
  } else {
    groups.forEach((group) => {
      const art = document.createElement("article");
      art.className = "news-card";
      const countLabel = `${group.count} item${group.count === 1 ? "" : "s"}`;
      const headlines = group.items.map((item) => {
        const title = item.url
          ? `<a class="source-link" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.headline || "Source")}</a>`
          : esc(item.headline || "Untitled");
        return `<li>
          <div class="headline">${title}</div>
          <div class="meta">${esc(item.source || "source unknown")} · ${esc(item.catalyst_type || "filing/news")} · ${esc(formatCtDate(item.published_at))} · ${esc(item.sentiment || "")}</div>
        </li>`;
      }).join("");
      const safeTicker = String(group.ticker || "unknown").replace(/[^A-Za-z0-9_-]/g, "") || "unknown";
      const listId = `news-list-${safeTicker}`;
      const newestDate = formatCtDate(group.items[0] && group.items[0].published_at);
      art.classList.add("collapsed");
      art.innerHTML = `<header class="news-card-head">
          <button type="button" class="news-toggle" aria-expanded="false" aria-controls="${listId}" aria-label="Expand headlines for ${esc(group.ticker)}">+</button>
          <div class="news-card-title">
            <div>${tickerLink(group.ticker)}${group.name ? ` <span class="muted">${esc(group.name)}</span>` : ""}</div>
            <div class="meta">Newest ${esc(newestDate)} · ${esc(countLabel)}</div>
          </div>
        </header>
        <ul class="news-list" id="${listId}" hidden>${headlines}</ul>`;
      news.appendChild(art);
    });
    bindNewsToggles();
  }

  const forecastBody = $("forecasts").querySelector("tbody");
  forecastBody.innerHTML = "";
  (app.forecasts || []).forEach((row) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${tickerLink(row.ticker)}</td><td>${num(row.forecast_score, 1)}</td><td>${esc(row.confidence || "—")}</td><td>${esc(row.direction || "—")}</td><td>${num(row.reference_price)}</td>`;
    forecastBody.appendChild(tr);
  });
  if (!(app.forecasts || []).length) {
    forecastBody.innerHTML = `<tr><td colspan="5">No forecasts stored yet.</td></tr>`;
  }

  const evalBox = $("eval");
  const summary = app.evaluation_summary || {};
  const evalTable = $("evaluations");
  const evalBody = evalTable.querySelector("tbody");
  evalBody.innerHTML = "";
  if (!summary.ready) {
    evalBox.innerHTML = `<p>${esc(summary.message || "No results yet. First evaluations arrive after 1 trading day.")}</p>
      <p class="empty">A later price rise is not the same as a correct forecast. Directional accuracy is tracked separately from “price went up.”</p>`;
    evalTable.closest(".table-wrap").hidden = true;
  } else {
    const byc = summary.by_confidence || {};
    evalBox.innerHTML = `<div class="stats">
      <div class="stat">Directional accuracy<b>${pct(summary.accuracy)}</b></div>
      <div class="stat">Average actual return<b>${pct(summary.average_actual_return)}</b></div>
      <div class="stat">Price went up<b>${pct(summary.price_up_rate)}</b></div>
      <div class="stat">Evaluations<b>${summary.count ?? 0}</b></div>
    </div>
    <p class="empty">${esc(summary.note || "")}</p>
    <p>Low: ${pct((byc.low || {}).accuracy)} · Medium: ${pct((byc.medium || {}).accuracy)} · High: ${pct((byc.high || {}).accuracy)}</p>`;
    evalTable.closest(".table-wrap").hidden = false;
    (app.evaluations || []).forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${tickerLink(row.ticker)}</td><td>${esc(row.horizon_trading_days ?? "—")}</td><td>${esc(row.predicted_direction || "—")}</td><td>${esc(row.actual_class || "—")}</td><td>${pct(row.actual_return)}</td><td>${esc(row.directional_forecast_correct)}</td>`;
      evalBody.appendChild(tr);
    });
  }

  const histBody = $("history").querySelector("tbody");
  histBody.innerHTML = "";
  const history = app.ranking_history || [];
  const latest = history.length ? history[history.length - 1] : null;
  ((latest && latest.rankings) || []).forEach((row) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${esc(latest.as_of_date || "—")}</td><td>${row.rank ?? "—"}</td><td>${tickerLink(row.ticker)}</td><td>${num(row.score, 1)}</td><td>${esc(row.label || "—")}</td>`;
    histBody.appendChild(tr);
  });
  if (!latest || !(latest.rankings || []).length) {
    histBody.innerHTML = `<tr><td colspan="5">Ranking history appears after the first snapshot.</td></tr>`;
  }

  const rb = $("repeats").querySelector("tbody");
  rb.innerHTML = "";
  const repeats = app.repeat_appearances || [];
  if (!repeats.length) {
    rb.innerHTML = `<tr><td colspan="5">Repeat appearances appear after ranking snapshots accumulate.</td></tr>`;
  } else {
    repeats.slice(0, 20).forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${tickerLink(row.ticker)}</td><td>${row.appearances}</td><td>${row.best_rank ?? "—"}</td><td>${row.worst_rank ?? "—"}</td><td>${esc(row.last_seen || "—")}</td>`;
      rb.appendChild(tr);
    });
  }

  renderRatingCheck(app);
  renderTradePlanCheck(app);

  const src = $("sources");
  src.innerHTML = "";
  (app.sources || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = `${s.name}: ${s.status} — ${s.detail || ""}`;
    src.appendChild(li);
  });
}

function setNewsCardExpanded(card, expanded) {
  const button = card.querySelector(".news-toggle");
  const list = card.querySelector(".news-list");
  if (!button || !list) return;
  button.setAttribute("aria-expanded", expanded ? "true" : "false");
  button.textContent = expanded ? "−" : "+";
  const ticker = (card.querySelector(".ticker-link") || {}).textContent || "company";
  button.setAttribute("aria-label", `${expanded ? "Collapse" : "Expand"} headlines for ${ticker}`);
  list.hidden = !expanded;
  card.classList.toggle("collapsed", !expanded);
}

function bindNewsToggles() {
  document.querySelectorAll(".news-card").forEach((card) => {
    const button = card.querySelector(".news-toggle");
    if (!button) return;
    button.addEventListener("click", (event) => {
      event.preventDefault();
      const expanded = button.getAttribute("aria-expanded") === "true";
      setNewsCardExpanded(card, !expanded);
    });
  });
  const expandAll = $("news-expand-all");
  const collapseAll = $("news-collapse-all");
  if (expandAll) {
    expandAll.onclick = () => document.querySelectorAll(".news-card").forEach((card) => setNewsCardExpanded(card, true));
  }
  if (collapseAll) {
    collapseAll.onclick = () => document.querySelectorAll(".news-card").forEach((card) => setNewsCardExpanded(card, false));
  }
}

load().then(render).catch((err) => {
  $("stamp").textContent = "Dashboard data is not available yet.";
  $("disclaimer").textContent = String(err);
});
