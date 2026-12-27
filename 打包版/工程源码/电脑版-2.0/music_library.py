"""Portable player state. Persist only server-known songs, never resolved media URLs."""
from __future__ import annotations
import re

from music_catalog import CatalogError, NETEASE, KUGOU, KUWO, QQ
from music_quality import LEVELS, MIGU

PREFERENCES = ("auto", *LEVELS)
MAX_QUEUE = 500
MAX_PLAYLISTS = 60
MAX_SAVED = 5000
KEY = re.compile(r"[a-zA-Z]{2,32}:[a-zA-Z0-9_-]{1,80}")


def unique_keys(values, limit):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(k for k in values if isinstance(k, str) and KEY.fullmatch(k)))[:limit]


def bounded_number(value, default, lower, upper):
    return max(lower, min(value, upper)) if isinstance(value, (int, float)) else default


def normalize_library(data):
    queue = unique_keys(data.get("queue"), MAX_QUEUE)
    playlists, seen = [], set()
    for item in (data.get("playlists") or [])[:MAX_PLAYLISTS]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:40]
        key = str(item.get("id") or "")
        if name and re.fullmatch(r"[\w-]{1,64}", key) and key not in seen:
            playlists.append(dict(id=key, name=name, keys=unique_keys(item.get("keys"), MAX_QUEUE)))
            seen.add(key)
    overrides = data.get("overrides")
    choices = {k:v for k,v in list(overrides.items())[-1000:] if KEY.fullmatch(k) and v in PREFERENCES} \
        if isinstance(overrides, dict) else {}
    local = data.get("local_choices")
    local_choices = {k:v for k,v in list(local.items())[-300:] if KEY.fullmatch(k)
                     and isinstance(v, str) and re.fullmatch(r"[\w-]{1,64}", v)} if isinstance(local, dict) else {}
    return dict(queue=queue, playlists=playlists, recent=unique_keys(data.get("recent"), 100),
                current=data.get("current") if data.get("current") in queue else "",
                position=bounded_number(data.get("position"), 0, 0, 86400) if data.get("current") in queue else 0,
                resume=data.get("resume") is not False,
                theme=data.get("theme") if data.get("theme") in ("light", "dark", "system") else "light",
                quality=data.get("quality") if data.get("quality") in PREFERENCES else "auto",
                repeat=data.get("repeat") if data.get("repeat") in ("off", "all", "one") else "off",
                shuffle=data.get("shuffle") is True, overrides=choices, local_choices=local_choices,
                volume=bounded_number(data.get("volume"), .75, 0, 1))


def library_keys(library):
    keys = set(library["queue"]) | set(library["recent"])
    for playlist in library["playlists"]:
        keys.update(playlist["keys"])
    if len(keys) > MAX_SAVED:
        raise CatalogError("已达到本地曲库的容量上限，请先整理歌单")
    return keys


def portable_meta(meta):
    return {k:v for k,v in meta.items() if k in {
        "fav_key", "source", "identifier", "source_label", "song_name", "singers",
        "album", "artist", "artists", "duration", "seconds", "approximate_duration", "cover_url", "cover_proxy",
        "qualities", "copyright_id", "file_size_bytes", "file_size", "ext", "lossless"
    }}


def listing_seed(source, row):
    """Minimal catalog fields needed by an existing client after a restart."""
    fields = {
        KUWO: ("MUSICRID", "SONGNAME", "DURATION", "ARTIST", "ARTISTID", "ALBUM", "MINFO",
               "musicrid", "name", "duration", "artist", "album", "artistid", "allartistid",
               "web_albumpic_short", "web_artistpic_short"),
        NETEASE: ("id", "name", "dt", "ar", "al", "l", "h", "sq", "hr"),
        QQ: ("id", "mid", "name", "title", "singer", "album", "interval", "songmid", "songname",
             "albummid", "albumname"),
        KUGOU: ("FileHash", "SongName", "SingerName", "AlbumName", "Singers", "Duration",
                "Image", "Bitrate", "HQBitrate", "SQBitrate", "ResBitrate", "FileSize",
                "HQFileSize", "SQFileSize", "ResFileSize", "AlbumID", "MixSongID"),
        MIGU: ("contentId", "copyrightId", "name", "songName", "singers", "singerList",
               "albums", "album", "imgItems", "duration", "lyricUrl"),
    }
    seed = {k:row[k] for k in fields.get(source, ()) if k in row}
    if source == QQ:
        seed["file"] = {k:v for k,v in (row.get("file") or {}).items()
                        if k in ("media_mid", "size_128mp3", "size_320mp3", "size_flac",
                                 "size_96ogg", "size_320ogg", "size_96aac")}
    if source == MIGU:
        for group in ("rateFormats", "newRateFormats", "audioFormats"):
            seed[group] = [{k:v for k,v in item.items() if k in {
                "resourceType", "formatType", "format", "size", "fileType",
                "androidFileType", "androidAccuracyLevel", "androidSize"
            }} for item in row.get(group) or [] if isinstance(item, dict)]
    return seed

