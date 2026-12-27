import copy
from .modules import BuildMusicClient, LoggerHandle, MusicClientBuilder, BaseMusicClient

DEFAULT_MUSIC_SOURCES = ['MiguMusicClient', 'KuwoMusicClient', 'NeteaseMusicClient', 'QQMusicClient', 'KugouMusicClient']


class MusicClient:
    LOSSLESS_QUALITY_DEFINITIONS = {'flac', 'wav', 'alac', 'ape', 'wv', 'tta', 'dsf', 'dff'}

    def __init__(self, music_sources=None, init_music_clients_cfg=None, clients_threadings=None, requests_overrides=None, search_rules=None):
        music_sources = music_sources or []
        music_sources = [music_sources] if isinstance(music_sources, str) else list(music_sources)
        init_music_clients_cfg = copy.deepcopy(init_music_clients_cfg or {})
        self.work_dirs = {}
        self.search_rules = copy.deepcopy(search_rules or {})
        self.clients_threadings = copy.deepcopy(clients_threadings or {})
        self.requests_overrides = copy.deepcopy(requests_overrides or {})
        self.music_sources = list(dict.fromkeys(music_sources if music_sources else DEFAULT_MUSIC_SOURCES))
        self.logger_handle = LoggerHandle()
        self.music_clients: dict[str, BaseMusicClient] = {}
        for music_source in self.music_sources:
            if music_source not in MusicClientBuilder.REGISTERED_MODULES:
                continue
            cfg = {
                'search_size_per_source': 6,
                'auto_set_proxies': False,
                'random_update_ua': False,
                'max_retries': 1,
                'maintain_session': False,
                'logger_handle': self.logger_handle,
                'disable_print': True,
                'work_dir': 'musicdl_outputs',
                'default_search_cookies': {},
                'default_download_cookies': {},
                'default_parse_cookies': {},
                'type': music_source,
                'search_size_per_page': 6,
                'strict_limit_search_size_per_page': True,
                'quark_parser_config': {},
                'freeproxy_settings': None,
                'enable_download_curl_cffi': False,
                'enable_parse_curl_cffi': False,
                'enable_search_curl_cffi': False,
            }
            cfg.update(init_music_clients_cfg.get(music_source, {}))
            self.music_clients[music_source] = BuildMusicClient(module_cfg=cfg)
            self.work_dirs[music_source] = cfg['work_dir']
