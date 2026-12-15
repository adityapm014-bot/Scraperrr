"use strict";

const state = {
  payload: null,
  activeView: "dashboard",
  feedScope: "all", // 'all' | '24h' | 'saved'
  sourceFilter: "all", // 'all' | 'bens_bites' | 'ai_rundown'
  tagFilter: "all",
  searchQuery: "",
  drawerArticleId: null,
  isSyncing: false,
};

const SOURCE_META = {
  bens_bites: {
    id: "bens_bites",
    name: "Ben's Bites",
    abbr: "BB",
    cls: "bb",
    platform: "Substack RSS + Archive API",
    url: "https://bensbites.substack.com",
  },
  ai_rundown: {
    id: "ai_rundown",
    name: "The AI Rundown",
    abbr: "AR",
    cls: "ar",
    platform: "Beehiiv RSS + Archive",
    url: "https://www.therundown.ai",
  },
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHttpUrl(url) {
  const s = String(url ?? "").trim();
  return /^https?:\/\//i.test(s) ? s : "#";
}

function formatRelativeTime(isoStr) {
  if (!isoStr) return "Unknown";
  const ts = Date.parse(isoStr);
  if (Number.isNaN(ts)) return isoStr;
  const diffSec = Math.round((Date.now() - ts) / 1000);
  if (diffSec < 60) return "Just now";
  const diffMin = Math.round(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay}d ago`;
}

function formatReadableDate(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatCountdown(isoStr) {
  if (!isoStr) return "24:00:00";
  const diffMs = Math.max(0, Date.parse(isoStr) - Date.now());
  const totalSec = Math.floor(diffMs / 1000);
  const h = String(Math.floor(totalSec / 3600)).padStart(2, "0");
  const m = String(Math.floor((totalSec % 3600) / 60)).padStart(2, "0");
  const s = String(totalSec % 60).padStart(2, "0");
  return `${h}:${m}:${s}`;
}

function showToast(message) {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.remove();
  }, 3200);
}

async function fetchDashboard() {
  const res = await fetch("/api/dashboard", { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  state.payload = await res.json();
  renderAll();
}

async function triggerSync() {
  if (state.isSyncing) return;
  state.isSyncing = true;
  updateSyncButtons(true);
  try {
    const res = await fetch("/api/scrape", { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.payload = await res.json();
    renderAll();
    const run = state.payload.last_run;
    if (run?.status === "new_articles") {
      showToast(`${run.new_articles_count} new article(s) collected from the last 24h`);
    } else if (run?.status === "no_new_articles") {
      showToast("Checked sources — no new articles in the last 24h");
    } else if (run?.status === "partial_error") {
      showToast("Sync partial — one source failed; existing data preserved");
    } else if (run?.status === "error") {
      showToast("Sync error — check network connectivity in Activity");
    }
  } catch (err) {
    showToast(`Sync failed: ${err.message}`);
  } finally {
    state.isSyncing = false;
    updateSyncButtons(false);
  }
}

async function toggleBookmark(articleId) {
  try {
    const res = await fetch(`/api/articles/${encodeURIComponent(articleId)}/save`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const updated = await res.json();

    const articles = state.payload?.articles || [];
    for (const art of articles) {
      if (art.id === articleId) {
        art.is_saved = updated.is_saved;
        art.saved_at = updated.saved_at;
      }
    }
    renderAll();
    if (state.drawerArticleId === articleId) {
      renderDrawer(articleId);
    }
    showToast(updated.is_saved ? "Article saved — persists across refresh" : "Removed from saved");
  } catch (err) {
    showToast(`Failed to update bookmark: ${err.message}`);
  }
}

function updateSyncButtons(syncing) {
  const btn = document.getElementById("sync-btn");
  if (btn) {
    btn.classList.toggle("syncing", syncing);
    btn.disabled = syncing;
    btn.querySelector("span").textContent = syncing ? "Syncing..." : "Sync 24h";
  }
  ["focused-sync-btn", "sources-sync-btn", "activity-sync-btn", "banner-sync-btn", "banner-retry-btn", "empty-sync-btn"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.disabled = syncing;
  });
}

function getFilteredArticles(scopeOverride = null, sourceOverride = null, applyDashboardSearch = true) {
  const articles = state.payload?.articles || [];
  const scope = scopeOverride || state.feedScope;
  const source = sourceOverride || state.sourceFilter;
  const q = applyDashboardSearch ? state.searchQuery.trim().toLowerCase() : "";

  return articles.filter((art) => {
    if (scope === "24h" && !art.is_within_24h) return false;
    if (scope === "saved" && !art.is_saved) return false;
    if (source !== "all" && art.source_id !== source) return false;
    if (applyDashboardSearch && state.tagFilter !== "all" && !(art.tags || []).includes(state.tagFilter)) return false;
    if (q) {
      const hay = `${art.title} ${art.summary} ${art.source_name} ${(art.tags || []).join(" ")}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderAll() {
  if (!state.payload) return;
  renderHeaderCounters();
  renderRunBanner();
  renderHeroCard();
  renderAnalyticsCharts();
  renderFilterRail();
  renderFeedList();
  renderRecentDrops();
  renderHealthGauge();
  renderFocusedView();
  renderSourcesView();
  renderActivityView();
}

function renderHeaderCounters() {
  const articles = state.payload.articles || [];
  const latestCount = articles.filter((a) => a.is_within_24h).length;
  const savedCount = articles.filter((a) => a.is_saved).length;

  document.getElementById("nav-badge-latest").textContent = String(latestCount);
  document.getElementById("nav-badge-saved").textContent = String(savedCount);
  document.getElementById("saved-chip-count").textContent = String(savedCount);

  const dot = document.getElementById("bell-status-dot");
  dot.className = "status-dot";
  const status = state.payload.last_run?.status;
  if (status === "new_articles") dot.classList.add("new");
  if (status === "error" || status === "partial_error") dot.classList.add("error");
}

function renderRunBanner() {
  const banner = document.getElementById("run-banner");
  const run = state.payload.last_run;
  if (!run) {
    banner.className = "run-banner";
    banner.innerHTML = `
      <div>
        <strong>Website Source of Truth initialized.</strong>
        <span style="color: var(--text-secondary)"> No scrape cycle has run yet — click <b>Sync 24h</b> to fetch Ben's Bites &amp; The AI Rundown.</span>
      </div>
      <button class="primary-btn-sm" id="banner-sync-btn">Sync Now</button>
    `;
    document.getElementById("banner-sync-btn")?.addEventListener("click", triggerSync);
    return;
  }

  if (run.status === "new_articles") {
    banner.className = "run-banner banner-new";
    banner.innerHTML = `
      <div>
        <strong class="accent-lime">+${run.new_articles_count} new article(s)</strong>
        <span style="color: var(--text-secondary)"> surfaced in the last 24h check (${escapeHtml(formatReadableDate(run.ran_at))}).</span>
      </div>
      <span class="kicker-chip lime">Fresh Drops</span>
    `;
    return;
  }

  if (run.status === "no_new_articles") {
    banner.className = "run-banner";
    banner.innerHTML = `
      <div>
        <strong>Quiet 24h check:</strong>
        <span style="color: var(--text-secondary)"> No new articles published since last check (${escapeHtml(formatReadableDate(run.ran_at))}). Existing brought-forward &amp; saved items remain intact.</span>
      </div>
      <span class="kicker-chip">All Caught Up</span>
    `;
    return;
  }

  banner.className = "run-banner banner-error";
  banner.innerHTML = `
    <div>
      <strong style="color: var(--danger)">Source connectivity issue (${escapeHtml(run.status)}):</strong>
      <span style="color: var(--text-secondary)"> Unable to reach remote feeds from this environment. Existing saved &amp; brought-forward articles are preserved.</span>
    </div>
    <button class="primary-btn-sm" id="banner-retry-btn">Retry</button>
  `;
  document.getElementById("banner-retry-btn")?.addEventListener("click", triggerSync);
}

function renderHeroCard() {
  const articles = state.payload.articles || [];
  const latestCount = articles.filter((a) => a.is_within_24h).length;
  const savedCount = articles.filter((a) => a.is_saved).length;
  const newCount = state.payload.last_run?.new_articles_count ?? 0;

  document.getElementById("hero-latest-count").textContent = String(latestCount);
  document.getElementById("hero-new-count").textContent = `+${newCount}`;
  document.getElementById("hero-total-count").textContent = String(articles.length);
  document.getElementById("hero-saved-count").textContent = String(savedCount);

  const chip = document.getElementById("hero-status-chip");
  const run = state.payload.last_run;
  if (run?.status === "new_articles") {
    chip.textContent = "New Articles";
    chip.className = "kicker-chip lime";
  } else if (run?.status === "no_new_articles") {
    chip.textContent = "Quiet 24h";
    chip.className = "kicker-chip";
  } else if (run) {
    chip.textContent = run.status.replace("_", " ");
    chip.className = "kicker-chip";
  } else {
    chip.textContent = "Awaiting First Sync";
    chip.className = "kicker-chip";
  }

  document.getElementById("hero-next-run").textContent = formatCountdown(run?.next_run_due_at);
}

function renderAnalyticsCharts() {
  const articles = state.payload.articles || [];
  const days = [];
  const now = new Date();
  for (let i = 6; i >= 0; i--) {
    const d = new Date(now);
    d.setUTCDate(d.getUTCDate() - i);
    const key = d.toISOString().slice(0, 10);
    const label = d.toLocaleDateString(undefined, { weekday: "short" });
    const count = articles.filter((a) => (a.published_at || "").slice(0, 10) === key).length;
    days.push({ key, label, count });
  }

  const maxLine = Math.max(2, ...days.map((d) => d.count));
  const w = 310;
  const h = 148;
  const padX = 24;
  const padTop = 18;
  const padBottom = 26;
  const plotH = h - padTop - padBottom;
  const stepX = (w - padX * 2) / (days.length - 1);

  const pts = days.map((d, i) => ({
    x: padX + i * stepX,
    y: padTop + plotH - (d.count / maxLine) * plotH,
    ...d,
  }));

  let pathD = `M ${pts[0].x} ${pts[0].y}`;
  for (let i = 1; i < pts.length; i++) {
    const cx = (pts[i - 1].x + pts[i].x) / 2;
    pathD += ` C ${cx} ${pts[i - 1].y}, ${cx} ${pts[i].y}, ${pts[i].x} ${pts[i].y}`;
  }
  const areaD = `${pathD} L ${pts[pts.length - 1].x} ${padTop + plotH} L ${pts[0].x} ${padTop + plotH} Z`;

  const lineSvg = `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" aria-label="7-day ingestion pulse">
      <defs>
        <linearGradient id="pulseFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#BFF549" stop-opacity="0.32" />
          <stop offset="100%" stop-color="#BFF549" stop-opacity="0.0" />
        </linearGradient>
      </defs>
      <line x1="${padX}" y1="${padTop + plotH}" x2="${w - padX}" y2="${padTop + plotH}" stroke="rgba(255,255,255,0.08)" />
      <path d="${areaD}" fill="url(#pulseFill)" />
      <path d="${pathD}" fill="none" stroke="#BFF549" stroke-width="2.6" stroke-linecap="round" />
      ${pts
        .map(
          (p) => `
          <circle cx="${p.x}" cy="${p.y}" r="3.6" fill="#000" stroke="#BFF549" stroke-width="2">
            <title>${escapeHtml(p.label)}: ${p.count} article(s)</title>
          </circle>
          <text x="${p.x}" y="${h - 6}" text-anchor="middle" fill="#6b7280" font-size="10">${escapeHtml(p.label)}</text>
        `
        )
        .join("")}
    </svg>
  `;
  document.getElementById("line-chart-container").innerHTML = lineSvg;

  const bbCount = articles.filter((a) => a.source_id === "bens_bites").length;
  const arCount = articles.filter((a) => a.source_id === "ai_rundown").length;
  const latestCount = articles.filter((a) => a.is_within_24h).length;
  const savedCount = articles.filter((a) => a.is_saved).length;

  const bars = [
    { label: "Ben's", count: bbCount, color: "#BFF549" },
    { label: "Rundown", count: arCount, color: "#09A1AF" },
    { label: "24h", count: latestCount, color: "#8B5CF6" },
    { label: "Saved", count: savedCount, color: "#F59E0B" },
  ];
  const maxBar = Math.max(1, ...bars.map((b) => b.count));
  const bw = 240;
  const barSlot = bw / bars.length;

  const barSvg = `
    <svg viewBox="0 0 ${bw} ${h}" width="100%" height="${h}" aria-label="Source distribution">
      ${bars
        .map((b, i) => {
          const bh = Math.max(8, (b.count / maxBar) * 92);
          const x = i * barSlot + 16;
          const y = 114 - bh;
          return `
            <rect x="${x}" y="22" width="28" height="92" rx="8" fill="rgba(255,255,255,0.04)" />
            <rect x="${x}" y="${y}" width="28" height="${bh}" rx="8" fill="${b.color}" opacity="0.92">
              <title>${escapeHtml(b.label)}: ${b.count}</title>
            </rect>
            <text x="${x + 14}" y="${y - 5}" text-anchor="middle" fill="#e5e7eb" font-size="10" font-weight="600">${b.count}</text>
            <text x="${x + 14}" y="${h - 6}" text-anchor="middle" fill="#6b7280" font-size="10">${escapeHtml(b.label)}</text>
          `;
        })
        .join("")}
    </svg>
  `;
  document.getElementById("bar-chart-container").innerHTML = barSvg;
}

function renderFilterRail() {
  const articles = state.payload.articles || [];
  const counts = {
    all: articles.length,
    bens_bites: articles.filter((a) => a.source_id === "bens_bites").length,
    ai_rundown: articles.filter((a) => a.source_id === "ai_rundown").length,
  };

  const rows = [
    { id: "all", name: "All Newsletters", sub: "Combined feed", abbr: "ALL", cls: "all" },
    { id: "bens_bites", name: "Ben's Bites", sub: "Substack", abbr: "BB", cls: "bb" },
    { id: "ai_rundown", name: "The AI Rundown", sub: "Beehiiv", abbr: "AR", cls: "ar" },
  ];

  const sourceList = document.getElementById("source-filter-list");
  sourceList.innerHTML = rows
    .map(
      (r) => `
      <button class="source-row-btn ${state.sourceFilter === r.id ? "active" : ""}" data-source-filter="${r.id}">
        <span class="source-row-left">
          <span class="source-avatar ${r.cls}">${r.abbr}</span>
          <span class="source-row-meta">
            <strong>${escapeHtml(r.name)}</strong>
            <span>${escapeHtml(r.sub)}</span>
          </span>
        </span>
        <span class="source-count-pill">${counts[r.id]}</span>
      </button>
    `
    )
    .join("");

  sourceList.querySelectorAll("[data-source-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.sourceFilter = btn.dataset.sourceFilter;
      renderFilterRail();
      renderFeedList();
    });
  });

  const allTags = new Set(["all"]);
  articles.forEach((a) => (a.tags || []).forEach((t) => allTags.add(t)));
  const tagList = document.getElementById("tag-filter-list");
  tagList.innerHTML = Array.from(allTags)
    .slice(0, 10)
    .map(
      (tag) => `
      <button class="tag-chip-btn ${state.tagFilter === tag ? "active" : ""}" data-tag-filter="${escapeHtml(tag)}">
        ${escapeHtml(tag === "all" ? "All Topics" : tag)}
      </button>
    `
    )
    .join("");

  tagList.querySelectorAll("[data-tag-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.tagFilter = btn.dataset.tagFilter;
      renderFilterRail();
      renderFeedList();
    });
  });
}

