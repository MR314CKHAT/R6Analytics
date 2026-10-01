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
from .match_feedback import (
    KillRecord,
    TimeRecord,
    decode_kill_records,
    decode_time_records,
    kill_records_as_payload,
)
from .players import PlayerRecord, decode_player_records

__all__ = [
    "DecoderUnavailableError",
    "Frame",
    "KillRecord",
    "RecContainer",
    "RecFormatError",
    "RecIntegrityError",
    "StdlibZstdBackend",
    "StringPair",
    "TimeRecord",
    "ZstdBackend",
    "available_backend",
    "decode_kill_records",
    "decode_time_records",
    "kill_records_as_payload",
    "PlayerRecord",
    "decode_player_records",
    "load",
]
