"""Metadata-only catalog. Audio providers run separately, on explicit user action."""
from __future__ import annotations

import asyncio
import html
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
from curl_cffi.requests import AsyncSession, Session
from curl_cffi.requests.exceptions import Timeout
from musicdl.modules.utils.kugouutils import KugouMusicClientUtils
from musicdl.modules.utils.qqutils import QQMusicClientUtils

PAGE_SIZE = 30
ARTIST_SIZE = 12
SONG_LIMIT = 6
CATALOG_SIZE = 20
SEARCH_TIMEOUT = 5.0
KUWO = "KuwoMusicClient"
NETEASE = "NeteaseMusicClient"
QQ = "QQMusicClient"
KUGOU = "KugouMusicClient"
ARTIST_SOURCES = (KUWO, NETEASE, QQ, KUGOU)
KUWO_SEARCH = "https://www.kuwo.cn/search/searchMusicBykeyWord"
KUWO_PARAMS = {"vipver": "1", "client": "kt", "cluster": 0, "strategy": 2012,
               "encoding": "utf8", "rformat": "json", "mobi": 1, "issubtitle": 1,
               "show_copyright_off": 1}


class CatalogError(Exception):
    """Short, user-visible catalog error without remote response bodies."""


def plain(value):
    return html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).strip()


def names(items):
    return ", ".join(plain(a["name"]) for a in items or [] if isinstance(a, dict) and a.get("name"))


def kuwo_picture(path, artist=False):
    if not path:
        return ""
    folder = "starheads" if artist else "albumcover"
    return f"https://img1.kuwo.cn/star/{folder}/{str(path).lstrip('/')}"


def valid_artist(source, aid):
    pattern = r"[a-zA-Z0-9]{14}" if source == QQ else r"[1-9][0-9]{0,14}"
    return source in ARTIST_SOURCES and bool(re.fullmatch(pattern, str(aid)))


def artist_ref(source, aid, name, cover=""):
    if valid_artist(source, aid) and plain(name):
        return dict(source=source, id=str(aid), name=plain(name),
                    cover=(cover or "").replace("http://", "https://", 1).replace("{size}", "240"))


def artist_meta(source, row):
    if source == KUWO:
        artist = artist_ref(source, row.get("ARTISTID"), row.get("ARTIST"), kuwo_picture(row.get("PICPATH"), True))
        count = row.get("SONGNUM")
    elif source == NETEASE:
        artist = artist_ref(source, row.get("id"), row.get("name"), row.get("img1v1Url") or row.get("picUrl"))
        count = row.get("musicSize")
    elif source == QQ:
        artist = artist_ref(source, row.get("singerMID"), row.get("singerName"), row.get("singerPic"))
        count = row.get("songNum")
    else:
        artist = artist_ref(source, row.get("AuthorId"), row.get("AuthorName"), row.get("Avatar"))
        count = row.get("AudioCount")
    if artist:
        artist.update(count=int(count) if str(count).isdigit() else None, country=plain(row.get("COUNTRY")))
    return artist


def track_artists(source, row):
    if source == KUWO:
        ids = str(row.get("allartistid") or row.get("ARTISTID") or row.get("artistid") or "")
        name = row.get("ARTIST") or row.get("artist")
        refs = [artist_ref(source, ids, name, kuwo_picture(row.get("web_artistpic_short"), True))]
    else:
        key = {NETEASE: "ar", QQ: "singer", KUGOU: "Singers"}.get(source)
        refs = []
        for singer in row.get(key) or []:
            if not isinstance(singer, dict):
                continue
            aid = singer.get("mid" if source == QQ else "id")
            cover = f"https://y.gtimg.cn/music/photo_new/T001R150x150M000{aid}.jpg" if source == QQ else ""
            refs.append(artist_ref(source, aid, singer.get("name"), cover))
        if source == KUGOU and not refs and isinstance(row.get("SingerId"), list) and len(row["SingerId"]) == 1:
            refs.append(artist_ref(source, row["SingerId"][0], row.get("SingerName")))
    return [ref for ref in refs if ref]


