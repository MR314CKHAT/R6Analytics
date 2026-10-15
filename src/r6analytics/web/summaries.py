"""Round payload -> rows for the local database (pure functions, no I/O).

Everything here is derived from the own decoder's round payload (docs/DATA_MODEL.md,
docs/REPLAY_FORMAT.md). The elapsed-time axis is the one the protocol uses:
seconds since the action phase started, negative during preparation, above 180
after a completed plant (ordering axis only). Values that rest on the ESTIMATED
movement clock carry ``estimated = 1``.
"""

from __future__ import annotations

import json
import math
from typing import Any

ACTION_CLOCK = 180
PREP_CLOCK = 45

#: Event types written to the ``events`` table, with the payload list they come from.
EVENT_TYPES = (
    "kill", "death", "downed", "revived", "operator_swap",
    "plant_start", "plant_complete", "disable_start", "disable_complete",
    "damage", "heal", "shot", "gadget_deployed", "gadget_removed", "drone_deployed", "drone_removed",
    "wall_hit", "reinforcement", "round_end",
)

_FEEDBACK_TYPES = {
    "Kill": "kill",
    "Death": "death",
    "Downed": "downed",
    "Revived": "revived",
    "OperatorSwap": "operator_swap",
    "DefuserPlantStart": "plant_start",
    "DefuserPlantComplete": "plant_complete",
    "DefuserDisableStart": "disable_start",
    "DefuserDisableComplete": "disable_complete",
}


def elapsed_of(event: dict[str, Any]) -> float | None:
    """Seconds since action start for a clocked event (None when unknown)."""
    seconds, phase = event.get("timeInSeconds"), event.get("phase")
    if seconds is None:
        return None
    if phase == "preparation":
        return float(-seconds)
    if phase == "action":
        return float(ACTION_CLOCK - seconds)
    if phase == "post_plant":
        return float(ACTION_CLOCK + PREP_CLOCK - seconds)
    return None


def clock_label(elapsed: float | None, estimated: bool = False) -> str:
    """``Prep 0:31`` / ``2:14`` / ``Post-Plant 0:20`` as the protocol prints it."""
    if elapsed is None:
        return "?"
    prefix = "~" if estimated else ""
    if elapsed < 0:
        secs = int(round(-elapsed))
    elif elapsed > ACTION_CLOCK:
        secs = int(round(ACTION_CLOCK + PREP_CLOCK - elapsed))
    else:
        secs = int(round(ACTION_CLOCK - elapsed))
    text = f"{secs // 60}:{secs % 60:02d}"
    if elapsed < 0:
        return f"{prefix}Prep {text}"
    if elapsed > ACTION_CLOCK:
        return f"{prefix}Post-Plant {text}"
    return prefix + text


def _role_of_team(payload: dict[str, Any]) -> dict[int, str | None]:
    return {i: t.get("role") for i, t in enumerate(payload.get("teams") or [])}


