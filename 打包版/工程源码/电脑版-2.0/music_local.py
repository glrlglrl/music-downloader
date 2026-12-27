"""Index individual files selected in the Windows dialog, without copying or uploading audio."""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import mutagen
from mutagen.flac import StreamInfo
from mutagen.id3 import ID3

LOCAL = "LocalMusicClient"
LOCAL_EXTENSIONS = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac"}


def tag_text(tags, *names):
    for name in names:
        value = tags.get(name)
        if value:
            if isinstance(value, (list, tuple)):
                value = ", ".join(map(str, value))
            return str(value).strip()[:300]
    return ""


def read_audio(path):
    result = mutagen.File(path)
    # Files without tags may have valid audio info but an empty mapping.
    if result is None or not getattr(result, "info", None):
        raise ValueError("无法读取音频信息")
    return result


@lru_cache(maxsize=512)
def file_properties(path, size, mtime_ns):
    """Read technical metadata only. Recheck when the file changes on disk."""
    try:
        info = None
        if Path(path).suffix.lower() == ".flac":
            # Avoid loading embedded artwork for every FLAC in the download list.
            with open(path, "rb") as fp:
                header = fp.read(8)
                if (header[:4] == b"fLaC" and len(header) == 8 and header[4] & 127 == 0
                        and int.from_bytes(header[5:], "big") == 34):
                    info = StreamInfo(fp)
        if info is None:
            info = read_audio(path).info
        seconds = float(getattr(info, "length", 0) or 0)
        return dict(sample_rate=int(getattr(info, "sample_rate", 0) or 0),
                    bits=int(getattr(info, "bits_per_sample", 0) or 0),
                    kbps=round((getattr(info, "bitrate", 0) or (size*8/seconds if seconds else 0))/1000))
    except Exception:
        # A missing or malformed header must not break the rest of the library.
        return {}


def artwork(file):
    pictures = getattr(file, "pictures", [])
    if pictures:
        return pictures[0].data
    tags = file.tags
    if isinstance(tags, ID3):
        for pic in tags.getall("APIC"):
            return pic.data
    if tags and tags.get("covr"):
        return bytes(tags["covr"][0])
    return b""


def local_cover(path):
    data = artwork(read_audio(path))
    if len(data) > 10 * 1024 * 1024:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return data, "image/webp"
    return None


def inspect_file(path):
    path = Path(path).resolve()
    if not path.is_file() or path.suffix.lower() not in LOCAL_EXTENSIONS:
        raise ValueError("不支持的本地文件")
    media = read_audio(path)
    info, tags = media.info, media.tags or {}
    size = path.stat().st_size
    secs = max(0, float(getattr(info, "length", 0) or 0))
    uid = hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()[:28]
    ext = path.suffix.lstrip(".").upper()
    title = tag_text(tags, "title", "TIT2", "\xa9nam") or path.stem
    artist = tag_text(tags, "artist", "TPE1", "\xa9ART", "aART", "albumartist")
    return dict(id="local-"+uid, fav_key=LOCAL+":"+uid, source=LOCAL, source_label="本地",
                song_name=title, singers=artist or "未知歌手", album=tag_text(tags, "album", "TALB", "\xa9alb") or "单曲",
                identifier=uid, path=str(path), filename=path.name, ext=ext, exists=True, status="done",
                seconds=secs, total=size, file_size_bytes=size, sample_rate=int(getattr(info, "sample_rate", 0) or 0),
                bits=int(getattr(info, "bits_per_sample", 0) or 0),
                kbps=round((getattr(info, "bitrate", 0) or (size*8/secs if secs else 0))/1000),
                cover_proxy=("/api/artwork/local-"+uid) if artwork(media) else "",
                cover_url="", qualities=[], artists=[])


def read_sidecar(path):
    if not path:
        return ""
    sidecar = Path(path).with_suffix(".lrc")
    try:
        if not sidecar.is_file() or sidecar.stat().st_size > 1024 * 1024:
            return ""
        data = sidecar.read_bytes()
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16", errors="replace")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("gb18030", errors="replace")
    except OSError:
        return ""