def track_info(source, row):
    """Map an untrusted listing to display fields. Keep provider payloads server-side."""
    artists = track_artists(source, row) if source in ARTIST_SOURCES else []
    seconds = row.get("duration") or row.get("Duration")
    if source == KUWO:
        ident = str(row.get("MUSICRID") or row.get("musicrid") or "").removeprefix("MUSIC_")
        title = row.get("SONGNAME") or row.get("name") or row.get("NAME")
        singer = row.get("ARTIST") or row.get("artist")
        album = row.get("ALBUM") or row.get("album")
        seconds = row.get("DURATION") or seconds
        cover = kuwo_picture(row.get("web_albumpic_short")) or row.get("hts_MVPIC") or row.get("img")
    elif source == "MiguMusicClient":
        ident, title = row.get("contentId"), row.get("name") or row.get("songName")
        singer = names(row.get("singers") or row.get("singerList"))
        album = row.get("album") or names(row.get("albums"))
        pictures = [i for i in row.get("imgItems") or [] if i.get("img")]
        cover = next((i["img"] for i in pictures if i.get("imgSizeType") == "02"),
                     pictures[0]["img"] if pictures else row.get("img1"))
        if cover:
            cover = urljoin("https://d.musicapp.migu.cn/", cover)
    elif source == NETEASE:
        ident, title, singer = row.get("id"), row.get("name"), names(row.get("ar"))
        al = row.get("al") or {}
        album, cover = al.get("name"), al.get("picUrl")
        seconds = float(row.get("dt") or 0) / 1000
    elif source == QQ:
        ident = row.get("mid") or row.get("songmid")
        title, singer = row.get("title") or row.get("songname"), names(row.get("singer"))
        al = row.get("album") or {}
        mid = al.get("mid") or row.get("albummid")
        album, seconds = al.get("title") or al.get("name") or row.get("albumname"), row.get("interval")
        cover = f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{mid}.jpg" if mid else ""
    elif source == KUGOU:
        ident = row.get("FileHash") or row.get("hash")
        title = row.get("SongName") or row.get("songname") or row.get("OriSongName")
        singer = row.get("SingerName") or names(row.get("Singers"))
        album = row.get("AlbumName") or row.get("album_name")
        cover = (row.get("Image") or row.get("cover_url") or "").replace("{size}", "240")
    else:
        ident, title, singer = row.get("id"), row.get("name"), row.get("artist")
        album, cover = "", ""
    if not ident or not plain(title):
        raise ValueError("Missing track identity")
    return dict(identifier=str(ident), song_name=plain(title), singers=plain(singer) or "未知歌手",
                album=plain(album) or "单曲", seconds=seconds, cover_url=cover or "",
                artist=artists[0] if len(artists) == 1 else None, artists=artists)


def song_rows(source, rows, limit=SONG_LIMIT):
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