function buildArticleCardHtml(art) {
  const meta = SOURCE_META[art.source_id] || { abbr: "AI", cls: "all", name: art.source_name };
  const tagsHtml = (art.tags || [])
    .slice(0, 3)
    .map((t) => `<span class="topic-tag">${escapeHtml(t)}</span>`)
    .join("");

  return `
    <article class="article-card" data-article-id="${escapeHtml(art.id)}">
      <div class="article-top">
        <div class="article-source-group">
          <span class="source-avatar ${meta.cls}" style="width:22px;height:22px;font-size:10px;border-radius:6px">${meta.abbr}</span>
          <strong>${escapeHtml(art.source_name)}</strong>
          <span>•</span>
          <span title="${escapeHtml(art.published_at)}">${escapeHtml(formatRelativeTime(art.published_at))}</span>
        </div>
        <div style="display:flex;gap:6px;align-items:center">
          ${art.is_new_in_last_run ? `<span class="badge-new">NEW</span>` : ""}
          ${art.is_within_24h ? `<span class="badge-24h">24H</span>` : ""}
        </div>
      </div>
      <button class="article-title-btn" data-open-drawer="${escapeHtml(art.id)}">${escapeHtml(art.title)}</button>
      <p class="article-summary">${escapeHtml(art.summary)}</p>
      <div class="article-bottom">
        <div class="article-tags">${tagsHtml}</div>
        <div class="article-actions">
          <button class="save-btn ${art.is_saved ? "saved" : ""}" data-save-id="${escapeHtml(art.id)}">
            ${art.is_saved ? "★ Saved" : "☆ Save"}
          </button>
          <a class="ext-link-pill" href="${escapeHtml(safeHttpUrl(art.url))}" target="_blank" rel="noopener noreferrer">Open ↗</a>
        </div>
      </div>
    </article>
  `;
}

