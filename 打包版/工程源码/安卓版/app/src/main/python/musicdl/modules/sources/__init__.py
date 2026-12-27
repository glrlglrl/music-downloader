from .base import BaseMusicClient
from .migu import MiguMusicClient
from .kuwo import KuwoMusicClient
from .netease import NeteaseMusicClient
from .qq import QQMusicClient
from .kugou import KugouMusicClient
from ..utils import BaseModuleBuilder


class MusicClientBuilder(BaseModuleBuilder):
    REGISTERED_MODULES = {
        'MiguMusicClient': MiguMusicClient,
        'KuwoMusicClient': KuwoMusicClient,
        'NeteaseMusicClient': NeteaseMusicClient,
        'QQMusicClient': QQMusicClient,
        'KugouMusicClient': KugouMusicClient,
    }


BuildMusicClient = MusicClientBuilder().build
