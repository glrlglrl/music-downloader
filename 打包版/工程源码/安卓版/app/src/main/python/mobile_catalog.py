"""Fast metadata-only catalog search using pooled requests.Session threads (zero curl_cffi)."""
from __future__ import annotations

import html
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import urljoin

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

SONG_LIMIT = 8
CATALOG_SIZE = 20
SEARCH_TIMEOUT = (3.5, 5.0)

MIGU = "MiguMusicClient"
KUWO = "KuwoMusicClient"
NETEASE = "NeteaseMusicClient"
QQ = "QQMusicClient"
KUGOU = "KugouMusicClient"

KUWO_SEARCH = "https://www.kuwo.cn/search/searchMusicBykeyWord"
KUWO_PARAMS = {
    "vipver": "1",
    "client": "kt",
    "cluster": 0,
    "strategy": 2012,
    "encoding": "utf8",
    "rformat": "json",
    "mobi": 1,
    "issubtitle": 1,
    "show_copyright_off": 1,
}
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


class CatalogError(Exception):
    """Short user-facing catalog error."""


class QQSearchUnavailable(CatalogError):
    pass


def plain(value) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).strip()


def names(items) -> str:
    return ", ".join(plain(a["name"]) for a in (items or []) if isinstance(a, dict) and a.get("name"))


def kuwo_picture(path) -> str:
    if not path:
        return ""
    return f"https://img1.kuwo.cn/star/albumcover/{str(path).lstrip('/')}"


def checked(response: requests.Response) -> requests.Response:
    if response.status_code in (401, 403, 429):
        raise CatalogError("访问受限")
    if response.status_code != 200:
        raise CatalogError(f"请求失败 ({response.status_code})")
    return response


def track_info(source: str, row: dict) -> dict:
    seconds = row.get("duration") or row.get("Duration")
    if source == KUWO:
        ident = str(row.get("MUSICRID") or row.get("musicrid") or "").removeprefix("MUSIC_")
        title = row.get("SONGNAME") or row.get("name") or row.get("NAME")
        singer = row.get("ARTIST") or row.get("artist")
        album = row.get("ALBUM") or row.get("album")
        seconds = row.get("DURATION") or seconds
        cover = kuwo_picture(row.get("web_albumpic_short")) or row.get("hts_MVPIC") or row.get("img") or ""
    elif source == MIGU:
        ident = row.get("contentId")
        title = row.get("name") or row.get("songName")
        singer = names(row.get("singers") or row.get("singerList"))
        album = row.get("album") or names(row.get("albums"))
        pictures = [i for i in (row.get("imgItems") or []) if isinstance(i, dict) and i.get("img")]
        cover = next(
            (i["img"] for i in pictures if i.get("imgSizeType") == "02"),
            pictures[0]["img"] if pictures else row.get("img1"),
        )
        if cover:
            cover = urljoin("https://d.musicapp.migu.cn/", str(cover))
    elif source == NETEASE:
        ident = row.get("id")
        title = row.get("name")
        singer = names(row.get("ar"))
        al = row.get("al") or {}
        album = al.get("name")
        cover = al.get("picUrl") or ""
        seconds = float(row.get("dt") or 0) / 1000
    elif source == QQ:
        ident = row.get("mid") or row.get("songmid")
        title = row.get("title") or row.get("songname")
        singer = names(row.get("singer"))
        al = row.get("album") or {}
        mid = al.get("mid") or row.get("albummid")
        album = al.get("title") or al.get("name") or row.get("albumname")
        seconds = row.get("interval")
        cover = f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{mid}.jpg" if mid else ""
    elif source == KUGOU:
        ident = row.get("FileHash") or row.get("hash")
        title = row.get("SongName") or row.get("songname") or row.get("OriSongName")
        singer = row.get("SingerName") or names(row.get("Singers"))
        album = row.get("AlbumName") or row.get("album_name")
        cover = str(row.get("Image") or row.get("cover_url") or "").replace("{size}", "240")
    else:
        raise ValueError("Unsupported source")

    if not ident or not plain(title):
        raise ValueError("Missing track identity")

    cover_str = str(cover or "").replace("http://", "https://", 1)
    return {
        "identifier": str(ident),
        "song_name": plain(title),
        "singers": plain(singer) or "未知歌手",
        "album": plain(album) or "单曲",
        "seconds": seconds,
        "cover_url": cover_str,
    }