function wireArticleCardEvents(container) {
  container.querySelectorAll("[data-save-id]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleBookmark(btn.dataset.saveId);
    });
  });
  container.querySelectorAll("[data-open-drawer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openDrawer(btn.dataset.openDrawer);
    });
  });
}

function renderFeedList() {
  const container = document.getElementById("dashboard-feed-list");
  const filtered = getFilteredArticles();

  if (!filtered.length) {
    const hasAny = (state.payload.articles || []).length > 0;
    container.innerHTML = `
      <div class="empty-state">
        <h3>${hasAny ? "No matching articles" : "Ready to scrape AI newsletters"}</h3>
        <p>${
          hasAny
            ? "Try switching between All Stored, Last 24h, or Saved, or clear your search filter."
            : "Click Sync 24h above to fetch the latest 24-hour issues from Ben's Bites and The AI Rundown."
        }</p>
        ${!hasAny ? `<button class="primary-btn-sm" id="empty-sync-btn">Sync Newsletters</button>` : ""}
      </div>
    `;
    document.getElementById("empty-sync-btn")?.addEventListener("click", triggerSync);
    return;
  }

  container.innerHTML = filtered.map(buildArticleCardHtml).join("");
  wireArticleCardEvents(container);
}

function renderRecentDrops() {
  const container = document.getElementById("recent-drops-list");
  const articles = state.payload.articles || [];
  if (!articles.length) {
    container.innerHTML = `
      <div class="empty-state" style="padding:24px 14px">
        <h3>No brought-forward issues yet</h3>
        <p>Synced articles and timestamps will appear here chronologically.</p>
      </div>
    `;
    return;
  }

  const latest = articles.filter((a) => a.is_within_24h).slice(0, 5);
  const earlier = articles.filter((a) => !a.is_within_24h).slice(0, 5);

  const renderGroup = (label, items) => {
    if (!items.length) return "";
    return `
      <div class="timeline-group-label">${escapeHtml(label)}</div>
      ${items
        .map((art) => {
          const meta = SOURCE_META[art.source_id] || { abbr: "AI", cls: "all" };
          const statusText = art.is_saved
            ? "Saved ★"
            : art.is_new_in_last_run
            ? "+ New"
            : formatRelativeTime(art.published_at);
          return `
            <div class="drop-row" data-drop-open="${escapeHtml(art.id)}">
              <div class="drop-left">
                <span class="source-avatar ${meta.cls}">${meta.abbr}</span>
                <div class="drop-text">
                  <strong>${escapeHtml(art.title)}</strong>
                  <span>${escapeHtml(art.source_name)} • ${escapeHtml(formatReadableDate(art.published_at))}</span>
                </div>
              </div>
              <span class="drop-status ${art.is_saved || art.is_new_in_last_run ? "" : "muted"}">${escapeHtml(statusText)}</span>
            </div>
          `;
        })
        .join("")}
    `;
  };

  container.innerHTML = renderGroup("Last 24 Hours", latest) + renderGroup("Brought Forward", earlier);
  container.querySelectorAll("[data-drop-open]").forEach((row) => {
    row.addEventListener("click", () => openDrawer(row.dataset.dropOpen));
  });
}

