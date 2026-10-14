"""Human-readable room timeline of a match (``r6a rooms``).

Built straight from the own decoder's round payloads (``playerRooms`` plus the
match feedback). Meant for the local operator: it prints real usernames, exactly
like the replay shows them - use ``r6a analyze`` for publishable, pseudonymized
output.
"""

from __future__ import annotations

from typing import Any, Iterable

_PHASE_TITLES = (
    ("preparation", "prep"),
    ("action", "action"),
    ("post_plant", "post-plant"),
)


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def _path_line(rooms: list[dict[str, Any]], phase: str) -> str | None:
    stays = [r for r in rooms if r.get("phase") == phase]
    if not stays:
        return None
    return " > ".join(f"{_clock(r['timeInSeconds'])} {r['room']}" for r in stays)


def render_round(payload: dict[str, Any]) -> list[str]:
    teams = payload.get("teams") or []
    winner = next((t for t in teams if t.get("won")), None)
    outcome = "unknown"
    if winner:
        outcome = f"{winner.get('role', '?').lower()} won"
        if winner.get("winCondition"):
            outcome += f" ({winner['winCondition']})"
    number = int(payload.get("roundNumber") or 0) + 1
    lines = [
        f"=== Round {number} | {payload.get('map', {}).get('name')} | "
        f"site: {payload.get('site')} | {outcome}"
    ]
    role_of_team = {i: t.get("role") for i, t in enumerate(teams)}
    rooms_by_name = {r["username"]: r.get("rooms") or [] for r in payload.get("playerRooms") or []}
    deaths: dict[str, dict[str, Any]] = {}
    for update in payload.get("matchFeedback") or []:
        name = update.get("type", {}).get("name")
        if name == "Kill":
            deaths.setdefault(update.get("target"), update)
        elif name == "Death":
            deaths.setdefault(update.get("username"), {**update, "targetRoom": update.get("room")})
    holes: dict[str, list[int]] = {}
    for event in payload.get("destructionEvents") or []:
        if event.get("username"):
            bucket = holes.setdefault(event["username"], [0, 0])
            bucket[0] += 1
            bucket[1] += bool(event.get("large"))
    damage: dict[str, int] = {}
    for event in payload.get("healthEvents") or []:
        if event.get("kind") == "damage":
            damage[event["username"]] = damage.get(event["username"], 0) + int(event.get("amount") or 0)

    for side in ("Defense", "Attack"):
        lines.append(f"  {side.upper()}")
        for player in payload.get("players") or []:
            if role_of_team.get(player.get("teamIndex")) != side:
                continue
            name = player.get("username")
            operator = (player.get("operator") or {}).get("name") or "?"
            death = deaths.get(name)
            fate = (
                f"died {death['time']} in {death.get('targetRoom') or '?'}"
                if death
                else "survived"
            )
            taken = f", took {damage[name]} damage" if name in damage else ""
            hits = f", {holes[name][0]} wall hits ({holes[name][1]} large)" if name in holes else ""
            lines.append(f"    {name} ({operator}) - {fate}{taken}{hits}")
            loadout = player.get("loadout") or {}
            if loadout:
                items = [
                    (loadout[slot].get("name") or "?")
                    for slot in ("primary_weapon", "secondary_weapon", "operator_gadget", "secondary_gadget")
                    if slot in loadout
                ]
                lines.append(f"        loadout    {' / '.join(items)}")
            for phase, title in _PHASE_TITLES:
                line = _path_line(rooms_by_name.get(name, []), phase)
                if line:
                    lines.append(f"        {title:10s} {line}")

    tracks = payload.get("playerPositions") or []
    mclock = payload.get("movementClock") or {}
    if tracks:
        lines.append(
            f"  POSITIONS: {len(tracks)} players tracked ({sum(t['sampleCount'] for t in tracks)} samples), "
            f"clock estimated from {mclock.get('anchors', 0)} anchors - see analyze JSON playerPositions"
        )
    pool = payload.get("reinforcements") or {}
    if pool.get("start") is not None:
        lines.append(f"  REINFORCEMENTS: {pool.get('used')} of {pool.get('start')} used (defending team)")
    gadgets = payload.get("gadgetEvents") or []
    if gadgets:
        lines.append("  GADGET USES (experimental: counts only, gadget type not decoded)")
        for g in gadgets:
            lines.append(
                f"    {g['time']}  {g['username']} {g['slot'].replace('_', ' ')} "
                f"(-{g['used']}, {g['remaining']} left) [{g.get('room') or '?'}]"
            )

    shots: dict[str, int] = {}
    for s in payload.get("shotEvents") or []:
        shots[s["username"]] = shots.get(s["username"], 0) + 1
    dealt: dict[str, dict[str, int]] = {}
    for event in payload.get("healthEvents") or []:
        if event.get("kind") == "damage" and event.get("attacker"):
            bucket = dealt.setdefault(event["attacker"], {"probable": 0, "ambiguous": 0})
            bucket[event.get("attribution") or "ambiguous"] += int(event.get("amount") or 0)
    if shots or dealt:
        lines.append(
            "  SHOTS AND DAMAGE DEALT (attribution = nearest enemy shot before the hit, "
            "probable; hits without a shot nearby stay unattributed)"
        )
        for player in payload.get("players") or []:
            name = player.get("username")
            if name not in shots and name not in dealt:
                continue
            bucket = dealt.get(name, {})
            extra = f" (+{bucket['ambiguous']} ambiguous)" if bucket.get("ambiguous") else ""
            lines.append(
                f"    {name}: {shots.get(name, 0)} shots, dealt {bucket.get('probable', 0)} hp{extra}"
            )
    deployables = payload.get("deployableEvents") or []
    if deployables:
        lines.append("  DEPLOYABLES (removed = destroyed or picked up; by whom is not decoded)")
        for d in deployables:
            lines.append(
                f"    {d['time']}  {d['username']} {(d.get('slot') or d['kind']).replace('_', ' ')} "
                f"{d['event']} [{d.get('room') or '?'}]"
            )

    events = [
        u for u in payload.get("matchFeedback") or []
        if u.get("type", {}).get("name") != "OperatorSwap"
    ]
    if events:
        lines.append("  EVENTS")
    for update in events:
        kind = update["type"]["name"]
        if kind == "Kill":
            hs = " (headshot)" if update.get("headshot") else ""
            lines.append(
                f"    {update['time']}  {update['username']} [{update.get('killerRoom') or '?'}]"
                f" killed {update['target']} [{update.get('targetRoom') or '?'}]{hs}"
            )
        else:
            label = {
                "DefuserPlantStart": "starts planting",
                "DefuserPlantComplete": "PLANTED",
                "DefuserDisableStart": "starts disabling",
                "DefuserDisableComplete": "DISABLED the defuser",
                "Downed": "is DOWN (DBNO)",
                "Revived": "was revived",
                "Death": "died (no killer)",
            }.get(kind, kind)
            lines.append(
                f"    {update['time']}  {update.get('username')} {label} "
                f"[{update.get('room') or '?'}]"
            )
    return lines


def render_match(payloads: Iterable[dict[str, Any]]) -> str:
    out: list[str] = []
    for payload in payloads:
        out.extend(render_round(payload))
        out.append("")
    return "\n".join(out)