async def search_songs(client, source, keyword, page=1, qq_common=None):
    """Cache a normal provider page. Stream only the best few hits initially."""
    if source == KUWO:
        r = await client.get(KUWO_SEARCH, params=dict(KUWO_PARAMS, ft="music", all=keyword, pn=page-1, rn=CATALOG_SIZE))
        rows = checked(r).json().get("abslist") or []
    elif source == "MiguMusicClient":
        params = {"text": keyword, "pageNo": page, "pageSize": CATALOG_SIZE, "isCopyright": 1, "sort": 1,
                  "searchSwitch": str({"song": 1, "album": 0, "singer": 0, "tagSong": 1, "mvSong": 0, "bestShow": 1})}
        r = await client.get("https://c.musicapp.migu.cn/v1.0/content/search_all.do", params=params,
                             headers={"Referer": "https://h5.nf.migu.cn/", "ua": "Android_migu",
                                      "version": "6.8.8", "channel": "014021I", "subchannel": "014021I"})
        rows = checked(r).json()["songResultData"].get("result", [])
    elif source == "KugouMusicClient":
        r = await client.get("https://songsearch.kugou.com/song_search_v2", params={
            "format": "json", "keyword": keyword, "platform": "WebFilter", "page": page, "pagesize": CATALOG_SIZE})
        rows = checked(r).json()["data"]["lists"]
    elif source == "NeteaseMusicClient":
        r = await client.post("https://music.163.com/api/cloudsearch/pc", headers={"Referer": "https://music.163.com/"},
                              data={"s": keyword, "type": "1", "limit": str(CATALOG_SIZE),
                                    "offset": str((page-1)*CATALOG_SIZE)})
        rows = checked(r).json()["result"].get("songs", [])
    elif source == QQ:
        try:
            data = await qq_search(client, qq_common, keyword, page, 0, CATALOG_SIZE)
            rows = data["body"].get("item_song") or []
        except QQSearchUnavailable:
            if page != 1:
                raise
            rows = await qq_suggestions(client, keyword)
    elif source == "GequbaoMusicClient":
        r = await client.get("https://www.gequbao.com/s/" + quote(keyword, safe=""))
        soup = BeautifulSoup(checked(r).content, "lxml")
        rows = []
        for a in soup.select('div.card div.row a[href^="/music/"][title]'):
            href = a["href"]
            if not re.fullmatch(r"/music/\d+", href):
                continue
            parent = a.find_parent("div", class_="row")
            singer = parent.select_one("small.text-jade")
            rows.append(dict(id=href.split("/")[-1], name=a.get_text(strip=True) or a["title"],
                             artist=singer.get_text(strip=True) if singer else "", url="https://www.gequbao.com" + href))
    else:
        raise CatalogError("不支持的音源")
    return song_rows(source, rows, CATALOG_SIZE)


def checked(response):
    if response.status_code in (401, 403, 429):
        raise CatalogError("访问受限")
    if response.status_code != 200:
        raise CatalogError(f"请求失败 ({response.status_code})")
    return response


class QQSearchUnavailable(CatalogError):
    pass


async def qq_suggestions(client, keyword):
    """QQ's public search suggestions contain song IDs, not a full result page."""
    headers = {"Referer": "https://y.qq.com/"}
    response = await client.get("https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg",
                                params=dict(key=keyword, format="json", platform="yqq.json"), headers=headers)
    suggestions = checked(response).json()["data"]["song"].get("itemlist") or []
    mids = [s["mid"] for s in suggestions[:SONG_LIMIT] if s.get("mid")]
    if not mids:
        raise CatalogError("QQ 音乐搜索暂不可用")
    payload = {"comm": {"ct":24, "cv":0, "format":"json"}}
    for i, mid in enumerate(mids):
        payload[f"req_{i}"] = dict(module="music.pf_song_detail_svr", method="get_song_detail_yqq",
                                    param=dict(song_mid=mid, song_type=0))
    response = await client.post(QQMusicClientUtils.endpoint, json=payload, headers=headers)
    data = checked(response).json()
    rows = []
    for i, mid in enumerate(mids):
        track = data.get(f"req_{i}", {}).get("data", {}).get("track_info") or {}
        if track.get("mid") == mid:
            rows.append(dict(track, _suggested=True))
    if not rows:
        raise CatalogError("QQ 音乐搜索暂不可用")
    return rows


async def qq_call(client, common, module, method, params):
    key = f"{module}.{method}"
    payload = {"comm": common, key: {"module": module, "method": method, "param": params}}
    r = await client.post(QQMusicClientUtils.endpoint, json=payload, headers={"Referer": "https://y.qq.com/"})
    part = checked(r).json()[key]
    if part.get("code") == 2001 and method == "DoSearchForQQMusicMobile":
        raise QQSearchUnavailable("QQ 音乐搜索暂不可用")
    if part.get("code") != 0:
        raise CatalogError("QQ 音乐暂不可用，请稍后重试")
    return part["data"]