function renderHealthGauge() {
  const run = state.payload.last_run;
  const sources = run?.sources || {};
  const sourceEntries = [
    { id: "bens_bites", name: "Ben's Bites" },
    { id: "ai_rundown", name: "The AI Rundown" },
  ];

  const okCount = sourceEntries.filter((s) => sources[s.id]?.status === "ok").length;
  const scorePct = run ? Math.round((okCount / sourceEntries.length) * 100) : 0;
  const angleDeg = -90 + (scorePct / 100) * 180;

  document.getElementById("health-gauge-container").innerHTML = `
    <svg viewBox="0 0 220 124" width="210" height="118" aria-label="24h Source Health Gauge">
      <path d="M 22 104 A 88 88 0 0 1 64 29" fill="none" stroke="#f87171" stroke-width="18" stroke-linecap="butt" opacity="0.85" />
      <path d="M 68 27 A 88 88 0 0 1 110 16" fill="none" stroke="#F59E0B" stroke-width="18" opacity="0.9" />
      <path d="M 114 16 A 88 88 0 0 1 156 27" fill="none" stroke="#09A1AF" stroke-width="18" opacity="0.92" />
      <path d="M 160 29 A 88 88 0 0 1 198 104" fill="none" stroke="#BFF549" stroke-width="18" opacity="0.96" />
      <g transform="translate(110, 104) rotate(${angleDeg})">
        <polygon points="-5,0 0,-64 5,0" fill="#e5e7eb" opacity="0.9" />
        <circle cx="0" cy="0" r="8" fill="#171A20" stroke="#BFF549" stroke-width="2.5" />
      </g>
      <text x="110" y="92" text-anchor="middle" fill="#9ca3af" font-size="11">${run ? `${scorePct}% Online` : "Idle"}</text>
    </svg>
  `;

  document.getElementById("health-source-rows").innerHTML = sourceEntries
    .map((s) => {
      const meta = sources[s.id];
      const badgeCls = !meta ? "warn" : meta.status === "ok" ? "ok" : "err";
      const label = !meta
        ? "Pending"
        : meta.status === "ok"
        ? `${meta.within_24h_count} in 24h`
        : "Offline / Error";
      return `
        <div class="health-row">
          <span>${escapeHtml(s.name)}</span>
          <span class="health-badge ${badgeCls}">${escapeHtml(label)}</span>
        </div>
      `;
    })
    .join("");
}