def song_rows(source: str, rows, limit: int = CATALOG_SIZE):
    result, seen = [], set()
    for row in rows or []:
        try:
            info = track_info(source, row)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if info["identifier"] in seen:
            continue
        seen.add(info["identifier"])
        result.append((info, row))
        if len(result) >= limit:
            break
    if rows and not result:
        raise CatalogError("曲目数据异常")
    return result


def _qq_endpoint() -> str:
    from musicdl.modules.utils.qqutils import QQMusicClientUtils
    return QQMusicClientUtils.endpoint


def _qq_random_search_id() -> str:
    from musicdl.modules.utils.qqutils import QQMusicClientUtils
    return QQMusicClientUtils.randomsearchid()


def qq_call(session: requests.Session, common: dict, module: str, method: str, params: dict):
    key = f"{module}.{method}"
    payload = {"comm": common, key: {"module": module, "method": method, "param": params}}
    r = session.post(
        _qq_endpoint(),
        json=payload,
        headers={"Referer": "https://y.qq.com/"},
        timeout=SEARCH_TIMEOUT,
    )
    part = checked(r).json()[key]
    if part.get("code") == 2001 and method == "DoSearchForQQMusicMobile":
        raise QQSearchUnavailable("QQ 音乐搜索暂不可用")
    if part.get("code") != 0:
        raise CatalogError("QQ 音乐暂不可用")
    return part["data"]


def qq_suggestions(session: requests.Session, keyword: str):
    headers = {"Referer": "https://y.qq.com/"}
    resp = session.get(
        "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg",
        params={"key": keyword, "format": "json", "platform": "yqq.json"},
        headers=headers,
        timeout=SEARCH_TIMEOUT,
    )
    suggestions = (checked(resp).json().get("data") or {}).get("song", {}).get("itemlist") or []
    mids = [s["mid"] for s in suggestions[:SONG_LIMIT] if isinstance(s, dict) and s.get("mid")]
    if not mids:
        raise CatalogError("QQ 音乐暂无结果")
    payload = {"comm": {"ct": 24, "cv": 0, "format": "json"}}
    for i, mid in enumerate(mids):
        payload[f"req_{i}"] = {
            "module": "music.pf_song_detail_svr",
            "method": "get_song_detail_yqq",
            "param": {"song_mid": mid, "song_type": 0},
        }
    resp2 = session.post(_qq_endpoint(), json=payload, headers=headers, timeout=SEARCH_TIMEOUT)
    data = checked(resp2).json()
    rows = []
    for i, mid in enumerate(mids):
        track = data.get(f"req_{i}", {}).get("data", {}).get("track_info") or {}
        if track.get("mid") == mid:
            rows.append(dict(track, _suggested=True))
    if not rows:
        raise CatalogError("QQ 音乐暂无结果")
    return rows


