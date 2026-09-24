"""Decoder layer: our own `.rec` reader (container, scanner, record decoders).

Ownership: everything in this package is our code. The pinned third-party parser is
a dev-time oracle only (`tests/` + `tools/dev/`), never imported here.
"""

from .container import (
    Frame,
    RecContainer,
    StdlibZstdBackend,
    StringPair,
    ZstdBackend,
    available_backend,
    load,
)
from .errors import DecoderUnavailableError, RecFormatError, RecIntegrityError

__all__ = [
    "DecoderUnavailableError",
    "Frame",
    "RecContainer",
    "RecFormatError",
    "RecIntegrityError",
    "StdlibZstdBackend",
    "StringPair",
    "ZstdBackend",
    "available_backend",
    "load",
]
