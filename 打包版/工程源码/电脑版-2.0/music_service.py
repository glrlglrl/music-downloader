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
from music_catalog import ARTIST_SOURCES, CATALOG_SIZE, Catalog, CatalogError, KUWO, SONG_LIMIT, artist_songs, search_artists, search_songs
from music_lyrics import fetch_lyrics, parse_lyrics
from music_library import normalize_library, library_keys, portable_meta, listing_seed
from music_local import LOCAL, file_properties, inspect_file, read_sidecar
from music_quality import (LOSSLESS_EXTS, QualityUnavailable, match_returned_file, parse_selected,
                           quality_for, quality_options, selectable_qualities, size_bytes)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
# Frozen (.exe): writable data/downloads live next to the exe; bundled resources live in _MEIPASS.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else RESOURCE_DIR
if not getattr(sys, "frozen", False) and APP_DIR.name == "源码":
    APP_DIR = APP_DIR.parent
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

    def get_library(self):
        with self._lock:
            return dict(normalize_library(self._state.get("library", {})), tracks=self._state.get("tracks", {}))

    def save_library(self, library, tracks, seeds):
        with self._lock:
            liked = {t["fav_key"] for t in self._state["favorites"]}
            old = self._state.get("seeds", {})
            seeds.update({k:old[k] for k in liked if k in old and k not in seeds})
            self._state.update(library=library, tracks=tracks, seeds=seeds)
            self._save_locked()

    def get_seed(self, key):
        with self._lock:
            return self._state.get("seeds", {}).get(key)

    def local_files(self):
        with self._lock:
            return [dict(v) for v in self._state.get("local_files", [])]

    def add_files(self, records):
        with self._lock:
            existing = {r["id"]:r for r in self._state.get("local_files", [])}
            before = len(existing)
            existing.update({r["id"]:r for r in records})
            self._state["local_files"] = list(existing.values())
            self._save_locked()
            return len(existing) - before

    def remove_local(self, file_id):
        with self._lock:
            records = self._state.get("local_files", [])
            rec = next((x for x in records if x["id"] == file_id), None)
            if not rec:
                return
            records.remove(rec)
            key = rec["fav_key"]
            lib = self._state.get("library", {})
            for collection in [lib.get("queue", []), lib.get("recent", []),
                               *(p["keys"] for p in lib.get("playlists", []))]:
                if key in collection:
                    collection.remove(key)
            if lib.get("current") == key:
                lib["current"] = ""
            self._state.get("tracks", {}).pop(key, None)
            self._state["favorites"] = [v for v in self._state["favorites"] if v["fav_key"] != key]
            self._save_locked()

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

    def toggle_favorite(self, track_meta: Dict[str, Any], seed=None) -> bool:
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
            saved.pop("selectable_qualities", None)
            if seed:
                self._state.setdefault("seeds", {})[fav_key] = seed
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
            items = [dict(d) for d in self._state.get("downloads", [])]
        for item in items:
            p = item.get("path") or ""
            item["exists"] = bool(p and os.path.isfile(p))
            if item["exists"]:
                try:
                    stat = os.stat(p)
                    item["total"] = stat.st_size
                    item["file_size"] = format_size(None, item["total"])
                    item.update(file_properties(p, stat.st_size, stat.st_mtime_ns))
                except OSError:
                    item["exists"] = False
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
        self._file_lock = threading.Lock()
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
        choices = quality_options(source, row, info.get("seconds"))
        selectable = selectable_qualities(source, row, choices)
        if source == "MiguMusicClient" and not info.get("seconds"):
            # Migu omits the duration in its search rows. Only estimate when
            # both CBR sizes independently predict the same length.
            durations = [q["bytes"] / (q["kbps"] * 125) for q in choices
                         if q["id"] in ("standard", "high") and q["kbps"] and not q["estimated"]]
            if len(durations) == 2 and abs(durations[0] - durations[1]) <= 2:
                info = dict(info, seconds=round(sum(durations) / 2), approximate_duration=True)
        with self._tracks_lock:
            token = self._track_keys.get(key)
            if token:
                entry = self._tracks.pop(token)
                entry["raw"] = row
                if entry["meta"]["qualities"] != choices or entry["meta"]["selectable_qualities"] != selectable:
                    entry["variants"].clear()
                entry["meta"].update(qualities=choices, selectable_qualities=selectable)
                self._tracks[token] = entry
            else:
                token = uuid.uuid4().hex[:16]
                cover = info["cover_url"]
                meta = dict(info, token=token, fav_key=key, source=source, source_label=SUPPORTED_SOURCES[source]["short"],
                            duration=format_duration(None, info["seconds"]), ext="", ext_raw="", file_size="",
                            qualities=choices, selectable_qualities=selectable, file_size_bytes=0,
                            lossless=False, has_lyric=False, pending=True,
                            cover_proxy=f"/api/cover?url={urllib.parse.quote(cover, safe='')}" if cover.startswith("http") else "")
                if source == "MiguMusicClient":
                    meta["copyright_id"] = str(row.get("copyrightId") or "")
                if info.get("approximate_duration"):
                    meta["duration"] = "≈" + meta["duration"]
                entry = dict(source=source, raw=row, meta=meta, resolved_at=0, future=None, variants={})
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

    def save_library(self, data):
        library = normalize_library(data)
        keys = library_keys(library)
        known = {v["fav_key"]: v for v in self.store.get_downloads() + self.store.get_favorites()
                 + self.store.local_files() if v.get("fav_key")}
        known.update(self.store.get_library()["tracks"])
        with self._tracks_lock:
            live = {k:self._tracks[self._track_keys[k]] for k in keys if k in self._track_keys}
        tracks, seeds = {}, {}
        for key in keys:
            if key in live:
                item = live[key]
                tracks[key] = portable_meta(item["meta"])
                seed = listing_seed(item["source"], item["raw"])
            elif key in known:
                tracks[key] = portable_meta(known[key])
                seed = self.store.get_seed(key)
            else:
                raise CatalogError("列表中有已过期的歌曲，请重新搜索后再添加")
            if seed:
                seeds[key] = seed
        self.store.save_library(library, tracks, seeds)

    def reopen(self, key):
        """Restore by stable source and ID. Never substitute a similarly named song."""
        with self._tracks_lock:
            entry = self._tracks.get(self._track_keys.get(key))
        if entry:
            return dict(entry["meta"], is_favorite=self.store.is_favorite(key))
        known = self.store.get_library()["tracks"].get(key)
        if not known:
            known = next((v for v in self.store.get_favorites() + self.list_downloads()
                          if v.get("fav_key") == key), None)
        source, _, ident = key.partition(":")
        if not known or source not in SUPPORTED_SOURCES:
            raise CatalogError("歌曲已过期，请重新搜索")
        seed = self.store.get_seed(key)
        if seed:
            info = {k:known.get(k) for k in ("song_name","singers","album","seconds","approximate_duration","artist","artists")}
            info.update(identifier=ident, cover_url=known.get("cover_url") or "")
            return self._register_listing(source, info, seed)
        query = " ".join(filter(None, (known.get("song_name"), known.get("singers"))))
        rows, _ = self.catalog.submit(search_songs, source, query).result(timeout=7)
        for info, row in rows:
            if info["identifier"] == ident:
                return self._register_listing(source, info, row)
        raise CatalogError("平台暂时找不到此版本，可点击歌名查找其他版本")

    def _resolve_one(self, entry, future):
        """Use the same musicdl parsers as a normal search, for exactly one chosen song."""
        try:
            source, row = entry["source"], copy.deepcopy(entry["raw"])
            client = self._build_single_client(source)
            option = entry.get("option")
            if option:
                song = parse_selected(client, source, row, option)
            elif source == "GequbaoMusicClient":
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
                if option:
                    raise QualityUnavailable("平台未提供所选音质，已隐藏该档位")
                raise CatalogError("该音源暂时没有可用音频，请尝试其他音源")
            headers = dict(client.default_download_headers or {})
            headers.update(song.default_download_headers or {})
            cookies = dict(client.default_download_cookies or {})
            cookies.update(song.default_download_cookies or {})
            ext = clean_field(song.ext, "mp3").lower().lstrip(".")
            size = (len(getattr(song, "downloaded_contents", b"") or b"") or size_bytes(song.file_size_bytes)
                    or size_bytes(getattr(song, "file_size", None)))
            match = match_returned_file(entry["meta"].get("qualities", []), ext, size)
            if option and (not match or match["id"] != option["id"]):
                raise QualityUnavailable("平台未返回所选音质，已隐藏该档位")
            duration = format_duration(song.duration, song.duration_s)
            meta = dict(entry["meta"], pending=False, ext=ext.upper(), ext_raw=ext,
                        file_size_bytes=size, file_size=format_size(song.file_size, size),
                        actual_quality=match["id"] if match else "", requested_quality=option["id"] if option else "auto",
                        has_lyric=bool(clean_field(song.lyric)), lossless=ext in LOSSLESS_EXTS)
            if duration != "--:--":
                meta["duration"] = duration
                meta["approximate_duration"] = False
            if not getattr(song, "cover_url", None):
                song.cover_url = meta["cover_url"]
            with self._tracks_lock:
                # A fresh search may have changed the listing while audio was resolving.
                meta.update(qualities=entry["meta"]["qualities"],
                            selectable_qualities=entry["meta"]["selectable_qualities"])
                entry.update(song_info=song, headers=headers, cookies=cookies, meta=meta, resolved_at=time.monotonic())
            future.set_result(entry)
        except Exception as exc:
            future.set_exception(exc if isinstance(exc, CatalogError) else CatalogError("音频解析失败，请换个音源重试"))
        finally:
            self._resolver_slots.release()

    def resolve_track(self, token, quality="auto"):
        # Simultaneous play and download requests for the same song share one job.
        with self._tracks_lock:
            entry = self._tracks.get(token)
            if not entry:
                return None
            option = quality_for(entry["meta"], quality)
            if option:
                variants = entry["variants"]
                if quality not in variants:
                    variants[quality] = dict(source=entry["source"], raw=entry["raw"], meta=entry["meta"],
                                             option=option, resolved_at=0, future=None)
                entry = variants[quality]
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
        if key.startswith(LOCAL + ":"):
            rec = next((r for r in self.store.local_files() if r["fav_key"] == key), None)
            return parse_lyrics(read_sidecar(rec["path"])) if rec else []
        with self._tracks_lock:
            entry = self._tracks.get(self._track_keys.get(key))
        if entry and not refresh:
            for variant in [entry, *entry["variants"].values()]:
                lines = parse_lyrics(getattr(variant.get("song_info"), "lyric", None))
                if lines:
                    return lines
        saved = None
        for rec in self.list_downloads():
            if rec.get("fav_key") != key or rec.get("status") != "done":
                continue
            saved = rec
            lines = parse_lyrics(read_sidecar(rec.get("path")))
            if lines:
                return lines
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

    def more_songs(self, source, keyword, page):
        # The first expansion reuses the page already cached by the fast search.
        args = (source, keyword) if page == 1 else (source, keyword, page)
        rows, _ = self.catalog.submit(search_songs, *args).result(timeout=7)
        tracks = [dict(self._register_listing(source, info, row), source_rank=(page-1)*CATALOG_SIZE+i)
                  for i, (info, row) in enumerate(rows)]
        more = len(rows) >= CATALOG_SIZE and source != "GequbaoMusicClient"
        return dict(source=source, tracks=tracks, next_page=page+1 if more else None)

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
                expand = kind == "song" and len(rows) > SONG_LIMIT
                if kind == "song":
                    rows = rows[:SONG_LIMIT]
                for index, (info, row) in enumerate(rows):
                    if stopped.is_set():
                        return
                    meta = self._register_listing(source, info, row)
                    meta["source_rank"] = index
                    count += 1
                    yield event("result", meta)
                yield event("source_done", {"source": source, "count": len(rows), "cached": cached,
                                            "next_page": 1 if expand else None,
                                            "suggested": bool(rows and rows[0][1].get("_suggested"))})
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
        try:
            address = urllib.parse.urlsplit(url)
            host = address.hostname or ""
            if (address.scheme not in ("http", "https") or address.username or address.port
                    or not re.fullmatch(r"[a-z0-9.-]+", host)
                    or not host.endswith((".126.net", ".163.com", ".kuwo.cn", ".gtimg.cn",
                                          ".qq.com", ".kugou.com", ".migu.cn"))):
                return None
        except ValueError:
            return None
        url = address._replace(scheme="https").geturl()
        if host.endswith(".music.126.net") and not address.query:
            url += "?param=240y240"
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
            with requests.get(url, headers=headers, timeout=(3, 4), stream=True, allow_redirects=False) as resp:
                ctype = resp.headers.get("Content-Type", "").split(";")[0].strip()
                if ctype == "image/jpg":
                    ctype = "image/jpeg"
                if resp.status_code != 200 or ctype not in ("image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"):
                    return None
                data = resp.raw.read(4 * 1024 * 1024 + 1, decode_content=True)
                if len(data) > 4 * 1024 * 1024:
                    return None
            if len(self._cover_cache) > 150:
                self._cover_cache.clear()
            self._cover_cache[url] = (data, ctype)
            return data, ctype
        except Exception:
            return None

    # --- Download Management ---
    def start_download(self, token: str, quality="auto") -> Dict[str, Any]:
        entry = self.resolve_track(token, quality)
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
            "quality": quality,
            "actual_quality": meta.get("actual_quality", ""),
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
        ext = meta["ext_raw"] or "mp3"
        base_name = f"{safe_filename(meta['song_name'], 72)} - {safe_filename(meta['singers'], 52)}"
        tmp_path = None
        try:
            dl_dir.mkdir(parents=True, exist_ok=True)
            if not re.fullmatch(r"[a-z0-9]{2,7}", ext):
                raise ValueError("未知的音频格式")
            with self._file_lock:
                dest = dl_dir / f"{base_name}.{ext}"
                idx = 1
                while dest.exists() or dest.with_suffix(".lrc").exists() or Path(str(dest) + ".part").exists():
                    dest = dl_dir / f"{base_name} ({idx}).{ext}"
                    idx += 1
                reserved = Path(str(dest) + ".part")
                reserved.touch(exist_ok=False)
                tmp_path = reserved
                self._update_dl(dl_id, filename=dest.name, path=str(dest))
            pre_bytes = getattr(song, "downloaded_contents", None)
            if pre_bytes:
                total = len(pre_bytes)
                tmp_path.write_bytes(pre_bytes)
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
                if total > 0 and resp.headers.get("Content-Length") and done != total:
                    raise ValueError("音频文件未接收完整")
            if not done:
                raise ValueError("音频文件为空")
            if dest.exists():
                raise FileExistsError("同名文件已经存在")
            tmp_path.rename(dest)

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
            if tmp_path and tmp_path.exists():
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

    def list_local(self):
        files = self.store.local_files()
        for rec in files:
            rec["exists"] = os.path.isfile(rec["path"])
        return files

    def index_local(self, paths):
        records, errors = [], 0
        for path in paths:
            try:
                meta = inspect_file(path)
                meta.update(duration=format_duration(None, meta["seconds"]), file_size=format_size(None, meta["total"]))
                records.append(meta)
            except Exception:
                # Individual tag parsers define their own exceptions.
                errors += 1
        added = self.store.add_files(records) if records else 0
        return dict(added=added, errors=errors, files=self.list_local())

    def get_download_path(self, dl_id: str) -> Optional[str]:
        if dl_id.startswith("local-"):
            rec = next((r for r in self.store.local_files() if r["id"] == dl_id), None)
        else:
            rec = self.get_download_status(dl_id)
        if not rec:
            return None
        path = rec.get("path") or ""
        return path if (path and os.path.isfile(path)) else None
