"""Fetch only the selected track's lyrics. No audio lookup or playback required."""
import base64
import html
import re
from urllib.parse import urlsplit

from musicdl.modules.utils.kuwoutils import KuwoMusicClientUtils

from music_catalog import KUGOU, KUWO, NETEASE, QQ, checked

STAMP = re.compile(r"\[(\d{1,3}):([0-5]?\d)(?:[.:](\d{1,3}))?\]")


def parse_lyrics(raw):
    """Return plain lines, or a timeline including repeated timestamps and translations."""
    text = html.unescape(str(raw or "")[:256000]).lstrip("\ufeff").strip()
    if not text or text.upper() in ("NULL", "NONE") or text.lower().startswith(("<html", "<!doctype")):
        return []
    shift = re.search(r"\[offset:\s*([+-]?\d{1,8})\]", text, re.I)
    offset = int(shift[1]) if shift else 0
    timed, untimed = {}, []
    for line in text.splitlines():
        stamps = STAMP.findall(line)
        line = STAMP.sub("", line).strip()
        line = re.sub(r"<\d{1,3}:\d{2}(?:\.\d+)?>", "", line).strip()
        if not line or re.fullmatch(r"\[[A-Za-z]+:.*\]", line):
            continue
        if not stamps:
            untimed.append({"time": None, "text": line})
        for mm, ss, frac in stamps:
            ms = (int(mm) * 60 + int(ss)) * 1000 + int(frac.ljust(3, "0"))
            lines = timed.setdefault(max(0, ms - offset), [])
            if line not in lines:
                lines.append(line)
    return [{"time": ms / 1000, "text": "\n".join(timed[ms])} for ms in sorted(timed)] or untimed


async def fetch_lyrics(client, source, sid, lyric_url="", copyright_id=""):
    if source == KUWO:
        params = KuwoMusicClientUtils.buildlyricsparams(sid, True)
        r = await client.get("https://newlyric.kuwo.cn/newlyric.lrc?" + params)
        decoded = KuwoMusicClientUtils.decodelyrics(checked(r).content, True)
        return KuwoMusicClientUtils.convertrawlrc(decoded) if decoded else ""
    if source == NETEASE:
        r = await client.post("https://music.163.com/api/song/lyric", data=dict(id=sid, lv="-1", tv="-1"),
                              headers={"Referer": "https://music.163.com/"})
        return (checked(r).json().get("lrc") or {}).get("lyric", "")
    if source == QQ:
        r = await client.get("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
                             params=dict(songmid=sid, format="json", platform="yqq"),
                             headers={"Referer": "https://y.qq.com/portal/player.html"})
        return base64.b64decode(checked(r).json().get("lyric") or "").decode("utf-8-sig", "replace")
    if source == KUGOU:
        r = await client.get("https://krcs.kugou.com/search", params=dict(
            hash=sid, ver=1, client="mobi", man="yes", duration=-1, keyword=""))
        matches = checked(r).json().get("candidates")
        if not matches:
            return ""
        r = await client.get("https://lyrics.kugou.com/download", params=dict(
            ver=1, client="pc", id=matches[0]["id"], accesskey=matches[0]["accesskey"], fmt="lrc", charset="utf8"))
        return base64.b64decode(checked(r).json().get("content") or "").decode("utf-8-sig", "replace")
    if source == "MiguMusicClient":
        if not lyric_url and copyright_id:
            r = await client.get("https://app.c.nf.migu.cn/MIGUM3.0/strategy/pc/listen/v1.0",
                                 params=dict(scene="", netType="01", resourceType="2", toneFlag="PQ",
                                             contentId=sid, copyrightId=copyright_id))
            lyric_url = (checked(r).json().get("data") or {}).get("lrcUrl") or ""
        url = urlsplit(lyric_url)
        if url.scheme in ("http", "https") and (url.hostname or "").endswith(".migu.cn"):
            r = await client.get(url._replace(scheme="https").geturl(), allow_redirects=False,
                                 headers={"Referer": "https://y.migu.cn/"})
            return checked(r).content.decode("utf-8-sig", "replace")
    return ""
