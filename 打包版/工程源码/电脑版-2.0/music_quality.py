"""Catalog-only file sizes and explicit quality selection for musicdl 2.14.2."""
from __future__ import annotations

import re
from types import FunctionType, SimpleNamespace

from music_catalog import CatalogError, KUWO, KUGOU, NETEASE, QQ

MIGU = "MiguMusicClient"
LEVELS = ("standard", "high", "lossless", "hires")
QUALITY_NAMES = dict(zip(LEVELS, ("标准", "高品质", "无损", "Hi-Res")))
MIGU_LEVELS = {"PQ": "standard", "HQ": "high", "SQ": "lossless", "ZQ": "hires"}
LOSSLESS_EXTS = {"flac", "wav", "alac", "ape"}
MB = 1024 ** 2


class QualityUnavailable(CatalogError):
    """A particular explicit tier was refused or did not match the returned file."""


def size_bytes(value):
    """Some catalogs return integer bytes, others a string like 13.6Mb."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMG]?)(?:I?B)?", str(value or "").strip(), re.I)
    if not match or len(match[1]) > 18:
        return 0
    return int(float(match[1]) * {"": 1, "K": 1024, "M": MB, "G": 1024 * MB}[match[2].upper()])


def positive(value):
    try:
        n = int(value)
        return n if 0 < n < 10**10 else 0
    except (ValueError, TypeError, OverflowError):
        return 0


def quality_options(source, row, duration=None):
    """No network access. A listed format does not imply a playback entitlement."""
    options = {}
    try:
        seconds = float(duration or 0)
        if not 0 < seconds < 86400:
            seconds = 0
    except (TypeError, ValueError):
        seconds = 0

    def add(level, fmt, size, kbps=None, sample=None, bits=None, rounded=False):
        fmt = str(fmt or "").lstrip(".").lower()
        if level not in LEVELS or level in options or fmt not in {"flac", "mp3", "aac", "m4a", "ogg", "wav"}:
            return
        n, rate = size_bytes(size), positive(kbps)
        if not n and not (seconds and rate):
            return
        options[level] = dict(id=level, label=QUALITY_NAMES[level], ext=fmt.upper(),
                              bytes=n or round(seconds * rate * 125), estimated=not n or rounded,
                              kbps=rate, sample_rate=positive(sample), bits=positive(bits))

    if source == NETEASE:
        for code, level in zip(("l", "h", "sq", "hr"), LEVELS):
            file = row.get(code)
            if isinstance(file, dict):
                add(level, "mp3" if code in ("l", "h") else "flac", file.get("size"),
                    round(positive(file.get("br")) / 1000), file.get("sr"))
    elif source == KUWO:
        for spec in str(row.get("MINFO") or row.get("N_MINFO") or "").split(";"):
            fields = dict(p.split(":", 1) for p in spec.split(",") if ":" in p)
            ext, rate = fields.get("format"), positive(fields.get("bitrate"))
            if ext == "mp3" and rate in (128, 320):
                add("standard" if rate == 128 else "high", ext, fields.get("size"), rate, rounded=True)
            elif ext == "flac" and fields.get("level") == "ff":
                # Kuwo's 2000 is a catalog tier, not a measured bit rate.
                add("lossless", ext, fields.get("size"), rounded=True)
    elif source == QQ:
        file = row.get("file") or {}
        if isinstance(file, dict):
            for code, level, ext, rate in (("128mp3", "standard", "mp3", 128),
                                           ("320mp3", "high", "mp3", 320),
                                           ("flac", "lossless", "flac", None),
                                           ("96ogg", "standard", "ogg", 96),
                                           ("320ogg", "high", "ogg", 320),
                                           ("96aac", "standard", "m4a", 96)):
                if size_bytes(file.get("size_" + code)):
                    add(level, ext, file["size_" + code], rate)
    elif source == KUGOU:
        for prefix, level, fmt in zip(("", "HQ", "SQ", "Res"), LEVELS, ("mp3", "mp3", "flac", "flac")):
            if row.get(prefix+"FileHash") or size_bytes(row.get(prefix+"FileSize")):
                add(level, row.get(prefix+"ExtName") or fmt, row.get(prefix+"FileSize"), row.get(prefix+"Bitrate"))
    elif source == MIGU:
        for group in ("newRateFormats", "rateFormats", "audioFormats"):
            for file in row.get(group) or []:
                if not isinstance(file, dict):
                    continue
                tier = file.get("formatType")
                level = MIGU_LEVELS.get(tier)
                if not level:
                    continue
                fmt = file.get("androidFileType") or file.get("fileType") or ("mp3" if tier in ("PQ","HQ") else "flac")
                bits = str(file.get("androidAccuracyLevel") or "").lower().removesuffix("bit")
                add(level, fmt, file.get("androidSize") or file.get("size"),
                    {"PQ":128, "HQ":320}.get(tier), bits=bits)
    return [options[k] for k in LEVELS if k in options]


def selectable_qualities(source, row, options):
    """Catalog sizes alone say nothing about which files this session may use.

    A single control affects BOTH playback and saving. Only offer distinct,
    explicitly permitted tiers for which the client supports a fixed request.
    Other catalogs currently lack a reliable per-session grant for both uses.
    """
    if source != NETEASE:
        return []
    priv = row.get("privilege")
    if not isinstance(priv, dict) or str(priv.get("id")) != str(row.get("id")) or str(priv.get("st")) != "0":
        return []
    # maxBrLevel and downloadMaxbr describe the catalog, pl and dl the caller.
    ranks = {"standard": 1, "higher": 1, "exhigh": 2, "lossless": 3, "hires": 4}
    cap = min(ranks.get(str(priv.get(k)), 0) for k in ("plLevel", "dlLevel"))
    rate = min(positive(priv.get(k)) for k in ("pl", "dl"))
    allowed, seen = [], set()
    for q in options:
        index = LEVELS.index(q["id"])
        signature = q["ext"], q["bytes"]
        if (index >= cap or rate < (128000, 320000, 999000, 1999000)[index]
                or q["estimated"] or signature in seen):
            continue
        seen.add(signature)
        allowed.append(q["id"])
    return allowed if len(allowed) >= 2 else []


def quality_for(meta, key):
    if key == "auto":
        return None
    for option in meta.get("qualities") or []:
        if option["id"] == key:
            if key not in meta.get("selectable_qualities", ()):
                raise QualityUnavailable("该版本无法指定音质，请使用自动模式")
            return option
    raise CatalogError("平台没有列出该音质，请重新选择")


def match_returned_file(options, ext, size):
    """Report a level only when the returned format and size identify it."""
    if size <= 0:
        return None
    eligible = [q for q in options if q["ext"].lower() == ext and q["bytes"] and
                abs(q["bytes"] - size) <= max(16384, q["bytes"] * (.06 if q["estimated"] else .025))]
    return min(eligible, key=lambda q: abs(q["bytes"] - size), default=None)


def parse_selected(client, source, row, option):
    """Limit a single official-client call without editing package files or global state.

    The pinned library reads its ordered list from module variables for four
    clients. A per-call function namespace prevents concurrent tracks from
    overwriting one another's preferences. Migu takes its list from the row.
    """
    kind = option["id"]
    parser = client._parsewithofficialapiv1
    kwargs = dict(search_result=row, song_info_flac=None, lossless_quality_is_sufficient=False, request_overrides={})
    if source == MIGU:
        for key in ("rateFormats", "newRateFormats", "audioFormats"):
            row[key] = [f for f in row.get(key) or [] if isinstance(f, dict)
                        and MIGU_LEVELS.get(f.get("formatType")) == kind]
        return parser(**kwargs)

    fn = parser.__func__
    env = fn.__globals__.copy()
    if source == NETEASE:
        env["MUSIC_QUALITIES"] = [{"standard": "standard", "high": "exhigh",
                                  "lossless": "lossless", "hires": "hires"}[kind]]
    elif source == KUGOU:
        env["MUSIC_QUALITIES"] = ({"standard": "128", "high": "320",
                                   "lossless": "flac", "hires": "high"}[kind],)
    elif source == KUWO:
        env["KuwoMusicClient"] = SimpleNamespace(MUSIC_QUALITIES=[
            {"standard": (128, "mp3"), "high": (320, "mp3"), "lossless": (22000, "flac")}[kind]])
    elif source == QQ:
        fmt = {"standard":"MP3_128", "high":"MP3_320", "lossless":"FLAC"}[kind]
        if option["ext"] == "OGG":
            fmt = "OGG_96" if kind == "standard" else "OGG_320"
        elif option["ext"] == "M4A":
            fmt = "ACC_96"
        choice = getattr(env["SongFileType"], fmt).value
        env["SongFileType"] = SimpleNamespace(SORTED_QUALITIES=SimpleNamespace(value=[choice]))
    else:
        raise CatalogError("这个平台只支持自动音质")
    selected = FunctionType(fn.__code__, env, fn.__name__, fn.__defaults__, fn.__closure__)
    selected.__kwdefaults__ = fn.__kwdefaults__
    return selected(client, **kwargs)

