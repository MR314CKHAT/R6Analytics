"""Exports: CSV, JSON and text reports built from the stored data (what the UI shows)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from ..io.protocol_report import render_match, render_round
from .summaries import clock_label


def csv_text(rows: list[dict[str, Any]], columns: list[str] | None = None) -> str:
    out = io.StringIO()
    if not rows:
        return ""
    cols = columns or list(rows[0].keys())
    writer = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in row.items()})
    return out.getvalue()


PLAYER_ROUND_COLUMNS = [
    "match_id", "round_number", "map_name", "site", "username", "side", "operator", "spawn", "kills", "deaths", "headshots", "assists", "score",
    "damage_dealt", "damage_dealt_ambiguous", "damage_taken", "shots", "wall_hits", "wall_hits_large", "gadgets_placed", "drones_deployed",
    "distance", "survived", "first_kill_t", "death_t", "downs", "revives", "sample_count",
]


def match_player_rows(match: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for rnd in match.get("round_list") or []:
        for p in rnd.get("players") or []:
            rows.append({"match_id": match.get("match_id"), "round_number": rnd["round_number"] + 1, "map_name": rnd.get("map_name"), "site": rnd.get("site"), **p})
    return rows


def match_report(match: dict[str, Any], notes: list[dict[str, Any]]) -> str:
    """Text report of a match: rounds, outcomes, player totals, notes."""
    lines = [
        f"R6 ANALYTICS - MATCH REPORT",
        f"Match {match.get('match_id')} | {match.get('map_name')} | {match.get('match_type') or '?'} | {match.get('game_version') or '?'}",
        f"Replays: {match.get('folder')}",
        f"Rounds: {match.get('rounds')} | first {match.get('first_timestamp') or '?'} | last {match.get('last_timestamp') or '?'}",
        f"Teams: {match.get('team_names')} | final score {match.get('final_scores')}",
        "",
        "ROUNDS",
    ]
    for rnd in match.get("round_list") or []:
        winner = rnd.get("winner_side") or "?"
        cond = f" ({rnd['win_condition']})" if rnd.get("win_condition") else ""
        end = clock_label(rnd.get("end_elapsed")) if rnd.get("end_elapsed") is not None else "?"
        lines.append(f"  R{rnd['round_number'] + 1:<3} {rnd.get('site') or '?':<32} {winner}{cond:<20} kills {rnd.get('kills')} end {end} tracked {rnd.get('tracked_players')}/{rnd.get('player_count')}")
        if rnd.get("quality"):
            lines.append("       notes: " + "; ".join(rnd["quality"]))
    lines += ["", "PLAYERS (totals over this match; damage dealt = probable attribution, see docs)"]
    for p in match.get("players") or []:
        lines.append(
            f"  {p['username']:<22} rounds {p['rounds']:<3} K {p['kills']:<3} D {p['deaths']:<3} HS {p['headshots']:<3} dmg dealt {p['damage_dealt']:<5} taken {p['damage_taken']:<5} shots {p['shots']:<4} wall hits {p['wall_hits']:<4} survived {p['survived']}/{p['rounds']}  ops {p.get('operators')}"
        )
    if notes:
        lines += ["", "NOTES"]
        for n in notes:
            where = f"R{n['round_number'] + 1} " if n.get("round_number") is not None else ""
            when = clock_label(n["t"]) if n.get("t") is not None else ""
            lines.append(f"  {where}{when} [{n.get('category')}] {n.get('username') or ''} {n['text']}")
    return "\n".join(lines) + "\n"


def round_report(payload: dict[str, Any], notes: list[dict[str, Any]], room_of: Any = None) -> str:
    lines = render_round(payload, room_of)
    if notes:
        lines += ["", "  NOTIZEN"]
        for n in notes:
            when = clock_label(n["t"]) if n.get("t") is not None else "-"
            span = f" bis {clock_label(n['t_end'])}" if n.get("t_end") is not None else ""
            lines.append(f"    {when}{span} [{n.get('category')}] {n.get('username') or ''} {n['text']}")
    return "\n".join(lines) + "\n"


def match_protocol(payloads: list[dict[str, Any]], room_of: Any = None) -> str:
    return render_match(payloads, room_of)
