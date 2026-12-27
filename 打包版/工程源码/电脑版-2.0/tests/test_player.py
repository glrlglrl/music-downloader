"""Offline regression checks. All transport and media payloads are local test fixtures."""
import asyncio
import hashlib
import json
import tempfile
import time
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from musicdl.modules.utils.qqutils import SongFileType
import music_catalog as c
import music_service as ms
from music_library import normalize_library
from music_quality import MIGU, match_returned_file, parse_selected, quality_options, size_bytes

MUSIC_QUALITIES = ["unchanged"]
KuwoMusicClient = SimpleNamespace(MUSIC_QUALITIES=["unchanged"])


class ReadOptions:
    def _parsewithofficialapiv1(self, **kwargs):
        return (MUSIC_QUALITIES, KuwoMusicClient.MUSIC_QUALITIES, SongFileType.SORTED_QUALITIES.value,
                kwargs["search_result"].get("rateFormats"))


class FixtureClient:
    default_download_headers = {}
    default_download_cookies = {}

    def __init__(self, wrong=False):
        self.wrong = wrong
        self.calls = []

    def _parsewithofficialapiv1(self, **kwargs):
        level = MUSIC_QUALITIES[0]
        self.calls.append(level)
        size = 100000 if self.wrong or level == "standard" else 260000
        return SimpleNamespace(with_valid_download_url=True, downloaded_contents=bytes(size),
                               default_download_headers={}, default_download_cookies={}, song_name="测试",
                               duration="00:06", duration_s=6, file_size_bytes=size,
                               file_size="", cover_url="", ext="mp3", lyric=None)


def catalog_row():
    return dict(id=123, name="测试", dt=6000, ar=[dict(id=12, name="甲")],
                l=dict(size=100000, br=128000), h=dict(size=260000, br=320000))


class PlayerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("DATA_DIR", "DEFAULT_DOWNLOAD_DIR"):
            replace = patch.object(ms, name, self.root)
            replace.start()
            self.addCleanup(replace.stop)
        self.service = self.new_service()

    def new_service(self):
        store = ms.LocalStore(self.root / "state.json")
        with patch.object(ms, "LocalStore", return_value=store):
            service = ms.MusicService()
        self.addCleanup(service.catalog.close)
        return service

    def register(self):
        row = catalog_row()
        return self.service._register_listing(c.NETEASE, c.track_info(c.NETEASE, row), row)

    def test_five_catalog_formats_and_no_phantom_tiers(self):
        cases = [
            (c.NETEASE, catalog_row(), ["standard", "high"]),
            (c.KUWO, {"MINFO":"level:s,bitrate:48,format:aac,size:8Kb;level:h,bitrate:128,format:mp3,size:1.5Mb;"
                               "level:ff,bitrate:2000,format:flac,size:39.1Mb"}, ["standard","lossless"]),
            (c.QQ, {"file":{"size_flac":12345,"size_try":6000,"size_128mp3":0}}, ["lossless"]),
            (c.KUGOU, c.kugou_track({"audio_info":{"filesize_128":"124000","filesize_320":250000,
                                           "filesize_flac":850000,"filesize_high":1450000}}),
                         ["standard","high","lossless","hires"]),
            (MIGU, {"rateFormats":[dict(formatType="HQ",size=200000),dict(formatType="SQ",androidSize=500000)],
                    "newRateFormats":[dict(formatType="HQ",size=200000)]}, ["high","lossless"]),
        ]
        for source, row, expected in cases:
            with self.subTest(source=source):
                options=quality_options(source,row)
                self.assertEqual([o["id"] for o in options], expected)
                self.assertTrue(all(o["bytes"]>0 for o in options))
        self.assertEqual(quality_options("unknown", {}, 180), [])
        self.assertEqual(quality_options(c.QQ, {"file":{"size_128mp3":0}}, 60), [])
        self.assertEqual(size_bytes("1.5Mb"), 1572864)
        self.assertEqual(size_bytes("badMb"),0)
        self.assertEqual(size_bytes("100KB"),102400)
        self.assertIsNone(match_returned_file(quality_options(c.NETEASE,catalog_row()),"flac",100000))

    def test_parser_filters_per_call_do_not_mutate_global_settings(self):
        def read(source, key):
            return parse_selected(ReadOptions(),source,dict(rateFormats=[dict(formatType="PQ"),dict(formatType="HQ")]),
                                  {"id":key,"ext":"MP3"})
        self.assertEqual(read(c.KUWO,"high")[1],[(320,"mp3")])
        self.assertEqual(read(c.QQ,"standard")[2],[SongFileType.MP3_128.value])
        self.assertEqual(read(c.KUGOU,"lossless")[0],("flac",))
        self.assertEqual(read(c.NETEASE,"hires")[0],["hires"])
        self.assertEqual(read(MIGU,"standard")[3],[dict(formatType="PQ")])
        self.assertEqual(KuwoMusicClient.MUSIC_QUALITIES,["unchanged"])
        self.assertEqual(MUSIC_QUALITIES,["unchanged"])
        self.assertGreater(len(SongFileType.SORTED_QUALITIES.value),1)

    def test_simultaneous_quality_requests_and_cache(self):
        t=self.register()
        client=FixtureClient()
        with patch.object(self.service, "_build_single_client", return_value=client):
            with ThreadPoolExecutor(4) as pool:
                jobs=[pool.submit(self.service.resolve_track,t["token"],q) for q in ("high","standard","high","standard")]
                result=[f.result(4)["meta"] for f in jobs]
            self.assertEqual([m["actual_quality"] for m in result],["high","standard","high","standard"])
            self.assertEqual([m["file_size_bytes"] for m in result],[260000,100000]*2)
            self.assertCountEqual(client.calls,["standard","exhigh"])
            self.assertTrue(self.service.get_track(t["token"])["meta"]["pending"])

    def test_no_silent_downgrade(self):
        t=self.register()
        with patch.object(self.service, "_build_single_client", return_value=FixtureClient(wrong=True)):
            with self.assertRaisesRegex(c.CatalogError,"所选音质"):
                self.service.resolve_track(t["token"],"high")
            with self.assertRaisesRegex(c.CatalogError,"没有列出"):
                self.service.resolve_track(t["token"],"lossless")

    def test_same_name_downloads_keep_files_and_quality(self):
        t=self.register()
        (self.root/"测试 - 甲.lrc").write_text("keep",encoding="utf8")
        with patch.object(self.service, "_build_single_client",return_value=FixtureClient()), \
             patch.object(ms.SongInfoUtils,"savelyricsthenwritetagstoaudio"):
            ids=[self.service.start_download(t["token"],q)["id"] for q in ("high","standard")]
            for _ in range(200):
                records=[self.service.get_download_status(k) for k in ids]
                if len(self.service.store.get_downloads())==2:
                    break
                time.sleep(.01)
            self.assertTrue(all(d["status"]=="done" for d in records))
            self.assertEqual([d["quality"] for d in records],["high","standard"])
            self.assertEqual([Path(d["path"]).stat().st_size for d in records],[260000,100000])
            self.assertNotEqual(records[0]["path"],records[1]["path"])
            self.assertEqual((self.root/"测试 - 甲.lrc").read_text("utf8"),"keep")

    def test_restart_favorite_queue_playlist_no_audio_url(self):
        item=self.register()
        key=item["fav_key"]
        self.service.save_library(dict(queue=[key,key],current=key,theme="dark",overrides={key:"high"},
            playlists=[dict(id="one",name="晚风",keys=[key])]))
        restored=self.new_service()
        obj=restored.store.get_library()
        self.assertEqual(obj["queue"],[key])
        self.assertEqual(obj["theme"],"dark")
        self.assertEqual(obj["overrides"][key],"high")
        self.assertEqual(obj["playlists"][0]["keys"],[key])
        raw=(self.root/"state.json").read_text("utf8")
        self.assertNotIn("download_url",raw)
        self.assertNotIn(item["token"],raw)
        with patch.object(restored.catalog, "submit",side_effect=AssertionError("network")):
            same=restored.reopen(key)
        self.assertEqual(same["fav_key"],key)
        self.assertEqual(same["qualities"],item["qualities"])
        self.assertNotEqual(same["token"],item["token"])
        with self.assertRaises(c.CatalogError):
            restored.reopen("NeteaseMusicClient:9999000")

    def test_local_index_dedupe_lyrics_and_unlink(self):
        wav=self.root/"silence.wav"
        with wave.open(str(wav),"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
            w.writeframes(bytes(32000))
        lrc=wav.with_suffix(".lrc")
        lrc.write_text("[00:00.10]时间标记",encoding="gb18030")
        before=hashlib.sha256(wav.read_bytes()).digest()
        out=self.service.index_local([wav,wav,lrc])
        self.assertEqual((out["added"],out["errors"]),(1,1))
        t=out["files"][0]
        self.assertEqual((t["sample_rate"],t["bits"],t["kbps"]),(16000,16,256))
        self.assertEqual(t["total"],wav.stat().st_size)
        key=t["fav_key"]
        self.assertEqual(self.service.lyrics(key),[dict(time=.1,text="时间标记")])
        self.service.save_library(dict(queue=[key],playlists=[dict(id="one",name="测试",keys=[key])]))
        self.service.store.toggle_favorite(t)
        self.service.store.remove_local(t["id"])
        self.assertEqual(self.service.store.get_library()["playlists"][0]["keys"],[])
        self.assertFalse(self.service.store.get_favorites())
        self.assertEqual(before,hashlib.sha256(wav.read_bytes()).digest())
        self.assertTrue(lrc.exists())

    def test_artist_details_identity_checked_and_plain(self):
        class Client:
            async def get(self,url,params):
                return SimpleNamespace(status_code=200,json=lambda:dict(id=12,desc="<b>简介</b><br>文字",country="地区"))
        result=asyncio.run(c.artist_detail(Client(),c.KUWO,"12"))
        self.assertEqual(result["bio"],"简介\n文字")
        with self.assertRaises(c.CatalogError):
            asyncio.run(c.artist_detail(Client(),c.KUWO,"13"))

    def test_first_expansion_uses_cached_page(self):
        async def lookup(client,source,keyword,page=1):
            songs=[dict(catalog_row(),id=(page-1)*20+i) for i in range(1,21)]
            return c.song_rows(source,songs,20)
        with patch.object(ms,"search_songs",lookup):
            events=list(self.service.search_stream("测试",[c.NETEASE]))
            self.assertEqual(sum(s.startswith("event: result") for s in events),6)
            self.assertIn('"next_page": 1',"".join(events))
            first=self.service.more_songs(c.NETEASE,"测试",1)
            second=self.service.more_songs(c.NETEASE,"测试",2)
            self.assertEqual(len(first["tracks"]),20)
            self.assertEqual(first["tracks"][0]["identifier"],"1")
            self.assertEqual(second["tracks"][0]["identifier"],"21")
            self.assertEqual(len(self.service.catalog._cache),2)

    def test_invalid_preferences_are_not_retained(self):
        data=normalize_library(dict(theme="invalid",volume=9,quality="unsupported",queue=["bad"],
                                    playlists=[{"name":"bad","id":"\" onclick=bad"}]))
        self.assertEqual((data["theme"],data["volume"],data["quality"]),("light",1,"auto"))
        self.assertFalse(data["queue"] or data["playlists"])