function renderFocusedView() {
  if (state.activeView !== "latest" && state.activeView !== "saved") return;
  const isSavedView = state.activeView === "saved";
  document.getElementById("focused-title").textContent = isSavedView ? "Saved Bookmarks" : "Latest 24 Hours";
  document.getElementById("focused-subtitle").textContent = isSavedView
    ? "Bookmarked articles persisted in your website Source of Truth across refreshes"
    : "Fresh articles published within the trailing 24-hour window";

  const sourceSelect = document.getElementById("focused-source-select").value;
  const items = getFilteredArticles(isSavedView ? "saved" : "24h", sourceSelect, false);
  const grid = document.getElementById("focused-article-grid");

  if (!items.length) {
    grid.innerHTML = `
      <div class="empty-state" style="grid-column: 1/-1">
        <h3>${isSavedView ? "No saved articles yet" : "No articles in the last 24 hours"}</h3>
        <p>${
          isSavedView
            ? "Click Save on any article card to keep it permanently available across refreshes."
            : "Run a 24h sync or check All Stored on the Dashboard for previously brought-forward issues."
        }</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = items.map(buildArticleCardHtml).join("");
  wireArticleCardEvents(grid);
}

function renderSourcesView() {
  const runSources = state.payload.last_run?.sources || {};
  const cards = [
    {
      ...SOURCE_META.bens_bites,
      status: runSources.bens_bites?.status || "pending",
      detail: runSources.bens_bites?.endpoint_used || "https://bensbites.substack.com/feed",
      error: runSources.bens_bites?.error,
    },
    {
      ...SOURCE_META.ai_rundown,
      status: runSources.ai_rundown?.status || "pending",
      detail: runSources.ai_rundown?.endpoint_used || "https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml",
      error: runSources.ai_rundown?.error,
    },
    {
      id: "reddit",
      name: "Reddit AI Communities",
      abbr: "RD",
      cls: "all",
      platform: "Phase 5 Expansion (Deferred)",
      url: "https://www.reddit.com",
      status: "deferred",
      detail: "Requires OAuth API key or throttled RSS pacing (1 req/min) per Phase 1 research.",
      error: null,
    },
    {
      id: "supabase",
      name: "Supabase Cloud Sync",
      abbr: "SB",
      cls: "ar",
      platform: "Phase 5 Persistence Upgrade (Deferred)",
      url: "https://supabase.com",
      status: "deferred",
      detail: "Current Source of Truth runs locally in SQLite (data/scraperrr.db) with 1:1 Supabase-ready tables.",
      error: null,
    },
  ];

  document.getElementById("sources-cards-grid").innerHTML = cards
    .map(
      (c) => `
      <div class="source-detail-card">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <div style="display:flex;align-items:center;gap:10px">
            <span class="source-avatar ${c.cls}">${c.abbr}</span>
            <div>
              <strong>${escapeHtml(c.name)}</strong>
              <div style="font-size:12px;color:var(--text-secondary)">${escapeHtml(c.platform)}</div>
            </div>
          </div>
          <span class="health-badge ${c.status === "ok" ? "ok" : c.status === "error" ? "err" : "warn"}">${escapeHtml(c.status)}</span>
        </div>
        <div style="font-size:12.5px;color:var(--text-secondary);word-break:break-word">${escapeHtml(c.detail)}</div>
        ${c.error ? `<div style="font-size:12px;color:var(--danger)">${escapeHtml(c.error)}</div>` : ""}
      </div>
    `
    )
    .join("");
}

function renderActivityView() {
  const run = state.payload.last_run;
  const container = document.getElementById("activity-details-body");
  if (!run) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>No 24h cycle recorded yet</h3>
        <p>Trigger a sync to populate scrape run telemetry and next-run schedule.</p>
      </div>
    `;
    return;
  }

  container.innerHTML = `
    <div class="health-row"><span>Run ID</span><strong>${escapeHtml(run.run_id)}</strong></div>
    <div class="health-row"><span>Executed At</span><strong>${escapeHtml(formatReadableDate(run.ran_at))}</strong></div>
    <div class="health-row"><span>Next 24h Check Due</span><strong>${escapeHtml(formatReadableDate(run.next_run_due_at))}</strong></div>
    <div class="health-row"><span>Outcome Status</span><strong class="accent-lime">${escapeHtml(run.status)}</strong></div>
    <div class="health-row"><span>New Articles Surfaced</span><strong>${run.new_articles_count}</strong></div>
    <div class="health-row"><span>Total Stored Locally</span><strong>${(state.payload.articles || []).length}</strong></div>
    <div class="health-row"><span>Saved Bookmarks Persisted</span><strong>${(state.payload.saved_articles || []).length}</strong></div>
  `;
}

