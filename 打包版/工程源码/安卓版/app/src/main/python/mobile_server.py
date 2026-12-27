"""Localhost threaded Flask API for Android WebView (and standalone local testing)."""
from __future__ import annotations

import logging
import os
import re
import socket
import threading
from pathlib import Path
from typing import Optional

import requests
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from werkzeug.serving import make_server

from mobile_catalog import CatalogError
from mobile_service import EXT_TO_MIME, SOURCE_ORDER, SUPPORTED_SOURCES, MobileMusicService

logging.getLogger("werkzeug").setLevel(logging.ERROR)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

_server_lock = threading.Lock()
_running_url: Optional[str] = None
_service: Optional[MobileMusicService] = None


def get_service() -> MobileMusicService:
    global _service
    if _service is None:
        default_root = BASE_DIR / "_runtime"
        _service = MobileMusicService(default_root / "files", default_root / "cache")
    return _service


app = Flask(__name__, static_folder=None)


@app.before_request
def local_only():
    host = (request.host or "").split(":")[0]
    if host not in ("127.0.0.1", "localhost"):
        return jsonify(error="仅限本机访问"), 403


@app.after_request
def security_headers(resp: Response) -> Response:
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.path.startswith("/api/") and request.path != "/api/cover":
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(CatalogError)
def handle_catalog_error(err: CatalogError):
    return jsonify(error=str(err)), 503


@app.errorhandler(TimeoutError)
def handle_timeout(_err: TimeoutError):
    return jsonify(error="请求超时，请重试"), 504


@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/static/<path:filename>")
def static_files(filename: str):
    return send_from_directory(STATIC_DIR, filename)


@app.get("/api/bootstrap")
def api_bootstrap():
    svc = get_service()
    selected = set(svc.store.get_selected_sources())
    sources = [
        {
            "id": sid,
            "label": SUPPORTED_SOURCES[sid]["label"],
            "short": SUPPORTED_SOURCES[sid]["short"],
            "selected": sid in selected,
        }
        for sid in SOURCE_ORDER
    ]
    return jsonify(
        {
            "sources": sources,
            "theme": svc.store.get_theme(),
            "folder": svc.get_folder_info(),
            "history": svc.store.get_history(),
            "downloads": svc.list_downloads(),
        }
    )


@app.post("/api/sources")
def api_sources():
    svc = get_service()
    data = request.get_json(silent=True) or {}
    saved = svc.store.set_selected_sources(data.get("sources") or [])
    return jsonify({"sources": saved})


@app.post("/api/theme")
def api_theme():
    svc = get_service()
    data = request.get_json(silent=True) or {}
    saved = svc.store.set_theme(str(data.get("theme") or "light"))
    return jsonify({"theme": saved})


@app.get("/api/folder")
def api_get_folder():
    return jsonify(get_service().get_folder_info())


@app.post("/api/desktop-folder")
def api_set_desktop_folder():
    svc = get_service()
    data = request.get_json(silent=True) or {}
    path_str = str(data.get("path") or "").strip()
    if not path_str:
        return jsonify(error="目录不能为空"), 400
    try:
        svc.store.set_desktop_download_dir(path_str)
        return jsonify(svc.get_folder_info())
    except Exception as exc:
        return jsonify(error=f"设置目录失败：{exc}"), 400


@app.get("/api/search")
def api_search():
    svc = get_service()
    keyword = (request.args.get("q") or "").strip()
    if not keyword:
        return jsonify(error="请输入歌名或歌手"), 400
    raw_sources = (request.args.get("sources") or "").strip()
    sources = [s.strip() for s in raw_sources.split(",") if s.strip() in SUPPORTED_SOURCES] or None
    query_id = request.args.get("id")
    refresh = request.args.get("refresh") == "1"

    @stream_with_context
    def generate():
        yield "retry: 10000\n\n"
        yield from svc.search_stream(keyword=keyword, sources=sources, query_id=query_id, refresh=refresh)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/search/cancel")
def api_cancel_search():
    get_service().cancel_search(request.args.get("id", ""))
    return jsonify(ok=True)


@app.get("/api/search/more")
def api_more_songs():
    svc = get_service()
    keyword = (request.args.get("q") or "").strip()
    source = request.args.get("source") or ""
    page = request.args.get("page", type=int)
    if not keyword or source not in SUPPORTED_SOURCES or not page or not (1 <= page <= 500):
        return jsonify(error="无效的分页请求"), 400
    return jsonify(svc.more_songs(source, keyword, page))


