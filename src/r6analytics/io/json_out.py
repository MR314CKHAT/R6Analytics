"""Serialize a `MatchAnalysis` to the documented JSON document shape.

Design rules encoded here:

* facts / derived / interpretations live in separate arrays (never merged);
* every metric carries its status - UNIMPLEMENTED metrics have NO value field;
* provenance (parser identity, config hash, capabilities, thresholds) is embedded
  so any published document can be reproduced and audited later;
* no usernames or profile ids are written unless `include_player_ids` is set -
  published artifacts stay free of third-party identifiers by default.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..analysis.match_analysis import MatchAnalysis
from ..model.facts import Provenance

SCHEMA_VERSION = 1


def _alias_map(analysis: MatchAnalysis) -> dict[str, str]:
    """Stable per-document pseudonyms: player id AND username -> player_1..n.

    Used when player ids must NOT appear in the document (default). Correlation
    between events, assignments and metrics is preserved; identity is not.
    """
    order: dict[str, str] = {}

    def alias(player_id: str) -> str:
        if player_id not in order:
            order[player_id] = f"player_{len(order) + 1}"
        return order[player_id]

    result: dict[str, str] = {}
    for round_analysis in analysis.rounds:
        for player in round_analysis.round_info.players:
            mapped = alias(player.player_id)
            if player.username:
                result[player.username] = mapped
    for identity in analysis.players:
        mapped = alias(identity.player_id)
        for username in identity.usernames:
            result[username] = mapped
    for player_id, mapped in order.items():
        result[player_id] = mapped
    return result


def _redact_player_ids(obj: Any, aliases: dict[str, str]) -> Any:
    """Replace ids/usernames with pseudonyms wherever they appear (recursive).

    Value-based on purpose: identifiers hide under many keys (`player_id`,
    `victim_player`, `traded_player`, ...), so ANY string that exactly equals a
    known id/username is replaced. Prose that merely *mentions* a username is
    left untouched (no partial rewrites).
    """
    if isinstance(obj, dict):
        return {key: _redact_player_ids(value, aliases) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_redact_player_ids(v, aliases) for v in obj]
    if isinstance(obj, str):
        return aliases.get(obj, obj)
    return obj


def _redact_paths(obj: Any) -> Any:
    """Strip host-specific directories from every provenance ``source.path``.

    Published documents must not leak local filesystem layout (user dir, match
    folder, recording date). Traceability is preserved: match_id + round_number
    + event id already resolve the round, and we keep the ``.rec`` basename so a
    local operator can still locate the file by name. Applied only when player
    ids are redacted (the publishable default); internal runs keep full paths.
    """
    if isinstance(obj, dict):
        return {
            key: (value.replace("\\", "/").rsplit("/", 1)[-1]
                  if key == "path" and isinstance(value, str) else _redact_paths(value))
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [_redact_paths(v) for v in obj]
    return obj


def _round_dict(
    analysis: MatchAnalysis,
    include_player_ids: bool,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for round_analysis in analysis.rounds:
        info = round_analysis.round_info
        outcome = info.outcome
        entry: dict[str, Any] = {
            "round_id": info.round_id,
            "round_number": info.round_number,
            "overtime_round_number": info.overtime_round_number,
            "map": info.map_name,
            "site": info.site,
            "teams": [
                {
                    "index": t.index,
                    "name": t.name,
                    "side": str(t.side),
                    "score_after_round": t.score_after_round,
                    "win_condition": t.win_condition,
                }
                for t in info.teams
            ],
            "outcome": {
                "winner_team_index": outcome.winner_team_index,
                "winner_side": str(outcome.winner_side),
                "source": outcome.source,
                "confident": outcome.confident,
                "note": outcome.note,
            },
            "events": [e.to_dict() for e in round_analysis.events],
            "derived_facts": [f.to_dict() for f in round_analysis.derived_facts],
            "role_assignments": [a.to_dict() for a in round_analysis.assignments],
            "metrics": [m.to_dict() for m in round_analysis.metrics],
            "rooms": [r.to_dict() for r in round_analysis.rooms],
            "health": [h.to_dict() for h in round_analysis.health],
            "utility": round_analysis.utility,
        }
        if include_player_ids:
            entry["players"] = [
                {
                    "player_id": p.player_id,
                    "team_index": p.team_index,
                    "side": str(p.side),
                    "operator": p.operator_name,
                    "effective_operator": p.effective_operator,
                }
                for p in info.players
            ]
        out.append(entry)
    return out


def _findings(analysis: MatchAnalysis) -> list[dict[str, Any]]:
    """Interpretations in their own array - never mixed with events/metrics."""
    from ..findings import FindingContext, breacher_findings

    implemented: dict[str, Any] = {}
    for round_analysis in analysis.rounds:
        for metric in round_analysis.metrics:
            if metric.implemented and metric.value is not None:
                implemented.setdefault(metric.name, metric.value)

    context = FindingContext(
        round_ids=tuple(r.round_info.round_id for r in analysis.rounds),
        thresholds=analysis.thresholds,
        implemented_metrics=implemented,
    )
    return [i.to_dict() for i in breacher_findings(context)]


def to_document(
    analysis: MatchAnalysis,
    *,
    include_player_ids: bool = False,
) -> dict[str, Any]:
    info = analysis.match_info
    metrics = analysis.all_metrics
    implemented = [m for m in metrics if m.implemented]
    unimplemented = [m for m in metrics if not m.implemented]

    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provenance": {
            "parser": analysis.parser,
            "config_hash": analysis.config_hash,
            "thresholds_used": analysis.thresholds,
            "capabilities": analysis.capabilities,
            "quality": analysis.quality.to_dict(),
            "player_id_policy": (
                "included" if include_player_ids else "pseudonymized (player_1..n)"
            ),
        },
        "match": {
            "match_id": info.match_id,
            "map": info.map_name,
            "gamemode": info.gamemode_name,
            "match_type": info.match_type_name,
            "timestamp": info.timestamp,
            "game_version": info.game_version,
            "code_version": info.code_version,
            "team_names": list(info.team_names),
            "rounds": len(analysis.rounds),
        },
        "roles": analysis.roles.describe(),
        "rounds": _round_dict(analysis, include_player_ids),
        "findings": _findings(analysis),
        "metric_summary": {
            "total": len(metrics),
            "implemented": len(implemented),
            "unimplemented": len(unimplemented),
            "unimplemented_names": sorted({m.name for m in unimplemented}),
        },
        "notes": [
            "UNIMPLEMENTED metrics carry a reason and required capabilities but no value.",
            "Role assignments marked provisional rest on the operator prior only.",
            "Round outcomes come from the score delta, never from the payload's won flag.",
            "findings[] are interpretations; events[] and metrics[] stay factual.",
            "derived_facts[] name their rule and thresholds; trades follow the owner's rule (5 s window, room proximity), UNVALIDATED.",
            "rooms[] are HUD room labels per player (not coordinates), cut at each death.",
            "health[] sums each player's own health component; the damage source is not in the data - the payload's probable attribution (nearest enemy shot) stays out of this document.",
        ],
    }

    if include_player_ids:
        document["players"] = [
            {
                "player_id": p.player_id,
                "profile_id": p.profile_id,
                "usernames": list(p.usernames),
                "rounds_played": p.rounds_played,
                "sides": [str(s) for s in p.sides],
            }
            for p in analysis.players
        ]
    else:
        # Redact the WHOLE document (quality details can embed usernames too).
        document = _redact_player_ids(document, _alias_map(analysis))
        document = _redact_paths(document)

    return document


def write_json(analysis: MatchAnalysis, path: Path, *, include_player_ids: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = to_document(analysis, include_player_ids=include_player_ids)
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return path
