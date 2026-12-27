"""Pure-Python compatibility shim for orjson (used by musicdl.modules.utils.qqutils)."""
from __future__ import annotations

import json
from typing import Any, Union

OPT_INDENT_2 = 1


def dumps(obj: Any, default=None, option: int = 0) -> bytes:
    indent = 2 if (option & OPT_INDENT_2) else None
    separators = (",", ": ") if indent else (",", ":")
    return json.dumps(obj, default=default, ensure_ascii=False, indent=indent, separators=separators).encode("utf-8")


def loads(data: Union[bytes, bytearray, memoryview, str]) -> Any:
    if isinstance(data, memoryview):
        data = data.tobytes().decode("utf-8")
    elif isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8")
    return json.loads(data)
