"""
Backend service wrapping CharlesPikachu/musicdl for the minimalist GUI.
Handles:
- Concurrent catalog search and on-demand musicdl audio resolution
- Safe audio & cover proxying with HTTP Range support for smooth <audio> playback
- Chunked background downloads with real-time progress + automatic metadata/cover/lrc writing
- Lightweight JSON persistence for search history, favorites, downloads, and settings
"""
from __future__ import annotations

import copy
from concurrent.futures import Future
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import urllib3
from musicdl import musicdl as musicdl_pkg
from musicdl.modules.utils import SongInfoUtils
from music_catalog import ARTIST_SOURCES, Catalog, CatalogError, KUWO, SONG_LIMIT, artist_songs, search_artists, search_songs
from music_lyrics import fetch_lyrics, parse_lyrics

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
# Frozen (.exe): writable data/downloads live next to the exe; bundled resources live in _MEIPASS.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
STATE_FILE = DATA_DIR / "state.json"
DEFAULT_DOWNLOAD_DIR = APP_DIR / "downloads"

# Curated, reliable musicdl sources (kept compact and simple)
SUPPORTED_SOURCES: Dict[str, Dict[str, Any]] = {
    "MiguMusicClient": {"label": "咪咕音乐", "short": "咪咕", "default": True},
    "KuwoMusicClient": {"label": "酷我音乐", "short": "酷我", "default": True},
    "NeteaseMusicClient": {"label": "网易云音乐", "short": "网易云", "default": False},
    "QQMusicClient": {"label": "QQ音乐", "short": "QQ音乐", "default": False},
    "KugouMusicClient": {"label": "酷狗音乐", "short": "酷狗", "default": False},
    "GequbaoMusicClient": {"label": "歌曲宝", "short": "歌曲宝", "default": False},
}
SOURCE_ORDER: List[str] = list(SUPPORTED_SOURCES.keys())
EXT_TO_MIME: Dict[str, str] = {
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "opus": "audio/opus",
    "ape": "audio/x-ape",
}


def format_duration(raw_duration: Any, duration_s: Any = None) -> str:
    """Format duration cleanly as MM:SS (or HH:MM:SS when >= 1 hour)."""
    if duration_s is not None:
        try:
            sec = int(round(float(duration_s)))
            if sec > 0:
                h, rem = divmod(sec, 3600)
                m, s = divmod(rem, 60)
                return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
        except Exception:
            pass
    text = str(raw_duration or "").strip()
    if not text or text in {"-:-:-", "NULL", "None", "00:00:00"}:
        return "--:--"
    parts = text.split(":")
    if len(parts) == 3 and parts[0] in {"00", "0"}:
        return f"{parts[1].zfill(2)}:{parts[2].zfill(2)}"
    return text


def format_size(file_size: Any, file_size_bytes: Any = None) -> str:
    """Normalize display file size like '8.36 MB'."""
    if file_size_bytes:
        try:
            b = int(float(file_size_bytes))
            if b > 0:
                if b >= 1024 * 1024:
                    return f"{b / 1024 / 1024:.2f} MB"
                return f"{b / 1024:.1f} KB"
        except Exception:
            pass
    text = str(file_size or "").strip()
    if not text or text in {"NULL", "None"}:
        return "未知大小"
    return text


def version_title(name):
    """Remove trailing version labels for cross-platform lookup."""
    base = name.strip()
    suffix = r"\s*(?:\([^()]*\)|（[^（）]*）|【[^】]*】|\[[^\[\]]*\])$"
    while match := re.search(suffix, base):
        if not match.start():
            break
        base = base[:match.start()]
    return base.strip() or name


def same_title(a, b):
    def normal(title):
        return re.sub(r"[\W_]+", "", version_title(title).casefold()) or title
    return normal(a) == normal(b)


def safe_filename(name: str, max_len: int = 100) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "未知曲目")).strip(" .")
    return cleaned[:max_len] or "未知曲目"


def clean_field(val: Any, fallback: str = "") -> str:
    text = str(val or "").strip()
    if not text or text.upper() in {"NULL", "NONE"}:
        return fallback
    return text