async def qq_search(client, common, keyword, page, kind, size):
    params = dict(searchid=QQMusicClientUtils.randomsearchid(), query=keyword, search_type=kind,
                  num_per_page=size, page_num=page, highlight=0, grp=1)
    return await qq_call(client, common, "music.search.SearchCgiService", "DoSearchForQQMusicMobile", params)


def kugou_request(path, params, headers, body=None):
    # musicdl provides a synchronous client for the public artist catalog.
    with Session(timeout=SEARCH_TIMEOUT) as session:
        result = KugouMusicClientUtils.sendrequest(session, "POST" if body else "GET", path,
                                                   params=params, headers=headers, cookies={}, data=body)
    if result.get("status") != 1:
        raise CatalogError("酷狗音乐暂不可用，请稍后重试")
    return result["data"]


def kugou_track(row):
    # Only retain the fields needed by the song card and the existing musicdl parser.
    audio, album = row.get("audio_info") or {}, row.get("album_info") or {}
    singers = [s.get("base") or {} for s in row.get("authors") or []]
    return dict(FileHash=audio.get("hash") or audio.get("hash_128"), SongName=row.get("audio_name"),
                FileSize=audio.get("filesize_128") or audio.get("filesize"), Bitrate=audio.get("bitrate"),
                HQFileSize=audio.get("filesize_320"), HQBitrate=320,
                SQFileSize=audio.get("filesize_flac"), SQBitrate=audio.get("bitrate_flac"),
                ResFileSize=audio.get("filesize_high"), ResBitrate=audio.get("bitrate_high"),
                SingerName=row.get("author_name"), AlbumName=album.get("album_name"),
                Singers=[dict(id=s.get("author_id"), name=s.get("author_name")) for s in singers],
                Image=(album.get("cover") or "").replace("http://", "https://").replace("{size}", "240"),
                Duration=float(audio.get("duration") or 0) / 1000, AlbumID=row.get("album_id"),
                MixSongID=row.get("album_audio_id"))


async def search_artists(client, source, keyword, page, qq_common=None):
    offset = (page - 1) * ARTIST_SIZE
    if source == KUWO:
        r = await client.get(KUWO_SEARCH, params=dict(KUWO_PARAMS, ft="artist", all=keyword, pn=page-1, rn=ARTIST_SIZE))
        data = checked(r).json()
        listing, total = data.get("abslist"), data["TOTAL"]
    elif source == NETEASE:
        r = await client.post("https://music.163.com/api/cloudsearch/pc", headers={"Referer": "https://music.163.com/"},
                              data=dict(s=keyword, type="100", limit=str(ARTIST_SIZE), offset=str(offset)))
        data = checked(r).json()["result"]
        listing, total = data.get("artists"), data.get("artistCount", 0)
    elif source == QQ:
        data = await qq_search(client, qq_common, keyword, page, 1, ARTIST_SIZE)
        listing, total = data["body"].get("singer"), data["meta"]["sum"]
    elif source == KUGOU:
        data = await asyncio.to_thread(kugou_request, "/v1/search/author",
                                       dict(keyword=keyword, page=page, pagesize=ARTIST_SIZE),
                                       {"x-router": "complexsearch.kugou.com"})
        listing, total = data.get("lists"), data["total"]
    else:
        raise CatalogError("不支持的歌手平台")
    artists = [a for row in listing or [] if (a := artist_meta(source, row))]
    if listing and not artists:
        raise CatalogError("歌手信息暂时无法读取")
    return dict(source=source, artists=artists, total=int(total or 0), page=page, size=ARTIST_SIZE)


