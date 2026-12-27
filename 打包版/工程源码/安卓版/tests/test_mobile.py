"""Offline unit & API tests for the Android mobile backend."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

PY_ROOT = Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"
sys.path.insert(0, str(PY_ROOT))

import mobile_catalog as mc
import mobile_server as msrv
import mobile_service as msvc


KUWO_ROW = {
    "MUSICRID": "MUSIC_888",
    "SONGNAME": "晴天",
    "ARTIST": "周杰伦",
    "ALBUM": "叶惠美",
    "DURATION": "269",
    "web_albumpic_short": "120/12/34/56.jpg",
}


class MobileBackendTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.svc = msvc.MobileMusicService(root / "files", root / "cache")
        self.addCleanup(self.svc.catalog.close)
        msrv._service = self.svc
        self.client = msrv.app.test_client()

    def test_bootstrap_and_static_ui(self):
        r = self.client.get("/", headers={"Host": "127.0.0.1:5055"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("音乐搜索", r.get_data(as_text=True))

        boot = self.client.get("/api/bootstrap", headers={"Host": "127.0.0.1:5055"}).get_json()
        self.assertEqual([s["short"] for s in boot["sources"] if s["selected"]], ["咪咕", "酷我"])
        self.assertIn("label", boot["folder"])

    def test_fast_cover_2_0_scheme_and_disk_cache(self):
        # Reject untrusted host
        self.assertIsNone(self.svc.fetch_cover("https://evil.example.com/a.jpg"))

        fake_resp = MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.status_code = 200
        fake_resp.headers = {"Content-Type": "image/jpeg"}
        fake_resp.raw.read.return_value = b"\xff\xd8\xff\xe0testjpeg"

        with patch.object(self.svc._cover_session, "get", return_value=fake_resp) as mock_get:
            res1 = self.svc.fetch_cover("http://p1.music.126.net/abc/cover.jpg")
            self.assertEqual(res1, (b"\xff\xd8\xff\xe0testjpeg", "image/jpeg"))
            called_url = mock_get.call_args.args[0]
            # Verify 2.0 Netease 240x240 thumbnail param & HTTPS upgrade
            self.assertEqual(called_url, "https://p1.music.126.net/abc/cover.jpg?param=240y240")
            self.assertEqual(mock_get.call_args.kwargs["headers"]["Referer"], "https://music.163.com/")

            # Clear memory cache and verify disk cache hit without network
            self.svc._cover_mem_cache.clear()
            res2 = self.svc.fetch_cover("http://p1.music.126.net/abc/cover.jpg")
            self.assertEqual(res2, (b"\xff\xd8\xff\xe0testjpeg", "image/jpeg"))
            self.assertEqual(mock_get.call_count, 1)

    def test_search_stream_resolve_range_play_and_download(self):
        def fake_search(_sess, source, keyword, page=1, qq_common=None):
            return mc.song_rows(source, [KUWO_ROW])

        fake_client = MagicMock(default_download_headers={}, default_download_cookies={})
        fake_client._parsewiththirdpartapis.return_value = None
        fake_client._parsewithofficialapiv1.return_value = SimpleNamespace(
            with_valid_download_url=True,
            downloaded_contents=b"0123456789ABCDEF" * 100,
            download_url="",
            default_download_headers={},
            default_download_cookies={},
            song_name="晴天",
            duration="04:29",
            duration_s=269,
            file_size_bytes=1600,
            file_size="",
            cover_url="",
            ext="mp3",
            lyric=None,
        )

        with patch.object(mc, "search_songs_sync", fake_search), \
             patch.object(self.svc, "_build_single_client", return_value=fake_client):
            sse_resp = self.client.get(
                "/api/search?q=晴天&sources=KuwoMusicClient",
                headers={"Host": "127.0.0.1:5055"},
            )
            body = sse_resp.get_data(as_text=True)
            self.assertIn("event: result", body)
            result_line = [
                line[6:]
                for block in body.split("\n\n")
                if block.startswith("event: result")
                for line in block.splitlines()
                if line.startswith("data: ")
            ][0]
            track = json.loads(result_line)
            token = track["token"]
            self.assertTrue(track["pending"])

            # Resolve on demand
            resolved = self.client.post(
                f"/api/resolve/{token}",
                headers={"Host": "127.0.0.1:5055"},
            ).get_json()
            self.assertFalse(resolved["pending"])
            self.assertEqual(resolved["ext"], "MP3")

            # Range-aware audio streaming
            stream_r = self.client.get(
                f"/api/stream/{token}",
                headers={"Host": "127.0.0.1:5055", "Range": "bytes=0-15"},
            )
            self.assertEqual(stream_r.status_code, 206)
            self.assertEqual(stream_r.data, b"0123456789ABCDEF")

            # Custom download folder + download execution
            custom_dir = Path(self._tmp.name) / "my_friend_music"
            folder_r = self.client.post(
                "/api/desktop-folder",
                json={"path": str(custom_dir)},
                headers={"Host": "127.0.0.1:5055"},
            )
            self.assertEqual(folder_r.status_code, 200)

            dl_r = self.client.post(
                "/api/download",
                json={"token": token},
                headers={"Host": "127.0.0.1:5055"},
            ).get_json()
            dl_id = dl_r["id"]

            for _ in range(100):
                dls = self.client.get("/api/downloads", headers={"Host": "127.0.0.1:5055"}).get_json()["downloads"]
                rec = next((x for x in dls if x["id"] == dl_id), None)
                if rec and rec["status"] == "done":
                    break
                time.sleep(0.02)

            self.assertEqual(rec["status"], "done")
            self.assertTrue((custom_dir / "晴天 - 周杰伦.mp3").is_file())

            # Offline playback from downloaded file with HTTP Range
            off_r = self.client.get(
                f"/api/local-audio/{dl_id}",
                headers={"Host": "127.0.0.1:5055", "Range": "bytes=2-5"},
            )
            self.assertEqual(off_r.status_code, 206)
            self.assertEqual(off_r.data, b"2345")


if __name__ == "__main__":
    unittest.main()