# ---------------------------------------------------------------------------
# Persistent Local State (History, Favorites, Downloads, Settings)
# ---------------------------------------------------------------------------
class LocalStore:
    def __init__(self, state_path: Path = STATE_FILE):
        self._path = state_path
        self._lock = threading.Lock()
        self._state: Dict[str, Any] = {
            "download_dir": str(DEFAULT_DOWNLOAD_DIR),
            "selected_sources": [s for s in SOURCE_ORDER if SUPPORTED_SOURCES[s]["default"]],
            "history": [],
            "favorites": [],
            "downloads": [],
        }
        self._load()

    def _load(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if self._path.exists():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._state.update(loaded)
            except Exception:
                pass
        # Ensure download dir exists
        dl_dir = Path(self._state.get("download_dir") or DEFAULT_DOWNLOAD_DIR)
        try:
            dl_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            DEFAULT_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
            self._state["download_dir"] = str(DEFAULT_DOWNLOAD_DIR)
        # Validate selected sources
        valid_sources = [s for s in (self._state.get("selected_sources") or []) if s in SUPPORTED_SOURCES]
        if not valid_sources:
            valid_sources = [s for s in SOURCE_ORDER if SUPPORTED_SOURCES[s]["default"]]
        self._state["selected_sources"] = valid_sources

    def _save_locked(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    def get_download_dir(self) -> str:
        with self._lock:
            return str(self._state["download_dir"])

    def set_download_dir(self, path_str: str) -> str:
        target = Path(path_str).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._state["download_dir"] = str(target)
            self._save_locked()
            return str(target)

    def get_selected_sources(self) -> List[str]:
        with self._lock:
            return list(self._state["selected_sources"])

    def set_selected_sources(self, sources: List[str]) -> List[str]:
        valid = [s for s in sources if s in SUPPORTED_SOURCES]
        if not valid:
            valid = [SOURCE_ORDER[0]]
        with self._lock:
            self._state["selected_sources"] = valid
            self._save_locked()
            return list(valid)

    # --- Search History ---
    def add_history(self, keyword: str, count: int = 0, kind: str = "song", source: str = "") -> None:
        kw = keyword.strip()
        if not kw:
            return
        with self._lock:
            history: List[Dict[str, Any]] = self._state.setdefault("history", [])
            history = [h for h in history if h.get("keyword") != kw]
            history.insert(
                0,
                {
                    "keyword": kw,
                    "kind": kind,
                    "source": source,
                    "count": int(count),
                    "timestamp": int(time.time()),
                    "time_str": time.strftime("%Y-%m-%d %H:%M"),
                },
            )
            self._state["history"] = history[:50]
            self._save_locked()

    def get_history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._state.get("history", []))

    def delete_history(self, keyword: Optional[str] = None) -> None:
        with self._lock:
            if keyword is None:
                self._state["history"] = []
            else:
                self._state["history"] = [h for h in self._state.get("history", []) if h.get("keyword") != keyword]
            self._save_locked()

    # --- Favorites ---
    def get_favorites(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._state.get("favorites", []))

    def toggle_favorite(self, track_meta: Dict[str, Any]) -> bool:
        fav_key = track_meta.get("fav_key")
        if not fav_key:
            return False
        with self._lock:
            favs: List[Dict[str, Any]] = self._state.setdefault("favorites", [])
            for idx, item in enumerate(favs):
                if item.get("fav_key") == fav_key:
                    favs.pop(idx)
                    self._save_locked()
                    return False
            saved = dict(track_meta)
            saved["saved_at"] = time.strftime("%Y-%m-%d %H:%M")
            favs.insert(0, saved)
            self._state["favorites"] = favs[:300]
            self._save_locked()
            return True

    def is_favorite(self, fav_key: str) -> bool:
        with self._lock:
            return any(item.get("fav_key") == fav_key for item in self._state.get("favorites", []))

    # --- Completed Downloads ---
    def get_downloads(self) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._state.get("downloads", []))
        for item in items:
            p = item.get("path") or ""
            item["exists"] = bool(p and os.path.isfile(p))
        return items

    def upsert_download(self, record: Dict[str, Any]) -> None:
        dl_id = record.get("id")
        if not dl_id:
            return
        with self._lock:
            items: List[Dict[str, Any]] = self._state.setdefault("downloads", [])
            items = [i for i in items if i.get("id") != dl_id]
            items.insert(0, dict(record))
            self._state["downloads"] = items[:300]
            self._save_locked()

    def delete_download(self, dl_id: str, remove_file: bool = False) -> None:
        target_path = ""
        with self._lock:
            items = self._state.get("downloads", [])
            remaining = []
            for i in items:
                if i.get("id") == dl_id:
                    target_path = i.get("path") or ""
                else:
                    remaining.append(i)
            self._state["downloads"] = remaining
            self._save_locked()
        if remove_file and target_path and os.path.isfile(target_path):
            try:
                os.remove(target_path)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# In-memory Track Registry & Download Runtime