async def artist_songs(client, aid, page, source=KUWO, qq_common=None):
    if not valid_artist(source, aid):
        raise CatalogError("无效的歌手")
    offset = (page - 1) * PAGE_SIZE
    name = ""
    if source == KUWO:
        r = await client.get("https://search.kuwo.cn/r.s", params={"stype": "artist2music", "artistid": aid,
                             "pn": page-1, "rn": PAGE_SIZE, "encoding": "utf8", "rformat": "json", "mobi": 1, "sortby": 0})
        data = checked(r).json()
        if int(data.get("pn", -1)) != page-1:
            raise CatalogError("曲库返回的页码不匹配")
        total, listing, name = int(data["total"]), data.get("musiclist"), plain(data.get("artist"))
    elif source == NETEASE:
        r = await client.post("https://music.163.com/api/v1/artist/songs", headers={"Referer": "https://music.163.com/"},
                              data=dict(id=aid, private_cloud="true", work_type="1", order="hot",
                                        limit=str(PAGE_SIZE), offset=str(offset)))
        data = checked(r).json()
        total, listing = int(data["total"]), data.get("songs")
    elif source == QQ:
        data = await qq_call(client, qq_common, "musichall.song_list_server", "GetSingerSongList",
                             dict(singerMid=aid, order=1, begin=offset, num=PAGE_SIZE))
        if data.get("singerMid") != aid:
            raise CatalogError("曲库返回的歌手不匹配")
        total = int(data["totalNum"])
        listing = [item["songInfo"] for item in data.get("songList") or []]
    else:
        data = await asyncio.to_thread(kugou_request, "/kmr/v1/author/audios",
                                       dict(author_id=aid, page=page, pagesize=PAGE_SIZE),
                                       {"x-router": "openapi.kugou.com", "kg-tid": "26"})
        total, listing = int(data["total"]), [kugou_track(row) for row in data.get("songs") or []]
    if offset >= total and page > 1:
        raise CatalogError("页码超出范围")
    if not listing and total:
        raise CatalogError("本页暂时无法读取")
    rows = song_rows(source, listing, PAGE_SIZE)
    if not name:
        name = next((a["name"] for info, _ in rows for a in info["artists"] if a["id"] == aid), "")
    return dict(source=source, id=aid, name=name, rows=rows, total=total, page=page, size=PAGE_SIZE)


def bio_text(value):
    text = re.sub(r"<(?:br\s*/?|/p)>", "\n", str(value or ""), flags=re.I)
    return "\n".join(line.strip() for line in plain(text).splitlines() if line.strip())[:12000]


async def artist_detail(client, source, aid):
    """Retrieve a short biography by platform ID, independently of song pagination."""
    if not valid_artist(source, aid):
        raise CatalogError("无效的歌手编号")
    if source == KUWO:
        r = await client.get("https://search.kuwo.cn/r.s", params=dict(
            stype="artistinfo", artistid=aid, encoding="utf8", rformat="json", mobi=1))
        d = checked(r).json()
        ident, name = d.get("id"), d.get("name")
        bio, alias, photo = d.get("desc") or d.get("info"), d.get("aartist"), d.get("hts_pic")
        fields = [("地区", d.get("country")), ("生日", d.get("birthday")), ("专辑", d.get("albumnum"))]
    elif source == NETEASE:
        r = await client.get("https://music.163.com/api/artist/head/info/get", params={"id": aid},
                             headers={"Referer": "https://music.163.com/"})
        d = checked(r).json()["data"]["artist"]
        ident, name = d.get("id"), d.get("name")
        bio, photo = d.get("briefDesc"), d.get("avatar") or d.get("cover")
        alias = " / ".join(str(a) for a in (d.get("alias") or [])[:4])
        fields = [("专辑", d.get("albumSize")), ("MV", d.get("mvSize"))]
    elif source == QQ:
        d = await qq_call(client, {"ct":24, "cv":0, "format":"json"}, "music.musichallSinger.SingerInfoInter",
                          "GetSingerDetail", dict(singer_mids=[aid], singer_id=[], ex_singer=1, wiki_singer=1))
        item = next((x for x in d.get("singer_list") or [] if x.get("basic_info", {}).get("singer_mid") == aid), {})
        basic, extra = item.get("basic_info", {}), item.get("ex_info", {})
        ident, name = basic.get("singer_mid"), basic.get("name")
        alias, bio = extra.get("foreign_name"), extra.get("desc")
        pmid = basic.get("singer_pmid") or aid
        photo = f"https://y.gtimg.cn/music/photo_new/T001R300x300M000{pmid}.jpg"
        fields = [("生日", extra.get("birthday"))]
    else:
        d = await asyncio.to_thread(kugou_request, "/kmr/v3/author", {},
                                    {"x-router": "openapi.kugou.com", "kg-tid": "36"}, {"author_id": int(aid)})
        ident, name = d.get("author_id"), d.get("author_name")
        photo, alias, bio = d.get("sizable_avatar"), "", d.get("intro")
        if not bio:
            bio = next((s.get("content") for s in d.get("long_intro") or [] if s.get("content")), "")
        fields = [("生日", d.get("birthday")), ("专辑", d.get("album_count")), ("MV", d.get("mv_count"))]
    if str(ident) != aid:
        raise CatalogError("平台暂未提供该歌手的资料")
    return dict(source=source, id=aid, name=plain(name), bio=bio_text(bio), alias=plain(alias)[:150],
                cover=(photo or "").replace("{size}", "240").replace("http://", "https://", 1),
                facts=[dict(label=k, value=plain(v)[:60]) for k,v in fields
                       if plain(v) not in ("", "0", "0000-00-00", "暂无", "未知")])


