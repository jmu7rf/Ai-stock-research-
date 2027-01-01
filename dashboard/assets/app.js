const $ = (id) => document.getElementById(id);

function pct(v) {
  if (typeof v !== "number") return "—";
  return (v * 100).toFixed(1) + "%";
}
function num(v, d = 2) {
  if (typeof v !== "number") return "—";
  return v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d });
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

function render(app) {
  $("stamp").innerHTML = `<strong>Last refresh</strong><br>${app.last_refresh_ct || "unknown"}<br><span>As of ${app.as_of_date || "—"}</span>`;
  $("disclaimer").textContent = app.disclaimer || "Research only. Not financial advice.";

  const tb = $("top10").querySelector("tbody");
  tb.innerHTML = "";
  (app.top10 || []).forEach((row) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${row.rank ?? "—"}</td>
      <td class="${moveClass(row.label)}">${row.label || "—"}</td>
      <td><strong>${row.ticker || ""}</strong><br><span style="color:#9aabc4">${row.name || ""}</span></td>
      <td>${num(row.price)}</td>
      <td>${pct(row.perf_1m)}</td>
      <td>${pct(row.perf_6m)}</td>
      <td>${pct(row.perf_1y)}</td>
      <td>${num(row.score, 1)}</td>
      <td>${row.confidence || "—"}</td>
      <td>${row.direction || "—"}</td>`;
    tb.appendChild(tr);
  });
  if (!(app.top10 || []).length) {
    tb.innerHTML = `<tr><td colspan="10">No ranking data yet.</td></tr>`;
  }

  const hot = $("hot");
  hot.innerHTML = "";
  if (!(app.hot || []).length) {
    hot.innerHTML = `<p class="empty">No near-term hot stocks flagged on this refresh.</p>`;
  } else {
    (app.hot || []).forEach((row) => {
      const card = document.createElement("div");
      card.className = "card";
      const reasons = (row.reasons || []).map((r) => `<span class="pill">${r}</span>`).join("");
      card.innerHTML = `<h3>${row.ticker} <span style="color:#9aabc4;font-weight:500">${num(row.price)}</span></h3>
        <div>${reasons}</div>
        <p class="empty">${row.flag || "Further research"} · volume vs avg ${typeof row.volume_ratio === "number" ? row.volume_ratio.toFixed(2) + "x" : "—"}</p>`;
      hot.appendChild(card);
    });
  }

  const news = $("news");
  news.innerHTML = "";
  const positive = (app.news || []).filter((n) => n.sentiment === "positive");
  const filings = (app.news || []).filter((n) => n.source === "SEC EDGAR");
  const items = (positive.length ? positive.concat(filings) : filings).slice(0, 20);
  if (!items.length) {
    news.innerHTML = `<p class="empty">No positive catalyst headlines stored for this refresh.</p>`;
  } else {
    items.forEach((item) => {
      const art = document.createElement("article");
      const title = item.url ? `<a href="${item.url}" target="_blank" rel="noopener">${item.headline || "Source"}</a>` : (item.headline || "Untitled");
      art.innerHTML = `<div><strong>${item.ticker || "—"}</strong> · ${title}</div>
        <div class="meta">${item.source || ""} · ${item.catalyst_type || "filing/news"} · ${item.published_at || "date unknown"} · ${item.sentiment || ""}</div>`;
      news.appendChild(art);
    });
  }

  const evalBox = $("eval");
  const summary = app.evaluation_summary || {};
  if (!summary.ready) {
    evalBox.innerHTML = `<p>${summary.message || "No results yet. First evaluations arrive after 1 trading day."}</p>
      <p class="empty">A later price rise is not the same as a correct forecast. Directional accuracy is tracked separately from “price went up.”</p>`;
  } else {
    const byc = summary.by_confidence || {};
    evalBox.innerHTML = `<div class="stats">
      <div class="stat">Directional accuracy<b>${pct(summary.accuracy)}</b></div>
      <div class="stat">Average actual return<b>${pct(summary.average_actual_return)}</b></div>
      <div class="stat">Price went up<b>${pct(summary.price_up_rate)}</b></div>
      <div class="stat">Evaluations<b>${summary.count ?? 0}</b></div>
    </div>
    <p class="empty">${summary.note || ""}</p>
    <p>Low: ${pct((byc.low || {}).accuracy)} · Medium: ${pct((byc.medium || {}).accuracy)} · High: ${pct((byc.high || {}).accuracy)}</p>`;
  }

  const rb = $("repeats").querySelector("tbody");
  rb.innerHTML = "";
  const repeats = app.repeat_appearances || [];
  if (!repeats.length) {
    rb.innerHTML = `<tr><td colspan="5">Repeat appearances appear after ranking snapshots accumulate.</td></tr>`;
  } else {
    repeats.slice(0, 20).forEach((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${row.ticker}</td><td>${row.appearances}</td><td>${row.best_rank ?? "—"}</td><td>${row.worst_rank ?? "—"}</td><td>${row.last_seen || "—"}</td>`;
      rb.appendChild(tr);
    });
  }

  const src = $("sources");
  src.innerHTML = "";
  (app.sources || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = `${s.name}: ${s.status} — ${s.detail || ""}`;
    src.appendChild(li);
  });
}

load().then(render).catch((err) => {
  $("stamp").textContent = "Dashboard data is not available yet.";
  $("disclaimer").textContent = String(err);
});
