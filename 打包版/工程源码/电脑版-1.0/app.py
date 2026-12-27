"""
Minimalist Desktop GUI for CharlesPikachu/musicdl.

Runs a lightweight threaded Flask API on localhost and opens a frameless
native desktop window via pywebview (Edge WebView2 on Windows).
Also supports `--browser` (open in default browser) and `--server-only --port N`.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Optional

# Guard against None stdout/stderr in PyInstaller --windowed (--noconsole) builds
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import requests
from flask import Flask, Response, jsonify, request, send_file, send_from_directory, stream_with_context
from werkzeug.serving import make_server

from music_catalog import ARTIST_SOURCES, KUWO, CatalogError, valid_artist
from music_service import (
    APP_DIR,
    EXT_TO_MIME,
    RESOURCE_DIR,
    SOURCE_ORDER,
    SUPPORTED_SOURCES,
    MusicService,
)

STATIC_DIR = RESOURCE_DIR / "static"
service = MusicService()
app = Flask(__name__, static_folder=None)
logging.getLogger("werkzeug").setLevel(logging.ERROR)


# ---------------------------------------------------------------------------
# Static Frontend
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/static/<path:filename>")
def static_files(filename: str):
    return send_from_directory(STATIC_DIR, filename)


# ---------------------------------------------------------------------------
# Config & Sources
# ---------------------------------------------------------------------------
@app.route("/api/bootstrap")
def api_bootstrap():
    selected = set(service.store.get_selected_sources())
    sources = [
        {
            "id": sid,
            "label": SUPPORTED_SOURCES[sid]["label"],
            "short": SUPPORTED_SOURCES[sid]["short"],
            "selected": sid in selected,
            "artists": sid in ARTIST_SOURCES,
        }
        for sid in SOURCE_ORDER
    ]
    return jsonify(
        {
            "sources": sources,
            "download_dir": service.store.get_download_dir(),
            "history": service.store.get_history(),
            "favorites": service.store.get_favorites(),
            "downloads": service.list_downloads(),
        }
    )


@app.route("/api/sources", methods=["POST"])
def api_update_sources():
    data = request.get_json(silent=True) or {}
    sources = data.get("sources") or []
    saved = service.store.set_selected_sources(sources)
    return jsonify({"sources": saved})


@app.route("/api/download-dir", methods=["POST"])
def api_set_download_dir():
    data = request.get_json(silent=True) or {}
    path_str = (data.get("path") or "").strip()
    if not path_str:
        return jsonify({"error": "目录不能为空"}), 400
    try:
        saved = service.store.set_download_dir(path_str)
        return jsonify({"download_dir": saved})
    except Exception as err:
        return jsonify({"error": f"设置目录失败：{err}"}), 400


@app.route("/api/open-folder", methods=["POST"])
def api_open_folder():
    folder = service.store.get_download_dir()
    os.makedirs(folder, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return jsonify({"ok": True})
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@app.route("/api/reveal-file/<dl_id>", methods=["POST"])
def api_reveal_file(dl_id: str):
    path = service.get_download_path(dl_id)
    if not path:
        return jsonify({"error": "本地文件不存在或已被移除"}), 404
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
        return jsonify({"ok": True})
    except Exception as err:
        return jsonify({"error": str(err)}), 500


# ---------------------------------------------------------------------------
# Streaming Search (SSE)
# ---------------------------------------------------------------------------
@app.route("/api/search")
def api_search():
    keyword = (request.args.get("q") or "").strip()
    if not keyword:
        return jsonify({"error": "请输入歌名、歌手或关键词"}), 400

    raw_sources = (request.args.get("sources") or "").strip()
    sources = [s.strip() for s in raw_sources.split(",") if s.strip() in SUPPORTED_SOURCES] or None
    kind = request.args.get("kind", "song")
    if kind not in ("song", "artist", "versions"):
        return jsonify(error="不支持的搜索类型"), 400

    @stream_with_context
    def generate():
        yield "retry: 10000\n\n"
        yield from service.search_stream(keyword=keyword, sources=sources, query_id=request.args.get("id"),
                                         refresh=request.args.get("refresh") == "1", kind=kind,
                                         exclude=request.args.get("exclude", ""), singer=request.args.get("singer", ""))

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.errorhandler(CatalogError)
def catalog_error(err):
    return jsonify(error=str(err)), 503


@app.errorhandler(TimeoutError)
def catalog_timeout(err):
    return jsonify(error="请求超时，请重试"), 504


@app.post("/api/search/cancel")
def cancel_search():
    service.cancel_search(request.args.get("id", ""))
    return jsonify(ok=True)


@app.get("/api/artists")
def artists():
    keyword = request.args.get("q", "").strip()
    source = request.args.get("source", KUWO)
    page = request.args.get("page", 1, type=int)
    if source not in ARTIST_SOURCES or not keyword or not 1 <= page <= 10000:
        return jsonify(error="请输入歌手名和有效页码"), 400
    result = service.list_artists(keyword, page, source, request.args.get("refresh") == "1")
    if page == 1:
        service.store.add_history(keyword, result["total"], kind="artist", source=source)
    return jsonify(result)


@app.get("/api/artists/<aid>/songs")
def artist_songs(aid):
    page = request.args.get("page", 1, type=int)
    source = request.args.get("source", KUWO)
    if not valid_artist(source, aid) or not 1 <= page <= 10000:
        return jsonify(error="无效的歌手或页码"), 400
    return jsonify(service.artist_page(aid, page, source, request.args.get("refresh") == "1"))


@app.get("/api/lyrics")
def lyrics():
    key = request.args.get("key", "")
    if not key or len(key) > 160:
        return jsonify(error="无效的歌曲"), 400
    return jsonify(lines=service.lyrics(key, request.args.get("refresh") == "1"))


@app.post("/api/resolve/<token>")
def resolve(token):
    entry = service.resolve_track(token)
    if not entry:
        return jsonify(error="歌曲会话已过期，请重新搜索"), 404
    meta = dict(entry["meta"])
    meta["is_favorite"] = service.store.is_favorite(meta["fav_key"])
    return jsonify(meta)


# ---------------------------------------------------------------------------
# Cover & Audio Proxies (Range-aware for instant seek)
# ---------------------------------------------------------------------------
@app.route("/api/cover")
def api_cover():
    url = (request.args.get("url") or "").strip()
    fetched = service.fetch_cover(url)
    if not fetched:
        return "", 404
    data, ctype = fetched
    return Response(data, mimetype=ctype, headers={"Cache-Control": "public, max-age=3600"})


def _serve_bytes_with_range(data: bytes, mime: str) -> Response:
    total = len(data)
    range_header = request.headers.get("Range")
    if not range_header:
        return Response(
            data,
            status=200,
            mimetype=mime,
            headers={"Accept-Ranges": "bytes", "Content-Length": str(total)},
        )
    m = re.match(r"bytes=(\d*)-(\d*)", range_header)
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


@app.route("/api/stream/<token>")
def api_stream(token: str):
    entry = service.resolve_track(token)
    if not entry:
        return "expired", 404
    song = entry["song_info"]
    meta = entry["meta"]
    mime = EXT_TO_MIME.get(meta["ext_raw"], "audio/mpeg")

    pre_bytes = getattr(song, "downloaded_contents", None)
    if pre_bytes:
        return _serve_bytes_with_range(pre_bytes, mime)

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
    except Exception as err:
        return str(err), 502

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

    return Response(
        stream_with_context(generate()),
        status=upstream.status_code,
        headers=out_headers,
    )


@app.route("/api/local-audio/<dl_id>")
def api_local_audio(dl_id: str):
    path = service.get_download_path(dl_id)
    if not path:
        return "file not found", 404
    ext = Path(path).suffix.lower().lstrip(".")
    mime = EXT_TO_MIME.get(ext, "audio/mpeg")
    return send_file(path, mimetype=mime, conditional=True)


# ---------------------------------------------------------------------------
# Downloads, History & Favorites APIs
# ---------------------------------------------------------------------------
@app.route("/api/download", methods=["POST"])
def api_start_download():
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()
    if not token:
        return jsonify({"error": "缺少歌曲标识"}), 400
    res = service.start_download(token)
    if "error" in res:
        return jsonify(res), 404
    return jsonify(res)


@app.route("/api/downloads")
def api_list_downloads():
    return jsonify({"downloads": service.list_downloads(), "download_dir": service.store.get_download_dir()})


@app.route("/api/download/<dl_id>")
def api_download_status(dl_id: str):
    rec = service.get_download_status(dl_id)
    if not rec:
        return jsonify({"error": "not found"}), 404
    return jsonify(rec)


@app.route("/api/download/<dl_id>", methods=["DELETE"])
def api_delete_download(dl_id: str):
    remove_file = request.args.get("remove_file", "false").lower() == "true"
    service.store.delete_download(dl_id, remove_file=remove_file)
    return jsonify({"ok": True})


@app.route("/api/history")
def api_get_history():
    return jsonify({"history": service.store.get_history()})


@app.route("/api/history", methods=["DELETE"])
def api_delete_history():
    keyword = request.args.get("keyword")
    service.store.delete_history(keyword=keyword if keyword else None)
    return jsonify({"history": service.store.get_history()})


@app.route("/api/favorites")
def api_get_favorites():
    return jsonify({"favorites": service.store.get_favorites()})


@app.route("/api/favorites/toggle", methods=["POST"])
def api_toggle_favorite():
    data = request.get_json(silent=True) or {}
    token = data.get("token")
    if token and (entry := service.get_track(token)):
        track_meta = dict(entry["meta"])
    else:
        track_meta = data
    added = service.store.toggle_favorite(track_meta)
    if token and (entry := service.get_track(token)):
        entry["meta"]["is_favorite"] = added
    return jsonify({"is_favorite": added, "favorites": service.store.get_favorites()})


# ---------------------------------------------------------------------------
# Native Desktop Window Bridge (pywebview)
# ---------------------------------------------------------------------------
class WindowBridge:
    def __init__(self):
        self._window = None
        self._maximized = False

    def attach(self, window):
        self._window = window

    def minimize(self):
        if self._window:
            self._window.minimize()

    def toggle_maximize(self):
        if not self._window:
            return False
        if self._maximized:
            self._window.restore()
            self._maximized = False
        else:
            self._window.maximize()
            self._maximized = True
        return self._maximized

    def close(self):
        if self._window:
            self._window.destroy()

    def choose_download_dir(self) -> Optional[str]:
        if not self._window:
            return None
        import webview

        dialog_type = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        result = self._window.create_file_dialog(dialog_type, directory=service.store.get_download_dir())
        if result and len(result) > 0:
            return service.store.set_download_dir(result[0])
        return None


def find_free_port(preferred: int = 0) -> int:
    if preferred > 0:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description="音乐搜索工具 - musicdl 极简桌面客户端")
    parser.add_argument("--browser", action="store_true", help="使用系统默认浏览器打开界面")
    parser.add_argument("--server-only", action="store_true", help="仅启动本地 HTTP 服务（不弹窗）")
    parser.add_argument("--port", type=int, default=0, help="指定本地服务端口")
    args = parser.parse_args()

    port = find_free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    server = make_server("127.0.0.1", port, app, threaded=True)

    if args.server_only:
        print(f"MusicDL GUI Server running at {url}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.shutdown()
        return

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    if args.browser:
        print(f"音乐搜索工具已启动：{url}", flush=True)
        webbrowser.open(url)
        try:
            server_thread.join()
        except KeyboardInterrupt:
            server.shutdown()
        return

    try:
        import webview

        bridge = WindowBridge()
        window = webview.create_window(
            title="音乐搜索工具",
            url=url,
            js_api=bridge,
            width=1060,
            height=700,
            min_size=(860, 560),
            frameless=True,
            easy_drag=False,
            background_color="#FFFFFF",
        )
        bridge.attach(window)
        icon_path = RESOURCE_DIR / "icon.ico"
        webview.start(debug=False, icon=str(icon_path) if icon_path.exists() else None)
    except Exception as err:
        print(f"原生窗口初始化失败（{err}），已切换为浏览器模式：{url}", flush=True)
        webbrowser.open(url)
        try:
            server_thread.join()
        except KeyboardInterrupt:
            pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
