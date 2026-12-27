"""Lightweight stdlib-only LoggerHandle replacement for embedded Android runtime."""
from __future__ import annotations

import logging


class LoggerHandle:
    def __init__(self, *args, **kwargs):
        self._logger = logging.getLogger("musicdl")

    def log(self, level, message, disable_print=False):
        if not disable_print:
            self._logger.log(level, str(message))

    def debug(self, message, disable_print=False):
        self.log(logging.DEBUG, message, disable_print=disable_print)

    def info(self, message, disable_print=False):
        self.log(logging.INFO, message, disable_print=disable_print)

    def warning(self, message, disable_print=False):
        self.log(logging.WARNING, message, disable_print=disable_print)

    def error(self, message, disable_print=False):
        self.log(logging.ERROR, message, disable_print=disable_print)


def colorize(string, color=None):
    return str(string)


def printfullline(*args, **kwargs):
    pass


def printtable(*args, **kwargs):
    return ""


def smarttrunctable(*args, **kwargs):
    return ""


def cursorpickintable(*args, **kwargs):
    return []
