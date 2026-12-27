"""Mobile music service: fast 2.0 cover proxy + on-demand musicdl resolution + Android SAF / desktop download."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import queue
import re
import shutil
import threading
import time
import urllib.parse
import uuid
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import urllib3

from mobile_catalog import CATALOG_SIZE, KUGOU, KUWO, MIGU, NETEASE, QQ, SONG_LIMIT, Catalog, CatalogError

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

SUPPORTED_SOURCES: Dict[str, Dict[str, Any]] = {
    MIGU: {"label": "咪咕音乐", "short": "咪咕", "default": True},
    KUWO: {"label": "酷我音乐", "short": "酷我", "default": True},
    NETEASE: {"label": "网易云音乐", "short": "网易云", "default": False},
    QQ: {"label": "QQ音乐", "short": "QQ音乐", "default": False},
    KUGOU: {"label": "酷狗音乐", "short": "酷狗", "default": False},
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


def _android_storage():
    """Return Kotlin StorageHelper singleton when running inside Chaquopy on Android, else None."""
    try:
        from com.tinglan.music import StorageHelper
        return StorageHelper.INSTANCE
    except Exception:
        return None


def format_duration(raw_duration: Any, duration_s: Any = None) -> str:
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
    if file_size_bytes:
        try:
            b = int(float(file_size_bytes))
            if b > 0:
                if b >= 1024 * 1024:
                    return f"{b / 1024 / 1024:.1f} MB"
                return f"{b / 1024:.0f} KB"
        except Exception:
            pass
    text = str(file_size or "").strip()
    if not text or text in {"NULL", "None", "0"}:
        return ""
    return text


def safe_filename(name: str, max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (name or "未知曲目")).strip(" .")
    return cleaned[:max_len] or "未知曲目"


def clean_field(val: Any, fallback: str = "") -> str:
    text = str(val or "").strip()
    if not text or text.upper() in {"NULL", "NONE"}:
        return fallback
    return text


def estimate_migu_seconds(row: dict) -> int:
    """Estimate Migu song duration from PQ(128k) & HQ(320k) byte sizes (from 2.0 scheme)."""
    sizes = {}
    for group in ("newRateFormats", "rateFormats", "audioFormats"):
        for item in row.get(group) or []:
            if not isinstance(item, dict):
                continue
            tier = item.get("formatType")
            if tier in ("PQ", "HQ") and tier not in sizes:
                raw_sz = item.get("androidSize") or item.get("size") or 0
                try:
                    b = int(float(raw_sz))
                    if b > 0:
                        sizes[tier] = b
                except (TypeError, ValueError):
                    pass
    if "PQ" in sizes and "HQ" in sizes:
        d1 = sizes["PQ"] / (128 * 125)
        d2 = sizes["HQ"] / (320 * 125)
        if abs(d1 - d2) <= 3:
            return round((d1 + d2) / 2)
    return 0


class LocalStore:
    def __init__(self, data_dir: Path, default_dl_dir: Path):
        self._data_dir = data_dir
        self._path = data_dir / "mobile_state.json"
        self._default_dl_dir = default_dl_dir
        self._lock = threading.Lock()
        self._state: Dict[str, Any] = {
            "download_dir": str(default_dl_dir),
            "selected_sources": [s for s in SOURCE_ORDER if SUPPORTED_SOURCES[s]["default"]],
            "theme": "light",
            "history": [],
            "downloads": [],
        }
        self._load()

    def _load(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        if self._path.exists():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._state.update(loaded)
            except Exception:
                pass
        valid = [s for s in (self._state.get("selected_sources") or []) if s in SUPPORTED_SOURCES]
        if not valid:
            valid = [s for s in SOURCE_ORDER if SUPPORTED_SOURCES[s]["default"]]
        self._state["selected_sources"] = valid
        if self._state.get("theme") not in ("light", "dark"):
            self._state["theme"] = "light"

    def _save_locked(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    def get_theme(self) -> str:
        with self._lock:
            return str(self._state.get("theme") or "light")

    def set_theme(self, theme: str) -> str:
        val = "dark" if theme == "dark" else "light"
        with self._lock:
            self._state["theme"] = val
            self._save_locked()
            return val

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

    def get_desktop_download_dir(self) -> str:
        with self._lock:
            p = Path(self._state.get("download_dir") or self._default_dl_dir)
        p.mkdir(parents=True, exist_ok=True)
        return str(p)

    def set_desktop_download_dir(self, path_str: str) -> str:
        target = Path(path_str).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._state["download_dir"] = str(target)
            self._save_locked()
            return str(target)

    def add_history(self, keyword: str, count: int = 0) -> None:
        kw = keyword.strip()
        if not kw:
            return
        with self._lock:
            history: List[Dict[str, Any]] = self._state.setdefault("history", [])
            history = [h for h in history if h.get("keyword") != kw]
            history.insert(0, {"keyword": kw, "count": int(count), "ts": int(time.time())})
            self._state["history"] = history[:20]
            self._save_locked()

    def get_history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._state.get("history", []))

    def clear_history(self, keyword: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if not keyword:
                self._state["history"] = []
            else:
                self._state["history"] = [h for h in self._state.get("history", []) if h.get("keyword") != keyword]
            self._save_locked()
            return list(self._state["history"])

    def get_downloads(self) -> List[Dict[str, Any]]:
        helper = _android_storage()
        with self._lock:
            items = [dict(d) for d in self._state.get("downloads", [])]
        for item in items:
            uri = item.get("uri") or ""
            path = item.get("path") or ""
            if helper is not None and uri:
                item["exists"] = bool(helper.uriExists(uri))
            else:
                item["exists"] = bool(path and os.path.isfile(path))
        return items

    def upsert_download(self, record: Dict[str, Any]) -> None:
        dl_id = record.get("id")
        if not dl_id:
            return
        with self._lock:
            items = [i for i in self._state.get("downloads", []) if i.get("id") != dl_id]
            # Replace older completed entry of the exact same fav_key if its file no longer exists
            fav_key = record.get("fav_key")
            cleaned = []
            for item in items:
                if fav_key and item.get("fav_key") == fav_key and item.get("status") == "error":
                    continue
                cleaned.append(item)
            cleaned.insert(0, dict(record))
            self._state["downloads"] = cleaned[:200]
            self._save_locked()

    def delete_download(self, dl_id: str) -> None:
        with self._lock:
            self._state["downloads"] = [i for i in self._state.get("downloads", []) if i.get("id") != dl_id]
            self._save_locked()


class MobileMusicService:
    def __init__(self, files_dir: Path, cache_dir: Path):
        self.files_dir = files_dir
        self.cache_dir = cache_dir
        self.cover_cache_dir = cache_dir / "covers"
        self.staging_dir = cache_dir / "dl_staging"
        self.cover_cache_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

        self.store = LocalStore(files_dir / "data", files_dir / "downloads")
        self.catalog = Catalog()

        self._jobs_lock = threading.Lock()
        self._jobs: Dict[str, threading.Event] = {}
        self._tracks_lock = threading.Lock()
        self._tracks: Dict[str, Dict[str, Any]] = {}
        self._track_keys: Dict[str, str] = {}
        self._resolver_slots = threading.BoundedSemaphore(4)
        self._dl_lock = threading.Lock()
        self._active_downloads: Dict[str, Dict[str, Any]] = {}
        self._cover_mem_cache: Dict[str, tuple[bytes, str]] = {}
        self._cover_session = requests.Session()
        self._cover_session.headers.update(
            {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )

        # Clean up any leftover staging files from previous runs
        for leftover in self.staging_dir.glob("*"):
            try:
                leftover.unlink()
            except OSError:
                pass

        # Pre-warm musicdl imports in background 0.6s after boot so startup is instant
        threading.Timer(0.6, self._prewarm_musicdl).start()

    def _prewarm_musicdl(self) -> None:
        try:
            import musicdl.musicdl  # noqa: F401
        except Exception:
            pass

    def get_folder_info(self) -> Dict[str, Any]:
        helper = _android_storage()
        if helper is not None:
            try:
                return json.loads(str(helper.getFolderInfoJson()))
            except Exception:
                return {"mode": "default", "label": "内部存储/Download/音乐下载", "uri": ""}
        return {"mode": "desktop", "label": self.store.get_desktop_download_dir(), "uri": ""}

    def _build_single_client(self, source: str):
        from musicdl import musicdl as musicdl_pkg

        mc = musicdl_pkg.MusicClient(
            music_sources=[source],
            init_music_clients_cfg={
                source: {
                    "search_size_per_source": SONG_LIMIT,
                    "search_size_per_page": SONG_LIMIT,
                    "disable_print": True,
                    "max_retries": 1,
                    "work_dir": str(self.staging_dir),
                    "enable_search_curl_cffi": False,
                    "enable_parse_curl_cffi": False,
                    "enable_download_curl_cffi": False,
                }
            },
        )
        return mc.music_clients[source]

    def _register_listing(self, source: str, info: dict, row: dict) -> dict:
        key = f"{source}:{info['identifier']}"
        seconds = info.get("seconds")
        approx = False
        if source == MIGU and not seconds:
            est = estimate_migu_seconds(row)
            if est > 0:
                seconds = est
                approx = True

        with self._tracks_lock:
            token = self._track_keys.get(key)
            if token and token in self._tracks:
                entry = self._tracks.pop(token)
                entry["raw"] = row
                self._tracks[token] = entry
            else:
                token = uuid.uuid4().hex[:16]
                cover = info.get("cover_url") or ""
                dur_str = format_duration(None, seconds)
                if approx and dur_str != "--:--":
                    dur_str = "≈" + dur_str
                meta = dict(
                    info,
                    seconds=seconds,
                    token=token,
                    fav_key=key,
                    source=source,
                    source_label=SUPPORTED_SOURCES[source]["short"],
                    duration=dur_str,
                    ext="",
                    ext_raw="",
                    file_size="",
                    file_size_bytes=0,
                    lossless=False,
                    pending=True,
                    cover_proxy=f"/api/cover?url={urllib.parse.quote(cover, safe='')}"
                    if cover.startswith("http")
                    else "",
                )
                entry = {
                    "source": source,
                    "raw": row,
                    "meta": meta,
                    "resolved_at": 0.0,
                    "future": None,
                }
                self._tracks[token] = entry
                self._track_keys[key] = token
                if len(self._tracks) > 1000:
                    oldest = next(iter(self._tracks))
                    old = self._tracks.pop(oldest)
                    self._track_keys.pop(old["meta"]["fav_key"], None)

            is_pending = (time.monotonic() - entry["resolved_at"] > 300) or ("song_info" not in entry)
            return dict(entry["meta"], pending=is_pending)

    def _resolve_one(self, entry: dict, future: Future) -> None:
        try:
            source = entry["source"]
            row = copy.deepcopy(entry["raw"])
            client = self._build_single_client(source)

            fallback = None
            if source != MIGU:
                try:
                    fallback = client._parsewiththirdpartapis(search_result=row, request_overrides={})
                except Exception:
                    fallback = None

            song = None
            try:
                song = client._parsewithofficialapiv1(
                    search_result=row,
                    song_info_flac=fallback,
                    lossless_quality_is_sufficient=(source != MIGU),
                    request_overrides={},
                )
            except Exception:
                if getattr(fallback, "with_valid_download_url", False):
                    song = fallback
                else:
                    raise

            if not getattr(song, "with_valid_download_url", False) and getattr(
                fallback, "with_valid_download_url", False
            ):
                song = fallback

            has_bytes = bool(getattr(song, "downloaded_contents", None))
            dl_url = str(getattr(song, "download_url", "") or "")
            if not getattr(song, "with_valid_download_url", False) or not (
                has_bytes or dl_url.startswith(("http://", "https://"))
            ):
                raise CatalogError("该音源暂无可用音频，请换其他版本试试")

            headers = dict(client.default_download_headers or {})
            headers.update(song.default_download_headers or {})
            cookies = dict(client.default_download_cookies or {})
            cookies.update(song.default_download_cookies or {})

            ext = clean_field(song.ext, "mp3").lower().lstrip(".")
            raw_bytes = getattr(song, "downloaded_contents", None)
            size = len(raw_bytes) if raw_bytes else (
                int(song.file_size_bytes) if isinstance(song.file_size_bytes, (int, float)) and song.file_size_bytes > 0 else 0
            )
            duration = format_duration(song.duration, song.duration_s)
            meta = dict(
                entry["meta"],
                pending=False,
                ext=ext.upper(),
                ext_raw=ext,
                file_size_bytes=size,
                file_size=format_size(song.file_size, size),
                lossless=ext in {"flac", "wav", "ape", "alac"},
            )
            if duration != "--:--":
                meta["duration"] = duration
            if not getattr(song, "cover_url", None):
                song.cover_url = meta["cover_url"]

            with self._tracks_lock:
                entry.update(
                    song_info=song,
                    headers=headers,
                    cookies=cookies,
                    meta=meta,
                    resolved_at=time.monotonic(),
                )
            future.set_result(entry)
        except Exception as exc:
            err = exc if isinstance(exc, CatalogError) else CatalogError("音频解析失败，请试试列表中其他音源")
            future.set_exception(err)
        finally:
            self._resolver_slots.release()

    def resolve_track(self, token: str) -> Optional[dict]:
        with self._tracks_lock:
            entry = self._tracks.get(token)
            if not entry:
                return None
            if "song_info" in entry and (time.monotonic() - entry["resolved_at"] < 300):
                return entry
            future = entry.get("future")
            if not future or future.done():
                if not self._resolver_slots.acquire(blocking=False):
                    raise CatalogError("正在解析其他歌曲，请稍候")
                entry["future"] = future = Future()
                threading.Thread(target=self._resolve_one, args=(entry, future), daemon=True).start()
        try:
            return future.result(timeout=32)
        except TimeoutError:
            raise CatalogError("解析超时，请换一个音源版本") from None

    # --- 2.0 Fast Cover Scheme (Thumbnail sizing + Strict Host Whitelist + Memory & Disk Cache) ---
    def fetch_cover(self, url: str) -> Optional[tuple[bytes, str]]:
        try:
            address = urllib.parse.urlsplit(url)
            host = (address.hostname or "").lower()
            if (
                address.scheme not in ("http", "https")
                or address.username
                or address.port
                or not re.fullmatch(r"[a-z0-9.-]+", host)
                or not host.endswith(
                    (".126.net", ".163.com", ".kuwo.cn", ".gtimg.cn", ".qq.com", ".kugou.com", ".migu.cn")
                )
            ):
                return None
        except ValueError:
            return None

        norm_url = address._replace(scheme="https").geturl()
        if host.endswith(".music.126.net") and not address.query:
            norm_url += "?param=240y240"

        mem = self._cover_mem_cache.get(norm_url)
        if mem:
            return mem

        digest = hashlib.sha256(norm_url.encode("utf-8")).hexdigest()[:28]
        disk_data = self.cover_cache_dir / f"{digest}.bin"
        disk_meta = self.cover_cache_dir / f"{digest}.mime"
        if disk_data.is_file() and disk_meta.is_file():
            try:
                data = disk_data.read_bytes()
                ctype = disk_meta.read_text(encoding="utf-8").strip()
                if data and ctype:
                    if len(self._cover_mem_cache) > 120:
                        self._cover_mem_cache.clear()
                    self._cover_mem_cache[norm_url] = (data, ctype)
                    return data, ctype
            except OSError:
                pass

        try:
            headers = {}
            if "126.net" in host or "163.com" in host:
                headers["Referer"] = "https://music.163.com/"
            elif "gtimg.cn" in host or "qq.com" in host:
                headers["Referer"] = "https://y.qq.com/"
            elif "migu.cn" in host:
                headers["Referer"] = "https://h5.nf.migu.cn/"

            with self._cover_session.get(
                norm_url,
                headers=headers,
                timeout=(2.5, 3.5),
                stream=True,
                allow_redirects=True,
                verify=False,
            ) as resp:
                ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if ctype == "image/jpg":
                    ctype = "image/jpeg"
                if resp.status_code != 200 or ctype not in (
                    "image/jpeg",
                    "image/png",
                    "image/webp",
                    "image/gif",
                    "image/avif",
                ):
                    return None
                data = resp.raw.read(3 * 1024 * 1024 + 1, decode_content=True)
                if not data or len(data) > 3 * 1024 * 1024:
                    return None

            if len(self._cover_mem_cache) > 120:
                self._cover_mem_cache.clear()
            self._cover_mem_cache[norm_url] = (data, ctype)

            try:
                disk_data.write_bytes(data)
                disk_meta.write_text(ctype, encoding="utf-8")
            except OSError:
                pass

            return data, ctype
        except Exception:
            return None

    # --- Streaming Search & Pagination ---
    def cancel_search(self, query_id: str) -> None:
        with self._jobs_lock:
            ev = self._jobs.get(query_id)
            if ev is not None:
                ev.set()

    def search_stream(self, keyword: str, sources=None, query_id=None, refresh: bool = False):
        kw = keyword.strip()
        selected = set(sources or self.store.get_selected_sources())
        chosen = [s for s in SOURCE_ORDER if s in selected] or SOURCE_ORDER[:2]
        query_id = query_id or uuid.uuid4().hex
        stopped = threading.Event()
        done_queue: queue.Queue[str] = queue.Queue()
        futures: Dict[str, Future] = {}
        count = 0

        def sse(name: str, payload: dict) -> str:
            return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        with self._jobs_lock:
            if query_id in self._jobs:
                self._jobs[query_id].set()
            self._jobs[query_id] = stopped

        try:
            for source in chosen:
                if stopped.is_set():
                    return
                fut = self.catalog.submit_search(source, kw, page=1, refresh=refresh)
                futures[source] = fut
                fut.add_done_callback(lambda _f, s=source: done_queue.put(s))
                yield sse("source_start", {"source": source, "label": SUPPORTED_SOURCES[source]["short"]})

            while futures and not stopped.is_set():
                try:
                    source = done_queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                fut = futures.pop(source, None)
                if fut is None or stopped.is_set():
                    continue
                try:
                    rows, cached = fut.result()
                except CatalogError as exc:
                    yield sse("source_error", {"source": source, "message": str(exc)})
                    continue

                has_more = len(rows) > SONG_LIMIT
                initial_rows = rows[:SONG_LIMIT]
                for idx, (info, row) in enumerate(initial_rows):
                    if stopped.is_set():
                        return
                    meta = self._register_listing(source, info, row)
                    meta["source_rank"] = idx
                    count += 1
                    yield sse("result", meta)

                yield sse(
                    "source_done",
                    {
                        "source": source,
                        "count": len(initial_rows),
                        "cached": cached,
                        "next_page": 1 if has_more else None,
                    },
                )

            if not stopped.is_set():
                self.store.add_history(kw, count)
                yield sse("done", {"count": count})
        finally:
            for fut in futures.values():
                fut.cancel()
            with self._jobs_lock:
                if self._jobs.get(query_id) is stopped:
                    del self._jobs[query_id]

    def more_songs(self, source: str, keyword: str, page: int) -> dict:
        rows, _ = self.catalog.submit_search(source, keyword.strip(), page=page, refresh=False).result(timeout=7)
        tracks = [
            dict(self._register_listing(source, info, row), source_rank=(page - 1) * CATALOG_SIZE + i)
            for i, (info, row) in enumerate(rows)
        ]
        has_more = len(rows) >= CATALOG_SIZE
        return {"source": source, "tracks": tracks, "next_page": page + 1 if has_more else None}

    # --- Download Worker (Embeds Tags & Cover, Writes via Android SAF / MediaStore or Desktop Dir) ---
    def start_download(self, token: str) -> Dict[str, Any]:
        entry = self.resolve_track(token)
        if not entry:
            return {"error": "歌曲会话已过期，请重新搜索"}

        meta = entry["meta"]
        fav_key = meta["fav_key"]
        with self._dl_lock:
            for active in self._active_downloads.values():
                if active.get("fav_key") == fav_key and active.get("status") == "downloading":
                    return {"id": active["id"], "record": dict(active)}

        dl_id = uuid.uuid4().hex[:12]
        folder_label = self.get_folder_info().get("label", "")
        record = {
            "id": dl_id,
            "token": token,
            "fav_key": fav_key,
            "source": meta["source"],
            "source_label": meta["source_label"],
            "song_name": meta["song_name"],
            "singers": meta["singers"],
            "album": meta["album"],
            "ext": meta["ext"],
            "ext_raw": meta["ext_raw"],
            "file_size": meta["file_size"],
            "duration": meta["duration"],
            "cover_url": meta["cover_url"],
            "cover_proxy": meta["cover_proxy"],
            "status": "downloading",
            "progress": 2,
            "downloaded": 0,
            "total": meta.get("file_size_bytes", 0),
            "speed": 0,
            "uri": "",
            "path": "",
            "filename": "",
            "folder": folder_label,
            "message": "准备下载…",
            "created_at": time.strftime("%m-%d %H:%M"),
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
        from musicdl.modules.utils import SongInfoUtils

        song = copy.deepcopy(entry["song_info"])
        meta = entry["meta"]
        ext = re.sub(r"[^a-z0-9]", "", (meta.get("ext_raw") or "mp3").lower()) or "mp3"
        mime = EXT_TO_MIME.get(ext, "audio/mpeg")
        base_name = f"{safe_filename(meta['song_name'], 64)} - {safe_filename(meta['singers'], 48)}"
        staging_audio = self.staging_dir / f"{dl_id}.{ext}"
        staging_lrc = staging_audio.with_suffix(".lrc")

        try:
            self.staging_dir.mkdir(parents=True, exist_ok=True)
            pre_bytes = getattr(song, "downloaded_contents", None)
            if pre_bytes:
                staging_audio.write_bytes(pre_bytes)
                done = len(pre_bytes)
                self._update_dl(dl_id, downloaded=done, total=done, progress=92, message="正在写入封面标签…")
            else:
                url = getattr(song, "download_url", "")
                if not isinstance(url, str) or not url.startswith("http"):
                    raise ValueError("该曲目暂不支持直链下载")
                with requests.get(
                    url,
                    headers=entry["headers"],
                    cookies=entry["cookies"],
                    stream=True,
                    timeout=(10, 35),
                    verify=False,
                ) as resp:
                    resp.raise_for_status()
                    total = int(float(resp.headers.get("Content-Length", 0) or 0))
                    if total <= 0:
                        total = int(meta.get("file_size_bytes", 0) or 0)
                    self._update_dl(dl_id, total=total, message="下载中…")
                    done = 0
                    last_t = time.time()
                    last_b = 0
                    with open(staging_audio, "wb") as fp:
                        for chunk in resp.iter_content(chunk_size=128 * 1024):
                            if not chunk:
                                continue
                            fp.write(chunk)
                            done += len(chunk)
                            now = time.time()
                            if now - last_t >= 0.2:
                                speed = (done - last_b) / max(now - last_t, 0.01)
                                pct = min(92, max(3, int(done * 92 / total))) if total > 0 else 55
                                self._update_dl(
                                    dl_id,
                                    downloaded=done,
                                    total=total,
                                    speed=speed,
                                    progress=pct,
                                )
                                last_t, last_b = now, done
                    if total > 0 and resp.headers.get("Content-Length") and done != total:
                        raise ValueError("网络中断，音频未接收完整")

            if not staging_audio.is_file() or staging_audio.stat().st_size <= 0:
                raise ValueError("下载的音频文件为空")

            # Best-effort embed ID3 / FLAC title, singer, album, lyrics, and cover art
            self._update_dl(dl_id, progress=95, speed=0, message="正在写入歌曲封面…")
            try:
                song._save_path = str(staging_audio)
                song.work_dir = str(self.staging_dir)
                SongInfoUtils.savelyricsthenwritetagstoaudio(song, overwrite=False, timeout=8)
            except Exception:
                pass

            actual_size = staging_audio.stat().st_size
            helper = _android_storage()
            if helper is not None:
                res_raw = str(helper.saveAudioFile(str(staging_audio), base_name, ext, mime))
                res = json.loads(res_raw)
                if not res.get("ok"):
                    raise RuntimeError(res.get("error") or "保存至手机文件夹失败")
                saved_uri = res.get("uri", "")
                saved_path = res.get("path", "")
                saved_name = res.get("filename", f"{base_name}.{ext}")
                saved_folder = res.get("folder", self.get_folder_info().get("label", ""))
            else:
                dl_dir = Path(self.store.get_desktop_download_dir())
                dest = dl_dir / f"{base_name}.{ext}"
                idx = 1
                while dest.exists():
                    dest = dl_dir / f"{base_name} ({idx}).{ext}"
                    idx += 1
                shutil.move(str(staging_audio), str(dest))
                saved_uri = ""
                saved_path = str(dest)
                saved_name = dest.name
                saved_folder = str(dl_dir)

            final_rec = self._update_dl(
                dl_id,
                status="done",
                progress=100,
                downloaded=actual_size,
                total=actual_size,
                file_size=format_size(None, actual_size),
                speed=0,
                uri=saved_uri,
                path=saved_path,
                filename=saved_name,
                folder=saved_folder,
                exists=True,
                message="已保存",
            )
            self.store.upsert_download(final_rec)
            with self._dl_lock:
                self._active_downloads.pop(dl_id, None)
        except Exception as err:
            err_rec = self._update_dl(
                dl_id,
                status="error",
                speed=0,
                message=f"下载失败：{err}",
            )
            self.store.upsert_download(err_rec)
            with self._dl_lock:
                self._active_downloads.pop(dl_id, None)
        finally:
            for f in (staging_audio, staging_lrc):
                try:
                    if f.exists():
                        f.unlink()
                except OSError:
                    pass

    def list_downloads(self) -> List[Dict[str, Any]]:
        with self._dl_lock:
            active = [dict(v) for v in self._active_downloads.values()]
        persisted = self.store.get_downloads()
        active_ids = {a["id"] for a in active}
        return active + [p for p in persisted if p.get("id") not in active_ids]

    def get_download_record(self, dl_id: str) -> Optional[Dict[str, Any]]:
        with self._dl_lock:
            if dl_id in self._active_downloads:
                return dict(self._active_downloads[dl_id])
        for item in self.store.get_downloads():
            if item.get("id") == dl_id:
                return item
        return None

    def open_downloaded_stream(self, dl_id: str):
        """Return (file_obj, total_size, mime) for offline playback of a downloaded song."""
        rec = self.get_download_record(dl_id)
        if not rec or not rec.get("exists"):
            return None
        ext = (rec.get("ext_raw") or rec.get("ext") or "mp3").lower().lstrip(".")
        mime = EXT_TO_MIME.get(ext, "audio/mpeg")
        helper = _android_storage()
        uri = rec.get("uri") or ""
        path = rec.get("path") or ""
        if helper is not None and uri:
            fd = int(helper.openReadFd(uri))
            if fd < 0:
                return None
            fobj = os.fdopen(fd, "rb")
            try:
                total = os.fstat(fobj.fileno()).st_size
            except OSError:
                fobj.close()
                return None
            return fobj, total, mime
        if path and os.path.isfile(path):
            fobj = open(path, "rb")
            return fobj, os.path.getsize(path), mime
        return None