function openDrawer(articleId) {
  state.drawerArticleId = articleId;
  renderDrawer(articleId);
  document.getElementById("drawer-backdrop").classList.remove("hidden");
  document.getElementById("article-drawer").classList.remove("hidden");
}

function closeDrawer() {
  state.drawerArticleId = null;
  document.getElementById("drawer-backdrop").classList.add("hidden");
  document.getElementById("article-drawer").classList.add("hidden");
}

function renderDrawer(articleId) {
  const art = (state.payload?.articles || []).find((a) => a.id === articleId);
  if (!art) return;

  document.getElementById("drawer-source").textContent = art.source_name;
  document.getElementById("drawer-meta").textContent = `${art.author ? art.author + " • " : ""}${formatReadableDate(art.published_at)} (${formatRelativeTime(art.published_at)})`;
  document.getElementById("drawer-title").textContent = art.title;
  document.getElementById("drawer-tags").innerHTML = (art.tags || [])
    .map((t) => `<span class="topic-tag">${escapeHtml(t)}</span>`)
    .join("");

  const imgWrap = document.getElementById("drawer-image-wrap");
  const imgEl = document.getElementById("drawer-image");
  const safeImg = safeHttpUrl(art.image_url);
  if (safeImg !== "#") {
    imgEl.src = safeImg;
    imgWrap.classList.remove("hidden");
  } else {
    imgWrap.classList.add("hidden");
  }

  document.getElementById("drawer-excerpt").textContent = art.content_excerpt || art.summary;
  const saveBtn = document.getElementById("drawer-save-btn");
  saveBtn.textContent = art.is_saved ? "★ Saved in Library" : "☆ Save Article";
  saveBtn.classList.toggle("saved", Boolean(art.is_saved));
  document.getElementById("drawer-external-link").href = safeHttpUrl(art.url);
}

