HLSDownloader = None
from .data import SongInfo
from .ip import RandomIPGenerator
from .songinfoutils import SongInfoUtils
from .modulebuilder import BaseModuleBuilder
from .hosts import obtainhostname, hostmatchessuffix
from .importutils import optionalimport, optionalimportfrom
from .cookies import cookies2dict, cookies2string, cachecookies
from .lyric import WhisperLRC, LyricSearchClient, extractdurationsecondsfromlrc, cleanlrc
from .logger import LoggerHandle, colorize, printtable, printfullline, smarttrunctable, cursorpickintable
from .misc import (
    AudioLinkTester, IOUtils, legalizestring, resp2json, isvalidresp, safeextractfromdict,
    usedownloadheaderscookies, useparseheaderscookies, usesearchheaderscookies,
    searchdictbykey, dedupkeeporder, hashablesth, safefunctioncall,
)
