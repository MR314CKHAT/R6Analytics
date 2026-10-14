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
from .defuser import DefuserAction, decode_defuser_actions
from .deployables import Deployable, DeployableWrite, decode_deployable_entities, decode_deployables
from .errors import DecoderUnavailableError, RecFormatError, RecIntegrityError
from .header import HeaderPlayer, MatchHeader, decode_header
from .ownership import Edge, Ownership, build_ownership
from .weapons import HitAttribution, Shot, attribute_hits, decode_shots
from .match_feedback import (
    KillRecord,
    TimeRecord,
    decode_kill_records,
    decode_time_records,
    kill_records_as_payload,
)
from .players import OperatorSwap, PlayerRecord, decode_operator_swaps, decode_player_records
from .scoreboard import ScoreboardRow, decode_scoreboard
from .site import SiteRecord, decode_site_records, site_for_defending_team

__all__ = [
    "DecoderUnavailableError",
    "DefuserAction",
    "Deployable",
    "DeployableWrite",
    "Edge",
    "HitAttribution",
    "Ownership",
    "Shot",
    "Frame",
    "HeaderPlayer",
    "KillRecord",
    "MatchHeader",
    "OperatorSwap",
    "PlayerRecord",
    "RecContainer",
    "RecFormatError",
    "RecIntegrityError",
    "ScoreboardRow",
    "SiteRecord",
    "StdlibZstdBackend",
    "StringPair",
    "TimeRecord",
    "ZstdBackend",
    "attribute_hits",
    "available_backend",
    "build_ownership",
    "decode_deployable_entities",
    "decode_deployables",
    "decode_defuser_actions",
    "decode_header",
    "decode_kill_records",
    "decode_operator_swaps",
    "decode_player_records",
    "decode_scoreboard",
    "decode_shots",
    "decode_site_records",
    "decode_time_records",
    "kill_records_as_payload",
    "load",
    "site_for_defending_team",
]