def _tracks(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    return {t["username"]: t.get("samples") or [] for t in payload.get("playerPositions") or []}


def position_at(samples: list[dict[str, Any]], t: float | None) -> dict[str, Any] | None:
    """Last sample with an estimated time at or before *t*."""
    if t is None:
        return None
    best = None
    for s in samples:
        st = s.get("t")
        if st is None:
            continue
        if st <= t:
            best = s
        else:
            break
    return best


def site_centre(payload: dict[str, Any]) -> tuple[float, float, float] | None:
    """Mean of the defenders' spawn positions (they spawn on the site)."""
    roles = _role_of_team(payload)
    pts = [
        p["spawnPosition"]
        for p in payload.get("players") or []
        if roles.get(p.get("teamIndex")) == "Defense" and p.get("spawnPosition")
    ]
    if not pts:
        return None
    n = len(pts)
    return (sum(p["x"] for p in pts) / n, sum(p["y"] for p in pts) / n, sum(p["z"] for p in pts) / n)


def round_summary(payload: dict[str, Any]) -> dict[str, Any]:
    teams = payload.get("teams") or []
    roles = _role_of_team(payload)
    winner = next((i for i, t in enumerate(teams) if t.get("won")), None)
    end = payload.get("roundEnd") or {}
    end_elapsed = elapsed_of(end) if end else None
    kills = sum(1 for e in payload.get("matchFeedback") or [] if e.get("type", {}).get("name") == "Kill")
    planted = any(e.get("type", {}).get("name") == "DefuserPlantComplete" for e in payload.get("matchFeedback") or [])
    disabled = any(e.get("type", {}).get("name") == "DefuserDisableComplete" for e in payload.get("matchFeedback") or [])
    centre = site_centre(payload)
    clock = payload.get("movementClock") or {}
    return {
        "round_number": int(payload.get("roundNumber") or 0),
        "map_name": (payload.get("map") or {}).get("name"),
        "map_id": (payload.get("map") or {}).get("id"),
        "site": payload.get("site"),
        "winner_team": winner,
        "winner_side": roles.get(winner) if winner is not None else None,
        "win_condition": teams[winner].get("winCondition") if winner is not None else None,
        "attack_team": next((i for i, r in roles.items() if r == "Attack"), None),
        "defense_team": next((i for i, r in roles.items() if r == "Defense"), None),
        "team_names": [t.get("name") for t in teams],
        "scores": [t.get("score") for t in teams],
        "starting_scores": [t.get("startingScore") for t in teams],
        "end_seconds": end.get("timeInSeconds"),
        "end_phase": end.get("phase"),
        "end_elapsed": end_elapsed,
        "duration_seconds": (end_elapsed + PREP_CLOCK) if end_elapsed is not None else None,
        "kills": kills,
        "planted": planted,
        "disabled": disabled,
        "players": len(payload.get("players") or []),
        "tracked_players": len(payload.get("playerPositions") or []),
        "movement_clock_anchors": clock.get("anchors"),
        "movement_clock_usable": bool(clock.get("usable")),
        "site_x": centre[0] if centre else None,
        "site_y": centre[1] if centre else None,
        "site_z": centre[2] if centre else None,
        "timestamp": payload.get("timestamp"),
        "game_version": payload.get("gameVersion"),
        "code_version": payload.get("codeVersion"),
        "match_id": payload.get("matchID"),
        "match_type": (payload.get("matchType") or {}).get("name"),
    }


def _distance(samples: list[dict[str, Any]]) -> float:
    total = 0.0
    prev = None
    for s in samples:
        if prev is not None:
            total += math.hypot(s["x"] - prev["x"], s["y"] - prev["y"])
        prev = s
    return total


def player_round_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    roles = _role_of_team(payload)
    tracks = _tracks(payload)
    feedback = payload.get("matchFeedback") or []
    health = payload.get("healthEvents") or []
    stats = {s.get("username"): s for s in payload.get("stats") or []}
    rows: list[dict[str, Any]] = []
    for p in payload.get("players") or []:
        name = p.get("username")
        kills = [e for e in feedback if e.get("type", {}).get("name") == "Kill" and e.get("username") == name]
        deaths = [
            e for e in feedback
            if (e.get("type", {}).get("name") == "Kill" and e.get("target") == name)
            or (e.get("type", {}).get("name") == "Death" and e.get("username") == name)
        ]
        kill_times = [elapsed_of(e) for e in kills]
        death_times = [elapsed_of(e) for e in deaths]
        dealt = sum(int(h.get("amount") or 0) for h in health if h.get("kind") == "damage" and h.get("attacker") == name and h.get("attribution") == "probable")
        dealt_amb = sum(int(h.get("amount") or 0) for h in health if h.get("kind") == "damage" and h.get("attacker") == name and h.get("attribution") == "ambiguous")
        taken = sum(int(h.get("amount") or 0) for h in health if h.get("kind") == "damage" and h.get("username") == name)
        downs = sum(1 for h in health if h.get("kind") == "down" and h.get("username") == name)
        revives = sum(1 for h in health if h.get("kind") == "revive" and h.get("username") == name)
        shots = sum(int(s.get("rounds") or 0) for s in payload.get("shotEvents") or [] if s.get("username") == name)
        hits = [d for d in payload.get("destructionEvents") or [] if d.get("username") == name]
        deploy = [d for d in payload.get("deployableEvents") or [] if d.get("username") == name]
        samples = tracks.get(name, [])
        stat = stats.get(name) or {}
        board = (stat.get("scoreboard") or {}).get("round") or {}
        loadout = {slot: (v or {}).get("name") for slot, v in (p.get("loadout") or {}).items()}
        rows.append(
            {
                "username": name,
                "profile_id": p.get("profileID"),
                "player_id": str(p.get("id")) if p.get("id") is not None else None,
                "team_index": p.get("teamIndex"),
                "side": roles.get(p.get("teamIndex")),
                "operator": (p.get("operator") or {}).get("name"),
                "loadout_json": json.dumps(loadout, ensure_ascii=False),
                "spawn": p.get("spawn"),
                "spawn_x": (p.get("spawnPosition") or {}).get("x"),
                "spawn_y": (p.get("spawnPosition") or {}).get("y"),
                "spawn_z": (p.get("spawnPosition") or {}).get("z"),
                "kills": len(kills),
                "deaths": 1 if deaths else 0,
                "headshots": sum(1 for e in kills if e.get("headshot")),
                "assists": board.get("assists"),
                "score": board.get("score"),
                "damage_dealt": dealt,
                "damage_dealt_ambiguous": dealt_amb,
                "damage_taken": taken,
                "shots": shots,
                "wall_hits": len(hits),
                "wall_hits_large": sum(1 for d in hits if d.get("large")),
                "gadgets_placed": sum(1 for d in deploy if d.get("event") == "deployed" and d.get("kind") == "gadget"),
                "drones_deployed": sum(1 for d in deploy if d.get("event") == "deployed" and d.get("kind") == "drone" and (elapsed_of(d) or 0) >= 0),
                "distance": round(_distance(samples), 1) if samples else None,
                "survived": 0 if deaths else 1,
                "first_kill_t": min((t for t in kill_times if t is not None), default=None),
                "death_t": min((t for t in death_times if t is not None), default=None),
                "downs": downs,
                "revives": revives,
                "sample_count": len(samples),
                "has_track": 1 if samples else 0,
                "reinforcements_est": sum(1 for r in payload.get("reinforcementEvents") or [] if r.get("username") == name and r.get("confidence") == "probable"),
            }
        )
    return rows


def _row(
    t: float | None,
    event: dict[str, Any] | None,
    type_: str,
    actor: str | None = None,
    target: str | None = None,
    *,
    pos: dict[str, Any] | None = None,
    value: float | None = None,
    estimated: bool = False,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "t": t,
        "seconds_remaining": (event or {}).get("timeInSeconds"),
        "phase": (event or {}).get("phase") or ("preparation" if t is not None and t < 0 else ("post_plant" if t is not None and t > ACTION_CLOCK else ("action" if t is not None else None))),
        "type": type_,
        "actor": actor,
        "target": target,
        "x": pos.get("x") if pos else None,
        "y": pos.get("y") if pos else None,
        "z": pos.get("z") if pos else None,
        "value": value,
        "estimated": 1 if estimated else 0,
        "detail_json": json.dumps(detail or {}, ensure_ascii=False),
    }


def event_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Chronological event rows. Positions attached to clocked events come from the
    estimated position track and are marked ``estimated``."""
    tracks = _tracks(payload)
    loadout_of = {p.get("username"): p.get("loadout") or {} for p in payload.get("players") or []}
    operator_of = {p.get("username"): (p.get("operator") or {}).get("name") for p in payload.get("players") or []}
    rows: list[dict[str, Any]] = []
    for e in payload.get("matchFeedback") or []:
        kind = _FEEDBACK_TYPES.get(e.get("type", {}).get("name"))
        if kind is None:
            continue
        t = elapsed_of(e)
        if kind == "kill":
            victim, killer = e.get("target"), e.get("username")
            pos_v = position_at(tracks.get(victim, []), t)
            pos_k = position_at(tracks.get(killer, []), t)
            dist = None
            if pos_v and pos_k:
                dist = round(math.hypot(pos_v["x"] - pos_k["x"], pos_v["y"] - pos_k["y"]), 1)
            detail = {"headshot": bool(e.get("headshot")), "victim_operator": operator_of.get(victim), "killer_operator": operator_of.get(killer), "distance": dist}
            rows.append(_row(t, e, "kill", killer, victim, pos=pos_k, estimated=pos_k is not None, detail=detail))
            rows.append(_row(t, e, "death", victim, killer, pos=pos_v, estimated=pos_v is not None, detail={"headshot": bool(e.get("headshot")), "killer": killer, "distance": dist}))
        elif kind == "death":
            name = e.get("username")
            pos = position_at(tracks.get(name, []), t)
            rows.append(_row(t, e, "death", name, None, pos=pos, estimated=pos is not None, detail={"killer": None}))
        elif kind == "operator_swap":
            rows.append(_row(t, e, kind, e.get("username"), None, detail={"operator": (e.get("operator") or {}).get("name")}))
        else:
            name = e.get("username")
            pos = position_at(tracks.get(name, []), t)
            rows.append(_row(t, e, kind, name, None, pos=pos, estimated=pos is not None, detail={"room": e.get("room")}))
    for h in payload.get("healthEvents") or []:
        t = elapsed_of(h)
        name = h.get("username")
        if h.get("kind") == "damage":
            pos = position_at(tracks.get(name, []), t)
            rows.append(
                _row(t, h, "damage", h.get("attacker"), name, pos=pos, value=float(h.get("amount") or 0), estimated=pos is not None,
                     detail={"attribution": h.get("attribution"), "hp_after": h.get("hpAfter"), "hp_before": h.get("hpBefore")})
            )
        elif h.get("kind") == "heal" and (t is None or t >= 0):
            rows.append(_row(t, h, "heal", name, None, value=float(h.get("amount") or 0), detail={"hp_after": h.get("hpAfter")}))
    for s in payload.get("shotEvents") or []:
        t = elapsed_of(s)
        rows.append(_row(t, s, "shot", s.get("username"), None, value=float(s.get("rounds") or 1)))
    swap_times: dict[str, list[float]] = {}
    for e in payload.get("matchFeedback") or []:
        if e.get("type", {}).get("name") == "OperatorSwap":
            ts = elapsed_of(e)
            if ts is not None:
                swap_times.setdefault(e.get("username"), []).append(ts)
    for d in payload.get("deployableEvents") or []:
        t = elapsed_of(d)
        name = d.get("username")
        slot = d.get("slot") or d.get("kind")
        if slot == "drone" and t is not None and t < 0:
            # measured: the drone pool is re-written at every operator swap and at the end of
            # preparation; only the first deployment in preparation is a real one
            if t > -2.0 or any(abs(t - ts) <= 1.5 for ts in swap_times.get(name, [])):
                continue
        item = None
        if slot in ("secondary_gadget", "operator_gadget"):
            item = (loadout_of.get(name, {}).get(slot) or {}).get("name")
        base = "drone" if d.get("kind") == "drone" else "gadget"
        type_ = f"{base}_{'deployed' if d.get('event') == 'deployed' else 'removed'}"
        pos = position_at(tracks.get(name, []), t)
        rows.append(_row(t, d, type_, name, None, pos=pos, estimated=pos is not None, detail={"slot": slot, "item": item}))
    for d in payload.get("destructionEvents") or []:
        t = d.get("t")
        rows.append(_row(float(t) if t is not None else None, None, "wall_hit", d.get("username"), None, pos=d.get("panel"), value=1.0, estimated=True, detail={"large": bool(d.get("large"))}))
    reinforcement_events = payload.get("reinforcementEvents")
    if reinforcement_events:
        for r in reinforcement_events:
            t = elapsed_of(r)
            rows.append(
                _row(t, r, "reinforcement", r.get("username"), None, pos=r.get("position"), value=float(r.get("remaining") or 0), estimated=r.get("confidence") == "ambiguous",
                     detail={"remaining": r.get("remaining"), "confidence": r.get("confidence"), "candidates": r.get("candidates") or []})
            )
    else:
        pool = payload.get("reinforcements") or {}
        for c in pool.get("changes") or []:
            t = elapsed_of(c)
            rows.append(_row(t, c, "reinforcement", None, None, value=float(c.get("remaining")), detail={"remaining": c.get("remaining")}))
    end = payload.get("roundEnd") or {}
    if end:
        rows.append(_row(elapsed_of(end), end, "round_end", None, None))
    rows.sort(key=lambda r: (r["t"] if r["t"] is not None else math.inf))
    return rows


def position_rows(payload: dict[str, Any]) -> list[tuple[str, float, float, float, float]]:
    out: list[tuple[str, float, float, float, float]] = []
    for track in payload.get("playerPositions") or []:
        name = track.get("username")
        for s in track.get("samples") or []:
            if s.get("t") is None:
                continue
            out.append((name, float(s["t"]), float(s["x"]), float(s["y"]), float(s["z"])))
    return out
