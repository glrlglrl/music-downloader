"""Run with python -m unittest discover -s tests. No external requests or user data."""
import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import music_catalog as cat
from music_lyrics import parse_lyrics
import music_service as ms


ROW = {"MUSICRID": "MUSIC_777", "ARTIST": "测试歌手", "SONGNAME": "测试歌曲", "ARTISTID": "123"}


class SearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        with patch.object(ms, 'DATA_DIR', folder), patch.object(ms, 'DEFAULT_DOWNLOAD_DIR', folder):
            store = ms.LocalStore(folder/"state.json")
        with patch.object(ms, "LocalStore", return_value=store):
            self.service = ms.MusicService()
        self.service.store.add_history = Mock()
        self.addCleanup(self.service.catalog.close)

    def track(self):
        return self.service._register_listing(cat.KUWO, cat.track_info(cat.KUWO, ROW), ROW)

    def test_cache_and_refresh_without_audio(self):
        calls = []
        async def listing(client, source, keyword):
            calls.append(keyword)
            return cat.song_rows(source, [ROW, ROW])
        with patch.object(ms, 'search_songs', listing), patch.object(self.service, '_build_single_client') as builder:
            for refresh in (False, False, True):
                events = list(self.service.search_stream("测试", [cat.KUWO], refresh=refresh))
                self.assertEqual(len(events), 4)
                data = json.loads(events[1].splitlines()[1][6:])
                self.assertEqual(data["fav_key"], "KuwoMusicClient:777")
                self.assertTrue(data["pending"])
                self.assertNotIn("raw", data)
            self.assertEqual(len(calls), 2)
            builder.assert_not_called()

    def test_cancel_stops_work_and_history(self):
        started = threading.Event()
        ended = threading.Event()
        async def listing(*args):
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                ended.set()
        with patch.object(ms, 'search_songs', listing):
            events = self.service.search_stream("停止", [cat.KUWO], query_id="test")
            next(events)
            self.assertTrue(started.wait(2))
            self.service.cancel_search("test")
            self.assertEqual(list(events), [])
            self.assertTrue(ended.wait(2))
            self.service.store.add_history.assert_not_called()
            self.assertFalse(self.service._jobs)

    def test_failure_does_not_remove_other_results(self):
        async def listing(client, source, keyword):
            if source != cat.KUWO:
                raise cat.CatalogError("访问受限")
            return cat.song_rows(source, [ROW])
        with patch.object(ms, "search_songs", listing):
            text = "".join(self.service.search_stream("测试", [cat.KUWO, "QQMusicClient"]))
        self.assertIn("event: source_error", text)
        self.assertIn("event: result", text)
        self.assertIn('"count": 1', text)

    def test_profile_id_and_page(self):
        row = {"musicrid": "777", "artist": "测试歌手", "artistid": "123", "name": "测试歌曲"}
        class Client:
            async def get(self, url, params):
                assert params["artistid"] == "123" and params["pn"] == 1
                return SimpleNamespace(status_code=200, json=lambda: {
                    "artist": "测试歌手", "pn": 1, "total": 31, "musiclist": [row]})
        data = asyncio.run(cat.artist_songs(Client(), "123", 2))
        self.assertEqual(data["total"], 31)
        self.assertEqual(data["rows"][0][0]["identifier"], self.track()["identifier"])

    def test_artist_platform_fanout_and_failure(self):
        async def artists(client, source, keyword, page):
            if source == cat.QQ:
                raise cat.CatalogError("暂不可用")
            return dict(source=source, artists=[cat.artist_ref(source, 123, keyword)],
                        total=21, page=page, size=12)
        with patch.object(ms, "search_artists", artists):
            events = list(self.service.search_stream("歌手", kind="artist"))
        batches = [json.loads(e.splitlines()[1][6:]) for e in events if e.startswith("event: source_done")]
        self.assertEqual({b["artists"][0]["source"] for b in batches}, set(cat.ARTIST_SOURCES) - {cat.QQ})
        self.assertEqual(sum(e.startswith("event: source_error") for e in events), 1)
        self.service.store.add_history.assert_called_once_with("歌手", 3, kind="artist")

    def test_platform_ids_and_duets(self):
        self.assertFalse(cat.valid_artist(cat.NETEASE, "0025NhlN2yWrP4"))
        self.assertFalse(cat.valid_artist(cat.KUGOU, "../1"))
        self.assertFalse(cat.valid_artist("unknown", "123"))
        info = cat.track_info(cat.NETEASE, dict(id=123, name="曲目", dt=1000,
                              ar=[{"id":12,"name":"甲"}, {"id":34,"name":"乙"}]))
        self.assertEqual([a["id"] for a in info["artists"]], ["12", "34"])
        self.assertIsNone(info["artist"])
        self.assertEqual(info["seconds"], 1)

    def test_qq_and_kugou_profile_paging(self):
        mid = "0025NhlN2yWrP4"
        class Client:
            async def post(self, url, json, headers):
                key = "musichall.song_list_server.GetSingerSongList"
                assert json[key]["param"] == dict(singerMid=mid, order=1, begin=30, num=30)
                song = dict(mid="abc", title="曲目", singer=[dict(mid=mid, name="甲")])
                data = dict(singerMid=mid, totalNum=31, songList=[dict(songInfo=song)])
                return SimpleNamespace(status_code=200, json=lambda: {key:dict(code=0, data=data)})
        qq = asyncio.run(cat.artist_songs(Client(), mid, 2, cat.QQ))
        self.assertEqual(qq["name"], "甲")
        self.assertEqual(qq["rows"][0][0]["identifier"], "abc")
        song = dict(audio_name="曲目", author_name="乙", audio_info=dict(hash="abc", duration="125500"),
                    authors=[dict(base=dict(author_id=12, author_name="乙"))])
        with patch.object(cat, "kugou_request", return_value=dict(total=31, songs=[song])) as fetch:
            listing = self.service.artist_page("12", 2, cat.KUGOU)
        self.assertEqual(fetch.call_args.args[1]["page"], 2)
        self.assertEqual(listing["tracks"][0]["seconds"], 125.5)
        self.assertEqual(listing["tracks"][0]["fav_key"], cat.KUGOU + ":abc")

    def test_versions_exclude_source_and_preserve_settings(self):
        calls = []
        async def lookup(client, source, keyword):
            calls.append((source, keyword))
            return [(dict(cat.track_info(cat.KUWO, ROW), song_name=name), ROW)
                    for name in ("测试歌曲（现场版）", "无关曲目")]
        before = self.service.store.get_selected_sources()
        with patch.object(ms, "search_songs", lookup):
            events = list(self.service.search_stream("测试歌曲 (Live)【片段】", kind="versions",
                                                     singer="甲", exclude=cat.KUWO))
        self.assertEqual(set(calls), {(s, "测试歌曲 甲") for s in ms.SOURCE_ORDER if s != cat.KUWO})
        self.assertEqual(sum(e.startswith("event: result") for e in events), len(ms.SOURCE_ORDER)-1)
        self.assertNotIn("无关曲目", "".join(events))
        self.assertEqual(before, self.service.store.get_selected_sources())
        self.service.store.add_history.assert_not_called()

    def test_timeline_and_untimed_text(self):
        self.assertEqual(parse_lyrics("[ar:测试]\n[offset:100]\n[00:02.5][0:01.120]A\n[00:02.50]B"),
                         [{"time":1.02,"text":"A"}, {"time":2.4,"text":"A\nB"}])
        self.assertEqual(parse_lyrics("文本"), [{"time":None,"text":"文本"}])
        self.assertFalse(parse_lyrics("NULL"))
        self.assertFalse(parse_lyrics("<html>error</html>"))

    def test_lyrics_lazy_cache_and_sidecar(self):
        track = self.track()
        key = track["fav_key"]
        calls = []
        async def lyric(client, source, sid, url, copyright_id):
            calls.append((source, sid))
            return "[00:01.50]时间标记"
        with patch.object(ms, "fetch_lyrics", lyric), patch.object(self.service, "resolve_track") as resolve:
            for refresh in (False, False, True):
                self.assertEqual(self.service.lyrics(key, refresh)[0]["time"], 1.5)
            self.assertEqual(calls, [(cat.KUWO, "777")]*2)
            path = self.service.store._path.parent / "test.wav"
            path.with_suffix(".lrc").write_text("[00:02]本地", encoding="utf8")
            self.service.store.upsert_download(dict(id="test", path=str(path), fav_key=key, status="done"))
            self.assertEqual(self.service.lyrics(key)[0]["text"], "本地")
            resolve.assert_not_called()

    def test_resolve_and_download_selected_track(self):
        track = self.track()
        client = Mock(default_download_headers={}, default_download_cookies={})
        client._parsewithofficialapiv1.return_value = SimpleNamespace(
            with_valid_download_url=True, downloaded_contents=b"test data", default_download_headers={},
            default_download_cookies={}, song_name="测试歌曲", duration="01:00", duration_s=60, file_size_bytes=9,
            file_size="", cover_url="", ext="mp3", lyric=None)
        with patch.object(self.service, "_build_single_client", return_value=client), \
                patch.object(ms.SongInfoUtils, "savelyricsthenwritetagstoaudio"), \
                patch.object(self.service.store, "_save_locked"):
            item = self.service.resolve_track(track['token'])
            self.assertFalse(item["meta"]["pending"])
            self.assertEqual(item["meta"]["ext"], "MP3")
            job = self.service.start_download(track["token"])
            for _ in range(100):
                status = self.service.get_download_status(job["id"])
                if status and status["status"] == "done":
                    break
                time.sleep(.01)
            self.assertEqual(status["status"], "done")
            self.assertEqual(Path(status["path"]).read_bytes(), b"test data")
            client._parsewithofficialapiv1.assert_called_once()