class Catalog:
    """A single I/O loop owns all HTTP handles and cache entries. Cancel a future to abort its transfer."""
    def __init__(self):
        self._cache = OrderedDict()
        self._client = None
        self._qq_setup = None
        self._loop = asyncio.SelectorEventLoop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True, name="catalog")
        self._thread.start()

    def submit(self, fn, *args, refresh=False):
        return asyncio.run_coroutine_threadsafe(self._fetch(fn, args, refresh), self._loop)

    async def _query(self, fn, args):
        if fn is artist_songs and args[-1] == QQ:
            return await fn(self._client, *args, qq_common={"ct":24, "cv":0, "format":"json"})
        if fn in (search_songs, search_artists) and args[0] == QQ:
            # musicdl's QQ initializer performs a synchronous network request. Share
            # initialization without holding up the other catalogs or sending it a keyword.
            if self._qq_setup is None:
                handle = self._qq_setup = Future()
                def initialize():
                    try:
                        handle.set_result(QQMusicClientUtils.buildcommonparams())
                    except Exception as exc:
                        handle.set_exception(exc)
                threading.Thread(target=initialize, daemon=True, name="qq-init").start()
            try:
                common = await asyncio.shield(asyncio.wrap_future(self._qq_setup))
            except Exception:
                self._qq_setup = None
                raise
            return await fn(self._client, *args, qq_common=common)
        return await fn(self._client, *args)

    async def _fetch(self, fn, args, refresh):
        key = (fn, args)
        cached = self._cache.get(key)
        if not refresh and cached and cached[0] > time.monotonic():
            self._cache.move_to_end(key)
            if cached[2]:
                raise CatalogError(cached[2])
            return cached[1], True
        if self._client is None:
            self._client = AsyncSession(max_clients=12, timeout=SEARCH_TIMEOUT, discard_cookies=True)
        error, result = "", None
        try:
            result = await asyncio.wait_for(self._query(fn, args), SEARCH_TIMEOUT)
        except (asyncio.TimeoutError, Timeout):
            error = "超时"
        except CatalogError as exc:
            error = str(exc)
        except (KeyError, AttributeError, TypeError, ValueError):
            error = "返回数据异常"
        except Exception:
            error = "连接失败"
        if not error or fn is search_songs:
            self._cache[key] = (time.monotonic() + (15 if error else 300), result, error)
            self._cache.move_to_end(key)
            while len(self._cache) > 100:
                self._cache.popitem(last=False)
        if error:
            raise CatalogError(error)
        return result, False

    def close(self):
        if self._client:
            asyncio.run_coroutine_threadsafe(self._client.close(), self._loop).result(timeout=3)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=3)
        self._loop.close()
