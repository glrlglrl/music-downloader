(() => {
  const ICONS = {
    play: '<svg viewBox="0 0 24 24" width="19" height="19" fill="currentColor"><path d="M8 5.5v13l11-6.5-11-6.5z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" width="19" height="19" fill="currentColor"><path d="M7 5h3.5v14H7V5zm6.5 0H17v14h-3.5V5z"/></svg>',
    download: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7.5 11.5L12 16l4.5-4.5"/><path d="M5 19h14"/></svg>',
    check: '<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    disc: '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.3"/></svg>',
    moon: '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 14.5A8.5 8.5 0 019.5 3.5a8.5 8.5 0 1011 11z"/></svg>',
    sun: '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2.2M12 19.8V22M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2 12h2.2M19.8 12H22M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6"/></svg>',
    trash: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13"/></svg>',
  };

  const $ = (id) => document.getElementById(id);
  const audio = $("audioEl");
  const searchForm = $("searchForm");
  const searchInput = $("searchInput");
  const btnClearInput = $("btnClearInput");
  const btnSearch = $("btnSearch");
  const folderLabelText = $("folderLabelText");
  const sourceBtnText = $("sourceBtnText");
  const statusStrip = $("statusStrip");
  const searchingDot = $("searchingDot");
  const statusText = $("statusText");
  const btnRefresh = $("btnRefresh");
  const platformChips = $("platformChips");
  const historyBox = $("historyBox");
  const historyChips = $("historyChips");
  const songList = $("songList");
  const moreWrap = $("moreWrap");
  const btnLoadMore = $("btnLoadMore");
  const playerBar = $("playerBar");
  const playerCoverBox = $("playerCoverBox");
  const playerTitle = $("playerTitle");
  const playerArtist = $("playerArtist");
  const playerClock = $("playerClock");
  const btnPlayerToggle = $("btnPlayerToggle");
  const seekRange = $("seekRange");
  const dlCountBadge = $("dlCountBadge");
  const sheetBackdrop = $("sheetBackdrop");
  const bottomSheet = $("bottomSheet");
  const toastEl = $("toast");

  const S = {
    theme: "light",
    sources: [],
    folder: { mode: "default", label: "内部存储/Download/音乐下载", uri: "" },
    history: [],
    tracks: new Map(),      // fav_key -> track meta
    songs: [],              // current search result list
    sourceStatus: {},       // sourceId -> { count, message, next_page }
    filterSource: "",
    query: "",
    searching: false,
    expanding: false,
    es: null,
    searchId: "",
    resolving: new Map(),   // fav_key -> Promise
    loadingKey: "",         // song currently waiting to play
    playingKey: "",         // song loaded into <audio>
    playIntent: 0,
    downloads: [],
    downloadedByKey: new Map(), // fav_key -> done record
    activeDlByKey: new Map(),   // fav_key -> downloading record
    sheetKind: "",
  };

  let toastTimer = null;
  let pollTimer = null;
  let isSeeking = false;
  let paintFrame = null;

  const hasAndroid = () => typeof window.AndroidBridge !== "undefined";
  const esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => String(s || "").normalize("NFKC").toLowerCase().replace(/\s+/g, "");

  function toast(msg) {
    toastEl.textContent = String(msg || "操作失败");
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 2500);
  }

  function fmtTime(sec) {
    if (!Number.isFinite(+sec) || +sec < 0) return "00:00";
    const s = Math.floor(+sec);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  async function api(path, opts = {}) {
    const resp = await fetch("/api/" + path, opts);
    let data = {};
    try {
      data = await resp.json();
    } catch (_) {
      throw new Error("本地服务连接异常");
    }
    if (!resp.ok) throw new Error(data.error || "请求失败");
    return data;
  }

  const post = (path, body = {}) =>
    api(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

  // ==================== 2.0 Fast Cover Lazy Loader (Max 3 Concurrent) ====================
  function coverHTML(item) {
    let url = item?.cover_proxy || "";
    if (!url && item?.cover_url) url = "/api/cover?url=" + encodeURIComponent(item.cover_url);
    if (!url.startsWith("/api/cover?")) url = "";
    return `<span class="art">${ICONS.disc}${url ? `<img alt="" decoding="async" data-art="${esc(url)}">` : ""}</span>`;
  }

  function initCoverObserver() {
    const waiting = new Set();
    const loaded = new Set();
    let active = 0;

    function pump() {
      for (const img of waiting) {
        if (active >= 3) return;
        waiting.delete(img);
        if (!img.isConnected) continue;
        active++;
        const finish = (ok) => {
          if (ok && img.naturalWidth > 0) {
            if (loaded.size > 350) loaded.delete(loaded.values().next().value);
            loaded.add(img.dataset.art);
            img.classList.add("loaded");
          } else {
            img.remove();
          }
          active--;
          img.onload = img.onerror = null;
          pump();
        };
        img.onload = () => finish(true);
        img.onerror = () => finish(false);
        img.src = img.dataset.art;
      }
    }

    const io = new IntersectionObserver(
      (entries) => {
        for (const { target: img, isIntersecting } of entries) {
          if (isIntersecting) {
            io.unobserve(img);
            if (loaded.has(img.dataset.art)) {
              img.src = img.dataset.art;
              img.classList.add("loaded");
            } else {
              waiting.add(img);
            }
          }
        }
        pump();
      },
      { rootMargin: "140px 0px" }
    );

    const scan = (node, adding) => {
      if (node.nodeType !== 1) return;
      const imgs = node.matches?.("img[data-art]") ? [node] : node.querySelectorAll?.("img[data-art]") || [];
      for (const img of imgs) {
        if (adding && !img.hasAttribute("src")) {
          if (loaded.has(img.dataset.art)) {
            img.src = img.dataset.art;
            img.classList.add("loaded");
          } else {
            io.observe(img);
          }
        } else if (!adding) {
          io.unobserve(img);
          waiting.delete(img);
        }
      }
    };

    new MutationObserver((records) => {
      for (const r of records) {
        r.removedNodes.forEach((n) => scan(n, false));
        r.addedNodes.forEach((n) => scan(n, true));
      }
    }).observe(document.body, { childList: true, subtree: true });
  }

  // ==================== Background Keep-Alive Sync ====================
  function syncKeepAlive() {
    if (!hasAndroid()) return;
    const playingActive = Boolean(S.playingKey && !audio.paused);
    const dlCount = S.activeDlByKey.size;
    const active = playingActive || dlCount > 0 || Boolean(S.loadingKey);
    let title = "";
    if (playingActive) {
      const t = S.tracks.get(S.playingKey);
      title = t ? `正在播放：${t.song_name} - ${t.singers}` : "正在播放音乐";
    } else if (dlCount > 0) {
      title = `正在下载 ${dlCount} 首音乐…`;
    } else if (S.loadingKey) {
      title = "正在解析音频…";
    }
    try {
      window.AndroidBridge.setKeepAlive(active, title);
    } catch (_) {}
  }

  // ==================== Theme & Top Controls ====================
  function applyTheme(theme) {
    S.theme = theme === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = S.theme;
    $("btnTheme").innerHTML = S.theme === "dark" ? ICONS.sun : ICONS.moon;
    if (hasAndroid()) {
      try {
        window.AndroidBridge.applySystemBarTheme(S.theme === "dark");
      } catch (_) {}
    }
  }

  $("btnTheme").onclick = () => {
    const next = S.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    post("theme", { theme: next }).catch(() => {});
  };

  function updateFolderUI(info) {
    if (!info) return;
    S.folder = info;
    folderLabelText.textContent = "保存至：" + (info.label || "Download/音乐下载");
    if (S.sheetKind === "folder") openFolderSheet();
  }

  window.__onAndroidFolderChanged = (jsonStr) => {
    try {
      const info = typeof jsonStr === "string" ? JSON.parse(jsonStr) : jsonStr;
      updateFolderUI(info);
      toast("已设置下载目录：" + info.label);
    } catch (_) {}
  };

  function renderSourceButton() {
    const sel = S.sources.filter((s) => s.selected).map((s) => s.short);
    if (sel.length === S.sources.length) {
      sourceBtnText.textContent = "全部音源";
    } else if (sel.length <= 2) {
      sourceBtnText.textContent = sel.join("·") || "选音源";
    } else {
      sourceBtnText.textContent = `${sel[0]}等${sel.length}个`;
    }
  }

  // ==================== Track Memory & Downloads Map ====================
  function rememberTrack(t) {
    if (!t?.fav_key) return null;
    const prev = S.tracks.get(t.fav_key) || {};
    const merged = { ...prev, ...t };
    S.tracks.set(t.fav_key, merged);
    return merged;
  }

  function syncDownloadsState(list) {
    S.downloads = list || [];
    S.downloadedByKey.clear();
    S.activeDlByKey.clear();
    for (const d of S.downloads) {
      if (!d.fav_key) continue;
      rememberTrack(d);
      if (d.status === "downloading") {
        S.activeDlByKey.set(d.fav_key, d);
      } else if (d.status === "done" && d.exists && !S.downloadedByKey.has(d.fav_key)) {
        S.downloadedByKey.set(d.fav_key, d);
      }
    }
    const doneTotal = S.downloads.filter((d) => d.status === "done" && d.exists).length;
    const activeTotal = S.activeDlByKey.size;
    const badgeNum = activeTotal || doneTotal;
    dlCountBadge.textContent = activeTotal ? `${activeTotal}↓` : String(doneTotal);
    dlCountBadge.classList.toggle("hidden", badgeNum === 0);
    syncKeepAlive();
  }

  // ==================== Search & Relevance Ranking ====================
  function rankSongs(list, q) {
    const target = norm(q);
    const sourceOrder = S.sources.map((s) => s.id);
    const score = (t) => {
      const title = norm(t.song_name);
      const singer = norm(t.singers);
      if ([title, singer, title + singer, singer + title].includes(target)) return 0;
      if (title.includes(target) || singer.includes(target)) return 1;
      return 2;
    };
    return [...list].sort(
      (a, b) =>
        score(a) - score(b) ||
        (a.source_rank ?? 99) - (b.source_rank ?? 99) ||
        sourceOrder.indexOf(a.source) - sourceOrder.indexOf(b.source)
    );
  }

  function stopSearch(notifyBackend = true) {
    if (S.es) {
      S.es.close();
      S.es = null;
    }
    if (notifyBackend && S.searchId) {
      post("search/cancel?id=" + encodeURIComponent(S.searchId)).catch(() => {});
    }
    S.searching = false;
    btnSearch.textContent = "搜索";
    btnSearch.classList.remove("stopping");
    searchingDot.classList.add("hidden");
  }

  function startSearch(rawKw, refresh = false) {
    const kw = String(rawKw || "").trim();
    if (!kw) {
      searchInput.focus();
      return toast("请输入歌名或歌手");
    }
    stopSearch(true);
    searchInput.value = kw;
    btnClearInput.classList.toggle("hidden", !kw);
    searchInput.blur();

    S.query = kw;
    S.songs = [];
    S.sourceStatus = {};
    S.filterSource = "";
    S.searching = true;
    S.searchId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random()));

    const chosen = S.sources.filter((s) => s.selected).map((s) => s.id);
    chosen.forEach((sid) => (S.sourceStatus[sid] = { loading: true }));

    btnSearch.textContent = "停止";
    btnSearch.classList.add("stopping");
    historyBox.classList.add("hidden");
    statusStrip.classList.remove("hidden");
    searchingDot.classList.remove("hidden");
    btnRefresh.classList.add("hidden");
    $("mainScroll").scrollTop = 0;
    renderAllResults();

    const params = new URLSearchParams({
      q: kw,
      id: S.searchId,
      sources: chosen.join(","),
    });
    if (refresh) params.set("refresh", "1");

    const es = (S.es = new EventSource("/api/search?" + params.toString()));
    const schedulePaint = () => {
      if (!paintFrame) {
        paintFrame = requestAnimationFrame(() => {
          paintFrame = null;
          S.songs = rankSongs(S.songs, S.query);
          renderAllResults();
        });
      }
    };

    es.addEventListener("result", (e) => {
      const item = rememberTrack(JSON.parse(e.data));
      if (item && !S.songs.some((x) => x.fav_key === item.fav_key)) {
        S.songs.push(item);
        schedulePaint();
      }
    });

    es.addEventListener("source_done", (e) => {
      const d = JSON.parse(e.data);
      S.sourceStatus[d.source] = { count: d.count, next_page: d.next_page };
      schedulePaint();
    });

    es.addEventListener("source_error", (e) => {
      const d = JSON.parse(e.data);
      S.sourceStatus[d.source] = { error: d.message };
      schedulePaint();
    });

    es.addEventListener("done", () => {
      stopSearch(false);
      S.songs = rankSongs(S.songs, S.query);
      if (!S.history.some((h) => h.keyword === kw)) {
        S.history.unshift({ keyword: kw, count: S.songs.length });
      }
      renderAllResults();
    });

    es.onerror = () => {
      if (!S.searching) return;
      stopSearch(false);
      renderAllResults("搜索连接中断，可点刷新重试");
    };
  }

  // ==================== Rendering Song Cards ====================
  function buildSongCardHTML(t) {
    const key = t.fav_key;
    const isPlaying = S.playingKey === key && !audio.paused;
    const isPlayLoading = S.loadingKey === key;
    const activeDl = S.activeDlByKey.get(key);
    const doneDl = S.downloadedByKey.get(key);
    const isResolvingOnly = S.resolving.has(key) && !isPlayLoading && !activeDl;

    let playInner = ICONS.play;
    if (isPlayLoading) playInner = '<span class="spinner"></span>';
    else if (isPlaying) playInner = ICONS.pause;

    let dlCls = "act-btn btn-dl";
    let dlInner = ICONS.download;
    let dlTitle = "下载歌曲";
    if (activeDl) {
      dlCls += " is-busy";
      dlInner = activeDl.progress >= 5 ? `${activeDl.progress}%` : '<span class="spinner"></span>';
      dlTitle = "正在下载";
    } else if (isResolvingOnly) {
      dlCls += " is-busy";
      dlInner = '<span class="spinner"></span>';
    } else if (doneDl) {
      dlCls += " is-done";
      dlInner = ICONS.check;
      dlTitle = "已下载，点击查看";
    }

    const fmtBadge = t.ext ? `<span class="tag-fmt">${esc(t.ext)}</span>` : "";
    const sizeInfo = doneDl?.file_size || t.file_size || "";
    const durInfo = t.duration && t.duration !== "--:--" ? `<span>${esc(t.duration)}</span>` : "";

    return `<article class="song-card ${S.playingKey === key ? "is-playing" : ""}" data-key="${esc(key)}">
      ${coverHTML(t)}
      <div class="song-meta">
        <div class="song-title">${esc(t.song_name)}</div>
        <div class="song-artist">${esc(t.singers)}${t.album && t.album !== "单曲" ? " · " + esc(t.album) : ""}</div>
        <div class="song-tags">
          <span class="tag-source">${esc(t.source_label)}</span>
          ${fmtBadge}
          ${durInfo}
          ${sizeInfo ? `<span>${esc(sizeInfo)}</span>` : ""}
        </div>
      </div>
      <div class="song-actions">
        <button type="button" class="act-btn btn-play" data-act="play" aria-label="${isPlaying ? "暂停" : "播放"}">${playInner}</button>
        <button type="button" class="${dlCls}" data-act="download" title="${dlTitle}" aria-label="${dlTitle}">${dlInner}</button>
      </div>
    </article>`;
  }

  function updateSingleCard(favKey) {
    if (!favKey) return;
    const t = S.tracks.get(favKey);
    if (!t) return;
    for (const card of songList.querySelectorAll(".song-card")) {
      if (card.dataset.key === favKey) {
        card.outerHTML = buildSongCardHTML(t);
      }
    }
  }

  function moreAvailableSources() {
    return Object.entries(S.sourceStatus)
      .filter(([sid, st]) => (!S.filterSource || S.filterSource === sid) && st?.next_page)
      .map(([sid]) => sid);
  }

  function renderHistory() {
    if (S.query || !S.history.length) {
      historyBox.classList.add("hidden");
      return;
    }
    historyBox.classList.remove("hidden");
    historyChips.innerHTML = S.history
      .slice(0, 12)
      .map((h) => `<button type="button" class="h-chip" data-kw="${esc(h.keyword)}">${esc(h.keyword)}</button>`)
      .join("");
  }

  function renderPlatformChips() {
    const entries = Object.keys(S.sourceStatus);
    if (!S.query || entries.length <= 1) {
      platformChips.classList.add("hidden");
      return;
    }
    platformChips.classList.remove("hidden");
    const allChip = `<button type="button" class="p-chip ${!S.filterSource ? "active" : ""}" data-src="">全部 ${S.songs.length}</button>`;
    const rest = entries
      .map((sid) => {
        const srcObj = S.sources.find((x) => x.id === sid);
        const st = S.sourceStatus[sid] || {};
        const cnt = S.songs.filter((x) => x.source === sid).length;
        const suffix = st.error ? "无" : st.loading ? "…" : cnt;
        return `<button type="button" class="p-chip ${S.filterSource === sid ? "active" : ""} ${st.error ? "fail" : ""}" data-src="${esc(sid)}" ${st.error ? "disabled" : ""}>${esc(srcObj?.short || sid)} ${suffix}</button>`;
      })
      .join("");
    platformChips.innerHTML = allChip + rest;
  }

  function renderAllResults(errHint = "") {
    if (!S.query) {
      statusStrip.classList.add("hidden");
      platformChips.classList.add("hidden");
      moreWrap.classList.add("hidden");
      renderHistory();
      return;
    }

    const visible = S.filterSource ? S.songs.filter((t) => t.source === S.filterSource) : S.songs;
    statusStrip.classList.remove("hidden");
    statusText.textContent = S.searching
      ? `正在搜索「${S.query}」· 已找到 ${visible.length} 首`
      : errHint || `共找到 ${visible.length} 首歌曲`;
    btnRefresh.classList.toggle("hidden", S.searching);

    renderPlatformChips();

    if (visible.length) {
      songList.innerHTML = visible.map(buildSongCardHTML).join("");
    } else if (S.searching) {
      songList.innerHTML = `<div class="empty-state"><div class="empty-disc"><span class="spinner"></span></div><strong>正在检索音源…</strong><p>马上为你列出匹配歌曲</p></div>`;
    } else {
      const allFailed = Object.values(S.sourceStatus).length > 0 && Object.values(S.sourceStatus).every((x) => x.error);
      songList.innerHTML = `<div class="empty-state"><div class="empty-disc">${ICONS.disc}</div><strong>${
        allFailed ? "音源暂时无法连接" : "未找到相关歌曲"
      }</strong><p>${allFailed ? "请检查手机网络，或开启更多音源后刷新重试" : "可以点击右上角开启更多音源（如网易云、QQ、酷狗）再试一次"}</p></div>`;
    }

    const canMore = !S.searching && moreAvailableSources().length > 0;
    moreWrap.classList.toggle("hidden", !canMore);
    btnLoadMore.disabled = S.expanding;
    btnLoadMore.textContent = S.expanding ? "正在加载…" : "加载更多歌曲";
  }

  // ==================== On-Demand Audio Resolution ====================
  async function ensureResolved(t) {
    const key = t.fav_key;
    if (!t.pending && t.token) return t;
    if (S.resolving.has(key)) return S.resolving.get(key);

    const job = post(`resolve/${encodeURIComponent(t.token)}`)
      .then((meta) => rememberTrack(meta))
      .finally(() => {
        S.resolving.delete(key);
        updateSingleCard(key);
      });

    S.resolving.set(key, job);
    updateSingleCard(key);
    return job;
  }

  // ==================== Button 1: Click -> Wait -> Play ====================
  function updatePlayerBar() {
    const key = S.loadingKey || S.playingKey;
    const t = S.tracks.get(key);
    if (!t) {
      playerBar.classList.add("hidden");
      syncKeepAlive();
      return;
    }
    playerBar.classList.remove("hidden");
    playerCoverBox.innerHTML = coverHTML(t);
    playerTitle.textContent = t.song_name;
    playerArtist.textContent = S.loadingKey === key ? "正在获取音频，请稍候…" : t.singers;
    if (S.loadingKey === key) {
      btnPlayerToggle.innerHTML = '<span class="spinner"></span>';
    } else {
      btnPlayerToggle.innerHTML = audio.paused ? ICONS.play : ICONS.pause;
    }
    syncKeepAlive();
  }

  async function playTrack(t) {
    if (!t) return;
    const key = t.fav_key;

    // Tapping currently loading track cancels waiting
    if (S.loadingKey === key) {
      S.playIntent++;
      S.loadingKey = "";
      updateSingleCard(key);
      updatePlayerBar();
      return;
    }

    // Tapping currently active track toggles play/pause
    if (S.playingKey === key && !S.loadingKey && audio.src) {
      if (audio.paused) {
        audio.play().catch(() => toast("播放失败，请换一个版本"));
      } else {
        audio.pause();
      }
      return;
    }

    const prevKey = S.playingKey;
    const prevLoading = S.loadingKey;
    const intent = ++S.playIntent;
    S.loadingKey = key;
    updateSingleCard(prevLoading);
    updateSingleCard(prevKey);
    updateSingleCard(key);
    updatePlayerBar();

    try {
      const localRec = S.downloadedByKey.get(key);
      let streamUrl = "";
      if (localRec && localRec.exists) {
        streamUrl = `/api/local-audio/${encodeURIComponent(localRec.id)}`;
      } else {
        const resolved = await ensureResolved(t);
        if (intent !== S.playIntent) return;
        streamUrl = `/api/stream/${encodeURIComponent(resolved.token)}`;
      }

      if (intent !== S.playIntent) return;
      S.playingKey = key;
      S.loadingKey = "";
      audio.src = streamUrl;
      await audio.play();
    } catch (err) {
      if (intent !== S.playIntent) return;
      if (err?.name !== "AbortError") {
        toast(err.message || "该版本暂时无法播放，请换下一条");
      }
    } finally {
      if (intent === S.playIntent) {
        S.loadingKey = "";
        updateSingleCard(prevKey);
        updateSingleCard(key);
        updatePlayerBar();
      }
    }
  }

  function playNextInList() {
    const visible = S.filterSource ? S.songs.filter((t) => t.source === S.filterSource) : S.songs;
    const list = visible.length ? visible : S.downloads.filter((d) => d.status === "done" && d.exists);
    if (!list.length) return;
    const idx = list.findIndex((x) => x.fav_key === S.playingKey);
    const next = list[(idx + 1) % list.length];
    if (next) playTrack(S.tracks.get(next.fav_key) || rememberTrack(next));
  }

  // ==================== Button 2: Click -> Download to Selected Folder ====================
  async function downloadTrack(t) {
    if (!t) return;
    const key = t.fav_key;
    if (S.activeDlByKey.has(key)) {
      return openDownloadsSheet();
    }
    const existing = S.downloadedByKey.get(key);
    if (existing && existing.exists) {
      toast(`已下载：${existing.filename}`);
      return openDownloadsSheet();
    }
    if (!t.token) {
      return toast("会话已过期，请重新搜索这首歌");
    }

    try {
      const resolved = await ensureResolved(t);
      const res = await post("download", { token: resolved.token });
      if (res.record) {
        S.activeDlByKey.set(key, res.record);
        updateSingleCard(key);
      }
      toast(`开始下载：${t.song_name}`);
      scheduleDownloadPoll();
    } catch (err) {
      toast(err.message || "下载失败，请试试其他音源");
    }
  }

  async function pollDownloads() {
    clearTimeout(pollTimer);
    try {
      const prevActiveKeys = new Set(S.activeDlByKey.keys());
      const data = await api("downloads");
      if (data.folder) updateFolderUI(data.folder);
      syncDownloadsState(data.downloads);

      for (const key of prevActiveKeys) {
        updateSingleCard(key);
        if (!S.activeDlByKey.has(key)) {
          const done = S.downloadedByKey.get(key);
          if (done) {
            toast(`已保存：${done.filename}`);
          } else {
            const failed = S.downloads.find((d) => d.fav_key === key && d.status === "error");
            if (failed) toast(failed.message || "下载失败");
          }
        }
      }
      for (const key of S.activeDlByKey.keys()) {
        updateSingleCard(key);
      }
      if (S.sheetKind === "downloads") renderDownloadsSheetBody();
    } catch (_) {}

    if (S.activeDlByKey.size > 0) {
      pollTimer = setTimeout(pollDownloads, 700);
    }
  }

  function scheduleDownloadPoll() {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(pollDownloads, 400);
  }

  // ==================== Bottom Sheets (Sources / Folder / Downloads) ====================
  function closeSheet() {
    S.sheetKind = "";
    sheetBackdrop.classList.add("hidden");
    bottomSheet.innerHTML = "";
  }

  window.__handleAndroidBack = () => {
    if (!sheetBackdrop.classList.contains("hidden")) {
      closeSheet();
      return true;
    }
    return false;
  };

  sheetBackdrop.onclick = (e) => {
    if (e.target === sheetBackdrop) closeSheet();
  };

  function openSourcesSheet() {
    S.sheetKind = "sources";
    sheetBackdrop.classList.remove("hidden");
    bottomSheet.innerHTML = `
      <div class="sheet-head">
        <h2>选择搜索音源</h2>
        <button type="button" class="sheet-close" id="btnCloseSheet">×</button>
      </div>
      <div class="sheet-body">
        <div class="source-check-list" id="sheetSourceList">
          ${S.sources
            .map(
              (s) => `<label class="source-check-item">
                <span>${esc(s.label)}</span>
                <input type="checkbox" value="${esc(s.id)}" ${s.selected ? "checked" : ""} />
              </label>`
            )
            .join("")}
        </div>
        <button type="button" class="sheet-btn primary" id="btnSaveSources">确定${S.query ? "并重新搜索" : ""}</button>
      </div>
    `;
    $("btnCloseSheet").onclick = closeSheet;
    $("btnSaveSources").onclick = async () => {
      const checked = Array.from(bottomSheet.querySelectorAll("input:checked")).map((n) => n.value);
      if (!checked.length) return toast("请至少勾选一个音源");
      const res = await post("sources", { sources: checked });
      S.sources.forEach((s) => (s.selected = res.sources.includes(s.id)));
      renderSourceButton();
      closeSheet();
      if (S.query) startSearch(S.query, false);
    };
  }

  function openFolderSheet() {
    S.sheetKind = "folder";
    sheetBackdrop.classList.remove("hidden");
    const isCustom = S.folder.mode === "custom";
    bottomSheet.innerHTML = `
      <div class="sheet-head">
        <h2>下载保存位置</h2>
        <button type="button" class="sheet-close" id="btnCloseSheet">×</button>
      </div>
      <div class="sheet-body">
        <div class="folder-card">
          <strong>当前保存文件夹</strong>
          <span>${esc(S.folder.label)}</span>
        </div>
        <button type="button" class="sheet-btn primary" id="btnPickFolder">选择手机上的文件夹</button>
        ${isCustom ? '<button type="button" class="sheet-btn secondary" id="btnResetFolder">恢复默认 (Download/音乐下载)</button>' : ""}
        ${hasAndroid() ? '<button type="button" class="sheet-btn secondary" id="btnViewSysFiles">在手机文件管理中查看</button>' : ""}
      </div>
    `;
    $("btnCloseSheet").onclick = closeSheet;
    $("btnPickFolder").onclick = async () => {
      if (hasAndroid()) {
        window.AndroidBridge.chooseFolder();
        closeSheet();
      } else {
        const next = prompt("输入下载保存目录路径：", S.folder.label);
        if (next && next.trim()) {
          try {
            const info = await post("desktop-folder", { path: next.trim() });
            updateFolderUI(info);
            toast("已更新保存目录");
            closeSheet();
          } catch (err) {
            toast(err.message);
          }
        }
      }
    };
    if ($("btnResetFolder")) {
      $("btnResetFolder").onclick = () => {
        if (hasAndroid()) {
          const info = JSON.parse(window.AndroidBridge.resetFolder());
          updateFolderUI(info);
          toast("已恢复默认下载目录");
          closeSheet();
        }
      };
    }
    if ($("btnViewSysFiles")) {
      $("btnViewSysFiles").onclick = () => {
        window.AndroidBridge.openSystemDownloads();
        closeSheet();
      };
    }
  }

  function renderDownloadsSheetBody() {
    const box = $("dlSheetList");
    if (!box) return;
    if (!S.downloads.length) {
      box.innerHTML = `<div class="empty-state" style="padding:32px 12px"><strong>暂无下载记录</strong><p>在搜索结果中点击下载按钮，歌曲就会保存到所选文件夹</p></div>`;
      return;
    }
    box.innerHTML = S.downloads
      .map((d) => {
        const busy = d.status === "downloading";
        const err = d.status === "error";
        const sub = busy
          ? `${d.message || "下载中"} ${d.progress || 0}%`
          : err
          ? d.message
          : d.exists
          ? `${d.ext || ""} ${d.file_size || ""} · ${d.folder || ""}`
          : "文件已被移动或删除";
        return `<div class="dl-item" data-dl="${esc(d.id)}" data-key="${esc(d.fav_key)}">
          ${coverHTML(d)}
          <div class="dl-meta">
            <div class="dl-name">${esc(d.song_name)} - ${esc(d.singers)}</div>
            <div class="dl-sub">${esc(sub)}</div>
          </div>
          ${
            !busy && d.exists && d.status === "done"
              ? `<button type="button" class="act-btn btn-play" data-dl-act="play" aria-label="播放">${
                  S.playingKey === d.fav_key && !audio.paused ? ICONS.pause : ICONS.play
                }</button>`
              : ""
          }
          ${
            !busy
              ? `<button type="button" class="icon-circle" data-dl-act="remove" aria-label="移除记录">${ICONS.trash}</button>`
              : ""
          }
        </div>`;
      })
      .join("");
  }

  function openDownloadsSheet() {
    S.sheetKind = "downloads";
    sheetBackdrop.classList.remove("hidden");
    bottomSheet.innerHTML = `
      <div class="sheet-head">
        <h2>已下载歌曲</h2>
        <button type="button" class="sheet-close" id="btnCloseSheet">×</button>
      </div>
      <div class="folder-card" style="margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;gap:8px">
        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">位置：${esc(S.folder.label)}</span>
        <button type="button" class="link-btn" id="btnDlChangeDir" style="flex-shrink:0">更换目录</button>
      </div>
      <div class="sheet-body" id="dlSheetList"></div>
    `;
    $("btnCloseSheet").onclick = closeSheet;
    $("btnDlChangeDir").onclick = openFolderSheet;
    renderDownloadsSheetBody();

    $("dlSheetList").onclick = async (e) => {
      const btn = e.target.closest("[data-dl-act]");
      if (!btn) return;
      const row = btn.closest("[data-dl]");
      const dlId = row.dataset.dl;
      const favKey = row.dataset.key;
      if (btn.dataset.dlAct === "play") {
        playTrack(S.tracks.get(favKey));
        renderDownloadsSheetBody();
      } else if (btn.dataset.dlAct === "remove") {
        await api("download/" + encodeURIComponent(dlId), { method: "DELETE" });
        await pollDownloads();
      }
    };
  }

  // ==================== Event Wiring ====================
  searchInput.oninput = () => {
    btnClearInput.classList.toggle("hidden", !searchInput.value);
    if (!searchInput.value.trim() && !S.searching) {
      S.query = "";
      renderHistory();
    }
  };

  btnClearInput.onclick = () => {
    searchInput.value = "";
    btnClearInput.classList.add("hidden");
    searchInput.focus();
  };

  searchForm.onsubmit = (e) => {
    e.preventDefault();
    if (S.searching && searchInput.value.trim() === S.query) {
      stopSearch(true);
      renderAllResults();
    } else {
      startSearch(searchInput.value, false);
    }
  };

  btnRefresh.onclick = () => {
    if (S.query) startSearch(S.query, true);
  };

  $("btnSources").onclick = openSourcesSheet;
  $("btnFolderBar").onclick = openFolderSheet;
  $("btnOpenDownloads").onclick = () => {
    pollDownloads();
    openDownloadsSheet();
  };

  platformChips.onclick = (e) => {
    const chip = e.target.closest(".p-chip");
    if (!chip || chip.disabled) return;
    S.filterSource = chip.dataset.src || "";
    renderAllResults();
  };

  historyChips.onclick = (e) => {
    const chip = e.target.closest(".h-chip");
    if (chip) startSearch(chip.dataset.kw, false);
  };

  $("btnClearHistory").onclick = async () => {
    const res = await api("history", { method: "DELETE" });
    S.history = res.history || [];
    renderHistory();
  };

  songList.onclick = (e) => {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const card = btn.closest(".song-card");
    const t = S.tracks.get(card?.dataset.key);
    if (!t) return;
    if (btn.dataset.act === "play") playTrack(t);
    else if (btn.dataset.act === "download") downloadTrack(t);
  };

  btnLoadMore.onclick = async () => {
    if (S.expanding || S.searching) return;
    const srcs = moreAvailableSources();
    if (!srcs.length) return;
    S.expanding = true;
    renderAllResults();

    const jobs = await Promise.allSettled(
      srcs.map((sid) =>
        api(
          "search/more?" +
            new URLSearchParams({
              source: sid,
              q: S.query,
              page: String(S.sourceStatus[sid].next_page),
            })
        )
      )
    );

    const existing = new Set(S.songs.map((x) => x.fav_key));
    let added = 0;
    jobs.forEach((res, idx) => {
      const sid = srcs[idx];
      if (res.status !== "fulfilled") return;
      const val = res.value;
      S.sourceStatus[sid].next_page = val.next_page;
      for (const item of val.tracks || []) {
        if (!existing.has(item.fav_key)) {
          existing.add(item.fav_key);
          S.songs.push(rememberTrack(item));
          added++;
        }
      }
    });

    S.songs = rankSongs(S.songs, S.query);
    S.expanding = false;
    renderAllResults();
    if (!added) toast("没有更多歌曲了");
  };

  // ==================== Audio Element Events ====================
  function syncClock() {
    if (isSeeking) return;
    const dur = Number.isFinite(audio.duration) ? audio.duration : 0;
    const cur = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
    const pct = dur > 0 ? Math.min(100, (cur * 100) / dur) : 0;
    seekRange.value = String(pct);
    seekRange.style.setProperty("--fill", `${pct}%`);
    const fallbackDur = S.tracks.get(S.playingKey)?.duration || "00:00";
    playerClock.textContent = `${fmtTime(cur)} / ${dur > 0 ? fmtTime(dur) : fallbackDur.replace("≈", "")}`;
  }

  seekRange.oninput = () => {
    isSeeking = true;
    const pct = Number(seekRange.value) || 0;
    seekRange.style.setProperty("--fill", `${pct}%`);
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      playerClock.textContent = `${fmtTime((audio.duration * pct) / 100)} / ${fmtTime(audio.duration)}`;
    }
  };

  seekRange.onchange = () => {
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      audio.currentTime = (audio.duration * (Number(seekRange.value) || 0)) / 100;
    }
    isSeeking = false;
    syncClock();
  };

  btnPlayerToggle.onclick = () => {
    if (S.loadingKey) {
      playTrack(S.tracks.get(S.loadingKey));
      return;
    }
    const t = S.tracks.get(S.playingKey);
    if (t) playTrack(t);
  };

  $("btnPlayerNext").onclick = playNextInList;

  $("btnPlayerClose").onclick = () => {
    const old = S.playingKey;
    S.playIntent++;
    S.loadingKey = "";
    S.playingKey = "";
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    updateSingleCard(old);
    updatePlayerBar();
  };

  audio.ontimeupdate = syncClock;
  audio.onloadedmetadata = syncClock;
  audio.onplay = audio.onpause = () => {
    updateSingleCard(S.playingKey);
    updatePlayerBar();
    if (S.sheetKind === "downloads") renderDownloadsSheetBody();
  };
  audio.onended = playNextInList;
  audio.onerror = () => {
    if (!S.playingKey) return;
    toast("音频流加载失败，请试试列表中其他音源");
    updatePlayerBar();
  };

  // ==================== Bootstrap ====================
  async function boot() {
    initCoverObserver();
    try {
      const data = await api("bootstrap");
      S.sources = data.sources || [];
      S.history = data.history || [];
      applyTheme(data.theme || "light");
      updateFolderUI(data.folder);
      renderSourceButton();
      syncDownloadsState(data.downloads || []);
      renderHistory();
      if (S.activeDlByKey.size > 0) scheduleDownloadPoll();
    } catch (err) {
      toast("初始化失败：" + err.message);
    }
  }

  boot();
})();