@app.get("/api/cover")
def api_cover():
    url = (request.args.get("url") or "").strip()
    fetched = get_service().fetch_cover(url)
    if not fetched:
        return "", 404
    data, ctype = fetched
    return Response(data, mimetype=ctype, headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/resolve/<token>")
def api_resolve(token: str):
    entry = get_service().resolve_track(token)
    if not entry:
        return jsonify(error="歌曲已过期，请重新搜索"), 404
    return jsonify(entry["meta"])


def _serve_bytes_range(data: bytes, mime: str) -> Response:
    total = len(data)
    rng = request.headers.get("Range")
    if not rng:
        return Response(
            data,
            status=200,
            mimetype=mime,
            headers={"Accept-Ranges": "bytes", "Content-Length": str(total)},
        )
    m = re.match(r"bytes=(\d*)-(\d*)", rng)
    if not m:
        return Response(data, status=200, mimetype=mime)
    start = int(m.group(1)) if m.group(1) else 0
    end = int(m.group(2)) if m.group(2) else total - 1
    end = min(end, total - 1)
    if start > end or start >= total:
        return Response(status=416, headers={"Content-Range": f"bytes */{total}"})
    chunk = data[start : end + 1]
    return Response(
        chunk,
        status=206,
        mimetype=mime,
        headers={
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(len(chunk)),
        },
    )


def _serve_fileobj_range(fobj, total: int, mime: str) -> Response:
    rng = request.headers.get("Range")
    start, end, status = 0, max(0, total - 1), 200
    if rng:
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        if m:
            start = int(m.group(1)) if m.group(1) else 0
            end = int(m.group(2)) if m.group(2) else total - 1
            end = min(end, total - 1)
            if start > end or start >= total:
                fobj.close()
                return Response(status=416, headers={"Content-Range": f"bytes */{total}"})
            status = 206

    length = (end - start + 1) if total > 0 else 0
    fobj.seek(start)

    def gen():
        remaining = length
        try:
            while remaining > 0:
                chunk = fobj.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk
        finally:
            fobj.close()

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(length)}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{total}"
    return Response(stream_with_context(gen()), status=status, mimetype=mime, headers=headers)


@app.get("/api/stream/<token>")
def api_stream(token: str):
    entry = get_service().resolve_track(token)
    if not entry:
        return "expired", 404
    song = entry["song_info"]
    meta = entry["meta"]
    mime = EXT_TO_MIME.get(meta["ext_raw"], "audio/mpeg")

    pre_bytes = getattr(song, "downloaded_contents", None)
    if pre_bytes:
        return _serve_bytes_range(pre_bytes, mime)

    url = getattr(song, "download_url", None)
    if not isinstance(url, str) or not url.startswith("http"):
        return "no url", 404

    upstream_headers = dict(entry["headers"])
    if request.headers.get("Range"):
        upstream_headers["Range"] = request.headers["Range"]

    try:
        upstream = requests.get(
            url,
            headers=upstream_headers,
            cookies=entry["cookies"],
            stream=True,
            timeout=(10, 30),
            verify=False,
        )
        upstream.raise_for_status()
    except Exception as exc:
        return str(exc), 502

    out_headers = {"Accept-Ranges": "bytes"}
    for h in ("Content-Length", "Content-Range", "Content-Type"):
        if h in upstream.headers:
            out_headers[h] = upstream.headers[h]
    out_headers.setdefault("Content-Type", mime)

    def generate():
        try:
            for chunk in upstream.iter_content(chunk_size=64 * 1024):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    return Response(stream_with_context(generate()), status=upstream.status_code, headers=out_headers)


@app.get("/api/local-audio/<dl_id>")
def api_local_audio(dl_id: str):
    opened = get_service().open_downloaded_stream(dl_id)
    if not opened:
        return "file not found", 404
    fobj, total, mime = opened
    return _serve_fileobj_range(fobj, total, mime)


@app.post("/api/download")
def api_start_download():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    if not token:
        return jsonify(error="缺少歌曲标识"), 400
    res = get_service().start_download(token)
    if "error" in res:
        return jsonify(res), 404
    return jsonify(res)


@app.get("/api/downloads")
def api_downloads():
    svc = get_service()
    return jsonify({"downloads": svc.list_downloads(), "folder": svc.get_folder_info()})


@app.delete("/api/download/<dl_id>")
def api_delete_download(dl_id: str):
    svc = get_service()
    rec = svc.get_download_record(dl_id)
    if rec and rec.get("status") == "downloading":
        return jsonify(error="正在下载中，请稍候"), 409
    svc.store.delete_download(dl_id)
    return jsonify(ok=True)


@app.delete("/api/history")
def api_delete_history():
    kw = request.args.get("keyword")
    return jsonify({"history": get_service().store.clear_history(kw if kw else None)})


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_android_server(files_dir: str, cache_dir: str) -> str:
    """Entrypoint invoked by Kotlin MainActivity via Chaquopy."""
    global _running_url, _service
    with _server_lock:
        if _running_url:
            return _running_url
        _service = MobileMusicService(Path(files_dir), Path(cache_dir))
        port = _find_free_port()
        server = make_server("127.0.0.1", port, app, threaded=True)
        t = threading.Thread(target=server.serve_forever, daemon=True, name="flask-mobile")
        t.start()
        _running_url = f"http://127.0.0.1:{port}/"
        return _running_url


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5055"))
    runtime_dir = BASE_DIR / "_runtime"
    _service = MobileMusicService(runtime_dir / "files", runtime_dir / "cache")
    print(f"Mobile Music Server running at http://127.0.0.1:{port}/", flush=True)
    make_server("127.0.0.1", port, app, threaded=True).serve_forever()
