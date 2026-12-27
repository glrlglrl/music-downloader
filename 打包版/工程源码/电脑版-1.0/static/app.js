(() => {
  const FALLBACK_COVER =
    "data:image/svg+xml;charset=UTF-8," +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240">
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0.25" y2="1">
            <stop offset="0%" stop-color="#9e95fa"/>
            <stop offset="48%" stop-color="#f7c4b8"/>
            <stop offset="100%" stop-color="#7687f4"/>
          </linearGradient>
          <radialGradient id="sun" cx="50%" cy="44%" r="28%">
            <stop offset="0%" stop-color="#fffdf4" stop-opacity="0.96"/>
            <stop offset="60%" stop-color="#ffe7c7" stop-opacity="0.5"/>
            <stop offset="100%" stop-color="#ffe7c7" stop-opacity="0"/>
          </radialGradient>
        </defs>
        <rect width="240" height="240" fill="url(#sky)"/>
        <circle cx="120" cy="104" r="56" fill="url(#sun)"/>
        <circle cx="120" cy="104" r="22" fill="#fffaf0" opacity="0.95"/>
        <path d="M0 154 Q58 118 122 142 T240 144 L240 240 L0 240 Z" fill="#6b66ba" opacity="0.42"/>
        <path d="M0 178 Q78 154 152 174 T240 168 L240 240 L0 240 Z" fill="#4b4a96" opacity="0.5"/>
      </svg>`
    );

  const state = {
    activeTab: "search",
    sources: [],
    downloadDir: "",
    searchResults: [],
    history: [],
    favorites: [],
    downloads: [],
    isSearching: false,
    eventSource: null,
    playing: null,
    tokenDownloads: {},
    lastVolume: 0.85,
  };

  const $ = (id) => document.getElementById(id);
  const audioEl = $("audioEl");
  const searchForm = $("searchForm");
  const searchInput = $("searchInput");
  const clearInputBtn = $("clearInputBtn");
  const searchBtn = $("searchBtn");
  const searchBtnLabel = $("searchBtnLabel");
  const resultsCountText = $("resultsCountText");
  const searchingPill = $("searchingPill");
  const searchResultsList = $("searchResultsList");
  const sourcePickerBtn = $("sourcePickerBtn");
  const sourceSummaryText = $("sourceSummaryText");
  const sourcePopover = $("sourcePopover");
  const sourceOptions = $("sourceOptions");
  const downloadsList = $("downloadsList");
  const downloadDirText = $("downloadDirText");
  const dlBadge = $("dlBadge");
  const statFavCount = $("statFavCount");
  const statDlCount = $("statDlCount");
  const historyList = $("historyList");
  const favoritesList = $("favoritesList");
  const favoritesSubtitle = $("favoritesSubtitle");
  const miniPlayer = $("miniPlayer");
  const playerCoverWrap = $("playerCoverWrap");
  const playerCover = $("playerCover");
  const playerTitle = $("playerTitle");
  const playerArtist = $("playerArtist");
  const playerToggleBtn = $("playerToggleBtn");
  const playerToggleIcon = $("playerToggleIcon");
  const playerSeek = $("playerSeek");
  const playerCurrentTime = $("playerCurrentTime");
  const playerDuration = $("playerDuration");
  const playerVolume = $("playerVolume");
  const volumeToggleBtn = $("volumeToggleBtn");
  const volumeIcon = $("volumeIcon");
  const playerCloseBtn = $("playerCloseBtn");
  const toastEl = $("toast");

  let toastTimer = null;
  let dlPollTimer = null;
  let isSeeking = false;

  // ==================== Helpers ====================
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 2400);
  }

  function formatSec(sec) {
    if (!Number.isFinite(sec) || sec < 0) return "00:00";
    const s = Math.floor(sec);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function formatSpeed(bps) {
    if (!bps || bps <= 0) return "";
    if (bps >= 1024 * 1024) return `${(bps / 1024 / 1024).toFixed(1)} MB/s`;
    return `${(bps / 1024).toFixed(0)} KB/s`;
  }

  function coverSrc(item) {
    return item.cover_proxy || FALLBACK_COVER;
  }

  function setRangeFill(el, pct) {
    const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    el.style.setProperty("--fill", `${clamped}%`);
  }

  function updateSidebarStats() {
    if (statFavCount) statFavCount.textContent = String(state.favorites.length);
    if (statDlCount) {
      const doneCount = state.downloads.filter((d) => d.status === "done").length;
      statDlCount.textContent = String(doneCount);
    }
  }

  // ==================== Window Controls (pywebview) ====================
  function hasPywebview() {
    return Boolean(window.pywebview && window.pywebview.api);
  }

  function initWindowControls() {
    $("btnMinimize").addEventListener("click", () => {
      if (hasPywebview()) window.pywebview.api.minimize();
    });
    $("btnMaximize").addEventListener("click", () => {
      if (hasPywebview()) window.pywebview.api.toggle_maximize();
    });
    $("btnClose").addEventListener("click", () => {
      if (hasPywebview()) window.pywebview.api.close();
      else window.close();
    });
  }

  // ==================== Navigation ====================
  function switchTab(tab) {
    if (state.activeTab === "lyrics" && tab !== "lyrics") lyricRequest?.abort();
    state.activeTab = tab;
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    document.querySelectorAll(".view").forEach((v) => {
      v.classList.toggle("active", v.id === `view-${tab}`);
    });
    if (tab === "search") renderSearchResults();
    if (tab === "downloads") refreshDownloads();
    if (tab === "history") refreshHistory();
    if (tab === "favorites") refreshFavorites();
  }

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // ==================== Sources Picker ====================
  function renderSources() {
    const selected = state.sources.filter((s) => s.selected);
    const names = selected.map((s) => s.short);
    if (names.length === 0) {
      sourceSummaryText.textContent = "选择音源";
    } else if (names.length === state.sources.length) {
      sourceSummaryText.textContent = `音源：全部 (${names.length})`;
    } else if (names.length > 3) {
      sourceSummaryText.textContent = `音源：${names.slice(0, 2).join("、")} 等 ${names.length} 个`;
    } else {
      sourceSummaryText.textContent = `音源：${names.join("、")}`;
    }

    sourceOptions.innerHTML = state.sources
      .map(
        (s) => `
        <label class="source-chip">
          <input type="checkbox" value="${esc(s.id)}" ${s.selected ? "checked" : ""} />
          <span>${esc(s.label)}</span>
        </label>
      `
      )
      .join("");

    sourceOptions.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        const checked = Array.from(sourceOptions.querySelectorAll("input:checked")).map((i) => i.value);
        if (checked.length === 0) {
          cb.checked = true;
          showToast("请至少保留一个音源");
          return;
        }
        state.sources.forEach((s) => {
          s.selected = checked.includes(s.id);
        });
        renderSources();
        try {
          await fetch("/api/sources", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sources: checked }),
          });
        } catch (_) {}
      });
    });
  }

  sourcePickerBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    sourcePopover.classList.toggle("hidden");
  });

  document.addEventListener("click", (e) => {
    if (!sourcePopover.contains(e.target) && !sourcePickerBtn.contains(e.target)) {
      sourcePopover.classList.add("hidden");
    }
  });

  // ==================== Search (SSE Streaming) ====================
  function buildSkeletonHTML() {
    const one = `
      <div class="skeleton-card">
        <div class="skel skel-cover"></div>
        <div class="skel-body">
          <div class="skel skel-title"></div>
          <div class="skel skel-line"></div>
          <div class="skel skel-line short"></div>
        </div>
        <div class="skel-actions">
          <div class="skel skel-circle"></div>
          <div class="skel skel-pill"></div>
        </div>
      </div>`;
    return one + one;
  }

  // Search and artist navigation share cards, but use independent catalog queries.
  let mode = "song";
  let view = "song";
  let query = "";
  let generation = 0;
  let requestId, controller, previous, artist, listing;
  let artistSource = "";
  let versionItem = null;
  const artistSources = $("artistSources");
  const sourceName = id => state.sources.find(s => s.id === id)?.label || "";

  function renderArtistSources() {
    const choices = [{id:"",short:"全部平台"}, ...state.sources.filter(s => s.artists)];
    artistSources.innerHTML = choices.map(s =>
      `<button type="button" data-platform="${esc(s.id)}" aria-pressed="${s.id === artistSource}">${esc(s.short)}</button>`
    ).join("");
    artistSources.querySelectorAll("button").forEach(btn => btn.onclick = () => {
      if (artistSource === btn.dataset.platform && view === "artist" && !pageError) return;
      artistSource = btn.dataset.platform;
      if (searchInput.value.trim()) startSearch(searchInput.value, "artist");
      else { renderArtistSources(); searchInput.focus(); }
    });
  }
  let statusBySource = {};
  let pageError = "";
  let requestedPage = 1;
  const scroller = $("viewsScroll");
  const banner = $("artistBanner");
  const pager = $("catalogPager");
  const footer = $("catalogFooter");
  const sourceStatus = $("sourceStatus");
  const normalize = (s) => s.trim().toLowerCase().replace(/\s+/g, "");

  function chooseMode(kind) {
    mode = kind;
    document.querySelectorAll("[data-kind]").forEach(btn => {
      btn.setAttribute("aria-pressed", String(btn.dataset.kind === kind));
    });
    searchInput.placeholder = mode === "artist" ? "输入歌手名，查看歌手主页" : "输入歌名 / 歌手 / 关键词，按回车搜索";
    $("sourcePickerBtn").parentElement.classList.toggle("hidden", kind === "artist" || view === "versions");
    artistSources.classList.toggle("hidden", kind !== "artist" || view === "profile");
    if (kind === "artist") renderArtistSources();
    $("sourcePopover").classList.add("hidden");
  }

  function setBusy(busy) {
    state.isSearching = busy;
    searchingPill.classList.toggle("hidden", !busy);
    searchBtnLabel.textContent = busy ? "停止" : "搜索";
    searchBtn.classList.toggle("is-stopping", busy);
  }

  function stopSearch(cancel = true) {
    generation++;
    if (state.eventSource) {
      state.eventSource.close();
      state.eventSource = null;
      if (cancel) fetch(`/api/search/cancel?id=${requestId}`, {method:"POST"}).catch(() => {});
    }
    if (controller) controller.abort();
    controller = null;
    setBusy(false);
  }

  function updateResultsCount() {
    if (view === "profile") {
      resultsCountText.textContent = "歌手主页";
    } else if (view === "artist") {
      const label = artistSource ? sourceName(artistSource) + " · 歌手" : "各平台匹配歌手";
      resultsCountText.textContent = label + (listing ? " · " + listing.total + " 条" : "");
    } else if (view === "versions") {
      resultsCountText.textContent = `其他平台版本 · ${state.searchResults.length} 条`;
    } else {
      resultsCountText.textContent = `搜索结果 (${state.searchResults.length} 条)`;
    }
  }

  function portrait(a) {
    const url = a.cover ? "/api/cover?url=" + encodeURIComponent(a.cover) : FALLBACK_COVER;
    return `<img class="portrait" src="${esc(url)}" alt="" loading="lazy" onerror="this.onerror=null;this.src='${FALLBACK_COVER}'">`;
  }

  function renderHeader() {
    updateResultsCount();
    const songs = view === "song" && !!query;
    const aggregate = view === "artist" && !artistSource;
    $("backToResults").classList.toggle("hidden", !previous);
    $("backToResults").textContent = previous?.tab === "favorites" ? "‹ 返回收藏" :
      previous?.tab === "downloads" ? "‹ 返回下载" : previous?.view === "profile" ? "‹ 返回歌手主页" : "‹ 返回搜索";
    $("refreshResults").classList.toggle("hidden", !query || state.isSearching);
    sourceStatus.innerHTML = songs || aggregate || view === "versions" ? state.sources.map(s => {
      const result = statusBySource[s.id];
      if (!result) return "";
      const note = result.message || (result.count != null ? (result.count ? result.count + " 条" : "无结果") : "检索中");
      return `<span class="${result.message ? "failed" : ""}" title="${result.cached ? "来自 5 分钟内的缓存" : esc(s.label)}">${esc(s.short)} · ${esc(note)}</span>`;
    }).join("") : "";
    if (aggregate && listing?.artists.length && !state.isSearching) {
      sourceStatus.insertAdjacentHTML("beforeend", "<span>选择单个平台可查看更多</span>");
    }
    sourceStatus.classList.toggle("hidden", !sourceStatus.innerHTML);
    banner.innerHTML = "";
    if (view === "profile") {
      banner.innerHTML = `<div class="profile-head">${portrait(artist)}
        <div><h2>${esc(listing?.name || artist.name)}</h2>
        <p>${esc(sourceName(artist.source))} · 全部歌曲${listing ? " " + listing.total + " 首" : ""}</p></div></div>`;
    } else if (view === "versions") {
      banner.innerHTML = `<div class="version-summary">《${esc(versionItem.song_name)}》 · ${esc(versionItem.singers)}
        <span>已排除${esc(versionItem.source_label || sourceName(versionItem.source))}，优先显示同歌手版本</span></div>`;
    } else if (songs) {
      const hit = state.searchResults.find(t => t.artist && normalize(t.artist.name) === normalize(query));
      if (hit) {
        banner.innerHTML = `<button class="artist-hit" type="button">${portrait(hit.artist)}<strong>${esc(hit.artist.name)}</strong>
            <span>${esc(hit.source_label)} · 查看歌手主页 &nbsp; ›</span></button>`;
        banner.firstElementChild.onclick = () => openArtist(hit.artist);
      }
    }
    const pages = listing?.size ? Math.ceil(listing.total / listing.size) : 0;
    for (const target of [pager, footer]) {
      target.innerHTML = "";
      if (pages < 2) continue;
      const page = listing.page;
      target.innerHTML = `<form class="pager-form">
        <span>${(page-1)*listing.size+1}–${Math.min(page*listing.size,listing.total)} / ${listing.total}</span>
        <button type="button" data-go="${page-1}" ${page<=1 ? "disabled" : ""}>上一页</button>
        <label>第 <input type="number" aria-label="页码" min="1" max="${pages}" value="${page}" required> / ${pages} 页</label>
        <button type="submit">跳转</button>
        <button type="button" data-go="${page+1}" ${page>=pages ? "disabled" : ""}>下一页</button></form>`;
      target.querySelectorAll("[data-go]").forEach(btn => btn.onclick = () => loadPage(Number(btn.dataset.go)));
      target.querySelector("form").onsubmit = e => {
        e.preventDefault();
        loadPage(Number(target.querySelector("input").value));
      };
    }
    searchResultsList.classList.toggle("profile-tracks", view === "profile");
    searchResultsList.classList.toggle("artist-grid", view === "artist" && !!listing?.artists.length);
  }

  function renderArtistList() {
    searchResultsList.innerHTML = listing.artists.map(a => `
      <button class="artist-card" data-source="${esc(a.source)}" type="button" title="查看${esc(sourceName(a.source))} · ${esc(a.name)}的主页">
        ${portrait(a)}
        <span><strong>${esc(a.name)}</strong><small>${esc(sourceName(a.source))}${a.count == null ? "" : " · 约 " + a.count + " 首"}</small></span>
        <b aria-hidden="true">›</b>
      </button>`).join("");
    searchResultsList.querySelectorAll(".artist-card").forEach((btn,i) => {
      btn.onclick = () => openArtist(listing.artists[i]);
    });
  }

  function snapshot() {
    return {query, view, mode, listing, artistSource, artist, statusBySource, versionItem, previous,
      tab:state.activeTab, tracks:state.searchResults, scroll:scroller.scrollTop, busy:state.isSearching, requestedPage,
      input:searchInput.value, pageError};
  }

  function openArtist(a) {
    previous = snapshot();
    artist = a;
    view = "profile";
    chooseMode("artist");
    searchInput.value = a.name;
    loadPage(1);
  }

  $("backToResults").onclick = () => {
    if (!previous) return;
    stopSearch();
    const saved = previous;
    ({query, view, listing, statusBySource, artist, artistSource, versionItem, previous, requestedPage, pageError} = saved);
    chooseMode(saved.mode);
    searchInput.value = saved.input;
    clearInputBtn.classList.toggle("hidden", !saved.input);
    state.searchResults = saved.tracks;
    if (saved.tab !== "search") switchTab(saved.tab);
    if (saved.busy && saved.tab === "search") {
      if (view === "profile") return loadPage(requestedPage);
      return startSearch(query, view, false, versionItem);
    }
    const favorites = new Set(state.favorites.map(item => item.fav_key));
    state.searchResults.forEach(t => t.is_favorite = favorites.has(t.fav_key));
    renderHeader();
    renderSearchResults();
    scroller.scrollTop = saved.scroll;
  };

  async function loadPage(page, refresh = false) {
    stopSearch();
    const current = generation;
    requestedPage = page;
    listing = null;
    state.searchResults = [];
    pageError = "";
    controller = new AbortController();
    setBusy(true);
    scroller.scrollTop = 0;
    renderHeader();
    renderSearchResults();
    const params = new URLSearchParams({page, source:artist?.source || artistSource});
    if (refresh) params.set("refresh","1");
    if (!artist) params.set("q", query);
    const url = artist ? `/api/artists/${encodeURIComponent(artist.id)}/songs?${params}` : `/api/artists?${params}`;
    try {
      const resp = await fetch(url, {signal:controller.signal});
      const data = await resp.json();
      if (generation !== current) return;
      if (!resp.ok) throw new Error(data.error || "曲库暂不可用");
      listing = data;
      state.searchResults = data.tracks || [];
      if (view === "artist" && page === 1) refreshHistory();
    } catch (err) {
      if (generation !== current) return;
      pageError = err.message || "曲库连接失败";
    }
    controller = null;
    setBusy(false);
    renderHeader();
    renderSearchResults();
  }

  function compareTracks(q, activeIds) {
    const performers = s => normalize(s).split(/[,，、&/]/).filter(Boolean);
    const target = versionItem ? performers(versionItem.singers) : [];
    const match = t => {
      const name = normalize(t.song_name), singer = normalize(t.singers), word = normalize(q);
      if (versionItem) {
        const credits = performers(singer);
        const overlap = target.filter(s => credits.includes(s)).length;
        const rank = overlap === target.length && overlap === credits.length ? 0 : overlap ? 1 : 2;
        return rank * 2 + (name === word ? 0 : 1);
      }
      if ([name, singer, name+singer, singer+name].includes(word)) return 0;
      return name.includes(word) || singer.includes(word) ? 1 : 2;
    };
    return (a,b) => match(a) - match(b) || a.source_rank - b.source_rank
      || activeIds.indexOf(a.source) - activeIds.indexOf(b.source) || a.fav_key.localeCompare(b.fav_key);
  }

  function openVersions(item) {
    if (state.activeTab === "lyrics") returnFromLyrics();
    if (state.activeTab !== "search" || view !== "versions") previous = snapshot();
    if (state.activeTab !== "search") switchTab("search");
    startSearch(item.song_name, "versions", false, item);
  }

  function mergeArtists() {
    const ranked = [];
    for (const source of state.sources) {
      const batch = statusBySource[source.id]?.artists || [];
      batch.forEach((a, i) => ranked.push({a, rank:i, exact:normalize(a.name) === normalize(query)}));
    }
    ranked.sort((a,b) => b.exact - a.exact || a.rank - b.rank);
    listing = {artists:ranked.map(entry => entry.a), total:ranked.length};
  }

  function startSearch(keyword, kind = "song", refresh = false, original = null) {
    const q = (keyword || "").trim();
    if (!q) {
      showToast(kind === "artist" ? "请输入歌手名" : "请输入歌名、歌手或关键词");
      searchInput.focus();
      return;
    }
    stopSearch();
    view = kind;
    versionItem = original;
    chooseMode(kind === "versions" ? "song" : kind);
    if (!original) previous = null;
    listing = artist = null;
    statusBySource = {};
    pageError = "";
    query = q;
    searchInput.value = q;
    clearInputBtn.classList.remove("hidden");
    if (kind === "artist" && artistSource) return loadPage(1, refresh);
    scroller.scrollTop = 0;
    state.searchResults = [];
    setBusy(true);
    renderHeader();
    renderSearchResults();

    const activeIds = state.sources.filter(s => original ? s.id !== original.source : s.selected).map(s => s.id);
    requestId = crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
    const params = new URLSearchParams({q, kind, id:requestId, sources:activeIds.join(",")});
    if (original) {
      params.set("exclude", original.source || original.fav_key?.split(":")[0] || "");
      if (original.singers && original.singers !== "未知歌手") params.set("singer", original.singers.split(/[,、，&/]/)[0].trim());
    }
    if (refresh) params.set("refresh","1");
    const es = new EventSource(`/api/search?${params}`);
    state.eventSource = es;
    const current = generation;
    let frame = null;
    function flush() {
      frame = null;
      if (generation !== current) return;
      if (kind === "artist") {
        mergeArtists();
        renderHeader();
        renderSearchResults();
        return;
      }
      state.searchResults.sort(compareTracks(q, activeIds));
      renderHeader();
      if (!state.searchResults.length) return;
      // Move existing cards rather than re-requesting cover art for every streamed batch.
      const cards = new Map([...searchResultsList.querySelectorAll(".song-card")].map(el => [el.dataset.token,el]));
      state.searchResults.forEach((t, i) => {
        const node = cards.get(t.token) || appendSearchCard(t, true);
        const place = searchResultsList.children[i];
        if (place !== node) searchResultsList.insertBefore(node, place || null);
      });
    }
    for (const name of ["source_start", "source_done", "source_error", "result"]) {
      es.addEventListener(name, ev => {
        if (generation !== current) return;
        const data = JSON.parse(ev.data);
        if (name === "result") state.searchResults.push(data);
        else statusBySource[data.source] = data;
        if (!frame) frame = requestAnimationFrame(flush);
      });
    }
    function finish(error) {
      if (generation !== current) return;
      if (frame) cancelAnimationFrame(frame);
      flush();
      stopSearch(false);
      if (error) {
        for (const entry of Object.values(statusBySource)) {
          if (entry.count == null && !entry.message) entry.message = "连接中断";
        }
        pageError = "搜索连接中断";
        showToast("搜索连接中断，可点击刷新重试");
      } else if (Object.values(statusBySource).length && Object.values(statusBySource).every(s => s.message)) {
        pageError = "本次查询的平台均暂不可用";
      }
      renderHeader();
      if (!state.searchResults.length) renderSearchResults();
      refreshHistory();
    }
    es.addEventListener("done", () => finish(false));
    es.onerror = () => finish(true);
  }

  function refreshResults() {
    if (view === "profile" || (view === "artist" && artistSource)) return loadPage(requestedPage, true);
    startSearch(query, view, true, versionItem);
  }
  $("refreshResults").onclick = refreshResults;
  document.querySelectorAll("[data-kind]").forEach(btn => btn.onclick = () => {
    const kind = btn.dataset.kind;
    if (kind === mode) return;
    chooseMode(kind);
    if (searchInput.value.trim()) startSearch(searchInput.value, kind);
    else searchInput.focus();
  });
  searchForm.addEventListener("submit", e => {
    e.preventDefault();
    if (state.isSearching && searchBtnLabel.textContent === "停止") {
      stopSearch();
      const order = state.sources.map(s => s.id);
      state.searchResults.sort(compareTracks(query, order));
      for (const entry of Object.values(statusBySource)) {
        if (entry.count == null && !entry.message) entry.message = "已停止";
      }
      pageError = "已停止搜索";
      renderHeader();
      renderSearchResults();
      return;
    }
    startSearch(searchInput.value, mode);
  });
  searchInput.addEventListener("input", () => {
    clearInputBtn.classList.toggle("hidden", !searchInput.value);
    if (state.isSearching) searchBtnLabel.textContent = searchInput.value.trim() === query ? "停止" : "搜索";
  });
  clearInputBtn.addEventListener("click", () => {
    searchInput.value = "";
    clearInputBtn.classList.add("hidden");
    searchInput.focus();
  });

  // ==================== Card Rendering ====================
  function buildSongCardHTML(item, mode = "search", animate = false) {
    const playKey = mode === "search" ? `stream:${item.token}` : `fav:${item.fav_key}`;
    const isThisPlaying = state.playing && state.playing.key === playKey && !audioEl.paused;
    const dlInfo = item.token ? state.tokenDownloads[item.token] : null;
    const isFav = mode === "favorite" ? true : Boolean(item.is_favorite);

    let dlBtnClass = "dl-pill-btn";
    let dlBtnInner = `
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 4v11"/>
        <path d="M7.5 11.5L12 16l4.5-4.5"/>
        <path d="M5 19h14"/>
      </svg>`;
    let dlCaption = "下载";

    if (dlInfo && dlInfo.status === "downloading") {
      dlBtnClass += " downloading";
      dlBtnInner = `${dlInfo.progress || 0}%`;
      dlCaption = "下载中";
    } else if (dlInfo && dlInfo.status === "done") {
      dlBtnClass += " done";
      dlBtnInner = `
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
          <path d="M5 13l4 4L19 7"/>
        </svg>`;
      dlCaption = "已下载";
    }

    const playIcon = isThisPlaying
      ? `<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><rect x="6" y="5" width="4" height="14" rx="1.2"/><rect x="14" y="5" width="4" height="14" rx="1.2"/></svg>`
      : `<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" style="margin-left:2px"><path d="M7.5 5.2v13.6L19 12 7.5 5.2z"/></svg>`;

    const heartIcon = isFav
      ? `<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M12 20.5l-1.35-1.23C5.8 14.88 3 12.34 3 9.15 3 6.58 5.02 4.6 7.55 4.6c1.45 0 2.84.68 3.75 1.75h1.4c.91-1.07 2.3-1.75 3.75-1.75C18.98 4.6 21 6.58 21 9.15c0 3.19-2.8 5.73-7.65 10.12L12 20.5z"/></svg>`
      : `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M12 20.2l-1.3-1.2C5.9 14.7 3.2 12.2 3.2 9.1 3.2 6.6 5.1 4.7 7.6 4.7c1.4 0 2.8.7 3.6 1.7h1.6c.8-1 2.2-1.7 3.6-1.7 2.5 0 4.4 1.9 4.4 4.4 0 3.1-2.7 5.6-7.5 9.9L12 20.2z"/></svg>`;

    return `
      <article class="song-card ${isThisPlaying ? "is-playing" : ""}" style="${animate ? "" : "animation:none"}" data-token="${esc(item.token || "")}" data-fav-key="${esc(item.fav_key || "")}">
        <div class="cover-frame" data-action="play" title="${isThisPlaying ? "暂停播放" : "点击试听"}">
          <img class="song-cover" loading="lazy" decoding="async" fetchpriority="low" src="${esc(coverSrc(item))}" alt="${esc(item.song_name)}" onerror="this.onerror=null;this.src='${FALLBACK_COVER}'" />
          <div class="cover-play-overlay">
            <span class="cover-play-pill">${playIcon}</span>
          </div>
          ${
            isThisPlaying
              ? `<span class="eq-badge" aria-hidden="true"><span class="eq-bar"></span><span class="eq-bar"></span><span class="eq-bar"></span></span>`
              : ""
          }
        </div>

        <div class="song-info">
          <div class="song-title-row">
            <button type="button" class="song-title" data-action="versions" title="${esc(item.song_name)} · 查找其他平台版本">${esc(item.song_name)}</button>
            ${item.lossless ? `<span class="source-tag lossless">无损</span>` : ""}
            ${item.source_label ? `<span class="source-tag">${esc(item.source_label)}</span>` : ""}
            <button type="button" class="fav-icon-btn ${isFav ? "active" : ""}" data-action="fav" title="${isFav ? "取消收藏" : "加入收藏"}">
              ${heartIcon}
            </button>
          </div>

          <div class="meta-lines">
            <div class="meta-row">
              <svg class="meta-icon" viewBox="0 0 24 24" width="14.5" height="14.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 3a3 3 0 00-3 3v5a3 3 0 006 0V6a3 3 0 00-3-3z"/>
                <path d="M19 10v1a7 7 0 01-14 0v-1M12 18v3M8.5 21h7"/>
              </svg>
              <span class="meta-label">歌手：</span>
              ${mode === "search" && view === "song" && item.singers !== "未知歌手"
                ? item.artists?.length
                  ? `<span class="meta-value">${item.artists.map((a,i) => `<button class="artist-link" type="button" data-action="artist" data-index="${i}" title="${esc(sourceName(a.source))} · 查看歌手主页">${esc(a.name)} ›</button>`).join("、")}</span>`
                  : `<button class="artist-link meta-value" type="button" data-action="artist" title="搜索歌手">${esc(item.singers)} ›</button>`
                : `<span class="meta-value" title="${esc(item.singers)}">${esc(item.singers)}</span>`}
            </div>
            <div class="meta-row">
              <svg class="meta-icon" viewBox="0 0 24 24" width="14.5" height="14.5" fill="none" stroke="currentColor" stroke-width="1.8">
                <circle cx="12" cy="12" r="8.5"/>
                <circle cx="12" cy="12" r="2.5"/>
              </svg>
              <span class="meta-label">专辑：</span>
              <span class="meta-value muted" title="${esc(item.album)}">${esc(item.album)}</span>
            </div>
          </div>

          <div class="spec-chips">
            ${resolving.has(item.token)
              ? '<span class="spec-chip pending"><span class="spinner-dot"></span>正在解析音频</span>'
              : failures.has(item.token)
              ? '<span class="spec-chip unavailable">音频暂不可用 · 可重试</span>'
              : item.pending
              ? '<span class="spec-chip pending" title="点击播放或下载时验证音频，并获取格式与大小">音频待验证</span>'
              : `            <span class="spec-chip" title="文件大小">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <ellipse cx="12" cy="6" rx="7" ry="2.6"/>
                <path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6"/>
                <path d="M5 12v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-6"/>
              </svg>
              ${esc(item.file_size)}
            </span>
            <span class="spec-chip ${item.lossless ? "format-lossless" : ""}" title="音频格式">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round">
                <path d="M4 12v0M8 8v8M12 5v14M16 9v6M20 12v0"/>
              </svg>
              ${esc(item.ext)}
            </span>
`}
            <span class="spec-chip ${item.duration === "--:--" ? "hidden" : ""}" title="歌曲时长">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="8.5"/>
                <path d="M12 7.5V12l3 1.8"/>
              </svg>
              ${esc(item.duration)}
            </span>
            <button type="button" class="text-btn lyric-btn" data-action="lyrics">歌词</button>
          </div>
        </div>

        <div class="song-actions">
          <div class="action-unit">
            <button type="button" class="play-circle-btn ${isThisPlaying ? "playing" : ""}" data-action="play" title="${isThisPlaying ? "暂停" : "播放"}">
              ${playIcon}
            </button>
            <span class="action-caption">${isThisPlaying ? "暂停" : "播放"}</span>
          </div>
          <div class="action-divider"></div>
          <div class="action-unit">
            <button type="button" class="${dlBtnClass}" data-action="download" title="下载到本地">
              ${dlBtnInner}
            </button>
            <span class="action-caption">${dlCaption}</span>
          </div>
        </div>
      </article>
    `;
  }

  function appendSearchCard(track, animate = false) {
    searchResultsList.querySelectorAll(".empty-state, .skeleton-card").forEach((el) => el.remove());
    const wrap = document.createElement("div");
    wrap.innerHTML = buildSongCardHTML(track, "search", animate).trim();
    const card = wrap.firstElementChild;
    bindCardActions(card, track, "search");
    searchResultsList.appendChild(card);
    return card;
  }

  function renderSearchResults() {
    if (view === "artist" && listing?.artists.length) return renderArtistList();
    if (query && !state.searchResults.length && !state.isSearching) {
      const empty = view === "artist" ? "没有相关歌手" : view === "versions" ? "其他平台暂未找到同名歌曲" : "没有相关歌曲";
      const retry = pageError && pageError !== "已停止搜索";
      searchResultsList.innerHTML = `<div class="empty-state"><div class="empty-title">${esc(pageError || empty)}</div>
        <div class="empty-sub">${retry ? "请稍后再试" : "试试其他关键词，或切换歌曲和歌手搜索"}</div>
        ${retry ? '<button class="soft-btn" id="retryCatalog">重试</button>' : ""}</div>`;
      if (retry) $("retryCatalog").onclick = refreshResults;
      return;
    }
    if (state.searchResults.length === 0) {
      if (state.isSearching) {
        searchResultsList.innerHTML = buildSkeletonHTML();
        return;
      }
      searchResultsList.innerHTML = `
        <div class="empty-state">
          <div class="empty-art" aria-hidden="true">
            <svg viewBox="0 0 32 32" width="32" height="32" fill="none">
              <circle cx="16" cy="16" r="11" stroke="currentColor" stroke-width="2" opacity="0.35"/>
              <path d="M13 21V11.5l9-2V19" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
              <circle cx="10.8" cy="21" r="2.3" fill="currentColor"/>
              <circle cx="19.8" cy="19" r="2.3" fill="currentColor"/>
            </svg>
          </div>
          <div class="empty-title">发现你想听的好声音</div>
          <div class="empty-sub">输入歌名或歌手实时检索，支持在线试听与无损下载（自动保存歌词与封面）</div>
          <div class="quick-tags">
            <button type="button" class="quick-tag" data-kw="稻香">稻香</button>
            <button type="button" class="quick-tag" data-kw="晴天">晴天</button>
            <button type="button" class="quick-tag" data-kw="江南">江南</button>
            <button type="button" class="quick-tag" data-kw="起风了">起风了</button>
            <button type="button" class="quick-tag" data-kw="夜曲">夜曲</button>
            <button type="button" class="quick-tag" data-kw="光年之外">光年之外</button>
          </div>
        </div>`;
      searchResultsList.querySelectorAll(".quick-tag").forEach((btn) => {
        btn.addEventListener("click", () => startSearch(btn.dataset.kw));
      });
      return;
    }

    searchResultsList.innerHTML = "";
    state.searchResults.forEach((track) => appendSearchCard(track, false));
  }

  function bindCardActions(card, item, mode) {
    card.querySelector('[data-action="versions"]').onclick = () => openVersions(item);
    card.querySelector('[data-action="lyrics"]').onclick = () => showLyrics(item, mode);
    card.querySelectorAll('[data-action="play"]').forEach((el) => {
      el.addEventListener("click", () => handlePlayItem(item, mode));
    });
    card.querySelectorAll('[data-action="artist"]').forEach(link => link.onclick = () => {
      const found = item.artists?.[Number(link.dataset.index)] || item.artist;
      if (found) openArtist(found);
      else {
        artistSource = state.sources.find(s => s.id === item.source && s.artists)?.id || "";
        startSearch(item.singers, "artist");
      }
    });
    const dlBtn = card.querySelector('[data-action="download"]');
    const favBtn = card.querySelector('[data-action="fav"]');
    if (dlBtn) {
      dlBtn.addEventListener("click", () => handleDownloadItem(item, mode));
    }
    if (favBtn) {
      favBtn.addEventListener("click", () => handleToggleFavorite(item));
    }
  }

  // ==================== Audio Playback ====================
  function updateVolumeIcon(vol) {
    if (vol <= 0.001) {
      volumeIcon.innerHTML = `<path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M16 9l5 6M21 9l-5 6"/>`;
    } else if (vol < 0.5) {
      volumeIcon.innerHTML = `<path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 9.5a3.5 3.5 0 010 5"/>`;
    } else {
      volumeIcon.innerHTML = `<path d="M11 5L6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 010 7"/><path d="M18.5 6a8.5 8.5 0 010 12"/>`;
    }
  }

  function updatePlayerButtonsUI() {
    const isPlaying = !audioEl.paused && Boolean(state.playing);
    updateLyricPosition();
    playerToggleIcon.innerHTML = isPlaying
      ? `<rect x="6" y="5" width="4" height="14" rx="1.2"/><rect x="14" y="5" width="4" height="14" rx="1.2"/>`
      : `<path d="M8 5.5v13l11-6.5-11-6.5z"/>`;
    if (playerCoverWrap) {
      playerCoverWrap.classList.toggle("active", isPlaying);
    }

    if (state.activeTab === "search" && state.searchResults.length > 0) {
      renderSearchResults();
    } else if (state.activeTab === "favorites") {
      renderFavorites();
    } else if (state.activeTab === "downloads") {
      renderDownloads();
    }
  }

  function playSource({ key, url, title, artist, cover, item, origin }) {
    if (state.playing && state.playing.key === key) {
      if (audioEl.paused) {
        audioEl.play().catch(() => showToast("播放失败，请尝试切换音源"));
      } else {
        audioEl.pause();
      }
      return;
    }
    state.playing = { key, url, title, artist, cover, item, origin };
    playerCover.src = cover || FALLBACK_COVER;
    playerCover.onerror = () => {
      playerCover.onerror = null;
      playerCover.src = FALLBACK_COVER;
    };
    playerTitle.textContent = title || "未知曲目";
    playerArtist.textContent = artist || "未知歌手";
    playerCurrentTime.textContent = "00:00";
    playerDuration.textContent = "00:00";
    playerSeek.value = 0;
    setRangeFill(playerSeek, 0);
    miniPlayer.classList.remove("hidden");

    const vol = parseFloat(playerVolume.value || "0.85");
    audioEl.src = url;
    audioEl.volume = vol;
    setRangeFill(playerVolume, vol * 100);
    updateVolumeIcon(vol);

    audioEl.play().catch(() => {
      showToast("无法在线播放该格式或链接，建议直接下载");
      updatePlayerButtonsUI();
    });
    updatePlayerButtonsUI();
  }

  const resolving = new Map();
  const failures = new Set();
  const starting = new Set();
  let playIntent = 0;

  function refreshCards() {
    if (state.activeTab === "search") renderSearchResults();
    if (state.activeTab === "favorites") renderFavorites();
  }

  async function resolveItem(item) {
    const token = item.token;
    if (!token) {
      switchTab("search");
      startSearch(`${item.song_name} ${item.singers}`);
      return false;
    }
    if (!resolving.has(token)) {
      failures.delete(token);
      const job = fetch(`/api/resolve/${encodeURIComponent(token)}`, {method:"POST"})
        .then(async resp => {
          const data = await resp.json();
          if (resp.status === 404) {
            showToast("会话已过期，正在重新搜索");
            switchTab("search");
            startSearch(`${item.song_name} ${item.singers}`);
            return false;
          }
          if (!resp.ok) throw new Error(data.error || "音频解析失败");
          for (const t of [item,...state.searchResults,...state.favorites,...(previous?.tracks || [])]) {
            if (t.token === token) Object.assign(t, data);
          }
          return true;
        }).catch(err => {
          failures.add(token);
          showToast(err.message || "音频解析失败，请换个音源");
          return false;
        }).finally(() => {
          resolving.delete(token);
          refreshCards();
        });
      resolving.set(token,job);
      refreshCards();
    }
    return resolving.get(token);
  }

  async function handlePlayItem(item, mode) {
    const intent = ++playIntent;
    const key = mode === "search" ? `stream:${item.token}` : `fav:${item.fav_key}`;
    const local = mode === "favorite" && state.downloads.find(
      d => d.fav_key === item.fav_key && d.status === "done" && d.exists
    );
    if (state.playing?.key === key && !audioEl.error) {
      playSource(state.playing);
      return;
    }
    if (!local && !(await resolveItem(item))) return;
    if (intent !== playIntent) return;
    if (audioEl.error) state.playing = null;
    playSource({
      key, url:local ? `/api/local-audio/${encodeURIComponent(local.id)}` : `/api/stream/${encodeURIComponent(item.token)}`,
      title:item.song_name, artist:item.singers, cover:coverSrc(item), item, origin:mode
    });
  }

  audioEl.addEventListener("play", updatePlayerButtonsUI);
  audioEl.addEventListener("pause", updatePlayerButtonsUI);
  audioEl.addEventListener("ended", updatePlayerButtonsUI);
  audioEl.addEventListener("loadedmetadata", () => {
    playerDuration.textContent = formatSec(audioEl.duration);
  });
  audioEl.addEventListener("timeupdate", () => {
    if (isSeeking || !audioEl.duration) return;
    const pct = (audioEl.currentTime / audioEl.duration) * 100;
    playerCurrentTime.textContent = formatSec(audioEl.currentTime);
    playerSeek.value = pct;
    setRangeFill(playerSeek, pct);
  });
  audioEl.addEventListener("error", () => {
    if (state.playing) {
      showToast("音频加载失败，可点击下载保存到本地播放");
      updatePlayerButtonsUI();
    }
  });

  playerToggleBtn.addEventListener("click", () => {
    if (!state.playing) return;
    if (audioEl.paused) audioEl.play().catch(() => {});
    else audioEl.pause();
  });

  playerSeek.addEventListener("input", () => {
    isSeeking = true;
    setRangeFill(playerSeek, playerSeek.value);
    if (audioEl.duration) {
      playerCurrentTime.textContent = formatSec((playerSeek.value / 100) * audioEl.duration);
    }
  });
  playerSeek.addEventListener("change", () => {
    if (audioEl.duration) {
      audioEl.currentTime = (playerSeek.value / 100) * audioEl.duration;
    }
    isSeeking = false;
  });

  playerVolume.addEventListener("input", () => {
    const v = parseFloat(playerVolume.value);
    audioEl.volume = v;
    if (v > 0) state.lastVolume = v;
    setRangeFill(playerVolume, v * 100);
    updateVolumeIcon(v);
  });

  volumeToggleBtn.addEventListener("click", () => {
    if (audioEl.volume > 0.001) {
      state.lastVolume = audioEl.volume;
      audioEl.volume = 0;
      playerVolume.value = 0;
      setRangeFill(playerVolume, 0);
      updateVolumeIcon(0);
    } else {
      const v = state.lastVolume || 0.85;
      audioEl.volume = v;
      playerVolume.value = v;
      setRangeFill(playerVolume, v * 100);
      updateVolumeIcon(v);
    }
  });

  playerCloseBtn.addEventListener("click", () => {
    audioEl.pause();
    ++playIntent;
    audioEl.removeAttribute("src");
    audioEl.load();
    state.playing = null;
    miniPlayer.classList.add("hidden");
    updatePlayerButtonsUI();
  });

  function playLocal(item) {
    ++playIntent;
    playSource({key:`local:${item.id}`, url:`/api/local-audio/${encodeURIComponent(item.id)}`,
      title:item.song_name, artist:item.singers, cover:coverSrc(item), item, origin:"local"});
  }

  // ==================== Lyrics ====================
  const lyricLines = $("lyricLines");
  let lyricRequest, lyricTrack, lyricReturn;
  let lineIndex = -1;
  let manualScrollUntil = 0;

  function returnFromLyrics() {
    if (!lyricReturn) return;
    switchTab(lyricReturn.tab);
    scroller.scrollTop = lyricReturn.scroll;
  }

  function isLyricTrackPlaying() {
    return !!state.playing && !!lyricTrack && (state.playing.item === lyricTrack.item ||
      (lyricTrack.item.fav_key && state.playing.item?.fav_key === lyricTrack.item.fav_key));
  }

  function updateLyricPosition(force = false) {
    if (state.activeTab !== "lyrics" || !lyricTrack) return;
    const current = isLyricTrackPlaying();
    const lines = lyricTrack.lines;
    const button = $("lyricsPlay");
    const label = current ? (audioEl.paused ? "继续播放" : "暂停播放") : "播放这首歌";
    if (!button.disabled && button.textContent !== label) button.textContent = label;
    const idx = current && lines[0]?.time != null
      ? lines.findLastIndex(line => line.time <= audioEl.currentTime) : -1;
    if (idx === lineIndex && !force) return;
    lyricLines.children[lineIndex]?.classList.remove("current");
    lineIndex = idx;
    const node = lyricLines.children[idx];
    if (!node) return;
    node.classList.add("current");
    if (performance.now() >= manualScrollUntil) {
      lyricLines.scrollTo({top:node.offsetTop + (node.offsetHeight - lyricLines.clientHeight) / 2,
        behavior:force ? "instant" : "smooth"});
    }
  }

  async function showLyrics(item, origin, refresh = false) {
    if (state.activeTab !== "lyrics") lyricReturn = {tab:state.activeTab, scroll:scroller.scrollTop};
    lyricRequest?.abort();
    const request = lyricRequest = new AbortController();
    lyricTrack = {item, origin, lines:[]};
    manualScrollUntil = 0;
    lineIndex = -1;
    switchTab("lyrics");
    scroller.scrollTop = 0;
    $("lyricsCover").onerror = () => { $("lyricsCover").onerror = null; $("lyricsCover").src = FALLBACK_COVER; };
    $("lyricsCover").src = coverSrc(item);
    $("lyricsTitle").textContent = item.song_name;
    $("lyricsArtist").textContent = [item.singers, item.source_label].filter(Boolean).join(" · ");
    $("lyricsPlay").disabled = false;
    $("lyricsVersions").onclick = () => openVersions(item);
    $("lyricsRefresh").onclick = () => showLyrics(item, origin, true);
    lyricLines.textContent = "正在查找歌词…";
    lyricLines.scrollTop = 0;
    updateLyricPosition();
    try {
      const params = new URLSearchParams({key:item.fav_key || "", refresh:refresh ? 1 : 0});
      const resp = await fetch("/api/lyrics?" + params, {signal:request.signal});
      const data = await resp.json();
      if (request.signal.aborted) return;
      if (!resp.ok) throw new Error(data.error || "歌词加载失败");
      lyricTrack.lines = data.lines;
      lyricLines.textContent = data.lines.length ? "" : "该版本暂无歌词，可试试其他平台版本";
      for (const line of data.lines) {
        const node = document.createElement(line.time == null ? "p" : "button");
        node.textContent = line.text;
        if (line.time != null) {
          node.type = "button";
          node.title = "播放时点击跳转至 " + formatSec(line.time);
          node.onclick = () => {
            if (!isLyricTrackPlaying() || !audioEl.duration) return showToast("请先播放这首歌，再点击歌词跳转");
            manualScrollUntil = 0;
            audioEl.currentTime = Math.min(line.time, audioEl.duration);
            updateLyricPosition(true);
          };
        }
        lyricLines.appendChild(node);
      }
      updateLyricPosition(true);
    } catch (err) {
      if (!request.signal.aborted) lyricLines.textContent = err.message || "歌词加载失败，请重试";
    }
  }

  $("lyricsBack").onclick = returnFromLyrics;
  $("lyricsPlay").onclick = async () => {
    const {item, origin} = lyricTrack;
    if (isLyricTrackPlaying()) return playerToggleBtn.click();
    const button = $("lyricsPlay");
    button.disabled = true;
    button.textContent = "正在准备播放…";
    try {
      if (origin === "local") playLocal(item);
      else await handlePlayItem(item, origin);
    } finally {
      if (lyricTrack.item === item) {
        button.disabled = false;
        updateLyricPosition(true);
      }
    }
  };
  $("playerLyrics").onclick = () => {
    if (state.playing) showLyrics(state.playing.item, state.playing.origin);
  };
  playerTitle.onclick = () => { if (state.playing) openVersions(state.playing.item); };
  for (const event of ["wheel", "touchstart", "pointerdown"]) {
    lyricLines.addEventListener(event, () => { manualScrollUntil = performance.now() + 4500; }, {passive:true});
  }
  audioEl.addEventListener("timeupdate", () => updateLyricPosition());
  audioEl.addEventListener("seeked", () => updateLyricPosition(true));
  window.addEventListener("resize", () => updateLyricPosition(true));
  document.addEventListener("keydown", e => {
    if (state.activeTab === "lyrics" && e.key === "Escape") returnFromLyrics();
  });

  // ==================== Downloads ====================
  async function handleDownloadItem(item, mode) {
    if (!item.token) {
      showToast("正在重新搜索以获取最新下载链接...");
      switchTab("search");
      startSearch(`${item.song_name} ${item.singers}`);
      return;
    }
    const existing = state.tokenDownloads[item.token];
    if (existing?.status === "downloading" || starting.has(item.token)) return;
    starting.add(item.token);

    try {
      if (!(await resolveItem(item))) return;
      const resp = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: item.token }),
      });
      const data = await resp.json();
      if (!resp.ok || data.error) {
        if (mode === "favorite") {
          showToast("链接已过期，正在为你重新搜索...");
          switchTab("search");
          startSearch(`${item.song_name} ${item.singers}`);
        } else {
          showToast(data.error || "下载启动失败");
        }
        return;
      }
      state.tokenDownloads[item.token] = { id: data.id, status: "downloading", progress: 0 };
      showToast(`开始下载：${item.song_name}`);
      if (state.activeTab === "search") renderSearchResults();
      startDownloadPolling();
    } catch (_) {
      showToast("网络异常，无法发起下载");
    } finally {
      starting.delete(item.token);
    }
  }

  function startDownloadPolling() {
    if (dlPollTimer) return;
    dlPollTimer = setInterval(async () => {
      await refreshDownloads(true);
      const hasActive = state.downloads.some((d) => d.status === "downloading");
      if (!hasActive) {
        clearInterval(dlPollTimer);
        dlPollTimer = null;
      }
    }, 650);
  }

  async function refreshDownloads(fromPoll = false) {
    try {
      const resp = await fetch("/api/downloads");
      const data = await resp.json();
      const prevMap = Object.fromEntries(state.downloads.map((d) => [d.id, d.status]));
      state.downloads = data.downloads || [];
      if (data.download_dir) {
        state.downloadDir = data.download_dir;
        downloadDirText.textContent = `保存路径：${state.downloadDir}`;
      }
      updateSidebarStats();

      let activeCount = 0;
      let changedSearchCard = false;
      state.downloads.forEach((d) => {
        if (d.status === "downloading") activeCount++;
        if (d.token && state.tokenDownloads[d.token]) {
          const prev = state.tokenDownloads[d.token];
          if (prev.status !== d.status || prev.progress !== d.progress) {
            state.tokenDownloads[d.token] = { id: d.id, status: d.status, progress: d.progress };
            changedSearchCard = true;
          }
        }
        if (fromPoll && prevMap[d.id] === "downloading" && d.status === "done") {
          showToast(`下载完成：${d.song_name}`);
        }
      });

      dlBadge.textContent = String(activeCount);
      dlBadge.classList.toggle("hidden", activeCount === 0);

      if (changedSearchCard && state.activeTab === "search") {
        renderSearchResults();
      }
      if (state.activeTab === "downloads") {
        renderDownloads();
      }
    } catch (_) {}
  }

  function renderDownloads() {
    if (state.downloads.length === 0) {
      downloadsList.innerHTML = `
        <div class="empty-state">
          <div class="empty-art" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 4v11"/><path d="M7.5 11.5L12 16l4.5-4.5"/><path d="M5 19h14"/>
            </svg>
          </div>
          <div class="empty-title">暂无下载记录</div>
          <div class="empty-sub">在歌曲搜索页面点击「下载」即可将音乐与歌词保存到本地</div>
        </div>`;
      return;
    }

    downloadsList.innerHTML = state.downloads
      .map((d) => {
        const playKey = `local:${d.id}`;
        const isPlaying = state.playing && state.playing.key === playKey && !audioEl.paused;
        const speedStr = d.status === "downloading" ? formatSpeed(d.speed) : "";
        const statusText =
          d.status === "downloading"
            ? `下载中 ${d.progress || 0}% ${speedStr ? "· " + speedStr : ""}`
            : d.status === "error"
            ? d.message || "下载失败"
            : `${d.ext || "MP3"} · ${d.file_size || ""} · ${d.created_at || ""}`;

        return `
          <div class="dl-card" data-dl-id="${esc(d.id)}">
            <img class="dl-cover" src="${esc(coverSrc(d))}" alt="" onerror="this.onerror=null;this.src='${FALLBACK_COVER}'" />
            <div class="dl-info">
              <button type="button" class="dl-title" data-dl-action="versions" title="查找其他平台版本">${esc(d.song_name)} — ${esc(d.singers)}</button>
              <div class="dl-sub">${esc(statusText)}</div>
              ${
                d.status === "downloading"
                  ? `<div class="dl-progress-track"><div class="dl-progress-fill" style="width:${d.progress || 0}%"></div></div>`
                  : ""
              }
            </div>
            <div class="dl-actions">
              ${
                d.status === "done" && d.exists
                  ? `<button type="button" class="text-btn" data-dl-action="lyrics">歌词</button>
                     <button type="button" class="soft-btn" data-dl-action="play">${isPlaying ? "暂停" : "播放"}</button>
                     <button type="button" class="ghost-btn" data-dl-action="reveal">定位</button>`
                  : ""
              }
              <button type="button" class="icon-del-btn" data-dl-action="remove" title="移除记录">×</button>
            </div>
          </div>
        `;
      })
      .join("");

    downloadsList.querySelectorAll(".dl-card").forEach((card) => {
      const id = card.dataset.dlId;
      const item = state.downloads.find((d) => d.id === id);
      if (!item) return;

      const playBtn = card.querySelector('[data-dl-action="play"]');
      const revealBtn = card.querySelector('[data-dl-action="reveal"]');
      const removeBtn = card.querySelector('[data-dl-action="remove"]');
      card.querySelector('[data-dl-action="versions"]').onclick = () => openVersions(item);

      if (playBtn) {
        playBtn.onclick = () => playLocal(item);
        card.querySelector('[data-dl-action="lyrics"]').onclick = () => showLyrics(item, "local");
      }
      if (revealBtn) {
        revealBtn.addEventListener("click", async () => {
          const r = await fetch(`/api/reveal-file/${encodeURIComponent(item.id)}`, { method: "POST" });
          if (!r.ok) showToast("文件不存在或已被移动");
        });
      }
      if (removeBtn) {
        removeBtn.addEventListener("click", async () => {
          await fetch(`/api/download/${encodeURIComponent(item.id)}`, { method: "DELETE" });
          await refreshDownloads();
        });
      }
    });
  }

  $("btnOpenFolder").addEventListener("click", async () => {
    await fetch("/api/open-folder", { method: "POST" });
  });

  $("btnChooseDir").addEventListener("click", async () => {
    if (hasPywebview() && window.pywebview.api.choose_download_dir) {
      const chosen = await window.pywebview.api.choose_download_dir();
      if (chosen) {
        state.downloadDir = chosen;
        downloadDirText.textContent = `保存路径：${chosen}`;
        showToast("已更新下载保存目录");
      }
      return;
    }
    const input = window.prompt("请输入新的下载保存目录路径：", state.downloadDir);
    if (input && input.trim()) {
      const r = await fetch("/api/download-dir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: input.trim() }),
      });
      const data = await r.json();
      if (r.ok && data.download_dir) {
        state.downloadDir = data.download_dir;
        downloadDirText.textContent = `保存路径：${data.download_dir}`;
        showToast("已更新下载保存目录");
      } else {
        showToast(data.error || "设置目录失败");
      }
    }
  });

  // ==================== History ====================
  async function refreshHistory() {
    try {
      const resp = await fetch("/api/history");
      const data = await resp.json();
      state.history = data.history || [];
      if (state.activeTab === "history") renderHistory();
    } catch (_) {}
  }

  function renderHistory() {
    if (state.history.length === 0) {
      historyList.innerHTML = `
        <div class="empty-state">
          <div class="empty-art" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>
            </svg>
          </div>
          <div class="empty-title">暂无搜索历史</div>
          <div class="empty-sub">你搜索过的关键词会自动记录在这里</div>
        </div>`;
      return;
    }
    historyList.innerHTML = state.history
      .map(
        (h) => `
        <div class="history-row" data-type="${h.kind === 'artist' ? 'artist' : 'song'}" data-source="${esc(h.source)}" data-kw="${esc(h.keyword)}">
          <span class="history-icon-chip" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>
            </svg>
          </span>
          <span class="history-kw">${esc(h.keyword)}</span>
          <span class="history-meta">
            <span class="history-count-chip">${h.kind === "artist" ? esc(sourceName(h.source) || "全部平台") + " · " : ""}${h.count || 0} ${h.kind === "artist" ? "条" : "首"}</span>
            <span>${esc(h.time_str || "")}</span>
          </span>
          <button type="button" class="icon-del-btn" data-del-kw="${esc(h.keyword)}" title="删除">×</button>
        </div>
      `
      )
      .join("");

    historyList.querySelectorAll(".history-row").forEach((row) => {
      row.addEventListener("click", (e) => {
        if (e.target.closest("[data-del-kw]")) return;
        const kw = row.dataset.kw;
        switchTab("search");
        if (row.dataset.type === "artist") artistSource = row.dataset.source || "";
        startSearch(kw, row.dataset.type);
      });
    });

    historyList.querySelectorAll("[data-del-kw]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const kw = btn.dataset.delKw;
        await fetch(`/api/history?keyword=${encodeURIComponent(kw)}`, { method: "DELETE" });
        await refreshHistory();
      });
    });
  }

  $("btnClearHistory").addEventListener("click", async () => {
    if (state.history.length === 0) return;
    await fetch("/api/history", { method: "DELETE" });
    await refreshHistory();
    showToast("已清空搜索历史");
  });

  // ==================== Favorites ====================
  async function handleToggleFavorite(item) {
    try {
      const resp = await fetch("/api/favorites/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item),
      });
      const data = await resp.json();
      state.favorites = data.favorites || [];
      const isFav = Boolean(data.is_favorite);
      state.searchResults.forEach((t) => {
        if (t.fav_key === item.fav_key) t.is_favorite = isFav;
      });
      updateSidebarStats();
      showToast(isFav ? `已收藏：${item.song_name}` : `已取消收藏：${item.song_name}`);
      if (state.activeTab === "search") renderSearchResults();
      if (state.activeTab === "favorites") renderFavorites();
    } catch (_) {
      showToast("操作失败");
    }
  }

  async function refreshFavorites() {
    try {
      const resp = await fetch("/api/favorites");
      const data = await resp.json();
      state.favorites = data.favorites || [];
      updateSidebarStats();
      if (state.activeTab === "favorites") renderFavorites();
    } catch (_) {}
  }

  function renderFavorites() {
    favoritesSubtitle.textContent = `共收藏 ${state.favorites.length} 首歌曲`;
    if (state.favorites.length === 0) {
      favoritesList.innerHTML = `
        <div class="empty-state">
          <div class="empty-art" style="color:#f45b7a;background:linear-gradient(145deg,#fff5f7,#ffe4ea)" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="28" height="28" fill="currentColor">
              <path d="M12 20.3l-1.35-1.23C5.8 14.68 3 12.14 3 8.95 3 6.38 5.02 4.4 7.55 4.4c1.45 0 2.84.68 3.75 1.75h1.4c.91-1.07 2.3-1.75 3.75-1.75C18.98 4.4 21 6.38 21 8.95c0 3.19-2.8 5.73-7.65 10.12L12 20.3z"/>
            </svg>
          </div>
          <div class="empty-title">还没有收藏任何歌曲</div>
          <div class="empty-sub">在搜索结果卡片中点击歌名旁的爱心图标即可加入收藏</div>
        </div>`;
      return;
    }
    favoritesList.innerHTML = "";
    state.favorites.forEach((item) => {
      const wrap = document.createElement("div");
      wrap.innerHTML = buildSongCardHTML(item, "favorite", false).trim();
      const card = wrap.firstElementChild;
      bindCardActions(card, item, "favorite");
      favoritesList.appendChild(card);
    });
  }

  // ==================== Bootstrap ====================
  async function bootstrap() {
    initWindowControls();
    chooseMode("song");
    setRangeFill(playerVolume, parseFloat(playerVolume.value) * 100);
    setRangeFill(playerSeek, 0);
    renderSearchResults();
    try {
      const resp = await fetch("/api/bootstrap");
      const data = await resp.json();
      state.sources = data.sources || [];
      renderArtistSources();
      state.downloadDir = data.download_dir || "";
      state.history = data.history || [];
      state.favorites = data.favorites || [];
      state.downloads = data.downloads || [];
      downloadDirText.textContent = `保存路径：${state.downloadDir}`;
      renderSources();
      updateSidebarStats();
      if (state.downloads.some((d) => d.status === "downloading")) {
        startDownloadPolling();
      }
    } catch (_) {
      showToast("后端服务连接失败");
    }
  }

  bootstrap();
})();