# ---------------------------------------------------------------------------
class MusicService:
    def __init__(self):
        self.store = LocalStore()
        self.catalog = Catalog()
        self._jobs_lock = threading.Lock()
        self._jobs = {}
        self._track_keys = {}
        self._resolver_slots = threading.BoundedSemaphore(4)
        self._tracks_lock = threading.Lock()
        self._dl_lock = threading.Lock()
        self._tracks: Dict[str, Dict[str, Any]] = {}
        self._active_downloads: Dict[str, Dict[str, Any]] = {}
        self._cover_cache: Dict[str, tuple[bytes, str]] = {}

    def _build_single_client(self, source: str):
        """Build a clean per-song musicdl client to avoid cross-request session races."""
        dl_dir = self.store.get_download_dir()
        mc = musicdl_pkg.MusicClient(
            music_sources=[source],
            init_music_clients_cfg={
                source: {
                    "search_size_per_source": SONG_LIMIT,
                    "search_size_per_page": SONG_LIMIT,
                    "disable_print": True,
                    "max_retries": 1,
                    "work_dir": dl_dir,
                }
            },
        )
        return mc.music_clients[source]

    def _register_listing(self, source, info, row):
        key = f"{source}:{info['identifier']}"
        with self._tracks_lock:
            token = self._track_keys.get(key)
            if token:
                entry = self._tracks.pop(token)
                entry["raw"] = row
                self._tracks[token] = entry
            else:
                token = uuid.uuid4().hex[:16]
                cover = info["cover_url"]
                meta = dict(info, token=token, fav_key=key, source=source, source_label=SUPPORTED_SOURCES[source]["short"],
                            duration=format_duration(None, info["seconds"]), ext="", ext_raw="", file_size="",
                            file_size_bytes=0, lossless=False, has_lyric=False, pending=True,
                            cover_proxy=f"/api/cover?url={urllib.parse.quote(cover, safe='')}" if cover.startswith("http") else "")
                if source == "MiguMusicClient":
                    meta["copyright_id"] = str(row.get("copyrightId") or "")
                entry = dict(source=source, raw=row, meta=meta, resolved_at=0, future=None)
                self._tracks[token] = entry
                self._track_keys[key] = token
                if len(self._tracks) > 1200:
                    oldest = next(iter(self._tracks))
                    old = self._tracks.pop(oldest)
                    self._track_keys.pop(old["meta"]["fav_key"], None)
            return dict(entry["meta"], is_favorite=self.store.is_favorite(key),
                        pending=time.monotonic() - entry["resolved_at"] > 300 or "song_info" not in entry)

    def get_track(self, token):
        with self._tracks_lock:
            return self._tracks.get(token)

    def _resolve_one(self, entry, future):
        """Use the same musicdl parsers as a normal search, for exactly one chosen song."""
        try:
            source, row = entry["source"], copy.deepcopy(entry["raw"])
            client = self._build_single_client(source)
            if source == "GequbaoMusicClient":
                row.update(client._getsongmetainfo(row, request_overrides={}))
                song = client._parsesearchresultfromweb(row, request_overrides={})
            else:
                fallback = None
                if source != "MiguMusicClient":
                    fallback = client._parsewiththirdpartapis(search_result=row, request_overrides={})
                try:
                    song = client._parsewithofficialapiv1(search_result=row, song_info_flac=fallback,
                                lossless_quality_is_sufficient=source != "MiguMusicClient", request_overrides={})
                except Exception:
                    if not getattr(fallback, "with_valid_download_url", False):
                        raise
                    song = fallback
                if not getattr(song, "with_valid_download_url", False):
                    song = fallback
            if not getattr(song, "with_valid_download_url", False) or not (
                    getattr(song, "downloaded_contents", None) or str(song.download_url).startswith(("http://", "https://"))):
                raise CatalogError("该音源暂时没有可用音频，请尝试其他音源")
            headers = dict(client.default_download_headers or {})
            headers.update(song.default_download_headers or {})
            cookies = dict(client.default_download_cookies or {})
            cookies.update(song.default_download_cookies or {})
            ext = clean_field(song.ext, "mp3").lower().lstrip(".")
            size = song.file_size_bytes if isinstance(song.file_size_bytes, (int, float)) else 0
            duration = format_duration(song.duration, song.duration_s)
            meta = dict(entry["meta"], pending=False, ext=ext.upper(), ext_raw=ext,
                        file_size_bytes=size, file_size=format_size(song.file_size, size),
                        has_lyric=bool(clean_field(song.lyric)), lossless=ext in {"flac", "wav", "ape", "alac"})
            if duration != "--:--":
                meta["duration"] = duration
            if not getattr(song, "cover_url", None):
                song.cover_url = meta["cover_url"]
            with self._tracks_lock:
                entry.update(song_info=song, headers=headers, cookies=cookies, meta=meta, resolved_at=time.monotonic())
            future.set_result(entry)
        except Exception as exc:
            future.set_exception(exc if isinstance(exc, CatalogError) else CatalogError("音频解析失败，请换个音源重试"))
        finally:
            self._resolver_slots.release()

    def resolve_track(self, token):
        # Simultaneous play and download requests for the same song share one job.
        with self._tracks_lock:
            entry = self._tracks.get(token)
            if not entry:
                return None
            if "song_info" in entry and time.monotonic() - entry["resolved_at"] < 300:
                return entry
            future = entry["future"]
            if not future or future.done():
                if not self._resolver_slots.acquire(blocking=False):
                    raise CatalogError("正在解析其他歌曲，请稍后重试")
                entry["future"] = future = Future()
                threading.Thread(target=self._resolve_one, args=(entry, future), daemon=True).start()
        try:
            return future.result(timeout=35)
        except TimeoutError:
            raise CatalogError("音频解析超时，请尝试其他音源") from None

    def lyrics(self, key, refresh=False):
        with self._tracks_lock:
            entry = self._tracks.get(self._track_keys.get(key))
        if entry and not refresh:
            lines = parse_lyrics(getattr(entry.get("song_info"), "lyric", None))
            if lines:
                return lines
        saved = None
        for rec in self.list_downloads():
            if rec.get("fav_key") != key or rec.get("status") != "done":
                continue
            saved = rec
            if rec.get("path"):
                sidecar = Path(rec["path"]).with_suffix(".lrc")
                try:
                    if sidecar.is_file() and sidecar.stat().st_size < 1024 * 1024:
                        lines = parse_lyrics(sidecar.read_text("utf-8-sig", errors="replace"))
                        if lines:
                            return lines
                except OSError:
                    pass
        if not (entry or saved):
            saved = next((f for f in self.store.get_favorites() if f.get("fav_key") == key), None)
        if not (entry or saved):
            raise CatalogError("歌曲会话已过期，请重新搜索")
        source, _, sid = key.partition(":")
        if source not in SUPPORTED_SOURCES or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", sid):
            return []
        url = entry["raw"].get("lyricUrl") if entry and source == "MiguMusicClient" else ""
        copyright_id = (entry["meta"] if entry else saved).get("copyright_id") or ""
        raw, _ = self.catalog.submit(fetch_lyrics, source, sid, url or "", str(copyright_id),
                                     refresh=refresh).result(timeout=7)
        return parse_lyrics(raw)

    def list_artists(self, keyword, page, source=KUWO, refresh=False):
        result, _ = self.catalog.submit(search_artists, source, keyword, page, refresh=refresh).result(timeout=7)
        return result

    def artist_page(self, aid, page, source=KUWO, refresh=False):
        listing, _ = self.catalog.submit(artist_songs, aid, page, source, refresh=refresh).result(timeout=7)
        result = dict(listing)
        result["tracks"] = [self._register_listing(source, info, row) for info, row in result.pop("rows")]
        return result

    def cancel_search(self, query_id):
        with self._jobs_lock:
            stopped = self._jobs.get(query_id)
            if stopped is not None:
                stopped.set()

    def search_stream(self, keyword, sources=None, query_id=None, refresh=False, kind="song", exclude="", singer=""):
        kw = keyword.strip()
        if kind == "artist":
            chosen = ARTIST_SOURCES
        elif kind == "versions":
            chosen = [s for s in SOURCE_ORDER if s != exclude]
            kw = (version_title(kw) + " " + singer.strip()).strip()
        else:
            selected = set(sources or self.store.get_selected_sources())
            chosen = [s for s in SOURCE_ORDER if s in selected] or SOURCE_ORDER[:2]
        query_id = query_id or uuid.uuid4().hex
        stopped = threading.Event()
        events = queue.Queue()
        futures = {}
        count = 0

        def event(name, data):
            return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        with self._jobs_lock:
            if query_id in self._jobs:
                self._jobs[query_id].set()
            self._jobs[query_id] = stopped
        try:
            for source in chosen:
                if stopped.is_set():
                    return
                if kind == "artist":
                    job = self.catalog.submit(search_artists, source, kw, 1, refresh=refresh)
                else:
                    job = self.catalog.submit(search_songs, source, kw, refresh=refresh)
                futures[source] = job
                job.add_done_callback(lambda f, s=source: events.put(s))
                yield event("source_start", {"source": source, "label": SUPPORTED_SOURCES[source]["label"]})
            while futures and not stopped.is_set():
                try:
                    source = events.get(timeout=0.1)
                except queue.Empty:
                    continue
                job = futures.pop(source)
                if stopped.is_set():
                    return
                try:
                    rows, cached = job.result()
                except CatalogError as exc:
                    yield event("source_error", {"source": source, "message": str(exc)})
                    continue
                if kind == "artist":
                    count += len(rows["artists"])
                    yield event("source_done", dict(rows, count=len(rows["artists"]), cached=cached))
                    continue
                if kind == "versions":
                    rows = [(info, raw) for info, raw in rows if same_title(keyword, info["song_name"])]
                for index, (info, row) in enumerate(rows):
                    if stopped.is_set():
                        return
                    meta = self._register_listing(source, info, row)
                    meta["source_rank"] = index
                    count += 1
                    yield event("result", meta)
                yield event("source_done", {"source": source, "count": len(rows), "cached": cached})
            if not stopped.is_set():
                if kind != "versions":
                    self.store.add_history(kw, count, kind=kind)
                yield event("done", {"count": count})
        finally:
            for job in futures.values():
                job.cancel()
            with self._jobs_lock:
                if self._jobs.get(query_id) is stopped:
                    del self._jobs[query_id]

    # --- Cover Proxy ---
    def fetch_cover(self, url: str) -> Optional[tuple[bytes, str]]:
        if not url or not url.startswith("http"):
            return None
        cached = self._cover_cache.get(url)
        if cached:
            return cached
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            if "126.net" in url or "163.com" in url:
                headers["Referer"] = "https://music.163.com/"
            elif "gtimg.cn" in url or "qq.com" in url:
                headers["Referer"] = "https://y.qq.com/"
            elif "bilibili" in url or "hdslb" in url:
                headers["Referer"] = "https://www.bilibili.com/"
            resp = requests.get(url, headers=headers, timeout=(2, 3), verify=False)
            resp.raise_for_status()
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
            if not ctype.startswith("image/"):
                return None
            data = resp.content
            if len(self._cover_cache) > 150:
                self._cover_cache.clear()
            self._cover_cache[url] = (data, ctype)
            return data, ctype
        except Exception:
            return None

    # --- Download Management ---
    def start_download(self, token: str) -> Dict[str, Any]:
        entry = self.resolve_track(token)
        if not entry:
            return {"error": "歌曲会话已过期，请重新搜索后再下载"}

        meta = entry["meta"]
        dl_id = uuid.uuid4().hex[:12]
        record = {
            "id": dl_id,
            "token": token,
            "fav_key": meta["fav_key"],
            "source": meta["source"],
            "copyright_id": meta.get("copyright_id", ""),
            "song_name": meta["song_name"],
            "singers": meta["singers"],
            "album": meta["album"],
            "ext": meta["ext"],
            "file_size": meta["file_size"],
            "duration": meta["duration"],
            "source_label": meta["source_label"],
            "cover_url": meta["cover_url"],
            "cover_proxy": meta["cover_proxy"],
            "status": "downloading",
            "progress": 0,
            "downloaded": 0,
            "total": meta.get("file_size_bytes", 0),
            "speed": 0,
            "path": "",
            "filename": "",
            "message": "",
            "created_at": time.strftime("%Y-%m-%d %H:%M"),
        }
        with self._dl_lock:
            self._active_downloads[dl_id] = dict(record)

        threading.Thread(target=self._run_download_worker, args=(dl_id, entry), daemon=True).start()
        return {"id": dl_id, "record": record}

    def _update_dl(self, dl_id: str, **fields) -> Dict[str, Any]:
        with self._dl_lock:
            rec = self._active_downloads.setdefault(dl_id, {"id": dl_id})
            rec.update(fields)
            return dict(rec)

    def _run_download_worker(self, dl_id: str, entry: Dict[str, Any]) -> None:
        song = copy.deepcopy(entry["song_info"])
        meta = entry["meta"]
        dl_dir = Path(self.store.get_download_dir())
        dl_dir.mkdir(parents=True, exist_ok=True)

        ext = meta["ext_raw"] or "mp3"
        base_name = f"{safe_filename(meta['song_name'])} - {safe_filename(meta['singers'])}"
        dest = dl_dir / f"{base_name}.{ext}"
        idx = 1
        while dest.exists():
            dest = dl_dir / f"{base_name} ({idx}).{ext}"
            idx += 1

        tmp_path = Path(str(dest) + ".part")
        try:
            pre_bytes = getattr(song, "downloaded_contents", None)
            if pre_bytes:
                total = len(pre_bytes)
                tmp_path.write_bytes(pre_bytes)
                os.replace(tmp_path, dest)
                done = total
            else:
                url = getattr(song, "download_url", "")
                if not isinstance(url, str) or not url.startswith("http"):
                    raise ValueError("该曲目暂不支持直链下载")
                with requests.get(
                    url,
                    headers=entry["headers"],
                    cookies=entry["cookies"],
                    stream=True,
                    timeout=(10, 30),
                    verify=False,
                ) as resp:
                    resp.raise_for_status()
                    total = int(float(resp.headers.get("Content-Length", 0) or 0))
                    if total <= 0:
                        total = int(meta.get("file_size_bytes", 0) or 0)
                    self._update_dl(dl_id, total=total, filename=dest.name, path=str(dest))
                    done = 0
                    last_t = time.time()
                    last_b = 0
                    with open(tmp_path, "wb") as fp:
                        for chunk in resp.iter_content(chunk_size=128 * 1024):
                            if not chunk:
                                continue
                            fp.write(chunk)
                            done += len(chunk)
                            now = time.time()
                            if now - last_t >= 0.2:
                                speed = (done - last_b) / max(now - last_t, 0.01)
                                pct = min(99, int(done * 100 / total)) if total > 0 else 50
                                self._update_dl(dl_id, downloaded=done, total=total, speed=speed, progress=pct)
                                last_t, last_b = now, done
                os.replace(tmp_path, dest)

            # Best-effort embed tags / cover / save .lrc using musicdl's SongInfoUtils
            try:
                song._save_path = str(dest)
                song.work_dir = str(dl_dir)
                SongInfoUtils.savelyricsthenwritetagstoaudio(song, overwrite=False, timeout=10)
            except Exception:
                pass

            actual_size = dest.stat().st_size
            final_rec = self._update_dl(
                dl_id,
                status="done",
                progress=100,
                downloaded=actual_size,
                total=actual_size,
                file_size=format_size(None, actual_size),
                speed=0,
                filename=dest.name,
                path=str(dest),
                exists=True,
                message="下载完成",
            )
            self.store.upsert_download(final_rec)
            # Remove from active map once persisted
            with self._dl_lock:
                self._active_downloads.pop(dl_id, None)
        except Exception as err:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            self._update_dl(dl_id, status="error", speed=0, message=f"下载失败：{err}")

    def list_downloads(self) -> List[Dict[str, Any]]:
        with self._dl_lock:
            active = [dict(v) for v in self._active_downloads.values()]
        persisted = self.store.get_downloads()
        active_ids = {a["id"] for a in active}
        return active + [p for p in persisted if p.get("id") not in active_ids]

    def get_download_status(self, dl_id: str) -> Optional[Dict[str, Any]]:
        with self._dl_lock:
            if dl_id in self._active_downloads:
                return dict(self._active_downloads[dl_id])
        for item in self.store.get_downloads():
            if item.get("id") == dl_id:
                return item
        return None

    def get_download_path(self, dl_id: str) -> Optional[str]:
        rec = self.get_download_status(dl_id)
        if not rec:
            return None
        path = rec.get("path") or ""
        return path if (path and os.path.isfile(path)) else None