function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.view === viewName);
  });

  document.getElementById("view-dashboard").classList.toggle("active", viewName === "dashboard");
  document
    .getElementById("view-focused-feed")
    .classList.toggle("active", viewName === "latest" || viewName === "saved");
  document.getElementById("view-sources").classList.toggle("active", viewName === "sources");
  document.getElementById("view-activity").classList.toggle("active", viewName === "activity");

  renderFocusedView();
}

function initListeners() {
  document.querySelectorAll(".nav-pill").forEach((pill) => {
    pill.addEventListener("click", () => switchView(pill.dataset.view));
  });

  document.querySelectorAll("[data-view-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.viewJump));
  });

  document.querySelectorAll("[data-feed-scope]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-feed-scope]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.feedScope = btn.dataset.feedScope;
      renderFeedList();
    });
  });

  document.getElementById("search-input").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderFeedList();
  });

  document.getElementById("focused-source-select").addEventListener("change", renderFocusedView);

  ["sync-btn", "focused-sync-btn", "sources-sync-btn", "activity-sync-btn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", triggerSync);
  });

  document.getElementById("drawer-close-btn").addEventListener("click", closeDrawer);
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);
  document.getElementById("drawer-save-btn").addEventListener("click", () => {
    if (state.drawerArticleId) toggleBookmark(state.drawerArticleId);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDrawer();
  });

  setInterval(() => {
    const run = state.payload?.last_run;
    const el = document.getElementById("hero-next-run");
    if (el && run?.next_run_due_at) {
      el.textContent = formatCountdown(run.next_run_due_at);
    }
  }, 1000);
}

initListeners();
fetchDashboard().catch((err) => {
  showToast(`Unable to load dashboard state: ${err.message}`);
});