def search_songs_sync(session: requests.Session, source: str, keyword: str, page: int = 1, qq_common=None):
    if source == KUWO:
        r = session.get(
            KUWO_SEARCH,
            params=dict(KUWO_PARAMS, ft="music", all=keyword, pn=page - 1, rn=CATALOG_SIZE),
            timeout=SEARCH_TIMEOUT,
        )
        rows = checked(r).json().get("abslist") or []
    elif source == MIGU:
        params = {
            "text": keyword,
            "pageNo": page,
            "pageSize": CATALOG_SIZE,
            "isCopyright": 1,
            "sort": 1,
            "searchSwitch": str(
                {"song": 1, "album": 0, "singer": 0, "tagSong": 1, "mvSong": 0, "bestShow": 1}
            ),
        }
        r = session.get(
            "https://c.musicapp.migu.cn/v1.0/content/search_all.do",
            params=params,
            headers={
                "Referer": "https://h5.nf.migu.cn/",
                "ua": "Android_migu",
                "version": "6.8.8",
                "channel": "014021I",
                "subchannel": "014021I",
            },
            timeout=SEARCH_TIMEOUT,
        )
        rows = (checked(r).json().get("songResultData") or {}).get("result") or []
    elif source == KUGOU:
        r = session.get(
            "https://songsearch.kugou.com/song_search_v2",
            params={
                "format": "json",
                "keyword": keyword,
                "platform": "WebFilter",
                "page": page,
                "pagesize": CATALOG_SIZE,
            },
            timeout=SEARCH_TIMEOUT,
        )
        rows = (checked(r).json().get("data") or {}).get("lists") or []
    elif source == NETEASE:
        r = session.post(
            "https://music.163.com/api/cloudsearch/pc",
            headers={"Referer": "https://music.163.com/"},
            data={
                "s": keyword,
                "type": "1",
                "limit": str(CATALOG_SIZE),
                "offset": str((page - 1) * CATALOG_SIZE),
            },
            timeout=SEARCH_TIMEOUT,
        )
        rows = (checked(r).json().get("result") or {}).get("songs") or []
    elif source == QQ:
        try:
            params = {
                "searchid": _qq_random_search_id(),
                "query": keyword,
                "search_type": 0,
                "num_per_page": CATALOG_SIZE,
                "page_num": page,
                "highlight": 0,
                "grp": 1,
            }
            data = qq_call(session, qq_common, "music.search.SearchCgiService", "DoSearchForQQMusicMobile", params)
            rows = (data.get("body") or {}).get("item_song") or []
        except QQSearchUnavailable:
            if page != 1:
                raise
            rows = qq_suggestions(session, keyword)
    else:
        raise CatalogError("不支持的音源")

    return song_rows(source, rows, CATALOG_SIZE)


class Catalog:
    """Thread-pooled HTTP catalog with per-worker keep-alive Session and 5-minute TTL cache."""

    def __init__(self):
        self._cache: OrderedDict = OrderedDict()
        self._cache_lock = threading.Lock()
        self._local = threading.local()
        self._pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="catalog")
        self._qq_lock = threading.Lock()
        self._qq_setup: Future | None = None

    def _session(self) -> requests.Session:
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": DEFAULT_UA})
            adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=12)
            sess.mount("https://", adapter)
            sess.mount("http://", adapter)
            self._local.session = sess
        return sess

    def _get_qq_common(self) -> dict:
        with self._qq_lock:
            if self._qq_setup is None:
                fut = Future()
                self._qq_setup = fut

                def init_qq():
                    try:
                        from musicdl.modules.utils.qqutils import QQMusicClientUtils
                        fut.set_result(QQMusicClientUtils.buildcommonparams())
                    except Exception as exc:
                        fut.set_exception(exc)

                threading.Thread(target=init_qq, daemon=True, name="qq-init").start()
            handle = self._qq_setup
        try:
            return handle.result(timeout=5.0)
        except Exception:
            with self._qq_lock:
                if self._qq_setup is handle:
                    self._qq_setup = None
            raise

    def submit_search(self, source: str, keyword: str, page: int = 1, refresh: bool = False) -> Future:
        return self._pool.submit(self._execute_search, source, keyword, page, refresh)

    def _execute_search(self, source: str, keyword: str, page: int, refresh: bool):
        key = (source, keyword, page)
        now = time.monotonic()
        if not refresh:
            with self._cache_lock:
                cached = self._cache.get(key)
                if cached and cached[0] > now:
                    self._cache.move_to_end(key)
                    if cached[2]:
                        raise CatalogError(cached[2])
                    return cached[1], True

        error = ""
        result = None
        try:
            qq_common = self._get_qq_common() if source == QQ else None
            result = search_songs_sync(self._session(), source, keyword, page=page, qq_common=qq_common)
        except requests.Timeout:
            error = "超时"
        except CatalogError as exc:
            error = str(exc)
        except (KeyError, AttributeError, TypeError, ValueError):
            error = "返回数据异常"
        except Exception:
            error = "连接失败"

        with self._cache_lock:
            self._cache[key] = (time.monotonic() + (15 if error else 300), result, error)
            self._cache.move_to_end(key)
            while len(self._cache) > 120:
                self._cache.popitem(last=False)

        if error:
            raise CatalogError(error)
        return result, False

    def close(self):
        self._pool.shutdown(wait=False, cancel_futures=True)
