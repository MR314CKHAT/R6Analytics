"""Stable identifier helpers.

Rule: display names never act as identifiers. Usernames can change, collide or be
non-ASCII; Ubisoft profile GUIDs are the durable key, with the file-local numeric
player id as an explicitly flagged fallback.
"""

from __future__ import annotations

ROUND_ID_PREFIX = "R"


def round_id(match_id: str, round_number: int) -> str:
    """Stable round identifier: ``{match_id}:R07``.

    Uses the 0-based ``roundnumber`` from the replay header, which was verified to
    match the ``-Rnn`` filename suffix in the corpus.
    """
    return f"{match_id}:{ROUND_ID_PREFIX}{round_number:02d}"


def player_id(profile_id: str | None, file_local_id: str | int | None) -> str:
    """Durable player identifier with a documented fallback."""
    if profile_id:
        return f"ubisoft:{profile_id.strip().lower()}"
    if file_local_id is not None:
        return f"filelocal:{file_local_id}"
    raise ValueError("player identity needs either a profile id or a file-local id")


def match_id_of(value: str) -> str:
    """Normalise a match id (header GUID) to a stable lowercase form."""
    return value.strip().lower()


def event_id(round_id_value: str, kind: str, sequence: int) -> str:
    return f"{round_id_value}:{kind}#{sequence:04d}"


def fact_id(round_id_value: str, kind: str, sequence: int) -> str:
    return f"{round_id_value}:fact:{kind}#{sequence:04d}"


def derived_id(round_id_value: str, kind: str, sequence: int) -> str:
    return f"{round_id_value}:derived:{kind}#{sequence:04d}"


def interpretation_id(round_id_value: str, kind: str, sequence: int) -> str:
    return f"{round_id_value}:interp:{kind}#{sequence:04d}"


def metric_id(scope_id: str, name: str) -> str:
    return f"{scope_id}:metric:{name}"


def quality_id(scope_id: str, code: str, sequence: int = 0) -> str:
    return f"{scope_id}:quality:{code}#{sequence:04d}"
